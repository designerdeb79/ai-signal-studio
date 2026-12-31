"""Upload videos and thumbnails to YouTube via YouTube Data API v3 for AI Signal Studio.

Uses Desktop OAuth 2.0 (PKCE + loopback redirect) with google-auth and
google-api-python-client. Store your OAuth client secret at
`.secrets/client_secret.json` before running `--auth-only`.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import http.server
import json
import os
import secrets
import sys
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Any

import requests
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]
DEFAULT_CLIENT_SECRET = Path(".secrets/client_secret.json")
DEFAULT_TOKEN_PATH = Path(".secrets/youtube_token.json")
DEFAULT_CHANNEL_ID = "UCgAO2z9TZpn7twcNLjtHvoQ"  # AI Signal Studio (@theaisignalstudio)


def _pkce_pair() -> tuple[str, str]:
    """Return a (code_verifier, S256 code_challenge) pair for OAuth PKCE."""
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode("ascii")
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def _load_client_config(path: Path) -> dict[str, Any]:
    """Load OAuth client configuration from Google Cloud's client_secret JSON."""
    if not path.exists():
        raise FileNotFoundError(
            f"OAuth client secret not found at {path.resolve()}.\n"
            "Download your Desktop App OAuth JSON from Google Cloud Console and save it there."
        )
    raw = json.loads(path.read_text(encoding="utf-8"))
    cfg = raw.get("installed") or raw.get("web")
    if not cfg or not cfg.get("client_id") or not cfg.get("client_secret"):
        raise ValueError(f"Invalid OAuth client secret JSON structure in {path}")
    return cfg


def _run_oauth_flow(client_secret_path: Path) -> Credentials:
    """Authenticate interactively in a browser using localhost loopback + PKCE."""
    cfg = _load_client_config(client_secret_path)
    verifier, challenge = _pkce_pair()
    state = secrets.token_urlsafe(24)
    result: dict[str, str] = {}

    class CallbackHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            params = urllib.parse.parse_qs(parsed.query)
            if "error" in params:
                result["error"] = params["error"][0]
                body = b"<h2>Authorization denied or failed. You may close this tab.</h2>"
            elif "code" in params:
                result["code"] = params["code"][0]
                result["state"] = params.get("state", [""])[0]
                body = b"<h2>YouTube authorization complete! You may close this tab.</h2>"
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = http.server.HTTPServer(("127.0.0.1", 0), CallbackHandler)
    port = server.server_address[1]
    redirect_uri = f"http://127.0.0.1:{port}"

    auth_uri = cfg.get("auth_uri", "https://accounts.google.com/o/oauth2/auth")
    token_uri = cfg.get("token_uri", "https://oauth2.googleapis.com/token")

    query = urllib.parse.urlencode(
        {
            "client_id": cfg["client_id"],
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(SCOPES),
            "access_type": "offline",
            "prompt": "consent select_account",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )
    auth_url = f"{auth_uri}?{query}"

    print("\nOpen this URL in your browser and select the AI Signal Studio (@aisignalstudio) channel:\n")
    print(auth_url)
    print("\nWaiting for authorization callback on", redirect_uri, "...\n")
    webbrowser.open(auth_url)

    try:
        while "code" not in result and "error" not in result:
            server.handle_request()
    finally:
        server.server_close()

    if "error" in result:
        raise RuntimeError(f"OAuth authorization failed: {result['error']}")
    if result.get("state") != state:
        raise RuntimeError("OAuth state mismatch; aborting.")

    resp = requests.post(
        token_uri,
        data={
            "code": result["code"],
            "client_id": cfg["client_id"],
            "client_secret": cfg["client_secret"],
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
            "code_verifier": verifier,
        },
        timeout=30,
    )
    resp.raise_for_status()
    token_data = resp.json()

    return Credentials(
        token=token_data["access_token"],
        refresh_token=token_data.get("refresh_token"),
        token_uri=token_uri,
        client_id=cfg["client_id"],
        client_secret=cfg["client_secret"],
        scopes=SCOPES,
    )


def get_credentials(client_secret_path: Path, token_path: Path) -> Credentials:
    """Load cached credentials, refresh if expired, or run interactive OAuth."""
    creds: Credentials | None = None
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except RefreshError:
                print("Saved YouTube token expired/revoked; starting fresh authorization...")
                creds = _run_oauth_flow(client_secret_path)
        else:
            creds = _run_oauth_flow(client_secret_path)
        token_path.parent.mkdir(parents=True, exist_ok=True)
        token_path.write_text(creds.to_json(), encoding="utf-8")

    return creds


def verify_channel(youtube: Any, expected_channel_id: str | None) -> dict[str, str]:
    """Fetch the authenticated channel and guard against uploading to the wrong channel."""
    resp = youtube.channels().list(part="snippet", mine=True).execute()
    items = resp.get("items") or []
    if not items:
        raise RuntimeError("No YouTube channel found for the authorized Google account.")
    ch = items[0]
    info = {
        "id": ch["id"],
        "title": ch["snippet"].get("title", ""),
        "customUrl": ch["snippet"].get("customUrl", ""),
    }
    if expected_channel_id and info["id"] != expected_channel_id:
        raise RuntimeError(
            f"Authorized channel mismatch: got '{info['title']}' ({info['id']}), "
            f"expected {expected_channel_id}. Delete {DEFAULT_TOKEN_PATH} and re-authorize."
        )
    return info


def upload_video(
    youtube: Any,
    video_path: Path,
    title: str,
    description: str,
    tags: list[str],
    privacy: str,
    category_id: str,
    made_for_kids: bool,
    thumbnail_path: Path | None,
) -> str:
    """Upload a video and optional custom thumbnail, returning the new video ID."""
    body: dict[str, Any] = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": category_id,
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": made_for_kids,
        },
    }

    media = MediaFileUpload(str(video_path), chunksize=4 * 1024 * 1024, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"Upload progress: {int(status.progress() * 100)}%")

    video_id = response["id"]
    actual_privacy = response.get("status", {}).get("privacyStatus", privacy)
    print(f"Uploaded video ID: {video_id}")
    print(f"Privacy status: {actual_privacy}")
    print(f"Watch URL:  https://www.youtube.com/watch?v={video_id}")
    print(f"Studio URL: https://studio.youtube.com/video/{video_id}/edit")

    if thumbnail_path:
        try:
            youtube.thumbnails().set(
                videoId=video_id,
                media_body=MediaFileUpload(str(thumbnail_path)),
            ).execute()
            print(f"Thumbnail uploaded: {thumbnail_path}")
        except HttpError as exc:
            print(f"Warning: video uploaded, but thumbnail upload failed: {exc}", file=sys.stderr)

    return video_id


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Upload videos to YouTube via YouTube Data API v3.")
    parser.add_argument("--client-secret", type=Path, default=DEFAULT_CLIENT_SECRET)
    parser.add_argument("--token", type=Path, default=DEFAULT_TOKEN_PATH)
    parser.add_argument(
        "--expected-channel-id",
        default=os.environ.get("YOUTUBE_CHANNEL_ID", DEFAULT_CHANNEL_ID),
        help="Optional channel ID guard (defaults to AI Signal Studio, or set YOUTUBE_CHANNEL_ID).",
    )
    parser.add_argument("--allow-any-channel", action="store_true")
    parser.add_argument("--auth-only", action="store_true", help="Authenticate and print channel info only.")
    parser.add_argument("--dry-run", action="store_true", help="Validate inputs and metadata without uploading.")
    parser.add_argument("--video", type=Path)
    parser.add_argument("--title")
    parser.add_argument("--description", default="")
    parser.add_argument("--description-file", type=Path)
    parser.add_argument("--tags", default="", help="Comma-separated list of tags.")
    parser.add_argument("--thumbnail", type=Path)
    parser.add_argument("--privacy", choices=["private", "unlisted", "public"], default="private")
    parser.add_argument("--category", default="28", help="YouTube categoryId (28 = Science & Technology).")
    parser.add_argument("--made-for-kids", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    expected = None if (args.allow_any_channel or not args.expected_channel_id) else args.expected_channel_id

    if not args.auth_only:
        if not args.video or not args.title:
            print("Error: --video and --title are required unless --auth-only is set.", file=sys.stderr)
            return 2
        if not args.video.exists():
            print(f"Error: video file not found: {args.video}", file=sys.stderr)
            return 2
        if args.thumbnail and not args.thumbnail.exists():
            print(f"Error: thumbnail file not found: {args.thumbnail}", file=sys.stderr)
            return 2

    description = args.description
    if args.description_file:
        description = args.description_file.read_text(encoding="utf-8")
    tags = [t.strip() for t in args.tags.split(",") if t.strip()]

    if args.dry_run:
        print("Dry-run check passed:")
        print(f"  Video:     {args.video} ({args.video.stat().st_size} bytes)" if args.video else "  Auth only")
        print(f"  Title:     {args.title}")
        print(f"  Privacy:   {args.privacy}")
        print(f"  Category:  {args.category}")
        print(f"  Tags:      {len(tags)} tags")
        print(f"  Thumbnail: {args.thumbnail}")
        print(f"  Secret:    {args.client_secret} (exists={args.client_secret.exists()})")
        return 0

    creds = get_credentials(args.client_secret, args.token)
    youtube = build("youtube", "v3", credentials=creds)
    channel = verify_channel(youtube, expected)
    print(f"Authenticated channel: {channel['title']} ({channel['customUrl']}) [{channel['id']}]")

    if args.auth_only:
        return 0

    upload_video(
        youtube=youtube,
        video_path=args.video,
        title=args.title,
        description=description,
        tags=tags,
        privacy=args.privacy,
        category_id=args.category,
        made_for_kids=args.made_for_kids,
        thumbnail_path=args.thumbnail,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

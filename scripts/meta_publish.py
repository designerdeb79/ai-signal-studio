#!/usr/bin/env python3
"""Publish Reels to Facebook Pages and Instagram Professional accounts via Meta Graph API.

Supports both direct local MP4 uploads (resumable upload via rupload.facebook.com)
and publicly hosted video URLs, with zero secret leakage in CLI flags or logs.

Configuration (environment variables take priority over `.secrets/meta.json`):
    META_PAGE_ACCESS_TOKEN   Facebook Page access token (pages_show_list,
                             pages_read_engagement, pages_manage_posts; plus
                             instagram_basic & instagram_content_publish for IG)
    FB_PAGE_ID               Facebook Page ID (default: 61598492241675 — AI Signal Studio)
    IG_USER_ID               Instagram Business/Creator User ID (optional; auto-discovered
                             from FB_PAGE_ID if omitted)
    IG_ACCESS_TOKEN          Optional separate token for Instagram (defaults to page token)
    META_GRAPH_API_VERSION   Graph API version (default: v27.0)

Optional local config file (`.secrets/meta.json`, git-ignored):
    {
      "page_access_token": "...",
      "fb_page_id": "61598492241675",
      "ig_user_id": "",
      "ig_access_token": "",
      "api_version": "v27.0"
    }

Examples:
    # Check credentials and discover linked Instagram account
    python3 scripts/meta_publish.py --check-auth

    # Dry-run validate MP4 specs & caption lengths without making network calls
    python3 scripts/meta_publish.py \
        --video episodes/ep-02-ai-skill-stack-2027/output/india/episode_02_india.mp4 \
        --caption "India is adopting AI 22 pts faster than the global average (WEF 2027)." \
        --platforms fb,ig --dry-run

    # Publish Facebook Reel as DRAFT + Instagram Reel live
    python3 scripts/meta_publish.py \
        --video episodes/ep-02-ai-skill-stack-2027/output/india/episode_02_india.mp4 \
        --title "India's 28% AI Jobs Headline Explained" \
        --caption-file path/to/caption.txt \
        --platforms fb --fb-state DRAFT
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_API_VERSION = "v27.0"
DEFAULT_FB_PAGE_ID = "61598492241675"  # AI Signal Studio (@theaisignalstudio)
DEFAULT_CONFIG_PATH = Path(".secrets/meta.json")
GRAPH_HOST = "https://graph.facebook.com"
IG_CAPTION_MAX_CHARS = 2200
REEL_MIN_DURATION_S = 3.0
REEL_MAX_DURATION_S = 90.0


@dataclass
class MetaConfig:
    page_access_token: str
    ig_access_token: str
    fb_page_id: str
    ig_user_id: str
    api_version: str

    @property
    def graph_base(self) -> str:
        return f"{GRAPH_HOST}/{self.api_version}"


def _redact(text: str, *secrets_list: str) -> str:
    redacted = text
    for secret in secrets_list:
        if secret and len(secret) >= 6:
            redacted = redacted.replace(secret, "***REDACTED***")
    return redacted


def load_config(config_path: Path, api_version_override: str | None = None) -> MetaConfig:
    file_cfg: dict[str, Any] = {}
    if config_path.exists():
        file_cfg = json.loads(config_path.read_text(encoding="utf-8"))

    page_token = (
        os.environ.get("META_PAGE_ACCESS_TOKEN")
        or os.environ.get("FB_PAGE_ACCESS_TOKEN")
        or str(file_cfg.get("page_access_token", "")).strip()
    )
    ig_token = (
        os.environ.get("IG_ACCESS_TOKEN")
        or str(file_cfg.get("ig_access_token", "")).strip()
        or page_token
    )
    fb_page_id = (
        os.environ.get("FB_PAGE_ID")
        or str(file_cfg.get("fb_page_id", "")).strip()
        or DEFAULT_FB_PAGE_ID
    )
    ig_user_id = (
        os.environ.get("IG_USER_ID")
        or str(file_cfg.get("ig_user_id", "")).strip()
    )
    api_version = (
        api_version_override
        or os.environ.get("META_GRAPH_API_VERSION")
        or str(file_cfg.get("api_version", "")).strip()
        or DEFAULT_API_VERSION
    )
    if not api_version.startswith("v"):
        api_version = f"v{api_version}"

    return MetaConfig(
        page_access_token=page_token,
        ig_access_token=ig_token,
        fb_page_id=fb_page_id,
        ig_user_id=ig_user_id,
        api_version=api_version,
    )


def _api_error_message(status: int, body_text: str, cfg: MetaConfig) -> str:
    try:
        payload = json.loads(body_text)
        err = payload.get("error") or {}
        if err:
            parts = [
                err.get("message", "Unknown Graph API error"),
                f"type={err.get('type')}" if err.get("type") else "",
                f"code={err.get('code')}" if err.get("code") is not None else "",
                f"subcode={err.get('error_subcode')}" if err.get("error_subcode") is not None else "",
                f"fbtrace_id={err.get('fbtrace_id')}" if err.get("fbtrace_id") else "",
            ]
            msg = " | ".join(p for p in parts if p)
        else:
            msg = body_text[:500]
    except Exception:
        msg = body_text[:500]
    return _redact(f"HTTP {status}: {msg}", cfg.page_access_token, cfg.ig_access_token)


def _request_json(
    method: str,
    url: str,
    cfg: MetaConfig,
    timeout: int = 60,
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
    data: dict[str, Any] | bytes | None = None,
    headers: dict[str, str] | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    if "json" in kwargs and json_body is None:
        json_body = kwargs.pop("json")
    if kwargs:
        raise TypeError(f"Unexpected request kwargs: {sorted(kwargs)}")

    req_url = url
    if params:
        sep = "&" if "?" in req_url else "?"
        req_url = f"{req_url}{sep}{urllib.parse.urlencode(params)}"

    req_headers = dict(headers or {})
    body: bytes | None = None
    if json_body is not None:
        body = json.dumps(json_body).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    elif isinstance(data, dict):
        body = urllib.parse.urlencode(data).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
    elif isinstance(data, bytes):
        body = data

    req = urllib.request.Request(req_url, data=body, headers=req_headers, method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw_text = resp.read().decode("utf-8", errors="replace")
            status_code = resp.status
    except urllib.error.HTTPError as exc:
        err_text = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(_api_error_message(exc.code, err_text, cfg)) from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(_redact(f"Network error: {exc.reason}", cfg.page_access_token, cfg.ig_access_token)) from exc

    try:
        return json.loads(raw_text)
    except ValueError as exc:
        raise RuntimeError(f"Non-JSON response from Meta ({status_code}): {raw_text[:300]}") from exc


def probe_video_specs(video_path: Path) -> dict[str, Any]:
    """Validate local MP4 specs using ffprobe when available."""
    info: dict[str, Any] = {
        "path": str(video_path),
        "bytes": video_path.stat().st_size,
        "warnings": [],
    }
    if not shutil.which("ffprobe"):
        info["warnings"].append("ffprobe not installed; skipped codec/duration check")
        return info

    raw = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=codec_type,codec_name,width,height,pix_fmt,r_frame_rate,sample_rate,channels",
            "-of",
            "json",
            str(video_path),
        ],
        text=True,
    )
    parsed = json.loads(raw)
    duration = float(parsed.get("format", {}).get("duration", 0.0))
    info["duration_seconds"] = round(duration, 2)
    if duration < REEL_MIN_DURATION_S or duration > REEL_MAX_DURATION_S:
        info["warnings"].append(
            f"Duration {duration:.2f}s is outside Meta Reels spec ({REEL_MIN_DURATION_S:.0f}-{REEL_MAX_DURATION_S:.0f}s)."
        )

    for stream in parsed.get("streams", []):
        stype = stream.get("codec_type")
        if stype == "video":
            w = int(stream.get("width", 0))
            h = int(stream.get("height", 0))
            info["video"] = {
                "codec": stream.get("codec_name"),
                "width": w,
                "height": h,
                "pix_fmt": stream.get("pix_fmt"),
                "fps": stream.get("r_frame_rate"),
            }
            if w and h and abs((w / h) - (9 / 16)) > 0.03:
                info["warnings"].append(f"Aspect ratio {w}x{h} is not 9:16.")
            if w < 540 or h < 960:
                info["warnings"].append(f"Resolution {w}x{h} is below 540x960 minimum.")
            if stream.get("pix_fmt") and stream.get("pix_fmt") != "yuv420p":
                info["warnings"].append(f"Pixel format {stream.get('pix_fmt')} (yuv420p recommended).")
        elif stype == "audio":
            info["audio"] = {
                "codec": stream.get("codec_name"),
                "sample_rate": stream.get("sample_rate"),
                "channels": stream.get("channels"),
            }
    return info


def discover_accounts(cfg: MetaConfig) -> dict[str, Any]:
    """Fetch Page metadata and linked Instagram Business/Creator user ID."""
    if not cfg.page_access_token:
        raise RuntimeError(
            "Missing META_PAGE_ACCESS_TOKEN (or FB_PAGE_ACCESS_TOKEN / .secrets/meta.json page_access_token)."
        )
    data = _request_json(
        "GET",
        f"{cfg.graph_base}/{cfg.fb_page_id}",
        cfg,
        params={
            "fields": "id,name,username,instagram_business_account{id,username}",
            "access_token": cfg.page_access_token,
        },
    )
    ig_acct = data.get("instagram_business_account") or {}
    if not cfg.ig_user_id and ig_acct.get("id"):
        cfg.ig_user_id = str(ig_acct["id"])
    return data


def _upload_binary_rupload(
    upload_url: str,
    video_path: Path,
    access_token: str,
    cfg: MetaConfig,
    offset: int = 0,
    timeout: int = 900,
) -> dict[str, Any]:
    file_size = video_path.stat().st_size
    headers = {
        "Authorization": f"OAuth {access_token}",
        "offset": str(offset),
        "file_size": str(file_size),
        "Content-Type": "application/octet-stream",
        "Content-Length": str(file_size - offset),
    }
    with video_path.open("rb") as fh:
        if offset:
            fh.seek(offset)
        payload = fh.read()
    return _request_json("POST", upload_url, cfg, timeout=timeout, headers=headers, data=payload)


def publish_facebook_reel(
    cfg: MetaConfig,
    video_path: Path | None,
    video_url: str | None,
    caption: str,
    title: str,
    fb_state: str,
    scheduled_publish_time: int | None,
    poll_interval: int,
    poll_timeout: int,
) -> dict[str, Any]:
    """Upload and publish (or save as DRAFT / SCHEDULED) a Facebook Page Reel."""
    if not cfg.page_access_token:
        raise RuntimeError("Missing META_PAGE_ACCESS_TOKEN for Facebook Reels upload.")

    print(f"[FB] Initializing Reel upload session on Page {cfg.fb_page_id} ({cfg.api_version})...")
    start = _request_json(
        "POST",
        f"{cfg.graph_base}/{cfg.fb_page_id}/video_reels",
        cfg,
        json={"upload_phase": "start", "access_token": cfg.page_access_token},
    )
    video_id = str(start["video_id"])
    upload_url = start.get("upload_url") or f"https://rupload.facebook.com/video-upload/{cfg.api_version}/{video_id}"
    print(f"[FB] Upload session created: video_id={video_id}")

    if video_url:
        print("[FB] Sending hosted video URL to rupload...")
        _request_json(
            "POST",
            upload_url,
            cfg,
            timeout=180,
            headers={
                "Authorization": f"OAuth {cfg.page_access_token}",
                "file_url": video_url,
            },
        )
    else:
        assert video_path is not None
        size_mb = video_path.stat().st_size / (1024 * 1024)
        print(f"[FB] Uploading {video_path.name} ({size_mb:.2f} MB) to rupload...")
        try:
            _upload_binary_rupload(upload_url, video_path, cfg.page_access_token, cfg)
        except RuntimeError as exc:
            # Check bytes_transfered for a single clean resume attempt if interrupted
            print(f"[FB] Upload warning: {exc}; checking upload status for resume...")
            st = _request_json(
                "GET",
                f"{cfg.graph_base}/{video_id}",
                cfg,
                params={"fields": "status", "access_token": cfg.page_access_token},
            )
            up_phase = (st.get("status") or {}).get("uploading_phase") or {}
            transferred = int(up_phase.get("bytes_transfered", 0) or 0)
            if 0 < transferred < video_path.stat().st_size:
                print(f"[FB] Resuming upload from byte offset {transferred}...")
                _upload_binary_rupload(upload_url, video_path, cfg.page_access_token, cfg, offset=transferred)
            else:
                raise

    finish_params: dict[str, Any] = {
        "access_token": cfg.page_access_token,
        "video_id": video_id,
        "upload_phase": "finish",
        "video_state": fb_state,
        "description": caption,
    }
    if title:
        finish_params["title"] = title
    if fb_state == "SCHEDULED":
        if not scheduled_publish_time:
            raise RuntimeError("--scheduled-publish-time (unix timestamp) is required when --fb-state SCHEDULED.")
        finish_params["scheduled_publish_time"] = str(scheduled_publish_time)

    print(f"[FB] Finalizing Reel with video_state={fb_state}...")
    finish = _request_json(
        "POST",
        f"{cfg.graph_base}/{cfg.fb_page_id}/video_reels",
        cfg,
        data=finish_params,
    )

    deadline = time.time() + poll_timeout
    last_status: dict[str, Any] = {}
    while time.time() < deadline:
        st = _request_json(
            "GET",
            f"{cfg.graph_base}/{video_id}",
            cfg,
            params={"fields": "status", "access_token": cfg.page_access_token},
        )
        last_status = st.get("status") or {}
        video_status = str(last_status.get("video_status", "")).lower()
        proc_phase = last_status.get("processing_phase") or {}
        pub_phase = last_status.get("publishing_phase") or {}
        up_phase = last_status.get("uploading_phase") or {}

        for pname, phase in (("uploading", up_phase), ("processing", proc_phase), ("publishing", pub_phase)):
            if str(phase.get("status", "")).lower() == "error" or phase.get("error"):
                raise RuntimeError(f"Facebook Reel {pname} error: {phase.get('error') or phase}")

        print(
            f"[FB] status={video_status or 'unknown'} "
            f"(up={up_phase.get('status')}, proc={proc_phase.get('status')}, pub={pub_phase.get('status')})"
        )
        if fb_state == "DRAFT" and str(proc_phase.get("status", "")).lower() == "complete":
            break
        if fb_state == "SCHEDULED" and str(proc_phase.get("status", "")).lower() == "complete":
            break
        if video_status == "ready" or str(pub_phase.get("status", "")).lower() == "complete":
            break
        time.sleep(poll_interval)
    else:
        print(f"[FB] Warning: polling timed out after {poll_timeout}s; video_id={video_id} may still finish processing.")

    result = {
        "platform": "facebook",
        "video_id": video_id,
        "video_state": fb_state,
        "finish_response": finish,
        "status": last_status,
        "reel_url": f"https://www.facebook.com/reel/{video_id}",
    }
    print(f"[FB] Done: {result['reel_url']} (state={fb_state})")
    return result


def publish_instagram_reel(
    cfg: MetaConfig,
    video_path: Path | None,
    video_url: str | None,
    caption: str,
    cover_url: str | None,
    thumb_offset_ms: int | None,
    share_to_feed: bool,
    poll_interval: int,
    poll_timeout: int,
) -> dict[str, Any]:
    """Upload, process, and publish an Instagram Reel."""
    if not cfg.ig_access_token:
        raise RuntimeError("Missing IG_ACCESS_TOKEN or META_PAGE_ACCESS_TOKEN for Instagram Reels upload.")
    if not cfg.ig_user_id:
        print("[IG] IG_USER_ID not set; attempting auto-discovery via linked Facebook Page...")
        discover_accounts(cfg)
    if not cfg.ig_user_id:
        raise RuntimeError(
            "Could not resolve IG_USER_ID. Set IG_USER_ID in secrets/env or link your Instagram "
            "Professional account to Facebook Page " + cfg.fb_page_id
        )

    payload: dict[str, Any] = {
        "media_type": "REELS",
        "caption": caption,
        "share_to_feed": "true" if share_to_feed else "false",
        "access_token": cfg.ig_access_token,
    }
    if cover_url:
        payload["cover_url"] = cover_url
    if thumb_offset_ms is not None:
        payload["thumb_offset"] = str(thumb_offset_ms)

    if video_url:
        payload["video_url"] = video_url
        print(f"[IG] Creating Reel container from public URL for IG user {cfg.ig_user_id}...")
    else:
        payload["upload_type"] = "resumable"
        print(f"[IG] Creating resumable Reel container for IG user {cfg.ig_user_id}...")

    container = _request_json(
        "POST",
        f"{cfg.graph_base}/{cfg.ig_user_id}/media",
        cfg,
        data=payload,
    )
    container_id = str(container["id"])
    print(f"[IG] Container created: {container_id}")

    if not video_url:
        assert video_path is not None
        upload_uri = container.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{cfg.api_version}/{container_id}"
        size_mb = video_path.stat().st_size / (1024 * 1024)
        print(f"[IG] Uploading {video_path.name} ({size_mb:.2f} MB) to rupload...")
        _upload_binary_rupload(upload_uri, video_path, cfg.ig_access_token, cfg)

    deadline = time.time() + poll_timeout
    status_code = "IN_PROGRESS"
    while time.time() < deadline:
        st = _request_json(
            "GET",
            f"{cfg.graph_base}/{container_id}",
            cfg,
            params={"fields": "status_code,status", "access_token": cfg.ig_access_token},
        )
        status_code = str(st.get("status_code", "")).upper()
        print(f"[IG] container={container_id} status_code={status_code}")
        if status_code == "FINISHED":
            break
        if status_code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram container failed: {st}")
        time.sleep(poll_interval)
    else:
        raise RuntimeError(f"Instagram container {container_id} did not finish processing within {poll_timeout}s.")

    print(f"[IG] Publishing Reel container {container_id}...")
    published = _request_json(
        "POST",
        f"{cfg.graph_base}/{cfg.ig_user_id}/media_publish",
        cfg,
        data={"creation_id": container_id, "access_token": cfg.ig_access_token},
    )
    media_id = str(published["id"])

    permalink = ""
    try:
        meta = _request_json(
            "GET",
            f"{cfg.graph_base}/{media_id}",
            cfg,
            params={"fields": "permalink", "access_token": cfg.ig_access_token},
        )
        permalink = str(meta.get("permalink", ""))
    except RuntimeError as exc:
        print(f"[IG] Warning: published (media_id={media_id}), but permalink lookup failed: {exc}")

    result = {
        "platform": "instagram",
        "ig_user_id": cfg.ig_user_id,
        "container_id": container_id,
        "media_id": media_id,
        "permalink": permalink,
    }
    print(f"[IG] Done: media_id={media_id}" + (f" ({permalink})" if permalink else ""))
    return result


def parse_platforms(raw: str) -> list[str]:
    aliases = {"fb": "fb", "facebook": "fb", "ig": "ig", "insta": "ig", "instagram": "ig", "both": "both", "all": "both"}
    selected: list[str] = []
    for part in raw.lower().split(","):
        p = part.strip()
        if not p:
            continue
        norm = aliases.get(p)
        if not norm:
            raise ValueError(f"Unknown platform '{p}'. Use fb, ig, or both.")
        if norm == "both":
            for x in ("fb", "ig"):
                if x not in selected:
                    selected.append(x)
        elif norm not in selected:
            selected.append(norm)
    if not selected:
        raise ValueError("No valid platforms selected.")
    return selected


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Publish Reels to Facebook Pages & Instagram via Meta Graph API.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH, help="Optional JSON config path (.secrets/meta.json)")
    parser.add_argument("--api-version", default=None, help=f"Graph API version (default: {DEFAULT_API_VERSION})")
    parser.add_argument("--check-auth", action="store_true", help="Verify Page token and auto-discover linked Instagram account.")
    parser.add_argument("--platforms", default="both", help="Comma-separated targets: fb, ig, or both.")
    parser.add_argument("--video", type=Path, help="Local 9:16 MP4 path (uses resumable rupload).")
    parser.add_argument("--video-url", help="Publicly accessible HTTPS MP4 URL (alternative to --video).")
    parser.add_argument("--title", default="", help="Optional Reel title (Facebook).")
    parser.add_argument("--caption", default="", help="Caption/description text (including hashtags).")
    parser.add_argument("--caption-file", type=Path, help="Read caption/description from a text file.")
    parser.add_argument("--cover-url", default=None, help="Optional public HTTPS cover image URL (Instagram).")
    parser.add_argument("--thumb-offset-ms", type=int, default=None, help="Optional Instagram thumbnail offset in milliseconds.")
    parser.add_argument("--no-share-to-feed", action="store_true", help="Instagram: do not share Reel to the main profile grid.")
    parser.add_argument("--fb-state", choices=["DRAFT", "PUBLISHED", "SCHEDULED"], default="DRAFT", help="Facebook Reel state (default: DRAFT for safety).")
    parser.add_argument("--scheduled-publish-time", type=int, default=None, help="Unix timestamp for --fb-state SCHEDULED.")
    parser.add_argument("--poll-interval", type=int, default=6, help="Seconds between processing status checks.")
    parser.add_argument("--poll-timeout", type=int, default=300, help="Max seconds to wait for Meta processing.")
    parser.add_argument("--result-out", type=Path, default=None, help="Optional path to write JSON publish result summary.")
    parser.add_argument("--dry-run", action="store_true", help="Validate inputs, MP4 specs, and caption lengths without calling Meta APIs.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    cfg = load_config(args.config, args.api_version)

    if args.check_auth:
        info = discover_accounts(cfg)
        ig_acct = info.get("instagram_business_account") or {}
        print(f"API Version:   {cfg.api_version}")
        print(f"Facebook Page: {info.get('name')} (id={info.get('id')}, username={info.get('username')})")
        if ig_acct.get("id"):
            print(f"Instagram Biz: @{ig_acct.get('username')} (id={ig_acct.get('id')})")
        elif cfg.ig_user_id:
            print(f"Instagram Biz: configured id={cfg.ig_user_id}")
        else:
            print("Instagram Biz: NOT linked or missing instagram_basic permission")
        return 0

    try:
        platforms = parse_platforms(args.platforms)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if bool(args.video) == bool(args.video_url):
        print("Error: specify exactly one of --video or --video-url.", file=sys.stderr)
        return 2

    caption = args.caption
    if args.caption_file:
        if not args.caption_file.exists():
            print(f"Error: caption file not found: {args.caption_file}", file=sys.stderr)
            return 2
        caption = args.caption_file.read_text(encoding="utf-8").strip()

    if "ig" in platforms and len(caption) > IG_CAPTION_MAX_CHARS:
        print(
            f"Error: Instagram caption length ({len(caption)}) exceeds {IG_CAPTION_MAX_CHARS} chars.",
            file=sys.stderr,
        )
        return 2

    video_info: dict[str, Any] = {}
    if args.video:
        if not args.video.exists():
            print(f"Error: video file not found: {args.video}", file=sys.stderr)
            return 2
        video_info = probe_video_specs(args.video)
    else:
        assert args.video_url is not None
        if not args.video_url.startswith("https://"):
            print("Error: --video-url must start with https://", file=sys.stderr)
            return 2
        video_info = {"url": args.video_url, "warnings": []}

    if args.fb_state == "SCHEDULED" and "fb" in platforms and not args.scheduled_publish_time:
        print("Error: --scheduled-publish-time is required when --fb-state SCHEDULED.", file=sys.stderr)
        return 2

    if args.dry_run:
        summary = {
            "dry_run": True,
            "api_version": cfg.api_version,
            "platforms": platforms,
            "fb_page_id": cfg.fb_page_id,
            "fb_state": args.fb_state,
            "ig_user_id": cfg.ig_user_id or "(auto-discover from FB Page)",
            "has_page_token": bool(cfg.page_access_token),
            "has_ig_token": bool(cfg.ig_access_token),
            "title": args.title,
            "caption_length": len(caption),
            "caption_preview": caption[:140],
            "video": video_info,
        }
        print(json.dumps(summary, indent=2))
        if args.result_out:
            args.result_out.parent.mkdir(parents=True, exist_ok=True)
            args.result_out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        return 0

    results: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []

    if "fb" in platforms:
        try:
            results.append(
                publish_facebook_reel(
                    cfg=cfg,
                    video_path=args.video,
                    video_url=args.video_url,
                    caption=caption,
                    title=args.title,
                    fb_state=args.fb_state,
                    scheduled_publish_time=args.scheduled_publish_time,
                    poll_interval=args.poll_interval,
                    poll_timeout=args.poll_timeout,
                )
            )
        except Exception as exc:
            msg = _redact(str(exc), cfg.page_access_token, cfg.ig_access_token)
            print(f"[FB] ERROR: {msg}", file=sys.stderr)
            errors.append({"platform": "facebook", "error": msg})

    if "ig" in platforms:
        try:
            results.append(
                publish_instagram_reel(
                    cfg=cfg,
                    video_path=args.video,
                    video_url=args.video_url,
                    caption=caption,
                    cover_url=args.cover_url,
                    thumb_offset_ms=args.thumb_offset_ms,
                    share_to_feed=not args.no_share_to_feed,
                    poll_interval=args.poll_interval,
                    poll_timeout=args.poll_timeout,
                )
            )
        except Exception as exc:
            msg = _redact(str(exc), cfg.page_access_token, cfg.ig_access_token)
            print(f"[IG] ERROR: {msg}", file=sys.stderr)
            errors.append({"platform": "instagram", "error": msg})

    report = {
        "dry_run": False,
        "api_version": cfg.api_version,
        "results": results,
        "errors": errors,
    }
    if args.result_out:
        args.result_out.parent.mkdir(parents=True, exist_ok=True)
        args.result_out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())

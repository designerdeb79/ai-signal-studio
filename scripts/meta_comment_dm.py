#!/usr/bin/env python3
"""Zero-cost self-hosted Meta Webhook server for Facebook & Instagram Comment-to-DM.

Listens for Meta `comments` (Instagram) and `feed` (Facebook Page) webhooks,
matches trigger keywords from episode `dm-automation.json` configs, optionally
posts a rotated public reply, and sends a Private Reply DM containing your setup link.

Pure Python stdlib (zero pip dependencies) — runs on Cloud Run, Render, Fly.io,
or locally behind a tunnel.

Environment variables:
    META_PAGE_ACCESS_TOKEN   Page token (pages_manage_metadata, pages_messaging,
                             pages_read_engagement, instagram_basic,
                             instagram_manage_comments, instagram_manage_messages)
    META_VERIFY_TOKEN        Secret string you enter in Meta App → Webhooks
    META_APP_SECRET          Optional (recommended) Meta App Secret for X-Hub-Signature-256
    FB_PAGE_ID               Facebook Page ID (default: 61598492241675)
    IG_USER_ID               Instagram Business/Creator User ID (auto-discovered if omitted)
    IG_ACCESS_TOKEN          Optional separate IG token (defaults to META_PAGE_ACCESS_TOKEN)
    META_GRAPH_API_VERSION   Graph API version (default: v27.0)
    DM_RULES_GLOB            Glob for episode rules (default: episodes/*/dm-automation.json)
    PORT                     HTTP listen port (default: 8080)
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import random
import re
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

DEFAULT_API_VERSION = "v27.0"
DEFAULT_FB_PAGE_ID = "61598492241675"
GRAPH_HOST = "https://graph.facebook.com"
MAX_SEEN_IDS = 5000


def _redact(text: str, *secrets: str) -> str:
    out = text
    for s in secrets:
        if s and len(s) >= 6:
            out = out.replace(s, "***REDACTED***")
    return out


class CommentDMService:
    def __init__(
        self,
        page_access_token: str,
        ig_access_token: str,
        verify_token: str,
        app_secret: str = "",
        fb_page_id: str = DEFAULT_FB_PAGE_ID,
        ig_user_id: str = "",
        api_version: str = DEFAULT_API_VERSION,
        rules: list[dict[str, Any]] | None = None,
        dry_run: bool = False,
    ) -> None:
        self.page_access_token = page_access_token
        self.ig_access_token = ig_access_token or page_access_token
        self.verify_token = verify_token
        self.app_secret = app_secret
        self.fb_page_id = fb_page_id
        self.ig_user_id = ig_user_id
        self.api_version = api_version if api_version.startswith("v") else f"v{api_version}"
        self.rules = rules if rules is not None else []
        self.dry_run = dry_run
        self._lock = threading.Lock()
        self._seen_comments: deque[str] = deque(maxlen=MAX_SEEN_IDS)
        self._seen_set: set[str] = set()

    @property
    def graph_base(self) -> str:
        return f"{GRAPH_HOST}/{self.api_version}"

    @classmethod
    def from_env(cls, dry_run: bool = False) -> "CommentDMService":
        page_token = os.environ.get("META_PAGE_ACCESS_TOKEN", "").strip()
        ig_token = os.environ.get("IG_ACCESS_TOKEN", "").strip() or page_token
        verify_token = os.environ.get("META_VERIFY_TOKEN", "").strip()
        app_secret = os.environ.get("META_APP_SECRET", "").strip()
        fb_page_id = os.environ.get("FB_PAGE_ID", "").strip() or DEFAULT_FB_PAGE_ID
        ig_user_id = os.environ.get("IG_USER_ID", "").strip()
        api_version = os.environ.get("META_GRAPH_API_VERSION", "").strip() or DEFAULT_API_VERSION
        rules_glob = os.environ.get("DM_RULES_GLOB", "episodes/*/dm-automation.json")
        rules = load_rules(rules_glob)
        return cls(
            page_access_token=page_token,
            ig_access_token=ig_token,
            verify_token=verify_token,
            app_secret=app_secret,
            fb_page_id=fb_page_id,
            ig_user_id=ig_user_id,
            api_version=api_version,
            rules=rules,
            dry_run=dry_run,
        )

    def _mark_seen(self, comment_id: str) -> bool:
        """Return True if comment_id is new, False if already processed."""
        with self._lock:
            if comment_id in self._seen_set:
                return False
            if len(self._seen_comments) == self._seen_comments.maxlen:
                oldest = self._seen_comments.popleft()
                self._seen_set.discard(oldest)
            self._seen_comments.append(comment_id)
            self._seen_set.add(comment_id)
            return True

    def verify_signature(self, raw_body: bytes, header_sig: str) -> bool:
        if not self.app_secret:
            return True
        if not header_sig.startswith("sha256="):
            return False
        expected = hmac.new(self.app_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, header_sig[7:].strip())

    def _request_json(
        self,
        method: str,
        url: str,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if params:
            sep = "&" if "?" in url else "?"
            url = f"{url}{sep}{urllib.parse.urlencode(params)}"
        headers: dict[str, str] = {}
        body: bytes | None = None
        if json_body is not None:
            body = json.dumps(json_body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        elif data is not None:
            body = urllib.parse.urlencode(data).encode("utf-8")
            headers["Content-Type"] = "application/x-www-form-urlencoded"

        req = urllib.request.Request(url, data=body, headers=headers, method=method.upper())
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return json.loads(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            err = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(_redact(f"HTTP {exc.code}: {err[:400]}", self.page_access_token, self.ig_access_token)) from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(_redact(f"Network error: {exc.reason}", self.page_access_token, self.ig_access_token)) from exc

    def ensure_ig_user_id(self) -> str:
        if self.ig_user_id:
            return self.ig_user_id
        if self.dry_run:
            return "DRY_RUN_IG_USER"
        if not self.page_access_token:
            raise RuntimeError("Missing META_PAGE_ACCESS_TOKEN")
        info = self._request_json(
            "GET",
            f"{self.graph_base}/{self.fb_page_id}",
            params={"fields": "instagram_business_account{id}", "access_token": self.page_access_token},
        )
        ig_id = str((info.get("instagram_business_account") or {}).get("id", ""))
        if not ig_id:
            raise RuntimeError(f"No linked Instagram Business/Creator account found on Page {self.fb_page_id}")
        self.ig_user_id = ig_id
        return ig_id

    def match_rule(self, text: str, platform: str, media_id: str = "") -> dict[str, Any] | None:
        clean = (text or "").strip()
        if not clean:
            return None
        for rule in self.rules:
            if not rule.get("enabled", True):
                continue
            platforms = rule.get("platforms", ["fb", "ig"])
            if platform not in platforms:
                continue
            target_ids = rule.get("target_media_ids") or []
            if target_ids and media_id and media_id not in target_ids:
                continue
            for kw in rule.get("keywords", []):
                pattern = r"\b" + re.escape(kw.strip()) + r"\b"
                if re.search(pattern, clean, flags=re.IGNORECASE):
                    return rule
        return None

    def send_instagram_reply(self, comment_id: str, rule: dict[str, Any]) -> dict[str, Any]:
        ig_id = self.ensure_ig_user_id()
        dm_text = rule["dm_text"]
        public_replies = rule.get("public_replies") or []
        public_msg = random.choice(public_replies) if public_replies else ""

        if self.dry_run:
            return {"platform": "ig", "dry_run": True, "comment_id": comment_id, "dm_text": dm_text, "public_reply": public_msg}

        dm_res = self._request_json(
            "POST",
            f"{self.graph_base}/{ig_id}/messages",
            params={"access_token": self.ig_access_token},
            json_body={
                "recipient": {"comment_id": comment_id},
                "message": {"text": dm_text},
            },
        )
        pub_res: dict[str, Any] | None = None
        if public_msg:
            try:
                pub_res = self._request_json(
                    "POST",
                    f"{self.graph_base}/{comment_id}/replies",
                    data={"message": public_msg, "access_token": self.ig_access_token},
                )
            except Exception as exc:
                print(f"[IG] Public reply warning for {comment_id}: {exc}", file=sys.stderr)
        return {"platform": "ig", "comment_id": comment_id, "dm": dm_res, "public_reply": pub_res}

    def send_facebook_reply(self, comment_id: str, rule: dict[str, Any]) -> dict[str, Any]:
        dm_text = rule["dm_text"]
        public_replies = rule.get("public_replies") or []
        public_msg = random.choice(public_replies) if public_replies else ""

        if self.dry_run:
            return {"platform": "fb", "dry_run": True, "comment_id": comment_id, "dm_text": dm_text, "public_reply": public_msg}

        dm_res = self._request_json(
            "POST",
            f"{self.graph_base}/{comment_id}/private_replies",
            data={"message": dm_text, "access_token": self.page_access_token},
        )
        pub_res: dict[str, Any] | None = None
        if public_msg:
            try:
                pub_res = self._request_json(
                    "POST",
                    f"{self.graph_base}/{comment_id}/comments",
                    data={"message": public_msg, "access_token": self.page_access_token},
                )
            except Exception as exc:
                print(f"[FB] Public reply warning for {comment_id}: {exc}", file=sys.stderr)
        return {"platform": "fb", "comment_id": comment_id, "dm": dm_res, "public_reply": pub_res}

    def handle_webhook_payload(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        """Process a Meta Webhook event payload and return actions taken."""
        obj = payload.get("object", "")
        actions: list[dict[str, Any]] = []

        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                field = change.get("field", "")
                val = change.get("value") or {}

                # Instagram Reel / Post comment event
                if obj == "instagram" and field == "comments":
                    comment_id = str(val.get("id", ""))
                    text = str(val.get("text", ""))
                    from_id = str((val.get("from") or {}).get("id", ""))
                    media_id = str((val.get("media") or {}).get("id", ""))
                    if not comment_id or (self.ig_user_id and from_id == self.ig_user_id):
                        continue
                    if not self._mark_seen(f"ig:{comment_id}"):
                        continue
                    rule = self.match_rule(text, "ig", media_id)
                    if rule:
                        actions.append(self.send_instagram_reply(comment_id, rule))

                # Facebook Page Reel / Post comment event
                elif obj == "page" and field == "feed":
                    if val.get("item") != "comment" or val.get("verb") != "add":
                        continue
                    comment_id = str(val.get("comment_id", ""))
                    text = str(val.get("message", ""))
                    from_id = str((val.get("from") or {}).get("id", ""))
                    post_id = str(val.get("post_id", ""))
                    if not comment_id or from_id == self.fb_page_id:
                        continue
                    if not self._mark_seen(f"fb:{comment_id}"):
                        continue
                    rule = self.match_rule(text, "fb", post_id)
                    if rule:
                        actions.append(self.send_facebook_reply(comment_id, rule))

        return actions


def load_rules(glob_pattern: str = "episodes/*/dm-automation.json") -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []
    for path in sorted(Path(".").glob(glob_pattern)):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            data["_source"] = str(path)
            rules.append(data)
        except Exception as exc:
            print(f"[warn] Failed to load {path}: {exc}", file=sys.stderr)
    return rules


def make_handler(service: CommentDMService):
    class WebhookHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path in ("/", "/healthz"):
                body = json.dumps({"status": "ok", "rules_loaded": len(service.rules)}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)
                return

            if parsed.path == "/webhook":
                qs = urllib.parse.parse_qs(parsed.query)
                mode = (qs.get("hub.mode") or [""])[0]
                token = (qs.get("hub.verify_token") or [""])[0]
                challenge = (qs.get("hub.challenge") or [""])[0]
                if mode == "subscribe" and service.verify_token and hmac.compare_digest(token, service.verify_token):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(challenge.encode("utf-8"))
                else:
                    self.send_response(403)
                    self.end_headers()
                return

            self.send_response(404)
            self.end_headers()

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path != "/webhook":
                self.send_response(404)
                self.end_headers()
                return

            length = int(self.headers.get("Content-Length", "0") or "0")
            raw_body = self.rfile.read(length)
            sig = self.headers.get("X-Hub-Signature-256", "")
            if not service.verify_signature(raw_body, sig):
                self.send_response(403)
                self.end_headers()
                return

            try:
                payload = json.loads(raw_body.decode("utf-8"))
                actions = service.handle_webhook_payload(payload)
                print(f"[webhook] processed event -> {len(actions)} action(s)")
            except Exception as exc:
                print(f"[webhook] error: {exc}", file=sys.stderr)

            # Always return 200 quickly so Meta does not retry endlessly
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok":true}')

        def log_message(self, format: str, *args: object) -> None:
            return

    return WebhookHandler


def main() -> int:
    port = int(os.environ.get("PORT", "8080"))
    dry_run = "--dry-run" in sys.argv
    svc = CommentDMService.from_env(dry_run=dry_run)
    print(f"Comment-to-DM webhook listening on :{port} (rules={len(svc.rules)}, dry_run={dry_run})")
    server = ThreadingHTTPServer(("0.0.0.0", port), make_handler(svc))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

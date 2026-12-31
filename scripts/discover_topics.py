"""Discover fresh AI updates, open-source repos, and 2027 engineering signals.

Fetches trending AI/agent repositories from GitHub Search API and top AI stories
from Hacker News Algolia API, then saves a markdown brief for episode planning.

Usage:
    python scripts/discover_topics.py --days 14 --out topics-brief.md
"""

from __future__ import annotations

import argparse
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests


def fetch_github_ai_repos(days: int, limit: int = 8) -> tuple[list[dict], str | None]:
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    query = f"(ai OR llm OR agent OR mcp OR skills) created:>{since}"
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "ai-signal-studio"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    resp = requests.get(
        "https://api.github.com/search/repositories",
        params={"q": query, "sort": "stars", "order": "desc", "per_page": limit},
        headers=headers,
        timeout=15,
    )
    if resp.status_code == 403:
        return [], "GitHub Search API rate-limited (set GITHUB_TOKEN env var for higher limits)."
    resp.raise_for_status()
    return resp.json().get("items", []), None


def fetch_hn_ai_stories(limit: int = 8) -> list[dict]:
    resp = requests.get(
        "https://hn.algolia.com/api/v1/search_by_date",
        params={
            "query": "AI agents open source",
            "tags": "story",
            "numericFilters": "points>60",
            "hitsPerPage": limit,
        },
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json().get("hits", [])


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch AI signal topics for short-form reels")
    parser.add_argument("--days", type=int, default=14, help="Lookback window for GitHub repos")
    parser.add_argument("--out", type=Path, default=Path("topics-brief.md"), help="Output markdown path")
    args = parser.parse_args()

    repos, gh_note = fetch_github_ai_repos(args.days)
    stories = fetch_hn_ai_stories()

    lines = [
        f"# AI Signal Studio — Topic Brief ({datetime.now().strftime('%Y-%m-%d')})",
        "",
        f"## Trending Open-Source AI Repos (Last {args.days} Days)",
        "",
    ]
    if gh_note:
        lines.append(f"> Note: {gh_note}")
    for r in repos:
        desc = (r.get("description") or "No description").replace("\n", " ")
        lines.append(
            f"- **{r['full_name']}** ({r['stargazers_count']:,} stars) — {desc}  \n  {r['html_url']}"
        )

    lines.extend(["", "## High-Signal Hacker News AI Discussions", ""])
    for s in stories:
        url = s.get("url") or f"https://news.ycombinator.com/item?id={s['objectID']}"
        lines.append(f"- **{s.get('title', 'Untitled')}** ({s.get('points', 0)} pts) — {url}")

    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(repos)} repos and {len(stories)} stories to {args.out}")


if __name__ == "__main__":
    main()

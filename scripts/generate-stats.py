#!/usr/bin/env python3
"""
Generate verified GitHub profile telemetry SVGs for MohdMaaz000:
  - assets/stats-overview.svg
  - assets/stats-langs.svg

Data sources:
  - With GITHUB_TOKEN / GH_TOKEN: GitHub GraphQL API (single query for repos,
    non-fork stars received, GitHub Linguist language bytes, 1Y contributions
    with date range, pull requests, and issues).
  - Without token (local fallback): GitHub REST API + public contributions
    calendar HTML.

Permissions & Token Configuration:
  - In GitHub Actions, pass `GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}` with
    minimal workflow permission `contents: write` (to commit updated SVGs).
  - Never fabricates metrics; preserves existing SVGs if API requests fail or
    are rate-limited.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "assets"

SELECTED_AI_REPOS = (
    "ai-hrms-interview",
    "agentic-rag-system",
    "approval_workflow_automation",
    "Semantic-Product-Search-",
)

LANG_COLORS = {
    "Python": "#3B82F6",
    "TypeScript": "#60A5FA",
    "JavaScript": "#93C5FD",
    "HTML": "#CBD5E1",
    "CSS": "#94A3B8",
    "Jupyter Notebook": "#64748B",
    "Dockerfile": "#38BDF8",
    "Shell": "#475569",
    "Other": "#334155",
}


def http_get_json(url: str, token: str | None = None) -> Any:
    headers = {
        "User-Agent": "MohdMaaz000-Stats-Generator/2.0",
        "Accept": "application/vnd.github+json",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def http_get_text(url: str) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "MohdMaaz000-Stats-Generator/2.0"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="replace")


def graphql_query(query: str, variables: dict[str, Any], token: str) -> Any:
    payload = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "User-Agent": "MohdMaaz000-Stats-Generator/2.0",
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        if "errors" in data:
            raise RuntimeError(f"GraphQL errors: {data['errors']}")
        return data["data"]


def fetch_contributions_from_html(username: str) -> tuple[int, str]:
    """Parse 1Y contributions and date range from GitHub's public calendar."""
    page = http_get_text(f"https://github.com/users/{username}/contributions")
    match = re.search(r"([\d,]+)\s+contributions?\s+in\s+the\s+last\s+year", page, re.I)
    if not match:
        raise RuntimeError("Could not parse contribution count from public page")
    total = int(match.group(1).replace(",", ""))
    dates = re.findall(r'data-date="(\d{4}-\d{2}-\d{2})"', page)
    date_range = f"{min(dates)} to {max(dates)}" if dates else "Last 12 Months"
    return total, date_range


def fetch_github_stats(username: str, token: str | None) -> dict[str, Any]:
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    if token:
        gql = """
        query($login: String!) {
          user(login: $login) {
            repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
              nodes {
                name
                stargazerCount
                languages(first: 15, orderBy: {field: SIZE, direction: DESC}) {
                  edges {
                    size
                    node {
                      name
                    }
                  }
                }
              }
            }
            allPublicRepos: repositories(first: 1, ownerAffiliations: OWNER, privacy: PUBLIC) {
              totalCount
            }
            contributionsCollection {
              contributionCalendar {
                totalContributions
                weeks {
                  contributionDays {
                    date
                  }
                }
              }
            }
            pullRequests {
              totalCount
            }
            issues {
              totalCount
            }
          }
        }
        """
        u = graphql_query(gql, {"login": username}, token)["user"]
        lang_bytes: dict[str, int] = {}
        ai_lang_bytes: dict[str, int] = {}
        stars_received = 0
        selected_lower = {r.lower() for r in SELECTED_AI_REPOS}

        for node in u["repositories"]["nodes"]:
            stars_received += int(node.get("stargazerCount", 0))
            repo_name = (node.get("name") or "").lower()
            for edge in node.get("languages", {}).get("edges", []):
                name = edge["node"]["name"]
                sz = int(edge["size"])
                lang_bytes[name] = lang_bytes.get(name, 0) + sz
                if repo_name in selected_lower:
                    ai_lang_bytes[name] = ai_lang_bytes.get(name, 0) + sz

        cal = u["contributionsCollection"]["contributionCalendar"]
        all_days = [d["date"] for w in cal.get("weeks", []) for d in w.get("contributionDays", [])]
        date_range = f"{min(all_days)} to {max(all_days)}" if all_days else "Last 12 Months"

        return {
            "username": username,
            "public_repos": int(u["allPublicRepos"]["totalCount"]),
            "contributions": int(cal["totalContributions"]),
            "contrib_range": date_range,
            "pull_requests": int(u["pullRequests"]["totalCount"]),
            "issues": int(u["issues"]["totalCount"]),
            "stars_received": stars_received,
            "lang_bytes": lang_bytes,
            "ai_lang_bytes": ai_lang_bytes,
            "lang_complete": bool(lang_bytes),
            "updated_at": now_str,
        }

    # Unauthenticated REST fallback
    user = http_get_json(f"https://api.github.com/users/{username}")
    public_repos = int(user["public_repos"])

    repos: list[dict[str, Any]] = []
    page = 1
    while True:
        batch = http_get_json(
            f"https://api.github.com/users/{username}/repos?per_page=100&page={page}"
        )
        if not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1

    owned_repos = [r for r in repos if not r.get("fork", False)]
    stars_received = sum(int(r.get("stargazers_count", 0)) for r in owned_repos)

    lang_bytes = {}
    ai_lang_bytes = {}
    lang_fetch_errors = 0
    selected_lower = {r.lower() for r in SELECTED_AI_REPOS}

    for repo in owned_repos:
        langs_url = repo.get("languages_url")
        if not langs_url:
            continue
        repo_name = (repo.get("name") or "").lower()
        try:
            repo_langs = http_get_json(langs_url)
            for lang, b in repo_langs.items():
                sz = int(b)
                lang_bytes[lang] = lang_bytes.get(lang, 0) + sz
                if repo_name in selected_lower:
                    ai_lang_bytes[lang] = ai_lang_bytes.get(lang, 0) + sz
        except Exception as exc:
            lang_fetch_errors += 1
            print(f"[warn] skipping languages for {repo.get('name')}: {exc}", file=sys.stderr)

    contributions, date_range = fetch_contributions_from_html(username)
    pull_requests = int(
        http_get_json(f"https://api.github.com/search/issues?q=is:pr+author:{username}")["total_count"]
    )
    issues = int(
        http_get_json(f"https://api.github.com/search/issues?q=is:issue+author:{username}")["total_count"]
    )

    return {
        "username": username,
        "public_repos": public_repos,
        "contributions": contributions,
        "contrib_range": date_range,
        "pull_requests": pull_requests,
        "issues": issues,
        "stars_received": stars_received,
        "lang_bytes": lang_bytes,
        "ai_lang_bytes": ai_lang_bytes,
        "lang_complete": lang_fetch_errors == 0 and bool(lang_bytes),
        "updated_at": now_str,
    }


def render_overview_svg(stats: dict[str, Any]) -> str:
    metrics = [
        ("PUBLIC REPOS", f"{stats['public_repos']:,}"),
        ("CONTRIBUTIONS (1Y)", f"{stats['contributions']:,}"),
        ("STARS RECEIVED (OWNED)", f"{stats['stars_received']:,}"),
        ("PULL REQUESTS", f"{stats['pull_requests']:,}"),
        ("ISSUES OPENED", f"{stats['issues']:,}"),
        ("ACCOUNT", f"@{html.escape(stats['username'])}"),
    ]

    cells = []
    for idx, (label, value) in enumerate(metrics):
        col = idx % 3
        row = idx // 3
        x = 24 + col * 180
        y = 70 + row * 90
        val_color = "#60A5FA" if idx in (1, 2) else "#F8FAFC"
        val_size = "15" if idx == 5 else "24"
        cells.append(
            f"""  <g transform="translate({x}, {y})">
    <rect width="168" height="76" rx="8" fill="#111827" stroke="#1E293B"/>
    <text x="14" y="25" font-family="'JetBrains Mono', monospace" font-size="9.5" fill="#64748B">{label}</text>
    <text x="14" y="56" font-family="'Inter', 'Segoe UI', sans-serif" font-size="{val_size}" font-weight="700" fill="{val_color}">{value}</text>
  </g>"""
        )

    cells_str = "\n".join(cells)
    contrib_range = html.escape(stats.get("contrib_range", "Last 12 Months"))
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 580 295" width="100%" role="img" aria-label="GitHub Overview Statistics">
  <rect width="580" height="295" rx="12" fill="#0E131D" stroke="#1F2937" stroke-width="1"/>
  <rect x="0" y="0" width="580" height="3" rx="1.5" fill="#3B82F6" opacity="0.85"/>
  <text x="24" y="32" font-family="'JetBrains Mono', monospace" font-size="11" fill="#60A5FA" letter-spacing="1.2">TELEMETRY // ACCOUNT OVERVIEW</text>
  <text x="556" y="32" text-anchor="end" font-family="'JetBrains Mono', monospace" font-size="9.5" fill="#64748B">UPDATED {stats['updated_at']}</text>
  <line x1="24" y1="45" x2="556" y2="45" stroke="#1E293B"/>
{cells_str}
  <text x="24" y="276" font-family="'JetBrains Mono', monospace" font-size="9.5" fill="#64748B">Contribution window: {contrib_range} · Stars received exclude starred-by-me &amp; forks.</text>
</svg>
"""


def _sort_and_bucket_langs(lang_bytes: dict[str, int], max_named: int = 5) -> list[tuple[str, int]]:
    sorted_items = sorted(lang_bytes.items(), key=lambda kv: kv[1], reverse=True)
    top = sorted_items[:max_named]
    other_bytes = sum(v for _, v in sorted_items[max_named:])
    if other_bytes > 0:
        top.append(("Other", other_bytes))
    return top


def render_langs_svg(stats: dict[str, Any]) -> str:
    lang_bytes: dict[str, int] = stats["lang_bytes"]
    total = sum(lang_bytes.values()) or 1

    # Sort overall distribution by actual byte count descending
    ordered_langs = _sort_and_bucket_langs(lang_bytes, max_named=5)

    # Stacked proportional bar (width 532)
    bar_x = 24.0
    bar_w = 532.0
    bar_segments = []
    cur_x = bar_x
    for idx, (lang, b) in enumerate(ordered_langs):
        seg_w = (b / total) * bar_w
        if idx == len(ordered_langs) - 1:
            seg_w = (bar_x + bar_w) - cur_x
        color = LANG_COLORS.get(lang, "#475569")
        bar_segments.append(
            f'    <rect x="{cur_x:.2f}" y="58" width="{max(seg_w, 1.0):.2f}" height="8" fill="{color}"/>'
        )
        cur_x += seg_w

    # Primary featured card: Python (kept visually prominent without manipulating percentages)
    py_bytes = lang_bytes.get("Python", 0)
    py_pct = (py_bytes / total) * 100.0
    py_bar_w = max(4.0, (py_pct / 100.0) * 504.0)

    # Remaining sorted languages in secondary cards
    secondary = [(lang, b) for lang, b in ordered_langs if lang != "Python"]
    sec_cards = []
    for idx, (lang, b) in enumerate(secondary[:5]):
        pct = (b / total) * 100.0
        color = LANG_COLORS.get(lang, "#475569")
        safe_lang = html.escape(lang)
        if idx < 3:
            w = 172
            x = 24 + idx * 180
            y = 140
        else:
            w = 262
            x = 24 + (idx - 3) * 270
            y = 174
        sec_cards.append(
            f"""  <g transform="translate({x}, {y})">
    <rect width="{w}" height="28" rx="6" fill="#111827" stroke="#1E293B"/>
    <circle cx="14" cy="14" r="3.8" fill="{color}"/>
    <text x="25" y="18" font-family="'Inter', 'Segoe UI', sans-serif" font-size="11.5" font-weight="500" fill="#E2E8F0">{safe_lang}</text>
    <text x="{w - 11}" y="18" text-anchor="end" font-family="'JetBrains Mono', monospace" font-size="10.5" fill="#94A3B8">{pct:.1f}%</text>
  </g>"""
        )

    # Selected 4 AI projects distribution (calculated dynamically from GitHub Linguist)
    ai_bytes: dict[str, int] = stats.get("ai_lang_bytes") or {}
    ai_total = sum(ai_bytes.values()) or 1
    ai_sorted = _sort_and_bucket_langs(ai_bytes, max_named=3)
    ai_summary = " · ".join(f"{lang} {(b / ai_total) * 100:.1f}%" for lang, b in ai_sorted)

    ai_bar_segments = []
    ai_cur_x = 38.0
    ai_bar_w = 504.0
    for idx, (lang, b) in enumerate(ai_sorted):
        seg_w = (b / ai_total) * ai_bar_w
        if idx == len(ai_sorted) - 1:
            seg_w = (38.0 + ai_bar_w) - ai_cur_x
        color = LANG_COLORS.get(lang, "#475569")
        ai_bar_segments.append(
            f'    <rect x="{ai_cur_x:.2f}" y="248" width="{max(seg_w, 1.0):.2f}" height="6" fill="{color}"/>'
        )
        ai_cur_x += seg_w

    segments_str = "\n".join(bar_segments)
    sec_cards_str = "\n".join(sec_cards)
    ai_segments_str = "\n".join(ai_bar_segments)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 580 295" width="100%" role="img" aria-label="Programming Language Distribution">
  <defs>
    <clipPath id="langBarClip">
      <rect x="24" y="58" width="532" height="8" rx="4"/>
    </clipPath>
    <clipPath id="aiBarClip">
      <rect x="38" y="248" width="504" height="6" rx="3"/>
    </clipPath>
  </defs>
  <rect width="580" height="295" rx="12" fill="#0E131D" stroke="#1F2937" stroke-width="1"/>
  <rect x="0" y="0" width="580" height="3" rx="1.5" fill="#3B82F6" opacity="0.85"/>
  <text x="24" y="32" font-family="'JetBrains Mono', monospace" font-size="11" fill="#60A5FA" letter-spacing="1.2">OVERALL LANGUAGES // GITHUB LINGUIST</text>
  <text x="556" y="32" text-anchor="end" font-family="'JetBrains Mono', monospace" font-size="9.5" fill="#64748B">NON-FORK REPOS · SORTED</text>
  <line x1="24" y1="45" x2="556" y2="45" stroke="#1E293B"/>

  <!-- Overall Account Proportional Bar -->
  <g clip-path="url(#langBarClip)">
{segments_str}
  </g>

  <!-- Primary Featured Language Card: Python -->
  <g transform="translate(24, 74)">
    <rect width="532" height="56" rx="8" fill="#111827" stroke="#2563EB" stroke-opacity="0.8" stroke-width="1.2"/>
    <circle cx="18" cy="22" r="5.5" fill="#3B82F6"/>
    <text x="32" y="27" font-family="'Inter', 'Segoe UI', sans-serif" font-size="17" font-weight="700" fill="#F8FAFC">Python</text>
    <rect x="106" y="13" width="70" height="18" rx="4" fill="#0B1528" stroke="#2563EB" stroke-opacity="0.8"/>
    <text x="141" y="25" text-anchor="middle" font-family="'JetBrains Mono', monospace" font-size="9" font-weight="600" fill="#60A5FA" letter-spacing="0.8">PRIMARY</text>
    <text x="516" y="27" text-anchor="end" font-family="'JetBrains Mono', monospace" font-size="18" font-weight="700" fill="#60A5FA">{py_pct:.1f}%</text>
    <rect x="14" y="40" width="504" height="5" rx="2.5" fill="#0B0F17"/>
    <rect x="14" y="40" width="{py_bar_w:.1f}" height="5" rx="2.5" fill="#3B82F6"/>
  </g>

  <!-- Secondary Sorted Language Cards -->
{sec_cards_str}

  <!-- Selected 4 AI Projects Breakdown -->
  <rect x="24" y="212" width="532" height="50" rx="8" fill="#0B0F17" stroke="#1E293B"/>
  <text x="38" y="231" font-family="'JetBrains Mono', monospace" font-size="9.5" fill="#94A3B8" letter-spacing="0.6">SELECTED 4 AI PROJECTS</text>
  <text x="542" y="231" text-anchor="end" font-family="'JetBrains Mono', monospace" font-size="9.5" fill="#CBD5E1">{html.escape(ai_summary)}</text>
  <g clip-path="url(#aiBarClip)">
{ai_segments_str}
  </g>

  <!-- Methodology Note -->
  <text x="24" y="280" font-family="'JetBrains Mono', monospace" font-size="9.2" fill="#64748B">Calculated from GitHub Linguist byte counts (forks excluded; AI row = 4 featured repos).</text>
</svg>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate verified GitHub telemetry SVGs.")
    parser.add_argument("--user", default=os.environ.get("GITHUB_USERNAME", "MohdMaaz000"))
    args = parser.parse_args()

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or None
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)

    try:
        stats = fetch_github_stats(args.user, token)
    except (urllib.error.URLError, TimeoutError, RuntimeError, KeyError) as exc:
        print(f"[error] Failed to fetch GitHub stats for {args.user}: {exc}", file=sys.stderr)
        overview_exists = (ASSETS_DIR / "stats-overview.svg").exists()
        langs_exists = (ASSETS_DIR / "stats-langs.svg").exists()
        if overview_exists and langs_exists:
            print("[info] Preserving existing stats SVGs due to API error.", file=sys.stderr)
            return 0
        return 1

    (ASSETS_DIR / "stats-overview.svg").write_text(render_overview_svg(stats), encoding="utf-8")
    langs_path = ASSETS_DIR / "stats-langs.svg"
    if stats.get("lang_complete", True) or not langs_path.exists():
        langs_path.write_text(render_langs_svg(stats), encoding="utf-8")
    else:
        print("[warn] Incomplete language fetch; preserving existing stats-langs.svg.", file=sys.stderr)

    print(
        f"[ok] Updated stats for {args.user}: "
        f"repos={stats['public_repos']}, contributions={stats['contributions']} ({stats['contrib_range']}), "
        f"stars_received={stats['stars_received']}, prs={stats['pull_requests']}, issues={stats['issues']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

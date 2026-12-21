#!/usr/bin/env python3
"""
Fetch real GitHub account statistics for MohdMaaz000 and render
monochrome-dark SVG cards (assets/stats-overview.svg & assets/stats-langs.svg).

Uses GITHUB_TOKEN (if provided) for GraphQL + higher rate limits, and
gracefully falls back to public REST + contribution calendar HTML locally.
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
AI_FOCUS_REPOS = ("agentic-rag-system", "Semantic-Product-Search-")

LANG_COLORS = {
    "Python": "#3B82F6",
    "TypeScript": "#60A5FA",
    "JavaScript": "#93C5FD",
    "HTML": "#CBD5E1",
    "CSS": "#94A3B8",
    "Jupyter Notebook": "#64748B",
    "Shell": "#475569",
    "PowerShell": "#475569",
    "Dockerfile": "#38BDF8",
    "Other": "#334155",
}


def http_get_json(url: str, token: str | None = None) -> Any:
    headers = {
        "User-Agent": "MohdMaaz000-Profile-Stats/1.0",
        "Accept": "application/vnd.github+json",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def http_get_text(url: str) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "MohdMaaz000-Profile-Stats/1.0"},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.read().decode("utf-8", errors="replace")


def graphql_query(query: str, variables: dict[str, Any], token: str) -> Any:
    payload = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "User-Agent": "MohdMaaz000-Profile-Stats/1.0",
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        if "errors" in data:
            raise RuntimeError(f"GraphQL errors: {data['errors']}")
        return data["data"]


def fetch_contributions_from_html(username: str) -> int:
    """Parse total contributions from GitHub's public contributions fragment."""
    page = http_get_text(f"https://github.com/users/{username}/contributions")
    match = re.search(r"([\d,]+)\s+contributions?\s+in\s+the\s+last\s+year", page, re.I)
    if match:
        return int(match.group(1).replace(",", ""))
    # Fallback: sum data-level / tooltip counts if heading format shifts
    counts = re.findall(r"(\d+)\s+contributions?\s+on\s+", page)
    if counts:
        return sum(int(c) for c in counts)
    raise RuntimeError("Could not parse contribution count from public page")


def fetch_github_stats(username: str, token: str | None) -> dict[str, Any]:
    if token:
        gql = """
        query($login: String!) {
          user(login: $login) {
            repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
              totalCount
              nodes {
                name
                stargazerCount
                languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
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
        try:
            u = graphql_query(gql, {"login": username}, token)["user"]
            lang_bytes: dict[str, int] = {}
            ai_lang_bytes: dict[str, int] = {}
            total_stars = 0
            for node in u["repositories"]["nodes"]:
                total_stars += int(node.get("stargazerCount", 0))
                repo_name = node.get("name", "")
                for edge in node.get("languages", {}).get("edges", []):
                    name = edge["node"]["name"]
                    sz = int(edge["size"])
                    lang_bytes[name] = lang_bytes.get(name, 0) + sz
                    if repo_name in AI_FOCUS_REPOS:
                        ai_lang_bytes[name] = ai_lang_bytes.get(name, 0) + sz
            return {
                "username": username,
                "public_repos": int(u["allPublicRepos"]["totalCount"]),
                "contributions": int(
                    u["contributionsCollection"]["contributionCalendar"]["totalContributions"]
                ),
                "pull_requests": int(u["pullRequests"]["totalCount"]),
                "issues": int(u["issues"]["totalCount"]),
                "stars": total_stars,
                "lang_bytes": lang_bytes,
                "ai_lang_bytes": ai_lang_bytes,
                "lang_complete": bool(lang_bytes),
                "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d UTC"),
            }
        except Exception as exc:
            print(f"[warn] GraphQL stats failed, falling back to REST/HTML: {exc}", file=sys.stderr)

    user = http_get_json(f"https://api.github.com/users/{username}", token)
    public_repos = int(user["public_repos"])

    # Paginate all public repos
    repos: list[dict[str, Any]] = []
    page = 1
    while True:
        batch = http_get_json(
            f"https://api.github.com/users/{username}/repos?per_page=100&page={page}",
            token,
        )
        if not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1

    owned_repos = [r for r in repos if not r.get("fork", False)]
    total_stars = sum(int(r.get("stargazers_count", 0)) for r in owned_repos)

    # Aggregate language bytes across owned repos
    lang_bytes = {}
    ai_lang_bytes: dict[str, int] = {}
    lang_fetch_errors = 0
    for repo in owned_repos:
        langs_url = repo.get("languages_url")
        if not langs_url:
            continue
        repo_name = repo.get("name", "")
        try:
            repo_langs = http_get_json(langs_url, token)
            for lang, b in repo_langs.items():
                sz = int(b)
                lang_bytes[lang] = lang_bytes.get(lang, 0) + sz
                if repo_name in AI_FOCUS_REPOS:
                    ai_lang_bytes[lang] = ai_lang_bytes.get(lang, 0) + sz
        except Exception as exc:
            lang_fetch_errors += 1
            print(f"[warn] skipping languages for {repo_name}: {exc}", file=sys.stderr)

    if lang_fetch_errors > 0 and lang_fetch_errors >= len(owned_repos) // 2:
        print(
            f"[warn] {lang_fetch_errors}/{len(owned_repos)} repo language calls failed (likely unauthenticated rate limit); "
            "language totals may be incomplete without GITHUB_TOKEN.",
            file=sys.stderr,
        )

    try:
        contributions = fetch_contributions_from_html(username)
    except Exception as exc:
        print(f"[warn] Contribution HTML fetch failed: {exc}", file=sys.stderr)
        contributions = 0

    try:
        pr_search = http_get_json(
            f"https://api.github.com/search/issues?q=is:pr+author:{username}",
            token,
        )
        pull_requests = int(pr_search["total_count"])
    except Exception as exc:
        print(f"[warn] PR search failed: {exc}", file=sys.stderr)
        pull_requests = 0

    try:
        issue_search = http_get_json(
            f"https://api.github.com/search/issues?q=is:issue+author:{username}",
            token,
        )
        issues = int(issue_search["total_count"])
    except Exception as exc:
        print(f"[warn] Issue search failed: {exc}", file=sys.stderr)
        issues = 0

    return {
        "username": username,
        "public_repos": public_repos,
        "contributions": contributions,
        "pull_requests": pull_requests,
        "issues": issues,
        "stars": total_stars,
        "lang_bytes": lang_bytes,
        "ai_lang_bytes": ai_lang_bytes,
        "lang_complete": lang_fetch_errors == 0 and bool(lang_bytes),
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d UTC"),
    }


def render_overview_svg(stats: dict[str, Any]) -> str:
    metrics = [
        ("PUBLIC REPOS", f"{stats['public_repos']:,}"),
        ("CONTRIBUTIONS (1Y)", f"{stats['contributions']:,}"),
        ("STARS RECEIVED", f"{stats['stars']:,}"),
        ("PULL REQUESTS", f"{stats['pull_requests']:,}"),
        ("ISSUES OPENED", f"{stats['issues']:,}"),
        ("ACCOUNT", f"@{html.escape(stats['username'])}"),
    ]

    cells = []
    for idx, (label, value) in enumerate(metrics):
        col = idx % 3
        row = idx // 3
        x = 24 + col * 180
        y = 74 + row * 94
        val_color = "#60A5FA" if idx in (1, 2) else "#F8FAFC"
        val_size = "15" if idx == 5 else "24"
        cells.append(
            f"""  <g transform="translate({x}, {y})">
    <rect width="168" height="78" rx="8" fill="#111827" stroke="#1E293B"/>
    <text x="14" y="26" font-family="'JetBrains Mono', monospace" font-size="10" fill="#64748B">{label}</text>
    <text x="14" y="57" font-family="'Inter', 'Segoe UI', sans-serif" font-size="{val_size}" font-weight="700" fill="{val_color}">{value}</text>
  </g>"""
        )

    cells_str = "\n".join(cells)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 580 285" width="100%" role="img" aria-label="GitHub Overview Statistics">
  <rect width="580" height="285" rx="12" fill="#0E131D" stroke="#1F2937" stroke-width="1"/>
  <rect x="0" y="0" width="580" height="3" rx="1.5" fill="#3B82F6" opacity="0.85"/>
  <text x="24" y="34" font-family="'JetBrains Mono', monospace" font-size="11" fill="#60A5FA" letter-spacing="1.2">TELEMETRY // ACCOUNT OVERVIEW</text>
  <text x="556" y="34" text-anchor="end" font-family="'JetBrains Mono', monospace" font-size="10" fill="#64748B">SYNCED {stats['updated_at']}</text>
  <line x1="24" y1="48" x2="556" y2="48" stroke="#1E293B"/>
{cells_str}
</svg>
"""


def render_langs_svg(stats: dict[str, Any]) -> str:
    lang_bytes: dict[str, int] = stats["lang_bytes"]
    total = sum(lang_bytes.values()) or 1

    # Fixed display order: Python primary, followed by JavaScript, HTML, CSS, TypeScript, Other
    primary_order = ["Python", "JavaScript", "HTML", "CSS", "TypeScript"]
    ordered_langs: list[tuple[str, int]] = [
        (lang, lang_bytes.get(lang, 0)) for lang in primary_order
    ]
    other_bytes = sum(b for lang, b in lang_bytes.items() if lang not in primary_order)
    ordered_langs.append(("Other", other_bytes))

    # Overall stacked proportional distribution bar (total width 532)
    bar_x = 24.0
    bar_w = 532.0
    bar_segments = []
    cur_x = bar_x
    non_zero = [(lang, b) for lang, b in ordered_langs if b > 0]
    for idx, (lang, b) in enumerate(non_zero):
        seg_w = (b / total) * bar_w
        if idx == len(non_zero) - 1:
            seg_w = (bar_x + bar_w) - cur_x
        color = LANG_COLORS.get(lang, "#475569")
        bar_segments.append(
            f'    <rect x="{cur_x:.2f}" y="58" width="{max(seg_w, 1.0):.2f}" height="8" fill="{color}"/>'
        )
        cur_x += seg_w

    # Primary featured card for Python (visually dominant)
    py_bytes = ordered_langs[0][1]
    py_pct = (py_bytes / total) * 100.0
    py_bar_w = max(4.0, (py_pct / 100.0) * 504.0)

    # Secondary cards for JavaScript, HTML, CSS, TypeScript, Other (5 compact cards)
    secondary = ordered_langs[1:]
    sec_cards = []
    for idx, (lang, b) in enumerate(secondary):
        pct = (b / total) * 100.0
        color = LANG_COLORS.get(lang, "#475569")
        safe_lang = html.escape(lang)
        if idx < 3:
            w = 172
            x = 24 + idx * 180
            y = 142
        else:
            w = 262
            x = 24 + (idx - 3) * 270
            y = 178
        sec_cards.append(
            f"""  <g transform="translate({x}, {y})">
    <rect width="{w}" height="28" rx="6" fill="#111827" stroke="#1E293B"/>
    <circle cx="14" cy="14" r="3.8" fill="{color}"/>
    <text x="25" y="18" font-family="'Inter', 'Segoe UI', sans-serif" font-size="11.5" font-weight="500" fill="#E2E8F0">{safe_lang}</text>
    <text x="{w - 11}" y="18" text-anchor="end" font-family="'JetBrains Mono', monospace" font-size="10.5" fill="#94A3B8">{pct:.1f}%</text>
  </g>"""
        )

    # Separate clearly labelled breakdown for Selected AI Projects (agentic-rag-system + Semantic-Product-Search-)
    ai_bytes: dict[str, int] = stats.get("ai_lang_bytes") or {}
    ai_total = sum(ai_bytes.values()) or 1
    ai_py = (ai_bytes.get("Python", 0) / ai_total) * 100.0
    ai_jup = (ai_bytes.get("Jupyter Notebook", 0) / ai_total) * 100.0
    ai_other = max(0.0, 100.0 - ai_py - ai_jup)
    ai_py_w = max(2.0, (ai_py / 100.0) * 504.0)
    ai_jup_w = max(0.0, (ai_jup / 100.0) * 504.0)
    ai_other_w = max(0.0, 504.0 - ai_py_w - ai_jup_w)

    segments_str = "\n".join(bar_segments)
    sec_cards_str = "\n".join(sec_cards)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 580 285" width="100%" role="img" aria-label="Programming Language Distribution">
  <defs>
    <clipPath id="langBarClip">
      <rect x="24" y="58" width="532" height="8" rx="4"/>
    </clipPath>
    <clipPath id="aiBarClip">
      <rect x="38" y="253" width="504" height="6" rx="3"/>
    </clipPath>
  </defs>
  <rect width="580" height="285" rx="12" fill="#0E131D" stroke="#1F2937" stroke-width="1"/>
  <rect x="0" y="0" width="580" height="3" rx="1.5" fill="#3B82F6" opacity="0.85"/>
  <text x="24" y="32" font-family="'JetBrains Mono', monospace" font-size="11" fill="#60A5FA" letter-spacing="1.2">DISTRIBUTION // GITHUB LINGUIST</text>
  <text x="556" y="32" text-anchor="end" font-family="'JetBrains Mono', monospace" font-size="10" fill="#64748B">ALL NON-FORK REPOS</text>
  <line x1="24" y1="45" x2="556" y2="45" stroke="#1E293B"/>

  <!-- Overall Account Proportional Bar -->
  <g clip-path="url(#langBarClip)">
{segments_str}
  </g>

  <!-- Primary Language Card: Python (Visually Dominant) -->
  <g transform="translate(24, 76)">
    <rect width="532" height="56" rx="8" fill="#111827" stroke="#2563EB" stroke-opacity="0.8" stroke-width="1.2"/>
    <circle cx="18" cy="22" r="5.5" fill="#3B82F6"/>
    <text x="32" y="27" font-family="'Inter', 'Segoe UI', sans-serif" font-size="17" font-weight="700" fill="#F8FAFC">Python</text>
    <rect x="106" y="13" width="70" height="18" rx="4" fill="#0B1528" stroke="#2563EB" stroke-opacity="0.8"/>
    <text x="141" y="25" text-anchor="middle" font-family="'JetBrains Mono', monospace" font-size="9" font-weight="600" fill="#60A5FA" letter-spacing="0.8">PRIMARY</text>
    <text x="516" y="27" text-anchor="end" font-family="'JetBrains Mono', monospace" font-size="18" font-weight="700" fill="#60A5FA">{py_pct:.1f}%</text>
    <rect x="14" y="40" width="504" height="5" rx="2.5" fill="#0B0F17"/>
    <rect x="14" y="40" width="{py_bar_w:.1f}" height="5" rx="2.5" fill="#3B82F6"/>
  </g>

  <!-- Secondary Language Cards -->
{sec_cards_str}

  <!-- Separate Selected AI Projects Breakdown -->
  <rect x="24" y="218" width="532" height="52" rx="8" fill="#0B0F17" stroke="#1E293B"/>
  <text x="38" y="236" font-family="'JetBrains Mono', monospace" font-size="9.5" fill="#94A3B8" letter-spacing="0.7">SELECTED AI PROJECTS (RAG &amp; SEARCH)</text>
  <text x="542" y="236" text-anchor="end" font-family="'JetBrains Mono', monospace" font-size="10" fill="#CBD5E1">Python {ai_py:.1f}% · Jupyter {ai_jup:.1f}% · Other {ai_other:.1f}%</text>
  <g clip-path="url(#aiBarClip)">
    <rect x="38" y="253" width="{ai_py_w:.1f}" height="6" fill="#3B82F6"/>
    <rect x="{38 + ai_py_w:.1f}" y="253" width="{ai_jup_w:.1f}" height="6" fill="#64748B"/>
    <rect x="{38 + ai_py_w + ai_jup_w:.1f}" y="253" width="{ai_other_w:.1f}" height="6" fill="#334155"/>
  </g>
</svg>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Update GitHub profile stats SVGs.")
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
            print("[info] Preserving existing stats SVGs.", file=sys.stderr)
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
        f"repos={stats['public_repos']}, contributions={stats['contributions']}, "
        f"stars={stats['stars']}, prs={stats['pull_requests']}, issues={stats['issues']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

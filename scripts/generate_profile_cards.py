"""
Generate 100% actual, dynamic, privacy-safe GitHub profile SVGs covering BOTH
public and private repositories (aggregate metrics only - no private repo names):

  - assets/stats-card.svg      (Stars, All-time/1Y Commits, PRs, Issues, Repos, Active Days ring)
  - assets/langs-card.svg      (Top languages by byte size across ALL owned public + private repos)
  - assets/streak-card.svg     (Total Contribs, Current Streak ring + Longest Streak below, Prev Month Contribs)
  - assets/activity-graph.svg  (Last 31 days smooth contribution area chart)

Requires GH_STATS_TOKEN (Personal Access Token with `repo` + `read:user` scope)
so GitHub GraphQL includes private repositories. Zero external dependencies.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import sys
import urllib.request
from pathlib import Path

ASSETS_DIR = Path(os.environ.get("ASSETS_DIR", "assets"))

# Unified AsyncMesh dark palette (all text tokens >= 5.8:1 contrast vs #0D1117)
BG = "#0D1117"
TRACK = "#161B22"
STROKE = "#1E293B"
DIVIDER = "#283548"
PILL_BG = "#131D2E"
PILL_STROKE = "#26364F"
BLUE = "#38BDF8"
ICE = "#7DD3FC"
INDIGO = "#818CF8"
PURPLE = "#C084FC"
TEXT = "#F8FAFC"
SEC = "#CBD5E1"
MUTED = "#94A3B8"
DIM = "#7F91AB"
PILL_TEXT = "#8B9BB4"
FONT_UI = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"

# Minimal 13x13 Lucide-inspired outline icon paths (viewBox 0 0 16 16)
ICONS = {
    "star": (
        '<path d="M8 2.1 9.8 5.8l4.1.6-3 2.9.7 4-3.6-1.9-3.6 1.9.7-4-3-2.9 4.1-.6Z" '
        'fill="none" stroke="{c}" stroke-width="1.45" stroke-linejoin="round"/>'
    ),
    "commit": (
        '<circle cx="8" cy="8" r="2.7" fill="none" stroke="{c}" stroke-width="1.45"/>'
        '<path d="M1.8 8h3.4M10.8 8h3.4" stroke="{c}" stroke-width="1.45" stroke-linecap="round"/>'
    ),
    "clock": (
        '<circle cx="8" cy="8" r="5.6" fill="none" stroke="{c}" stroke-width="1.45"/>'
        '<path d="M8 4.8V8l2.2 1.4" fill="none" stroke="{c}" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    "pr": (
        '<circle cx="4.2" cy="4.2" r="1.8" fill="none" stroke="{c}" stroke-width="1.45"/>'
        '<circle cx="4.2" cy="11.8" r="1.8" fill="none" stroke="{c}" stroke-width="1.45"/>'
        '<circle cx="11.8" cy="11.8" r="1.8" fill="none" stroke="{c}" stroke-width="1.45"/>'
        '<path d="M4.2 6v4M7.8 4.2h2.2a1.8 1.8 0 0 1 1.8 1.8v4" fill="none" stroke="{c}" stroke-width="1.45" stroke-linecap="round"/>'
    ),
    "issue": (
        '<circle cx="8" cy="8" r="5.6" fill="none" stroke="{c}" stroke-width="1.45"/>'
        '<circle cx="8" cy="8" r="1.4" fill="{c}"/>'
    ),
    "repo": (
        '<path d="M3.2 2.8h7.6a1.4 1.4 0 0 1 1.4 1.4v9.1l-4.2-2.2-4.2 2.2V4.2a1.4 1.4 0 0 1 1.4-1.4Z" '
        'fill="none" stroke="{c}" stroke-width="1.45" stroke-linejoin="round"/>'
    ),
}


def graphql(query: str, token: str, variables: dict | None = None) -> dict:
    payload = json.dumps({"query": query, "variables": variables or {}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "asyncmesh-profile-cards",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "errors" in data:
        raise RuntimeError(f"GraphQL errors: {data['errors']}")
    return data["data"]


def fmt_date(d: dt.date, with_year: bool = False) -> str:
    fmt = "%b %-d, %Y" if (with_year and os.name != "nt") else (
        "%b %#d, %Y" if with_year else ("%b %-d" if os.name != "nt" else "%b %#d")
    )
    return d.strftime(fmt)


def truncate(text: str, max_len: int) -> str:
    return text if len(text) <= max_len else text[: max_len - 1].rstrip() + "..."


def fetch_all_data(token: str) -> dict:
    # 1. Authenticated viewer metadata + PRs + Issues + ContributedTo
    meta = graphql(
        """
        query {
          viewer {
            login
            name
            createdAt
            pullRequests(first: 1) { totalCount }
            issues(first: 1) { totalCount }
            repositoriesContributedTo(
              first: 1
              includeUserRepositories: true
              contributionTypes: [COMMIT, ISSUE, PULL_REQUEST, REPOSITORY]
            ) { totalCount }
          }
        }
        """,
        token,
    )["viewer"]

    login = meta["login"]
    display_name = meta.get("name") or login
    created_year = int(meta["createdAt"][:4])
    today = dt.datetime.now(dt.timezone.utc).date()

    # 2. Paginate ALL owned non-fork repositories (public + private) for Stars, Count & Languages
    repos = []
    cursor = None
    while True:
        res = graphql(
            """
            query($cursor: String) {
              viewer {
                repositories(
                  first: 100
                  ownerAffiliations: OWNER
                  isFork: false
                  after: $cursor
                ) {
                  pageInfo { hasNextPage endCursor }
                  nodes {
                    stargazerCount
                    isPrivate
                    languages(first: 12, orderBy: { field: SIZE, direction: DESC }) {
                      edges { size node { name color } }
                    }
                  }
                }
              }
            }
            """,
            token,
            {"cursor": cursor},
        )["viewer"]["repositories"]
        repos.extend(res["nodes"])
        if not res["pageInfo"]["hasNextPage"]:
            break
        cursor = res["pageInfo"]["endCursor"]

    total_stars = sum(int(r["stargazerCount"]) for r in repos)
    total_repos = len(repos)
    private_repos = sum(1 for r in repos if r["isPrivate"])
    public_repos = total_repos - private_repos

    lang_bytes: dict[str, int] = {}
    lang_colors: dict[str, str] = {}
    for r in repos:
        for edge in r["languages"]["edges"]:
            name = edge["node"]["name"]
            size = int(edge["size"])
            lang_bytes[name] = lang_bytes.get(name, 0) + size
            if name not in lang_colors and edge["node"].get("color"):
                lang_colors[name] = edge["node"]["color"]

    # 3. Lifetime contribution calendar & commits (public + private)
    days: dict[str, int] = {}
    total_contribs = 0
    all_time_commits = 0
    for yr in range(created_year, today.year + 1):
        frm = f"{yr}-01-01T00:00:00Z"
        to = f"{yr}-12-31T23:59:59Z"
        cc = graphql(
            """
            query($from: DateTime!, $to: DateTime!) {
              viewer {
                contributionsCollection(from: $from, to: $to) {
                  totalCommitContributions
                  restrictedContributionsCount
                  contributionCalendar {
                    totalContributions
                    weeks { contributionDays { date contributionCount } }
                  }
                }
              }
            }
            """,
            token,
            {"from": frm, "to": to},
        )["viewer"]["contributionsCollection"]
        all_time_commits += int(cc["totalCommitContributions"]) + int(cc["restrictedContributionsCount"])
        cal = cc["contributionCalendar"]
        total_contribs += int(cal["totalContributions"])
        for w in cal["weeks"]:
            for d in w["contributionDays"]:
                days[d["date"]] = int(d["contributionCount"])

    # 4. Exact rolling last-365-days commits
    last_yr_from = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%SZ")
    last_yr_to = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    cc_1y = graphql(
        """
        query($from: DateTime!, $to: DateTime!) {
          viewer {
            contributionsCollection(from: $from, to: $to) {
              totalCommitContributions
              restrictedContributionsCount
            }
          }
        }
        """,
        token,
        {"from": last_yr_from, "to": last_yr_to},
    )["viewer"]["contributionsCollection"]
    commits_1y = int(cc_1y["totalCommitContributions"]) + int(cc_1y["restrictedContributionsCount"])

    # 5. Streak + Previous Month + Last 31 days
    positive_dates = sorted(dt.date.fromisoformat(k) for k, v in days.items() if v > 0)
    first_date = positive_dates[0] if positive_dates else today

    cur_end = today
    cur_count = 0
    cursor_d = today
    if days.get(today.isoformat(), 0) == 0 and days.get((today - dt.timedelta(days=1)).isoformat(), 0) > 0:
        cursor_d = today - dt.timedelta(days=1)
        cur_end = cursor_d
    cur_start = cursor_d
    while days.get(cursor_d.isoformat(), 0) > 0:
        cur_count += 1
        cur_start = cursor_d
        cursor_d -= dt.timedelta(days=1)

    longest = 0
    run = 0
    prev: dt.date | None = None
    for d in positive_dates:
        if prev and (d - prev).days == 1:
            run += 1
        else:
            run = 1
        if run > longest:
            longest = run
        prev = d

    first_of_month = today.replace(day=1)
    prev_month_end = first_of_month - dt.timedelta(days=1)
    prev_month_start = prev_month_end.replace(day=1)
    prev_month_count = sum(
        v for k, v in days.items() if prev_month_start.isoformat() <= k <= prev_month_end.isoformat()
    )

    last_31 = []
    for offset in range(30, -1, -1):
        d = today - dt.timedelta(days=offset)
        last_31.append((d, days.get(d.isoformat(), 0)))
    active_days_30 = sum(1 for _, c in last_31[-30:] if c > 0)

    return {
        "display_name": display_name,
        "total_stars": total_stars,
        "total_repos": total_repos,
        "public_repos": public_repos,
        "private_repos": private_repos,
        "commits_1y": commits_1y,
        "all_time_commits": all_time_commits,
        "total_prs": int(meta["pullRequests"]["totalCount"]),
        "total_issues": int(meta["issues"]["totalCount"]),
        "contributed_to": int(meta["repositoriesContributedTo"]["totalCount"]),
        "lang_bytes": lang_bytes,
        "lang_colors": lang_colors,
        "total_contribs": total_contribs,
        "total_range": f"{fmt_date(first_date, True)} - Present",
        "current_streak": cur_count,
        "current_range": f"{fmt_date(cur_start)} - {fmt_date(cur_end)}" if cur_count > 1 else fmt_date(today),
        "longest_streak": longest,
        "prev_month_count": prev_month_count,
        "prev_month_label": prev_month_end.strftime("%b %Y"),
        "prev_month_range": f"{fmt_date(prev_month_start)} - {fmt_date(prev_month_end, True)}",
        "last_31": last_31,
        "active_days_30": active_days_30,
        "updated_at": fmt_date(today, True),
    }


def render_stats_svg(s: dict) -> str:
    w, h = 440, 210
    pct = min(1.0, max(0.0, s["active_days_30"] / 30.0))
    r = 39
    circ = 2 * 3.14159265 * r
    dash = circ * pct
    rows = [
        ("star", "Total Stars Earned", f"{s['total_stars']:,}", BLUE),
        ("commit", "Commits (all time)", f"{s['all_time_commits']:,}", INDIGO),
        ("clock", "Commits (last year)", f"{s['commits_1y']:,}", BLUE),
        ("pr", "Total Pull Requests", f"{s['total_prs']:,}", PURPLE),
        ("issue", "Total Issues", f"{s['total_issues']:,}", INDIGO),
        ("repo", "Repos (pub + priv)", f"{s['total_repos']} ({s['public_repos']}+{s['private_repos']})", BLUE),
    ]
    row_svg = []
    for i, (icon_key, label, val, col) in enumerate(rows):
        y = 72 + i * 22.5
        icon_markup = ICONS[icon_key].format(c=col)
        row_svg.append(
            f'<g transform="translate(21, {y - 11.2:.1f}) scale(0.86)">{icon_markup}</g>'
            f'<text x="41" y="{y:.1f}" fill="{MUTED}" font-size="12.2" font-weight="500">{html.escape(label)}</text>'
            f'<text x="282" y="{y:.1f}" fill="{TEXT}" font-size="12.4" font-weight="700" text-anchor="end" font-variant-numeric="tabular-nums">{html.escape(val)}</text>'
        )

    arc_svg = ""
    if dash > 0.2:
        arc_svg = (
            f'<circle r="{r}" stroke="url(#sa-ring)" stroke-width="6.5" fill="none" '
            f'stroke-linecap="round" stroke-dasharray="{dash:.1f} {circ:.1f}" transform="rotate(-90)"/>'
        )

    title = truncate(f"{s['display_name']}'s GitHub Stats", 32)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none">
  <defs>
    <linearGradient id="sa-top" x1="56" y1="0" x2="384" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{BLUE}" stop-opacity="0"/>
      <stop offset="38%" stop-color="{BLUE}" stop-opacity="0.48"/>
      <stop offset="68%" stop-color="{INDIGO}" stop-opacity="0.42"/>
      <stop offset="100%" stop-color="{INDIGO}" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="sa-ring" x1="-39" y1="-39" x2="39" y2="39" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{BLUE}"/>
      <stop offset="60%" stop-color="{INDIGO}"/>
      <stop offset="100%" stop-color="{PURPLE}"/>
    </linearGradient>
    <radialGradient id="sa-glow" cx="0.86" cy="0.56" r="0.38">
      <stop offset="0%" stop-color="{BLUE}" stop-opacity="0.08"/>
      <stop offset="100%" stop-color="{BLUE}" stop-opacity="0"/>
    </radialGradient>
    <clipPath id="sa-clip">
      <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="12"/>
    </clipPath>
  </defs>
  <g clip-path="url(#sa-clip)">
    <rect width="{w}" height="{h}" fill="{BG}"/>
    <rect width="{w}" height="{h}" fill="url(#sa-glow)"/>
    <path d="M56 1.25 H384" stroke="url(#sa-top)" stroke-width="1.5" stroke-linecap="round"/>

    <text x="22" y="34" fill="{TEXT}" font-family="{FONT_UI}" font-size="15" font-weight="700">{html.escape(title)}</text>
    <rect x="326" y="19" width="92" height="20" rx="10" fill="{PILL_BG}" stroke="{PILL_STROKE}" stroke-width="1"/>
    <text x="372" y="32.5" fill="{PILL_TEXT}" font-family="{FONT_UI}" font-size="9.5" font-weight="600" text-anchor="middle">public + private</text>
    <path d="M22 49 H418" stroke="{STROKE}" stroke-width="1"/>

    <g font-family="{FONT_UI}">{''.join(row_svg)}</g>

    <g transform="translate(366, 122)">
      <circle r="{r}" stroke="{STROKE}" stroke-width="6.5" fill="none"/>
      {arc_svg}
      <text y="5" fill="{TEXT}" font-family="{FONT_UI}" font-size="24" font-weight="700" text-anchor="middle" font-variant-numeric="tabular-nums">{s["active_days_30"]}</text>
      <text y="21" fill="{PILL_TEXT}" font-family="{FONT_UI}" font-size="9.5" font-weight="500" text-anchor="middle">active / 30d</text>
    </g>
  </g>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="12" stroke="{STROKE}" stroke-width="1.5"/>
</svg>
"""


def render_langs_svg(s: dict) -> str:
    w, h = 420, 210
    items = sorted(s["lang_bytes"].items(), key=lambda kv: kv[1], reverse=True)[:8]
    total = sum(v for _, v in items) or 1
    bar_x, bar_y, bar_w, bar_h = 22, 64, 376, 10

    bar_segs = []
    separators = []
    if items:
        x_cur = float(bar_x)
        for idx, (name, val) in enumerate(items):
            seg_w = (val / total) * bar_w
            col = s["lang_colors"].get(name, INDIGO)
            bar_segs.append(
                f'<rect x="{x_cur:.2f}" y="{bar_y}" width="{max(seg_w, 1.5):.2f}" height="{bar_h}" fill="{col}"/>'
            )
            if idx > 0:
                separators.append(
                    f'<line x1="{x_cur:.2f}" y1="{bar_y}" x2="{x_cur:.2f}" y2="{bar_y + bar_h}" stroke="{BG}" stroke-width="1.2"/>'
                )
            x_cur += seg_w

    legend = []
    if items:
        for i, (name, val) in enumerate(items):
            col_i = i % 2
            row_i = i // 2
            lx = 22 + col_i * 198
            col_r = lx + 178
            ly = 101 + row_i * 25.5
            pct = (val / total) * 100
            col = s["lang_colors"].get(name, INDIGO)
            disp_name = truncate(name, 18)
            legend.append(
                f'<circle cx="{lx + 4.5}" cy="{ly - 4}" r="4.2" fill="{col}"/>'
                f'<text x="{lx + 15}" y="{ly:.1f}" fill="{SEC}" font-family="{FONT_UI}" font-size="11.6" font-weight="500">{html.escape(disp_name)}</text>'
                f'<text x="{col_r}" y="{ly:.1f}" fill="{MUTED}" font-family="{FONT_UI}" font-size="11.4" font-weight="600" text-anchor="end" font-variant-numeric="tabular-nums">{pct:.1f}%</text>'
            )
    else:
        legend.append(
            f'<text x="{w / 2:.0f}" y="138" fill="{DIM}" font-family="{FONT_UI}" font-size="12.5" text-anchor="middle">No language data yet</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none">
  <defs>
    <linearGradient id="lg-top" x1="56" y1="0" x2="364" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{INDIGO}" stop-opacity="0"/>
      <stop offset="40%" stop-color="{INDIGO}" stop-opacity="0.46"/>
      <stop offset="70%" stop-color="{PURPLE}" stop-opacity="0.42"/>
      <stop offset="100%" stop-color="{PURPLE}" stop-opacity="0"/>
    </linearGradient>
    <radialGradient id="lg-glow" cx="0.16" cy="0.34" r="0.42">
      <stop offset="0%" stop-color="{INDIGO}" stop-opacity="0.08"/>
      <stop offset="100%" stop-color="{INDIGO}" stop-opacity="0"/>
    </radialGradient>
    <clipPath id="lg-bar">
      <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="5"/>
    </clipPath>
    <clipPath id="lg-clip">
      <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="12"/>
    </clipPath>
  </defs>
  <g clip-path="url(#lg-clip)">
    <rect width="{w}" height="{h}" fill="{BG}"/>
    <rect width="{w}" height="{h}" fill="url(#lg-glow)"/>
    <path d="M56 1.25 H364" stroke="url(#lg-top)" stroke-width="1.5" stroke-linecap="round"/>

    <text x="22" y="34" fill="{TEXT}" font-family="{FONT_UI}" font-size="15" font-weight="700">Most Used Languages</text>
    <rect x="306" y="19" width="92" height="20" rx="10" fill="{PILL_BG}" stroke="{PILL_STROKE}" stroke-width="1"/>
    <text x="352" y="32.5" fill="{PILL_TEXT}" font-family="{FONT_UI}" font-size="9.5" font-weight="600" text-anchor="middle">public + private</text>
    <path d="M22 49 H398" stroke="{STROKE}" stroke-width="1"/>

    <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="5" fill="{TRACK}"/>
    <g clip-path="url(#lg-bar)">{''.join(bar_segs)}{''.join(separators)}</g>
    <g>{''.join(legend)}</g>
  </g>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="12" stroke="{STROKE}" stroke-width="1.5"/>
</svg>
"""


def render_streak_svg(s: dict) -> str:
    w, h = 560, 210
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none">
  <defs>
    <linearGradient id="st-top-edge" x1="70" y1="0" x2="490" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{BLUE}" stop-opacity="0"/>
      <stop offset="35%" stop-color="{BLUE}" stop-opacity="0.48"/>
      <stop offset="68%" stop-color="{PURPLE}" stop-opacity="0.42"/>
      <stop offset="100%" stop-color="{PURPLE}" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="st-div" x1="0" y1="30" x2="0" y2="180" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{DIVIDER}" stop-opacity="0"/>
      <stop offset="22%" stop-color="{DIVIDER}" stop-opacity="1"/>
      <stop offset="78%" stop-color="{DIVIDER}" stop-opacity="1"/>
      <stop offset="100%" stop-color="{DIVIDER}" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="st-hdiv" x1="210" y1="0" x2="350" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{DIVIDER}" stop-opacity="0"/>
      <stop offset="25%" stop-color="{DIVIDER}" stop-opacity="1"/>
      <stop offset="75%" stop-color="{DIVIDER}" stop-opacity="1"/>
      <stop offset="100%" stop-color="{DIVIDER}" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="st-ring" x1="245" y1="34" x2="315" y2="102" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{BLUE}"/>
      <stop offset="60%" stop-color="{INDIGO}"/>
      <stop offset="100%" stop-color="{PURPLE}"/>
    </linearGradient>
    <radialGradient id="st-glow" cx="0.5" cy="0.28" r="0.46">
      <stop offset="0%" stop-color="{BLUE}" stop-opacity="0.08"/>
      <stop offset="100%" stop-color="{BLUE}" stop-opacity="0"/>
    </radialGradient>
    <clipPath id="st-clip">
      <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="12"/>
    </clipPath>
  </defs>

  <g clip-path="url(#st-clip)">
    <rect width="{w}" height="{h}" fill="{BG}"/>
    <rect width="{w}" height="{h}" fill="url(#st-glow)"/>
    <path d="M70 1.25 H490" stroke="url(#st-top-edge)" stroke-width="1.5" stroke-linecap="round"/>

    <line x1="184" y1="30" x2="184" y2="180" stroke="url(#st-div)" stroke-width="1"/>
    <line x1="376" y1="30" x2="376" y2="180" stroke="url(#st-div)" stroke-width="1"/>

    <g text-anchor="middle" font-family="{FONT_UI}">
      <text x="92" y="92" fill="{TEXT}" font-size="32" font-weight="700" font-variant-numeric="tabular-nums">{s["total_contribs"]:,}</text>
      <text x="92" y="118" fill="{MUTED}" font-size="13" font-weight="500">Total Contributions</text>
      <text x="92" y="139" fill="{DIM}" font-size="11">{html.escape(s["total_range"])}</text>
    </g>

    <g text-anchor="middle" font-family="{FONT_UI}">
      <circle cx="280" cy="68" r="35" stroke="{STROKE}" stroke-width="4.5" fill="none"/>
      <circle cx="280" cy="68" r="35" stroke="url(#st-ring)" stroke-width="4.5" fill="none"/>
      <circle cx="280" cy="33" r="11" fill="{BG}"/>
      <path d="M280 23.5c.9 2.7 4.4 4.8 4.4 8.5a4.8 4.8 0 1 1-9.6 0c0-1.7.7-3.2 1.7-4.4-.1 1.4.8 2.5 1.8 2.5-.2-2.3.4-4.9 1.7-6.6Z" fill="{PURPLE}"/>
      <path d="M280.1 29.8c.5 1.2 2 2.2 2 3.9a2.1 2.1 0 1 1-4.2 0c0-.9.4-1.7 1-2.3 0 .7.4 1.2.8 1.2-.1-1 .2-2 .4-2.8Z" fill="#F3E8FF"/>
      <text x="280" y="77" fill="{TEXT}" font-size="28" font-weight="700" font-variant-numeric="tabular-nums">{s["current_streak"]}</text>
      <text x="280" y="124" fill="{BLUE}" font-size="13" font-weight="700">Current Streak</text>
      <text x="280" y="141" fill="{DIM}" font-size="11">{html.escape(s["current_range"])}</text>
      <line x1="210" y1="156" x2="350" y2="156" stroke="url(#st-hdiv)" stroke-width="1"/>
      <text x="280" y="179" fill="{MUTED}" font-size="12" font-weight="500">Longest Streak: <tspan fill="{TEXT}" font-weight="700">{s["longest_streak"]} days</tspan></text>
    </g>

    <g text-anchor="middle" font-family="{FONT_UI}">
      <text x="468" y="92" fill="{TEXT}" font-size="32" font-weight="700" font-variant-numeric="tabular-nums">{s["prev_month_count"]:,}</text>
      <text x="468" y="118" fill="{MUTED}" font-size="13" font-weight="500">{html.escape(s["prev_month_label"])} Contribs</text>
      <text x="468" y="139" fill="{DIM}" font-size="11">{html.escape(s["prev_month_range"])}</text>
    </g>
  </g>

  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="12" stroke="{STROKE}" stroke-width="1.5"/>
</svg>
"""


def _smooth_bezier_path(coords: list[tuple[float, float, dt.date, int]], y_min: float, y_max: float) -> str:
    """Build a clamped Catmull-Rom cubic Bezier SVG path that never overshoots data bounds."""
    n = len(coords)
    if n == 0:
        return ""
    if n == 1:
        return f"M {coords[0][0]:.1f} {coords[0][1]:.1f}"

    def clamp_y(val: float) -> float:
        return max(y_min, min(y_max, val))

    parts = [f"M {coords[0][0]:.1f} {coords[0][1]:.1f}"]
    for i in range(n - 1):
        p0 = coords[i - 1] if i > 0 else coords[i]
        p1 = coords[i]
        p2 = coords[i + 1]
        p3 = coords[i + 2] if i + 2 < n else coords[i + 1]

        c1x = p1[0] + (p2[0] - p0[0]) / 6.0
        c1y = clamp_y(p1[1] + (p2[1] - p0[1]) / 6.0)
        c2x = p2[0] - (p3[0] - p1[0]) / 6.0
        c2y = clamp_y(p2[1] - (p3[1] - p1[1]) / 6.0)
        parts.append(f"C {c1x:.1f} {c1y:.1f} {c2x:.1f} {c2y:.1f} {p2[0]:.1f} {p2[1]:.1f}")
    return " ".join(parts)


def render_activity_svg(s: dict) -> str:
    pts = s["last_31"]
    w, h = 876, 236
    pad_l, pad_r, pad_t, pad_b = 48, 28, 62, 40
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b
    raw_max = max((c for _, c in pts), default=0)
    max_v = max(raw_max, 1)
    y_bot = pad_t + plot_h

    coords = []
    for i, (d, c) in enumerate(pts):
        x = pad_l + (i / max(1, len(pts) - 1)) * plot_w
        y = y_bot - (c / max_v) * plot_h
        coords.append((x, y, d, c))

    line_d = _smooth_bezier_path(coords, pad_t, y_bot)
    area_d = f"{line_d} L {coords[-1][0]:.1f} {y_bot:.1f} L {coords[0][0]:.1f} {y_bot:.1f} Z"

    # Unique integer y-ticks (avoids duplicate 0/1 ticks on quiet months)
    tick_vals = sorted({0, round(max_v / 3), round(2 * max_v / 3), max_v}, reverse=True)
    grid_lines = []
    for val in tick_vals:
        gy = y_bot - (val / max_v) * plot_h
        is_base = val == 0
        stroke_col = "#263549" if is_base else STROKE
        dash_attr = "" if is_base else ' stroke-dasharray="3 4"'
        grid_lines.append(
            f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{w - pad_r}" y2="{gy:.1f}" stroke="{stroke_col}" stroke-width="1"{dash_attr}/>'
            f'<text x="{pad_l - 10}" y="{gy + 3.8:.1f}" fill="{DIM}" font-family="{FONT_UI}" font-size="10.5" text-anchor="end" font-variant-numeric="tabular-nums">{val}</text>'
        )

    x_labels = []
    for i in (0, 5, 10, 15, 20, 25, 30):
        if i < len(coords):
            x, _, d, _ = coords[i]
            anchor = "start" if i == 0 else ("end" if i == 30 else "middle")
            x_labels.append(
                f'<text x="{x:.1f}" y="{h - 16}" fill="{DIM}" font-family="{FONT_UI}" font-size="10.5" text-anchor="{anchor}">{fmt_date(d)}</text>'
            )

    dots = []
    peak_idx = max(range(len(coords)), key=lambda idx: coords[idx][3]) if raw_max > 0 else -1
    for i, (x, y, _, c) in enumerate(coords):
        if c <= 0 or i == peak_idx or i == len(coords) - 1:
            continue
        dots.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.7" fill="{BG}" stroke="{BLUE}" stroke-width="1.5"/>'
        )

    peak_markup = ""
    if peak_idx >= 0:
        px, py, pd, pc = coords[peak_idx]
        lbl_x = max(pad_l + 28, min(w - pad_r - 28, px))
        peak_markup = (
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="6.5" fill="{PURPLE}" fill-opacity="0.22"/>'
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.4" fill="{PURPLE}" stroke="{BG}" stroke-width="1.2"/>'
            f'<text x="{lbl_x:.1f}" y="{max(pad_t - 7, py - 10):.1f}" fill="{TEXT}" font-family="{FONT_UI}" font-size="10" font-weight="700" text-anchor="middle">peak {pc}</text>'
        )

    latest_x, latest_y, _, latest_c = coords[-1]
    latest_markup = ""
    if peak_idx != len(coords) - 1:
        latest_markup = (
            f'<circle cx="{latest_x:.1f}" cy="{latest_y:.1f}" r="5.5" fill="{BLUE}" fill-opacity="0.22"/>'
            f'<circle cx="{latest_x:.1f}" cy="{latest_y:.1f}" r="2.9" fill="{ICE if latest_c > 0 else BLUE}" stroke="{BG}" stroke-width="1.2"/>'
        )

    total_31 = sum(c for _, c in pts)
    badge_text = f"{total_31:,} contribs · public + private"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none">
  <defs>
    <linearGradient id="ac-top" x1="110" y1="0" x2="766" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{BLUE}" stop-opacity="0"/>
      <stop offset="35%" stop-color="{BLUE}" stop-opacity="0.46"/>
      <stop offset="68%" stop-color="{PURPLE}" stop-opacity="0.42"/>
      <stop offset="100%" stop-color="{PURPLE}" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="ac-stroke" x1="{pad_l}" y1="0" x2="{w - pad_r}" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{BLUE}"/>
      <stop offset="55%" stop-color="{INDIGO}"/>
      <stop offset="100%" stop-color="{PURPLE}"/>
    </linearGradient>
    <linearGradient id="ac-fill" x1="0" y1="{pad_t}" x2="0" y2="{y_bot}" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{BLUE}" stop-opacity="0.26"/>
      <stop offset="70%" stop-color="{INDIGO}" stop-opacity="0.06"/>
      <stop offset="100%" stop-color="{BLUE}" stop-opacity="0"/>
    </linearGradient>
    <clipPath id="ac-clip">
      <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="12"/>
    </clipPath>
  </defs>
  <g clip-path="url(#ac-clip)">
    <rect width="{w}" height="{h}" fill="{BG}"/>
    <path d="M110 1.25 H766" stroke="url(#ac-top)" stroke-width="1.5" stroke-linecap="round"/>

    <text x="24" y="34" fill="{TEXT}" font-family="{FONT_UI}" font-size="15.5" font-weight="700">Contribution Activity <tspan fill="{PILL_TEXT}" font-size="12.5" font-weight="500">· Last 31 Days</tspan></text>
    <rect x="{w - 208}" y="19" width="184" height="21" rx="10.5" fill="{PILL_BG}" stroke="{PILL_STROKE}" stroke-width="1"/>
    <text x="{w - 116}" y="33" fill="{PILL_TEXT}" font-family="{FONT_UI}" font-size="9.8" font-weight="600" text-anchor="middle">{html.escape(badge_text)}</text>

    {''.join(grid_lines)}
    <path d="{area_d}" fill="url(#ac-fill)"/>
    <path d="{line_d}" stroke="url(#ac-stroke)" stroke-width="2.3" stroke-linejoin="round" stroke-linecap="round"/>
    {''.join(dots)}
    {peak_markup}
    {latest_markup}
    {''.join(x_labels)}
  </g>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="12" stroke="{STROKE}" stroke-width="1.5"/>
</svg>
"""


def main() -> None:
    token = os.environ.get("GH_STATS_TOKEN", "").strip()
    if not token:
        print(
            "ERROR: GH_STATS_TOKEN is not set. Add a Personal Access Token with "
            "'repo' and 'read:user' scope in Repo Settings -> Secrets -> Actions "
            "so public + private stats are 100% accurate.",
            file=sys.stderr,
        )
        sys.exit(1)

    stats = fetch_all_data(token)
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    (ASSETS_DIR / "stats-card.svg").write_text(render_stats_svg(stats), encoding="utf-8")
    (ASSETS_DIR / "langs-card.svg").write_text(render_langs_svg(stats), encoding="utf-8")
    (ASSETS_DIR / "streak-card.svg").write_text(render_streak_svg(stats), encoding="utf-8")
    (ASSETS_DIR / "activity-graph.svg").write_text(render_activity_svg(stats), encoding="utf-8")
    print(
        f"Updated 4 SVGs in {ASSETS_DIR}: stars={stats['total_stars']}, "
        f"commits_all={stats['all_time_commits']}, commits_1y={stats['commits_1y']}, "
        f"repos={stats['total_repos']} ({stats['public_repos']}p+{stats['private_repos']}priv), "
        f"contribs={stats['total_contribs']}, prev_month={stats['prev_month_count']}"
    )


if __name__ == "__main__":
    main()

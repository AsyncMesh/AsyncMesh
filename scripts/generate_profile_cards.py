"""
Generate 100% actual, dynamic, privacy-safe GitHub profile SVGs covering BOTH
public and private repositories (aggregate metrics only - no private repo names):

  - assets/stats-card.svg      (Stars, All-time/1Y Contribs, PRs, Issues, Repos, Active Days ring)
  - assets/langs-card.svg      (Top languages by byte size across ALL owned public + private repos)
  - assets/streak-card.svg     (Total Contribs, Current Streak ring + Longest Streak below, Prev Month Contribs)
  - assets/activity-graph.svg  (Last 31 days smooth contribution area chart)
  - assets/snake-dark.svg      (Custom growing snake animation, dark theme, public + private)
  - assets/snake-light.svg     (Custom growing snake animation, light theme, public + private)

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

    # 4. Exact rolling last-365-days commits + total contributions (matches GitHub profile graph)
    last_yr_from = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%SZ")
    last_yr_to = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    cc_1y = graphql(
        """
        query($from: DateTime!, $to: DateTime!) {
          viewer {
            contributionsCollection(from: $from, to: $to) {
              totalCommitContributions
              restrictedContributionsCount
              contributionCalendar {
                totalContributions
              }
            }
          }
        }
        """,
        token,
        {"from": last_yr_from, "to": last_yr_to},
    )["viewer"]["contributionsCollection"]
    commits_1y = int(cc_1y["totalCommitContributions"]) + int(cc_1y["restrictedContributionsCount"])
    contribs_1y = int(cc_1y["contributionCalendar"]["totalContributions"])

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

    # 6. Build 53x7 contribution grid (Sun..Sat) aligned to GitHub calendar
    # Python weekday(): Mon=0..Sun=6 -> days since Sunday = (weekday() + 1) % 7
    current_sunday = today - dt.timedelta(days=(today.weekday() + 1) % 7)
    start_sunday = current_sunday - dt.timedelta(weeks=52)
    grid_53: list[list[int]] = []
    for col in range(53):
        week_counts = []
        for row in range(7):
            cell_d = start_sunday + dt.timedelta(weeks=col, days=row)
            if cell_d > today:
                week_counts.append(-1)
            else:
                week_counts.append(days.get(cell_d.isoformat(), 0))
        grid_53.append(week_counts)

    return {
        "display_name": display_name,
        "total_stars": total_stars,
        "total_repos": total_repos,
        "public_repos": public_repos,
        "private_repos": private_repos,
        "commits_1y": commits_1y,
        "contribs_1y": contribs_1y,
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
        "grid_53": grid_53,
        "updated_at": fmt_date(today, True),
    }


def render_stats_svg(s: dict) -> str:
    w, h = 430, 220
    pct = min(1.0, max(0.0, s["active_days_30"] / 30.0))
    r = 38
    circ = 2 * 3.14159265 * r
    dash = circ * pct
    rows = [
        ("star", "Total Stars Earned", f"{s['total_stars']:,}", BLUE),
        ("commit", "Commits (all time)", f"{s['all_time_commits']:,}", INDIGO),
        ("clock", "Contribs (last year)", f"{s['contribs_1y']:,}", BLUE),
        ("pr", "Total Pull Requests", f"{s['total_prs']:,}", PURPLE),
        ("issue", "Total Issues", f"{s['total_issues']:,}", INDIGO),
        ("repo", "Repos (pub + priv)", f"{s['total_repos']} ({s['public_repos']}+{s['private_repos']})", BLUE),
    ]
    row_svg = []
    for i, (icon_key, label, val, col) in enumerate(rows):
        y = 78 + i * 23.0
        icon_markup = ICONS[icon_key].format(c=col)
        row_svg.append(
            f'<g transform="translate(22, {y - 11.2:.1f}) scale(0.86)">{icon_markup}</g>'
            f'<text x="42" y="{y:.1f}" fill="{MUTED}" font-size="12.2" font-weight="500">{html.escape(label)}</text>'
            f'<text x="278" y="{y:.1f}" fill="{TEXT}" font-size="12.4" font-weight="700" text-anchor="end" font-variant-numeric="tabular-nums">{html.escape(val)}</text>'
        )

    arc_svg = ""
    if dash > 0.2:
        arc_svg = (
            f'<circle r="{r}" stroke="{BLUE}" stroke-width="6.5" fill="none" '
            f'stroke-linecap="round" stroke-dasharray="{dash:.1f} {circ:.1f}" transform="rotate(-90)"/>'
        )

    title = truncate(f"{s['display_name']}'s GitHub Stats", 30)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none">
  <defs>
    <clipPath id="sa-clip">
      <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="12"/>
    </clipPath>
  </defs>
  <g clip-path="url(#sa-clip)">
    <rect width="{w}" height="{h}" fill="{BG}"/>

    <text x="22" y="36" fill="{TEXT}" font-family="{FONT_UI}" font-size="15" font-weight="700">{html.escape(title)}</text>
    <path d="M22 52 H408" stroke="{STROKE}" stroke-width="1"/>

    <g font-family="{FONT_UI}">{''.join(row_svg)}</g>

    <g transform="translate(358, 128)">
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
    w, h = 430, 220
    items = sorted(s["lang_bytes"].items(), key=lambda kv: kv[1], reverse=True)[:8]
    total = sum(v for _, v in items) or 1
    bar_x, bar_y, bar_w, bar_h = 22, 70, 386, 10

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
            lx = 22 + col_i * 203
            col_r = lx + 183
            ly = 108 + row_i * 26.5
            pct = (val / total) * 100
            col = s["lang_colors"].get(name, INDIGO)
            disp_name = truncate(name, 18)
            legend.append(
                f'<circle cx="{lx + 4.5}" cy="{ly - 4}" r="4.2" fill="{col}"/>'
                f'<text x="{lx + 15}" y="{ly:.1f}" fill="{SEC}" font-family="{FONT_UI}" font-size="11.8" font-weight="500">{html.escape(disp_name)}</text>'
                f'<text x="{col_r}" y="{ly:.1f}" fill="{MUTED}" font-family="{FONT_UI}" font-size="11.5" font-weight="600" text-anchor="end" font-variant-numeric="tabular-nums">{pct:.1f}%</text>'
            )
    else:
        legend.append(
            f'<text x="{w / 2:.0f}" y="144" fill="{DIM}" font-family="{FONT_UI}" font-size="12.5" text-anchor="middle">No language data yet</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none">
  <defs>
    <clipPath id="lg-bar">
      <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="5"/>
    </clipPath>
    <clipPath id="lg-clip">
      <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="12"/>
    </clipPath>
  </defs>
  <g clip-path="url(#lg-clip)">
    <rect width="{w}" height="{h}" fill="{BG}"/>

    <text x="22" y="36" fill="{TEXT}" font-family="{FONT_UI}" font-size="15" font-weight="700">Most Used Languages</text>
    <path d="M22 52 H408" stroke="{STROKE}" stroke-width="1"/>

    <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="5" fill="{TRACK}"/>
    <g clip-path="url(#lg-bar)">{''.join(bar_segs)}{''.join(separators)}</g>
    <g>{''.join(legend)}</g>
  </g>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="12" stroke="{STROKE}" stroke-width="1.5"/>
</svg>
"""


def render_streak_svg(s: dict) -> str:
    w, h = 876, 190
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none">
  <defs>
    <clipPath id="st-clip">
      <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="12"/>
    </clipPath>
  </defs>

  <g clip-path="url(#st-clip)">
    <rect width="{w}" height="{h}" fill="{BG}"/>

    <line x1="292" y1="28" x2="292" y2="162" stroke="{DIVIDER}" stroke-width="1"/>
    <line x1="584" y1="28" x2="584" y2="162" stroke="{DIVIDER}" stroke-width="1"/>

    <g text-anchor="middle" font-family="{FONT_UI}">
      <text x="146" y="88" fill="{TEXT}" font-size="34" font-weight="700" font-variant-numeric="tabular-nums">{s["total_contribs"]:,}</text>
      <text x="146" y="114" fill="{MUTED}" font-size="13" font-weight="500">Total Contributions</text>
      <text x="146" y="135" fill="{DIM}" font-size="11.5">{html.escape(s["total_range"])}</text>
    </g>

    <g text-anchor="middle" font-family="{FONT_UI}">
      <circle cx="438" cy="60" r="33" stroke="{BLUE}" stroke-width="4.5" fill="none"/>
      <circle cx="438" cy="27" r="10.5" fill="{BG}"/>
      <path d="M438 17.5c.9 2.7 4.4 4.8 4.4 8.5a4.8 4.8 0 1 1-9.6 0c0-1.7.7-3.2 1.7-4.4-.1 1.4.8 2.5 1.8 2.5-.2-2.3.4-4.9 1.7-6.6Z" fill="{PURPLE}"/>
      <path d="M438.1 23.8c.5 1.2 2 2.2 2 3.9a2.1 2.1 0 1 1-4.2 0c0-.9.4-1.7 1-2.3 0 .7.4 1.2.8 1.2-.1-1 .2-2 .4-2.8Z" fill="#F3E8FF"/>
      <text x="438" y="69" fill="{TEXT}" font-size="27" font-weight="700" font-variant-numeric="tabular-nums">{s["current_streak"]}</text>
      <text x="438" y="114" fill="{BLUE}" font-size="13" font-weight="700">Current Streak</text>
      <text x="438" y="131" fill="{DIM}" font-size="11">{html.escape(s["current_range"])}</text>
      <line x1="358" y1="145" x2="518" y2="145" stroke="{DIVIDER}" stroke-width="1"/>
      <text x="438" y="167" fill="{MUTED}" font-size="12" font-weight="500">Longest Streak: <tspan fill="{TEXT}" font-weight="700">{s["longest_streak"]} days</tspan></text>
    </g>

    <g text-anchor="middle" font-family="{FONT_UI}">
      <text x="730" y="88" fill="{TEXT}" font-size="34" font-weight="700" font-variant-numeric="tabular-nums">{s["prev_month_count"]:,}</text>
      <text x="730" y="114" fill="{MUTED}" font-size="13" font-weight="500">{html.escape(s["prev_month_label"])} Contribs</text>
      <text x="730" y="135" fill="{DIM}" font-size="11.5">{html.escape(s["prev_month_range"])}</text>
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
    badge_text = f"{total_31:,} contribs"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none">
  <defs>
    <clipPath id="ac-clip">
      <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="12"/>
    </clipPath>
  </defs>
  <g clip-path="url(#ac-clip)">
    <rect width="{w}" height="{h}" fill="{BG}"/>

    <text x="24" y="34" fill="{TEXT}" font-family="{FONT_UI}" font-size="15.5" font-weight="700">Contribution Activity <tspan fill="{PILL_TEXT}" font-size="12.5" font-weight="500">· Last 31 Days</tspan></text>
    <rect x="{w - 122}" y="19" width="98" height="21" rx="10.5" fill="{PILL_BG}" stroke="{PILL_STROKE}" stroke-width="1"/>
    <text x="{w - 73}" y="33" fill="{PILL_TEXT}" font-family="{FONT_UI}" font-size="9.8" font-weight="600" text-anchor="middle">{html.escape(badge_text)}</text>

    {''.join(grid_lines)}
    <path d="{area_d}" fill="{BLUE}" fill-opacity="0.12"/>
    <path d="{line_d}" stroke="{BLUE}" stroke-width="2.3" stroke-linejoin="round" stroke-linecap="round"/>
    {''.join(dots)}
    {peak_markup}
    {latest_markup}
    {''.join(x_labels)}
  </g>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="12" stroke="{STROKE}" stroke-width="1.5"/>
</svg>
"""


def _compress_axis_keyframes(
    path: list[tuple[int, int]],
    total_steps: int,
    step_offset: int,
    coord_fn,
) -> tuple[str, str]:
    """Build minimal linear keyframe (keyTimes, values) for one axis, keeping only breakpoints."""
    n = total_steps
    if n <= 1:
        v = coord_fn(path[0])
        return "0;1", f"{v};{v}"

    # Build raw sequence of values at each time step t = 0..n-1
    pts: list[tuple[int, float]] = []
    for t in range(n):
        idx = max(0, min(len(path) - 1, t - step_offset))
        pts.append((t, coord_fn(path[idx])))

    # Remove collinear interior points to keep SVG tiny while staying silky smooth
    kept: list[tuple[int, float]] = [pts[0]]
    for i in range(1, len(pts) - 1):
        t0, v0 = kept[-1]
        t1, v1 = pts[i]
        t2, v2 = pts[i + 1]
        expected = v0 + (v2 - v0) * ((t1 - t0) / (t2 - t0))
        if abs(v1 - expected) > 1e-3:
            kept.append((t1, v1))
    kept.append(pts[-1])

    denom = n - 1
    kt = ";".join(f"{t / denom:.5f}".rstrip("0").rstrip(".") or "0" for t, _ in kept)
    vs = ";".join(f"{v:.1f}".rstrip("0").rstrip(".") or "0" for _, v in kept)
    return kt, vs


def _build_arcade_snake_path(grid: list[list[int]]) -> list[tuple[int, int]]:
    """
    Build a lively arcade-style hunting path across the 53x7 contribution grid.
    Uses BFS shortest paths to chase the nearest uneaten contribution cell while
    dodging the snake's own growing body whenever possible. Falls back cleanly
    to an unconstrained BFS so 100% of contribution cells are guaranteed eaten.
    """
    from collections import deque

    cols = len(grid)
    rows = 7
    valid = {(c, r) for c in range(cols) for r in range(rows) if grid[c][r] >= 0}
    targets = {(c, r) for c in range(cols) for r in range(rows) if grid[c][r] > 0}
    if not targets:
        return [(0, r) for r in range(rows) if (0, r) in valid] or [(0, 0)]

    # Start 3 empty cells away from the leftmost active dot for a clean lead-in
    first_dot = min(targets, key=lambda p: (p[0], abs(p[1] - 3)))
    candidates = [
        (first_dot[0], r)
        for r in (first_dot[1] - 3, first_dot[1] + 3, first_dot[1] - 2, first_dot[1] + 2, 0, 6)
        if (first_dot[0], r) in valid and (first_dot[0], r) not in targets
    ]
    start = candidates[0] if candidates else (
        (max(0, first_dot[0] - 2), first_dot[1]) if (max(0, first_dot[0] - 2), first_dot[1]) in valid else first_dot
    )

    dirs = ((1, 0), (0, 1), (0, -1), (-1, 0))
    # Brief spawn hold on start so LEN 03 is clearly visible before the first chomp
    path: list[tuple[int, int]] = [start, start, start, start]
    remaining = set(targets)
    remaining.discard(start)
    max_body = 100
    cur_len = 3

    def bfs(src: tuple[int, int], blocked: set[tuple[int, int]]) -> list[tuple[int, int]] | None:
        q: deque[tuple[int, int]] = deque([src])
        parent: dict[tuple[int, int], tuple[int, int] | None] = {src: None}
        while q:
            u = q.popleft()
            if u != src and u in remaining:
                route: list[tuple[int, int]] = []
                node: tuple[int, int] | None = u
                while node is not None and node != src:
                    route.append(node)
                    node = parent[node]
                route.reverse()
                return route
            uc, ur = u
            # Slightly prefer continuing smoothly by rotating direction priority with parity
            for dc, dr in dirs:
                v = (uc + dc, ur + dr)
                if v in valid and v not in parent and (v not in blocked or v in remaining):
                    parent[v] = u
                    q.append(v)
        return None

    safety = 0
    while remaining and safety < 600:
        safety += 1
        cur = path[-1]
        # Recent body segments to dodge (exclude tail tip that moves away)
        body_tail = path[max(0, len(path) - max(0, cur_len - 1)) :]
        blocked = set(body_tail[:-1]) if len(body_tail) > 1 else set()
        # Keep targets reachable even if briefly adjacent to body
        blocked -= remaining

        route = bfs(cur, blocked)
        if route is None:
            # Relax body constraint cleanly so we never stall or skip a dot
            route = bfs(cur, set())
        if not route:
            break

        for step in route:
            path.append(step)
            if step in remaining:
                remaining.remove(step)
                cur_len = min(max_body, cur_len + 1)

    return path


def render_snake_svg(s: dict, dark: bool = True) -> str:
    """
    Render a creative arcade-style growing-snake SVG across the 53x7 contribution grid.
    Features:
      - Smart BFS nearest-dot hunting path (no robotic column zig-zag)
      - Directional pixel eyes on the head tracking movement direction
      - Crisp white eat-flash + expanding pulse ring on peak contribution dots
      - Live-ticking LEN & percentage HUD beside the progress bar (zero gradients)
    """
    grid: list[list[int]] = s["grid_53"]
    cols = len(grid)
    rows = 7
    cell = 11.5
    gap = 4.0
    pitch = cell + gap
    grid_w = cols * cell + (cols - 1) * gap
    # Match 876px profile card grid exactly
    w = 876
    pad_x = (w - grid_w) / 2.0
    pad_y = 18.0
    bar_h = 8.0
    bar_gap = 20.0
    h = round(pad_y * 2 + rows * cell + (rows - 1) * gap + bar_gap + bar_h + 4.0)

    if dark:
        bg = BG
        empty = "#161B22"
        levels = ("#0C4A6E", "#0284C7", "#38BDF8", "#7DD3FC")
        snake_head = "#C084FC"
        snake_body = ("#A855F7", "#818CF8", "#38BDF8", "#0284C7")
        eye_fill = "#0D1117"
        flash_fill = "#F8FAFC"
        ring_stroke = "#38BDF8"
        bar_track = "#161B22"
        bar_fill = "#38BDF8"
        hud_muted = "#7F91AB"
        hud_val = "#F8FAFC"
        clear_col = "#34D399"
        border = STROKE
    else:
        bg = "#FFFFFF"
        empty = "#EBEDF0"
        levels = ("#BAE6FD", "#38BDF8", "#0284C7", "#0369A1")
        snake_head = "#7C3AED"
        snake_body = ("#6D28D9", "#4F46E5", "#0284C7", "#0369A1")
        eye_fill = "#FFFFFF"
        flash_fill = "#7C3AED"
        ring_stroke = "#7C3AED"
        bar_track = "#EBEDF0"
        bar_fill = "#0284C7"
        hud_muted = "#656D76"
        hud_val = "#1F2328"
        clear_col = "#1A7F37"
        border = "#D0D7DE"

    # Quantile-ish level buckets matching GitHub's 4 non-zero intensity tiers
    positives = sorted(c for col in grid for c in col if c > 0)
    if positives:
        p25 = positives[len(positives) // 4]
        p50 = positives[len(positives) // 2]
        p75 = positives[(3 * len(positives)) // 4]
    else:
        p25 = p50 = p75 = 1

    def cell_color(count: int) -> str:
        if count <= 0:
            return empty
        if count <= p25:
            return levels[0]
        if count <= p50:
            return levels[1]
        if count <= p75:
            return levels[2]
        return levels[3]

    path = _build_arcade_snake_path(grid)
    # Dynamic loop duration driven by active contribution days (readable, never rushed)
    active_days = len(positives)
    dur_sec = max(16.0, min(60.0, max(active_days * 0.34, len(path) * 0.145)))
    total_steps = len(path)
    denom = max(1, total_steps - 1)

    # First visit step per cell + chronological eat events
    first_visit: dict[tuple[int, int], int] = {}
    eat_steps: list[int] = []
    eat_cells: dict[tuple[int, int], int] = {}
    for step, pos in enumerate(path):
        if pos not in first_visit:
            first_visit[pos] = step
        c, r = pos
        if grid[c][r] > 0 and pos not in eat_cells:
            eat_cells[pos] = step
            eat_steps.append(step)

    start_len = 3
    max_len = 100
    target_len = min(max_len, start_len + len(eat_steps))

    # Grid cells with crisp eat-flash (bright flash -> empty)
    grid_rects: list[str] = []
    pop_rings: list[str] = []
    for c in range(cols):
        x = pad_x + c * pitch
        for r in range(rows):
            cnt = grid[c][r]
            if cnt < 0:
                continue
            y = pad_y + r * pitch
            col_hex = cell_color(cnt)
            pos = (c, r)
            if pos in eat_cells:
                step = eat_cells[pos]
                t_eat = step / denom
                t_fade = min(1.0, (step + 1.2) / denom)
                t_s = f"{t_eat:.5f}".rstrip("0").rstrip(".") or "0"
                t_f = f"{t_fade:.5f}".rstrip("0").rstrip(".") or "0"
                if t_f > t_s:
                    grid_rects.append(
                        f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell:.1f}" height="{cell:.1f}" rx="2.5" fill="{col_hex}">'
                        f'<animate attributeName="fill" values="{col_hex};{flash_fill};{empty};{empty}" '
                        f'keyTimes="0;{t_s};{t_f};1" calcMode="discrete" dur="{dur_sec:.1f}s" repeatCount="indefinite"/>'
                        f'</rect>'
                    )
                else:
                    grid_rects.append(
                        f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell:.1f}" height="{cell:.1f}" rx="2.5" fill="{col_hex}">'
                        f'<animate attributeName="fill" values="{col_hex};{empty};{empty}" '
                        f'keyTimes="0;{t_s};1" calcMode="discrete" dur="{dur_sec:.1f}s" repeatCount="indefinite"/>'
                        f'</rect>'
                    )
                # Expanding arcade ripple ring on peak (level-4) contribution dots
                if cnt > p75:
                    t_end = min(1.0, t_eat + 0.032)
                    t_e = f"{t_end:.5f}".rstrip("0").rstrip(".") or "0"
                    pop_rings.append(
                        f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell:.1f}" height="{cell:.1f}" rx="2.5" '
                        f'fill="none" stroke="{ring_stroke}" stroke-width="1.4" opacity="0">'
                        f'<animate attributeName="x" values="{x:.1f};{x:.1f};{x - 6:.1f};{x - 6:.1f}" keyTimes="0;{t_s};{t_e};1" dur="{dur_sec:.1f}s" repeatCount="indefinite"/>'
                        f'<animate attributeName="y" values="{y:.1f};{y:.1f};{y - 6:.1f};{y - 6:.1f}" keyTimes="0;{t_s};{t_e};1" dur="{dur_sec:.1f}s" repeatCount="indefinite"/>'
                        f'<animate attributeName="width" values="{cell:.1f};{cell:.1f};{cell + 12:.1f};{cell + 12:.1f}" keyTimes="0;{t_s};{t_e};1" dur="{dur_sec:.1f}s" repeatCount="indefinite"/>'
                        f'<animate attributeName="height" values="{cell:.1f};{cell:.1f};{cell + 12:.1f};{cell + 12:.1f}" keyTimes="0;{t_s};{t_e};1" dur="{dur_sec:.1f}s" repeatCount="indefinite"/>'
                        f'<animate attributeName="opacity" values="0;0.85;0;0" keyTimes="0;{t_s};{t_e};1" dur="{dur_sec:.1f}s" repeatCount="indefinite"/>'
                        f'</rect>'
                    )
            else:
                grid_rects.append(
                    f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell:.1f}" height="{cell:.1f}" rx="2.5" fill="{empty}"/>'
                )

    # Growing snake segments (drawn tail -> head so head & eyes sit on top)
    snake_rects: list[str] = []
    for k in range(target_len - 1, -1, -1):
        taper = min(3.2, (k / max(1, target_len - 1)) * 3.0)
        size = cell - taper
        offset = taper / 2.0
        rx = 3.5 if k == 0 else 2.7

        if k == 0:
            fill = snake_head
        else:
            band = min(len(snake_body) - 1, int(((k - 1) / max(1, target_len - 2)) * len(snake_body)))
            fill = snake_body[band]

        kt_x, vs_x = _compress_axis_keyframes(path, total_steps, k, lambda p, off=offset: pad_x + p[0] * pitch + off)
        kt_y, vs_y = _compress_axis_keyframes(path, total_steps, k, lambda p, off=offset: pad_y + p[1] * pitch + off)
        init_x = pad_x + path[0][0] * pitch + offset
        init_y = pad_y + path[0][1] * pitch + offset

        if k < start_len:
            op_anim = ""
            init_op = "1"
        else:
            unlock_step = eat_steps[k - start_len]
            t_unlock = unlock_step / denom
            t_u = f"{t_unlock:.5f}".rstrip("0").rstrip(".") or "0"
            init_op = "0"
            op_anim = (
                f'<animate attributeName="opacity" values="0;1;1" '
                f'keyTimes="0;{t_u};1" calcMode="discrete" dur="{dur_sec:.1f}s" repeatCount="indefinite"/>'
            )

        snake_rects.append(
            f'<rect x="{init_x:.1f}" y="{init_y:.1f}" width="{size:.1f}" height="{size:.1f}" rx="{rx:.1f}" '
            f'fill="{fill}" opacity="{init_op}">'
            f'<animate attributeName="x" values="{vs_x}" keyTimes="{kt_x}" calcMode="linear" dur="{dur_sec:.1f}s" repeatCount="indefinite"/>'
            f'<animate attributeName="y" values="{vs_y}" keyTimes="{kt_y}" calcMode="linear" dur="{dur_sec:.1f}s" repeatCount="indefinite"/>'
            f'{op_anim}'
            f'</rect>'
        )

    # Directional pixel eyes on the head tracking movement vector
    def eye_pos(step_idx: int, side: int) -> tuple[float, float]:
        cur = path[step_idx]
        nxt = path[min(total_steps - 1, step_idx + 1)]
        dc = nxt[0] - cur[0]
        dr = nxt[1] - cur[1]
        if dc == 0 and dr == 0 and step_idx > 0:
            prev = path[step_idx - 1]
            dc, dr = cur[0] - prev[0], cur[1] - prev[1]
        cx = pad_x + cur[0] * pitch + cell / 2.0
        cy = pad_y + cur[1] * pitch + cell / 2.0
        if abs(dc) >= abs(dr):
            fx = 2.4 if dc >= 0 else -2.4
            fy = -2.1 if side == 0 else 2.1
        else:
            fy = 2.4 if dr >= 0 else -2.4
            fx = -2.1 if side == 0 else 2.1
        return cx + fx - 1.1, cy + fy - 1.1

    eye_svg: list[str] = []
    for side in (0, 1):
        # Build step-indexed eye keyframes directly
        ex_pts = [(t, eye_pos(t, side)[0]) for t in range(total_steps)]
        ey_pts = [(t, eye_pos(t, side)[1]) for t in range(total_steps)]
        ex_kt, ex_vs = [], []
        ey_kt, ey_vs = [], []
        for pts_list, out_kt, out_vs in ((ex_pts, ex_kt, ex_vs), (ey_pts, ey_kt, ey_vs)):
            kept = [pts_list[0]]
            for i in range(1, len(pts_list) - 1):
                t0, v0 = kept[-1]
                t1, v1 = pts_list[i]
                t2, v2 = pts_list[i + 1]
                exp = v0 + (v2 - v0) * ((t1 - t0) / (t2 - t0))
                if abs(v1 - exp) > 0.05:
                    kept.append((t1, v1))
            kept.append(pts_list[-1])
            for tk, vk in kept:
                out_kt.append(f"{tk / denom:.5f}".rstrip("0").rstrip(".") or "0")
                out_vs.append(f"{vk:.1f}".rstrip("0").rstrip(".") or "0")
        ix, iy = eye_pos(0, side)
        eye_svg.append(
            f'<rect x="{ix:.1f}" y="{iy:.1f}" width="2.2" height="2.2" rx="1.1" fill="{eye_fill}">'
            f'<animate attributeName="x" values="{";".join(ex_vs)}" keyTimes="{";".join(ex_kt)}" calcMode="linear" dur="{dur_sec:.1f}s" repeatCount="indefinite"/>'
            f'<animate attributeName="y" values="{";".join(ey_vs)}" keyTimes="{";".join(ey_kt)}" calcMode="linear" dur="{dur_sec:.1f}s" repeatCount="indefinite"/>'
            f'</rect>'
        )

    # Bottom full-width solid progress bar (clean, zero text HUD)
    bar_x = pad_x
    bar_w = grid_w
    bar_y = pad_y + rows * cell + (rows - 1) * gap + bar_gap

    bar_fill_svg = ""
    if eat_steps:
        total_eats = len(eat_steps)
        stride = max(1, total_eats // 90)
        b_times = ["0"]
        b_widths = ["0"]
        for i in range(0, total_eats, stride):
            t = eat_steps[i] / denom
            bw = ((i + 1) / total_eats) * bar_w
            b_times.append(f"{t:.4f}".rstrip("0").rstrip(".") or "0")
            b_widths.append(f"{bw:.1f}")
        if b_times[-1] != "1":
            b_times.append("1")
            b_widths.append(f"{bar_w:.1f}")
        bar_fill_svg = (
            f'<rect x="{bar_x:.1f}" y="{bar_y:.1f}" width="0" height="{bar_h:.1f}" rx="4" fill="{bar_fill}">'
            f'<animate attributeName="width" values="{";".join(b_widths)}" keyTimes="{";".join(b_times)}" '
            f'calcMode="discrete" dur="{dur_sec:.1f}s" repeatCount="indefinite"/>'
            f'</rect>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none">
  <rect x="0.75" y="0.75" width="{w - 1.5:.1f}" height="{h - 1.5:.1f}" rx="12" fill="{bg}" stroke="{border}" stroke-width="1.25"/>
  <g>{''.join(grid_rects)}</g>
  <g>{''.join(pop_rings)}</g>
  <g>{''.join(snake_rects)}</g>
  <g>{''.join(eye_svg)}</g>
  <rect x="{bar_x:.1f}" y="{bar_y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" rx="4" fill="{bar_track}"/>
  {bar_fill_svg}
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
    (ASSETS_DIR / "snake-dark.svg").write_text(render_snake_svg(stats, dark=True), encoding="utf-8")
    (ASSETS_DIR / "snake-light.svg").write_text(render_snake_svg(stats, dark=False), encoding="utf-8")
    print(
        f"Updated 6 SVGs in {ASSETS_DIR}: stars={stats['total_stars']}, "
        f"commits_all={stats['all_time_commits']}, commits_1y={stats['commits_1y']}, "
        f"contribs_1y={stats['contribs_1y']}, "
        f"repos={stats['total_repos']} ({stats['public_repos']}p+{stats['private_repos']}priv), "
        f"contribs={stats['total_contribs']}, prev_month={stats['prev_month_count']}"
    )


if __name__ == "__main__":
    main()

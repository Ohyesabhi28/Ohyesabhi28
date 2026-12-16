"""Render the overview and languages cards from the GitHub GraphQL API.

Writes overview.svg, overview-dark.svg, languages.svg and languages-dark.svg into the
output directory. Reads the user from GITHUB_USER and the token from ACCESS_TOKEN.
"""
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from html import escape

API = "https://api.github.com/graphql"
W, H = 480, 330

THEMES = {
    "": dict(bg="#ffffff", border="#e1e4e8", title="#24292f", text="#57606a",
             num="#24292f", accent="#0366d6", track="#ebedf0"),
    "-dark": dict(bg="#0d1117", border="#6e7681", title="#f0f6fc", text="#c9d1d9",
                  num="#f0f6fc", accent="#58a6ff", track="#21262d"),
}


def query(token, text, variables):
    req = urllib.request.Request(
        API,
        data=json.dumps({"query": text, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {token}", "User-Agent": "stats-cards"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = json.load(resp)
    if body.get("errors"):
        raise RuntimeError(body["errors"])
    return body["data"]


PROFILE = """
query($login: String!) {
  user(login: $login) {
    name createdAt
    followers { totalCount }
    repositoriesContributedTo(first: 1, contributionTypes: [COMMIT, PULL_REQUEST, ISSUE, REPOSITORY]) { totalCount }
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false, after: $after) {
      pageInfo { hasNextPage endCursor }
      nodes {
        stargazerCount forkCount
        languages(first: 20, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
  }
}
""".replace("$login: String!", "$login: String!, $after: String")

YEAR = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      totalCommitContributions totalPullRequestContributions
      totalIssueContributions totalPullRequestReviewContributions
    }
  }
}
"""


def collect(token, login):
    repos, after, profile = [], None, None
    while True:
        user = query(token, PROFILE, {"login": login, "after": after})["user"]
        profile = profile or user
        repos += user["repositories"]["nodes"]
        info = user["repositories"]["pageInfo"]
        if not info["hasNextPage"]:
            break
        after = info["endCursor"]

    totals = dict(commits=0, prs=0, issues=0, reviews=0)
    now = datetime.now(timezone.utc)
    for year in range(int(profile["createdAt"][:4]), now.year + 1):
        data = query(token, YEAR, {
            "login": login,
            "from": f"{year}-01-01T00:00:00Z",
            "to": f"{year}-12-31T23:59:59Z" if year < now.year else now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        })["user"]["contributionsCollection"]
        totals["commits"] += data["totalCommitContributions"]
        totals["prs"] += data["totalPullRequestContributions"]
        totals["issues"] += data["totalIssueContributions"]
        totals["reviews"] += data["totalPullRequestReviewContributions"]

    langs = {}
    for repo in repos:
        for edge in repo["languages"]["edges"]:
            name = edge["node"]["name"]
            entry = langs.setdefault(name, [0, edge["node"]["color"] or "#8b949e"])
            entry[0] += edge["size"]

    return dict(
        stars=sum(r["stargazerCount"] for r in repos),
        forks=sum(r["forkCount"] for r in repos),
        repos=len(repos),
        followers=profile["followers"]["totalCount"],
        contributed=profile["repositoriesContributedTo"]["totalCount"],
        langs=sorted(((n, s, c) for n, (s, c) in langs.items()), key=lambda x: -x[1]),
        **totals,
    )


def frame(theme, title, body):
    t = THEMES[theme]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'font-family="-apple-system,BlinkMacSystemFont,Segoe UI,Helvetica,Arial,sans-serif">'
        f'<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="8" fill="{t["bg"]}" stroke="{t["border"]}"/>'
        f'<text x="28" y="44" font-size="18" font-weight="600" fill="{t["title"]}">{escape(title)}</text>'
        f"{body}</svg>"
    )


def overview(theme, d):
    t = THEMES[theme]
    rows = [
        ("Stars earned", d["stars"]), ("Forks", d["forks"]),
        ("Total commits", d["commits"]), ("Pull requests", d["prs"]),
        ("Issues opened", d["issues"]), ("Code reviews", d["reviews"]),
        ("Repositories contributed to", d["contributed"]), ("Followers", d["followers"]),
    ]
    out = []
    for i, (label, value) in enumerate(rows):
        y = 84 + i * 30
        out.append(f'<text x="28" y="{y}" font-size="14" fill="{t["text"]}">{escape(label)}</text>')
        out.append(f'<text x="{W - 28}" y="{y}" font-size="14" font-weight="600" text-anchor="end" fill="{t["num"]}">{value:,}</text>')
    return frame(theme, "GitHub statistics", "".join(out))


def languages(theme, d):
    t = THEMES[theme]
    langs = d["langs"][:6]
    total = sum(s for _, s, _ in d["langs"]) or 1
    bar_x, bar_w = 28, W - 56
    out = [f'<clipPath id="c"><rect x="{bar_x}" y="64" width="{bar_w}" height="10" rx="5"/></clipPath>'
           f'<rect x="{bar_x}" y="64" width="{bar_w}" height="10" rx="5" fill="{t["track"]}"/><g clip-path="url(#c)">']
    x = bar_x
    for _, size, color in langs:
        w = bar_w * size / total
        out.append(f'<rect x="{x:.2f}" y="64" width="{w:.2f}" height="10" fill="{escape(color)}"/>')
        x += w
    out.append("</g>")
    for i, (name, size, color) in enumerate(langs):
        col, row = divmod(i, 3)
        x0, y = 28 + col * 220, 118 + row * 52
        out.append(f'<circle cx="{x0 + 5}" cy="{y - 5}" r="5" fill="{escape(color)}"/>')
        out.append(f'<text x="{x0 + 18}" y="{y}" font-size="14" fill="{t["num"]}">{escape(name)}</text>')
        out.append(f'<text x="{x0 + 18}" y="{y + 20}" font-size="12" fill="{t["text"]}">{100 * size / total:.1f}%</text>')
    return frame(theme, "Languages used", "".join(out))


def main():
    login, token, out_dir = os.environ["GITHUB_USER"], os.environ["ACCESS_TOKEN"], sys.argv[1]
    data = collect(token, login)
    os.makedirs(out_dir, exist_ok=True)
    for theme in THEMES:
        for name, render in (("overview", overview), ("languages", languages)):
            with open(os.path.join(out_dir, f"{name}{theme}.svg"), "w", encoding="utf-8") as f:
                f.write(render(theme, data))
    print("wrote cards for", login)


if __name__ == "__main__":
    main()

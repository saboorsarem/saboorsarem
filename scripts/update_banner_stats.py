#!/usr/bin/env python3
"""Rewrite the Repos / Stars / Followers values in the banner SVGs with live GitHub data."""
import json
import os
import re
import sys
import urllib.request

USER = "saboorsarem"
TOKEN = os.environ.get("GH_TOKEN", "")
FILES = ["dark_mode.svg", "light_mode.svg"]


def api(path):
    headers = {
        "User-Agent": "banner-stats-bot",
        "Accept": "application/vnd.github+json",
    }
    if TOKEN:
        headers["Authorization"] = "Bearer " + TOKEN
    req = urllib.request.Request("https://api.github.com" + path, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def main():
    user = api("/users/" + USER)

    stars = 0
    page = 1
    while True:
        repos = api("/users/%s/repos?per_page=100&page=%d" % (USER, page))
        stars += sum(r.get("stargazers_count", 0) for r in repos)
        if len(repos) < 100:
            break
        page += 1

    values = {
        "Repos": str(user["public_repos"]),
        "Stars": str(stars),
        "Followers": str(user["followers"]),
    }

    changed = False
    for fn in FILES:
        with open(fn, encoding="utf-8", newline="") as f:
            text = f.read()
        for label, val in values.items():
            pattern = re.compile(
                r"(>" + label + r"</tspan>.*?<tspan class=\"value\">)[^<]*(</tspan>)"
            )
            new_text, n = pattern.subn(lambda m: m.group(1) + val + m.group(2), text)
            if n == 0:
                sys.exit(fn + ': no <tspan class="value"> found for ' + label)
            if new_text != text:
                changed = True
            text = new_text
        with open(fn, "w", encoding="utf-8", newline="") as f:
            f.write(text)

    print(("updated " if changed else "no change in ") + ", ".join(FILES) + " -> " + json.dumps(values))


if __name__ == "__main__":
    main()

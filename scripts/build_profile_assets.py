#!/usr/bin/env python3
"""Build every generated asset for the saboorsarem GitHub profile README.

Produces, in assets/:
  hero.gif            animated terminal hero (1200x460, 12 fps, 9 s loop)
  footer.gif          dripping-blood footer strip (1200x120, 12 fps, 4 s loop)
  tech-stack.svg      blood-styled stack pills
  contributions.svg   real contribution calendar + live profile stats
  card-*.jpg          project card screenshots
  link-*.svg          social link pills

Usage:
    python scripts/build_profile_assets.py                # everything
    python scripts/build_profile_assets.py --gifs         # only the two GIFs
    python scripts/build_profile_assets.py --static       # SVGs, cards and links
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
STAGE_DIR = ROOT / "scripts" / "profile"
USER = "saboorsarem"

FONT = "Inter, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "'JetBrains Mono', Consolas, 'SF Mono', Menlo, monospace"

# Blood palette
BG = "#080305"
PANEL = "#12060a"
PANEL_2 = "#1a090d"
EDGE = "#4a141c"
EDGE_SOFT = "#2e0d13"
RED = "#ff5a63"
RED_DEEP = "#c81e2b"
TEXT = "#ffe9eb"
MUTED = "#b98a8f"
FAINT = "#7c4d52"

LEVEL_COLORS = ["#1b080c", "#4a1119", "#7d1a26", "#c0202f", "#ff5a63"]


# --------------------------------------------------------------------------- helpers


def find_chrome() -> Path:
    for candidate in [
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
        Path.home() / "AppData" / "Local" / "Google" / "Chrome" / "Application" / "chrome.exe",
    ]:
        if candidate.is_file():
            return candidate
    found = shutil.which("chrome") or shutil.which("chrome.exe")
    if found:
        return Path(found)
    raise SystemExit("Chrome not found.")


def find_ffmpeg() -> Path:
    found = shutil.which("ffmpeg") or shutil.which("ffmpeg.exe")
    if found:
        return Path(found)
    raise SystemExit("ffmpeg not found on PATH.")


def api(path: str) -> dict:
    headers = {"User-Agent": "saboorsarem-profile-builder", "Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request("https://api.github.com" + path, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


_FONT_FILES = {
    "400": "Inter-Regular.otf", "500": "Inter-Medium.otf", "600": "Inter-SemiBold.otf",
    "700": "Inter-Bold.otf", "800": "Inter-ExtraBold.otf",
}


def text_width(text: str, size: float, weight: str = "600") -> float:
    """Advance width of `text`, measured with the real Inter face when it is installed."""
    from PIL import ImageFont

    path = Path(r"C:\Windows\Fonts") / _FONT_FILES.get(weight, "Inter-Regular.otf")
    if path.is_file():
        font = ImageFont.truetype(str(path), int(size * 4))
        return font.getlength(text) / 4.0
    factor = {"400": 0.54, "500": 0.56, "600": 0.58, "700": 0.61, "800": 0.64}[weight]
    return len(text) * size * factor


# --------------------------------------------------------------------------- GIFs


def render_frames(stage: Path, width: int, height: int, fps: int, dur: float, out_dir: Path, workers: int, offset: float = 0.0) -> int:
    chrome = find_chrome()
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    count = int(round(dur * fps))

    def one(i: int) -> None:
        profile = Path(tempfile.gettempdir()) / f"profile_stage_profile_{i % 6}"
        url = stage.as_uri() + f"?t={i / fps + offset:.4f}"
        subprocess.run(
            [
                str(chrome), "--headless=new", "--disable-gpu", "--hide-scrollbars",
                "--force-device-scale-factor=1", f"--window-size={width},{height}",
                f"--user-data-dir={profile}", f"--screenshot={out_dir / f'f{i:04d}.png'}", url,
            ],
            capture_output=True, text=True, check=False,
        )

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(one, range(count)))
    return count


def encode_gif(frames_dir: Path, fps: int, out: Path, colors: int = 160) -> None:
    ffmpeg = find_ffmpeg()
    out.parent.mkdir(parents=True, exist_ok=True)
    vf = (
        f"split[s0][s1];[s0]palettegen=max_colors={colors}:stats_mode=diff[p];"
        "[s1][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle"
    )
    result = subprocess.run(
        [str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error",
         "-framerate", str(fps), "-i", str(frames_dir / "f%04d.png"),
         "-vf", vf, "-loop", "0", str(out)],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        sys.stderr.write(result.stdout + result.stderr)
        raise SystemExit("ffmpeg gif encode failed")
    print(f"wrote {out.relative_to(ROOT)} ({out.stat().st_size // 1024} KB)")


def build_gifs(workers: int = 6) -> None:
    tmp = ROOT / "out" / "frames"
    for name, stage, w, h, fps, dur, colors, offset in [
        ("hero", STAGE_DIR / "hero.html", 1200, 460, 12, 9.0, 160, 0.5),
        ("footer", STAGE_DIR / "footer.html", 1200, 120, 12, 4.0, 96, 0.0),
    ]:
        frames = tmp / name
        count = render_frames(stage, w, h, fps, dur, frames, workers, offset)
        print(f"{name}: rendered {count} frames at {w}x{h}")
        encode_gif(frames, fps, ASSETS / f"{name}.gif", colors)


# --------------------------------------------------------------------------- static SVGs


def pill(x: float, y: float, h: float, label: str, sub: str, accent: bool = False) -> tuple[str, float]:
    """One rounded chip; returns (svg fragment, advance width)."""
    size = 13.5
    sub_size = 11.5
    pad = 14.0
    w = pad * 2 + text_width(label, size, "700")
    if sub:
        w += 6 + text_width(sub, sub_size, "500")
    fill = "#1c070b" if accent else PANEL
    stroke = RED_DEEP if accent else EDGE
    txt_color = "#ffffff" if accent else TEXT
    frag = [
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{h / 2:.1f}" '
        f'fill="{fill}" stroke="{stroke}" stroke-width="1"/>',
        f'<text x="{x + pad:.1f}" y="{y + h / 2 + size * 0.35:.1f}" font-size="{size}" '
        f'font-weight="700" fill="{txt_color}" letter-spacing="0.2">{escape(label)}</text>',
    ]
    if sub:
        frag.append(
            f'<text x="{x + pad + text_width(label, size, "700") + 6:.1f}" y="{y + h / 2 + size * 0.35:.1f}" '
            f'font-size="{sub_size}" font-weight="500" fill="{MUTED}" letter-spacing="0.2">{escape(sub)}</text>'
        )
    return "".join(frag), w


def escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_tech_stack() -> None:
    rows = [
        [("Blood", "0.0.25"), ("Win32", ""), ("DXGI · D3D11", ""), ("DWM", ""), ("C", ""), ("WPF · C#", "")],
        [("Rust", ""), ("Python", ""), ("TypeScript", ""), ("Node.js", ""), ("Docker", ""), ("GitHub Actions", "")],
    ]
    width = 1200
    row_h = 34
    gap_x = 12
    top = 34
    body = []
    y = top
    for row in rows:
        x = 44.0
        for label, sub in row:
            frag, w = pill(x, y, row_h, label, sub, accent=(label == "Blood"))
            body.append(frag)
            x += w + gap_x
        y += row_h + 12
    height = y + 18
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" font-family="{FONT}" role="img" aria-label="Blood, Win32, DXGI D3D11, DWM, C, WPF C#, Rust, Python, TypeScript, Node.js, Docker, GitHub Actions">
<defs>
  <linearGradient id="fade" x1="0" y1="0" x2="1" y2="0">
    <stop offset="0" stop-color="{RED_DEEP}" stop-opacity="0"/><stop offset="0.5" stop-color="{RED_DEEP}"/><stop offset="1" stop-color="{RED_DEEP}" stop-opacity="0"/>
  </linearGradient>
</defs>
<rect width="{width}" height="{height}" rx="16" fill="{BG}"/>
<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="16" fill="none" stroke="{EDGE_SOFT}"/>
<rect x="44" y="18" width="380" height="1" fill="url(#fade)"/>
<text x="44" y="14" font-size="0" fill="none"> </text>
{"".join(body)}
</svg>
'''
    # header text drawn after the pills so it sits above the rule
    header = (f'<text x="44" y="12" font-size="10.5" font-weight="700" letter-spacing="3.2" '
              f'fill="{MUTED}">STACK</text>')
    svg = svg.replace('<text x="44" y="14" font-size="0" fill="none"> </text>', header)
    (ASSETS / "tech-stack.svg").write_text(svg, encoding="utf-8")
    print("wrote assets/tech-stack.svg")


def build_links() -> None:
    links = [
        ("x", "X", "@saborsarem", "https://x.com/saborsarem"),
        ("linkedin", "LinkedIn", "saboor-sarem", "https://www.linkedin.com/in/saboor-sarem-167151446/"),
        ("telegram", "Telegram", "@saboorsarem", "https://t.me/saboorsarem"),
        ("email", "Email", "saboorsaremdanishyar@gmail.com", "mailto:saboorsaremdanishyar@gmail.com"),
        ("site", "Website", "saboorsarem.github.io", "https://saboorsarem.github.io/"),
    ]
    for slug, label, sub, url in links:
        size, sub_size, h = 13.5, 11.5, 40
        w = 32 + text_width(label, size, "700") + 7 + text_width(sub, sub_size, "500") + 12
        svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w:.0f}" height="{h}" viewBox="0 0 {w:.0f} {h}" font-family="{FONT}" role="img" aria-label="{escape(label)}: {escape(sub)}">
<rect x="0.5" y="0.5" width="{w - 1:.0f}" height="{h - 1}" rx="10" fill="{PANEL}"/>
<rect x="0.5" y="0.5" width="{w - 1:.0f}" height="{h - 1}" rx="10" fill="none" stroke="{EDGE}"/>
<circle cx="17" cy="{h / 2}" r="4" fill="{RED}"/>
<circle cx="17" cy="{h / 2}" r="8" fill="none" stroke="{RED}" stroke-opacity="0.35"/>
<text x="32" y="{h / 2 + size * 0.35:.1f}" font-size="{size}" font-weight="700" fill="{TEXT}">{escape(label)}</text>
<text x="{32 + text_width(label, size, "700") + 7:.1f}" y="{h / 2 + size * 0.35:.1f}" font-size="{sub_size}" font-weight="500" fill="{MUTED}">{escape(sub)}</text>
</svg>
'''
        (ASSETS / f"link-{slug}.svg").write_text(svg, encoding="utf-8")
    print("wrote 5 link pills")


def build_chips() -> None:
    chips = [
        ("blood", "BLOOD"),
        ("win32", "WIN32"),
        ("dxgi", "DXGI"),
        ("windows", "WINDOWS"),
        ("office-formats", "DOCX · XLSX · PPTX"),
    ]
    out_dir = ASSETS / "chips"
    out_dir.mkdir(parents=True, exist_ok=True)
    size, h = 10.5, 22
    for slug, label in chips:
        w = text_width(label, size, "700") + 20
        svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w:.0f}" height="{h}" viewBox="0 0 {w:.0f} {h}" font-family="{FONT}" role="img" aria-label="{escape(label)}">
<rect x="0.5" y="0.5" width="{w - 1:.0f}" height="{h - 1}" rx="6" fill="{PANEL}" stroke="{EDGE}"/>
<text x="{w / 2:.1f}" y="{h / 2 + size * 0.36:.1f}" font-size="{size}" font-weight="700" letter-spacing="0.9" fill="{TEXT}" text-anchor="middle">{escape(label)}</text>
</svg>
'''
        (out_dir / f"chip-{slug}.svg").write_text(svg, encoding="utf-8")
    print("wrote 5 chips")


def build_cards() -> None:
    from PIL import Image

    sources = {
        "card-blood-office.jpg": r"C:\Users\User\.capy\work\bo_main\docs\screenshots\writer.png",
        "card-bloodcam.jpg": r"C:\Users\User\.capy\work\bloodcam\docs\screenshots\window-mode.png",
    }
    for name, src in sources.items():
        path = Path(src)
        if not path.is_file():
            print(f"skip {name}: {src} not found")
            continue
        im = Image.open(path).convert("RGB")
        tw, th = 1000, 625
        scale = max(tw / im.width, th / im.height)
        im2 = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
        left = (im2.width - tw) // 2
        top = (im2.height - th) // 2
        im2.crop((left, top, left + tw, top + th)).save(ASSETS / name, "JPEG", quality=84, optimize=True, progressive=True)
        print(f"wrote assets/{name} ({(ASSETS / name).stat().st_size // 1024} KB)")


# --------------------------------------------------------------------------- contributions


def fetch_contributions() -> tuple[list[tuple[dt.date, int]], str]:
    url = f"https://github.com/users/{USER}/contributions"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (profile-builder)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        html = r.read().decode("utf-8", "replace")
    cells = re.findall(r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*?data-level="(\d)"', html)
    if not cells:
        cells = re.findall(r'data-level="(\d)"[^>]*?data-date="(\d{4}-\d{2}-\d{2})"', html)
        cells = [(d, l) for l, d in cells]
    days = sorted((dt.date.fromisoformat(d), int(l)) for d, l in cells)
    m = re.search(r"([\d,]+)\s+contributions?\s+in\s+the\s+last\s+year", html)
    total_text = m.group(1) if m else ""
    return days, total_text


def build_contributions() -> None:
    days, total_text = fetch_contributions()
    user = api("/users/" + USER)
    stars = 0
    page = 1
    while True:
        repos = api(f"/users/{USER}/repos?per_page=100&page={page}")
        stars += sum(r.get("stargazers_count", 0) for r in repos)
        if len(repos) < 100:
            break
        page += 1

    first = days[0][0]
    # GitHub weeks start on Sunday
    offset = (first.weekday() + 1) % 7  # Monday=0 -> Sunday=6
    weeks = math.ceil((len(days) + offset) / 7)

    cell, gap = 12.0, 3.5
    left = 60.0
    top = 92.0
    width = 1200
    grid_w = weeks * (cell + gap)
    height = top + 7 * (cell + gap) + 46

    rects = []
    months = []
    seen_month = set()
    for i, (day, level) in enumerate(days):
        idx = offset + i
        col = idx // 7
        row = idx % 7
        x = left + col * (cell + gap)
        y = top + row * (cell + gap)
        rects.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell}" height="{cell}" rx="3" '
            f'fill="{LEVEL_COLORS[min(level, 4)]}"><title>{day.isoformat()} · level {level}</title></rect>'
        )
        if day.day <= 7 and (day.year, day.month) not in seen_month:
            seen_month.add((day.year, day.month))
            months.append((x, day.strftime("%b")))

    month_labels = "".join(
        f'<text x="{x:.1f}" y="{top - 10:.1f}" font-size="10.5" font-weight="600" fill="{FAINT}">{m}</text>'
        for x, m in months
    )
    weekday_labels = "".join(
        f'<text x="{left - 12:.1f}" y="{top + r * (cell + gap) + cell - 2.5:.1f}" font-size="10" font-weight="600" '
        f'fill="{FAINT}" text-anchor="end">{lbl}</text>'
        for r, lbl in [(1, "Mon"), (3, "Wed"), (5, "Fri")]
    )
    legend_x = left + grid_w - 5 * (cell + gap) - 30
    legend = "".join(
        f'<rect x="{legend_x + i * (cell + gap):.1f}" y="{top + 7 * (cell + gap) + 14:.1f}" width="{cell}" height="{cell}" rx="3" fill="{LEVEL_COLORS[i]}"/>'
        for i in range(5)
    )

    total = sum(1 for _, l in days if l > 0)
    total_contribs = total_text or str(total)
    stats = [
        ("Repos", user["public_repos"]),
        ("Stars", stars),
        ("Followers", user["followers"]),
        ("Contributions", total_contribs),
    ]
    stat_x = width - 44 - 4 * 118
    stat_frags = []
    for i, (label, value) in enumerate(stats):
        x = stat_x + i * 118
        stat_frags.append(
            f'<text x="{x}" y="34" font-size="26" font-weight="800" fill="{TEXT}">{escape(str(value))}</text>'
            f'<text x="{x}" y="52" font-size="10.5" font-weight="700" letter-spacing="1.6" fill="{MUTED}">{escape(label.upper())}</text>'
        )

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height:.0f}" viewBox="0 0 {width} {height:.0f}" font-family="{FONT}" role="img" aria-label="Contribution calendar: {escape(total_contribs)} contributions in the last year, {user['public_repos']} public repositories, {stars} stars, {user['followers']} followers">
<defs>
  <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="#0b0306"/><stop offset="1" stop-color="{BG}"/>
  </linearGradient>
  <radialGradient id="glow" cx="0.1" cy="0" r="0.75">
    <stop offset="0" stop-color="{RED_DEEP}" stop-opacity="0.20"/><stop offset="0.6" stop-color="{RED_DEEP}" stop-opacity="0.03"/><stop offset="1" stop-color="{RED_DEEP}" stop-opacity="0"/>
  </radialGradient>
</defs>
<rect width="{width}" height="{height:.0f}" rx="16" fill="url(#bg)"/>
<rect width="{width}" height="{height:.0f}" rx="16" fill="url(#glow)"/>
<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 0.5:.0f}" rx="16" fill="none" stroke="{EDGE_SOFT}"/>
<text x="44" y="34" font-size="11" font-weight="700" letter-spacing="3.2" fill="{MUTED}">ACTIVITY</text>
<text x="44" y="60" font-size="13.5" font-weight="600" fill="{TEXT}">{escape(total_contribs)} contributions in the last year</text>
{"".join(stat_frags)}
{month_labels}
{weekday_labels}
{"".join(rects)}
{legend}
<text x="{legend_x - 10:.1f}" y="{top + 7 * (cell + gap) + 24:.1f}" font-size="10" font-weight="600" fill="{FAINT}" text-anchor="end">Less</text>
<text x="{legend_x + 5 * (cell + gap) + 6:.1f}" y="{top + 7 * (cell + gap) + 24:.1f}" font-size="10" font-weight="600" fill="{FAINT}">More</text>
</svg>
'''
    (ASSETS / "contributions.svg").write_text(svg, encoding="utf-8")
    print(f"wrote assets/contributions.svg ({total_contribs} contributions, {stars} stars)")


ICONS = {
    "star": "M12 2.2l2.95 6.4 6.95.85-5.1 4.8 1.3 6.85L12 17.7 5.9 21.1l1.3-6.85L2.1 9.45l6.95-.85z",
    "repo": "M5 3h11a3 3 0 0 1 3 3v15H8a3 3 0 0 1-3-3V5a2 2 0 0 1 2-2zm2 4h9V5.8H7zm0 3v6h9v-6z",
    "followers": "M12 12.4a4.2 4.2 0 1 0 0-8.4 4.2 4.2 0 0 0 0 8.4zm0 2c-4.3 0-7.5 2.3-7.5 5.2V21h15v-1.4c0-2.9-3.2-5.2-7.5-5.2z",
    "contributions": "M3.5 3.5h7v7h-7zm10 0h7v7h-7zm-10 10h7v7h-7zm10 0h7v7h-7z",
}


def build_stats() -> None:
    """The 'Star Synergy' style cards: icon + label | value, in blood colours."""
    user = api("/users/" + USER)
    stars = 0
    page = 1
    while True:
        repos = api(f"/users/{USER}/repos?per_page=100&page={page}")
        stars += sum(r.get("stargazers_count", 0) for r in repos)
        if len(repos) < 100:
            break
        page += 1
    days, total_text = fetch_contributions()
    contributions = total_text or str(sum(1 for _, l in days if l > 0))

    cards = [
        ("star", "Star Synergy", f"{stars:,}"),
        ("contributions", "Contributions", contributions),
        ("repo", "Repositories", f"{user['public_repos']:,}"),
        ("followers", "Followers", f"{user['followers']:,}"),
    ]
    width, height = 1200, 104
    pad, gap = 44, 16
    cw = (width - pad * 2 - gap * 3) / 4
    ch = 84
    cy = 10
    parts = []
    for i, (icon, label, value) in enumerate(cards):
        x = pad + i * (cw + gap)
        parts.append(
            f'<rect x="{x:.1f}" y="{cy}" width="{cw:.1f}" height="{ch}" rx="16" fill="{PANEL}" stroke="{EDGE}"/>'
            f'<rect x="{x + 1:.1f}" y="{cy + 1}" width="{cw - 2:.1f}" height="{ch - 2}" rx="15" fill="none" stroke="{RED_DEEP}" stroke-opacity="0.18"/>'
            f'<g transform="translate({x + 18:.1f} {cy + 27}) scale(1.25)" fill="{RED}"><path d="{ICONS[icon]}"/></g>'
            f'<text x="{x + 60:.1f}" y="{cy + 47}" font-size="13.5" font-weight="700" letter-spacing="0.4" fill="{TEXT}">{escape(label)}</text>'
            f'<line x1="{x + cw - 116:.1f}" y1="{cy + 18}" x2="{x + cw - 116:.1f}" y2="{cy + ch - 18}" stroke="{EDGE}" stroke-width="1"/>'
            f'<text x="{x + cw - 18:.1f}" y="{cy + 51}" font-size="30" font-weight="800" fill="{TEXT}" text-anchor="end">{escape(value)}</text>'
        )
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" font-family="{FONT}" role="img" aria-label="Star Synergy {cards[0][2]}, {cards[1][2]} contributions, {cards[2][2]} repositories, {cards[3][2]} followers">
<rect width="{width}" height="{height}" rx="18" fill="{BG}"/>
<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="18" fill="none" stroke="{EDGE_SOFT}"/>
{"".join(parts)}
</svg>
'''
    (ASSETS / "stats.svg").write_text(svg, encoding="utf-8")
    print(f"wrote assets/stats.svg (stars={stars}, repos={user['public_repos']}, followers={user['followers']}, contributions={contributions})")


def build_static() -> None:
    build_tech_stack()
    build_chips()
    build_links()
    build_cards()
    build_contributions()
    build_stats()


def build_activity() -> None:
    """The part a scheduled job refreshes: the calendar, the cards and the live counts."""
    build_contributions()
    build_stats()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gifs", action="store_true")
    ap.add_argument("--static", action="store_true")
    ap.add_argument("--contributions", action="store_true", help="only refresh the activity calendar")
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()
    ASSETS.mkdir(exist_ok=True)
    if args.contributions:
        build_activity()
        return 0
    run_all = not (args.gifs or args.static)
    if args.gifs or run_all:
        build_gifs(args.workers)
    if args.static or run_all:
        build_static()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

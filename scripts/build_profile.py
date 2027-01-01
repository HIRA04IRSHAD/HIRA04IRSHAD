#!/usr/bin/env python3
"""Build the SVG cards and the activity list for the HIRA04IRSHAD profile README.

    python scripts/build_profile.py                 rebuild every card + activity
    python scripts/build_profile.py --thumbs DIR    re-cut screenshot thumbnails
                                                    from the PNGs in DIR (needs Pillow)

Set GITHUB_TOKEN (the workflow does) so the GitHub API does not rate-limit you.
Only the standard library is needed for a normal run. The output is the same
every time the inputs are the same, so the daily workflow commits only real changes.
"""

import base64
import html
import json
import os
import re
import sys
import textwrap
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
README = ROOT / "README.md"
USER = "HIRA04IRSHAD"

SANS = "'Segoe UI', -apple-system, BlinkMacSystemFont, 'Helvetica Neue', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, 'SF Mono', SFMono-Regular, 'Cascadia Mono', Consolas, 'Liberation Mono', Menlo, monospace"

PINK, PINK_L = "#EC4899", "#F472B6"
INDIGO, INDIGO_L = "#6366F1", "#818CF8"
AMBER, AMBER_L = "#F59E0B", "#FBBF24"
EMERALD, EMERALD_L = "#10B981", "#34D399"
SKY, VIOLET = "#38BDF8", "#8B5CF6"

# ---------------------------------------------------------------- content

# "Currently working on" cards, top to bottom. The link text shows the live site (its host
# when the address is long) or github.com; set `shown` to replace it.
NOW = [
    dict(
        slug="brick-kiln-india", repo=f"{USER}/brick-kiln-india", shot="brick-kiln-india",
        title="Brick Kiln Finder — kilns from space",
        desc="Finds, outlines and counts brick kilns in Sentinel-2 satellite images with YOLO "
             "and SAM: 0.78 mAP50 on India's test tiles and 22,372 predicted kilns in Uttar Pradesh.",
        tags=["PyTorch", "YOLO11 OBB", "SAM"],
        live="https://hira04irshad.github.io/brick-kiln-india/map.html",
        shown="hira04irshad.github.io/brick-kiln-india/map.html", status="IN PROGRESS",
    ),
    dict(
        slug="project-master", repo=f"{USER}/project-master", shot="project-master",
        title="Project Blueprint — from idea to poster",
        desc="A Claude Code skill that takes you from a raw project idea to a project you can "
             "explain: 8 planning docs, a task list, a build log and an honest poster.",
        tags=["Claude Code skill", "Node.js", "JavaScript"],
        live="https://hira04irshad.github.io/project-master/", status="IN PROGRESS",
    ),
    dict(
        slug="stale-context", repo=f"{USER}/stale-context", shot="stale-context",
        title="stale-context — fresh files for AI agents",
        desc="A Claude Code add-on that notices when files change after the agent read them, "
             "sends just what changed, and keeps a plan tree of every approach tried.",
        tags=["Node.js", "Claude Code", "No dependencies"],
        live=None, status="IN PROGRESS",
    ),
    dict(
        slug="role-divided", repo=f"{USER}/role-divided", shot="role-divided",
        title="Role Divided — one AI, many roles",
        desc="A browser extension for claude.ai, ChatGPT and Gemini: pick your role, such as "
             "study or a side project, and a short note tells the AI what that role needs.",
        tags=["Chrome extension", "Manifest V3", "JavaScript"],
        live=None, status="IN PROGRESS",
    ),
    dict(
        slug="saranda", repo="saranda-webad/saranda_website_project", shot="saranda",
        title="Saranda House website — IIT Madras BS",
        desc="The official house website used by students across the IIT Madras BS programme. "
             "I build pages and reusable components with the Saranda WebOps team.",
        tags=["Next.js", "React", "Tailwind CSS", "Sanity CMS"],
        live="https://saranda.iitmbs.org", status="CONTRIBUTING",
    ),
]

# "My Top Open Source Projects" pin cards. A description here replaces the repo's own.
PINS = [
    (f"{USER}/ShoppingPro", None),
    (f"{USER}/smartsearch-pdf", None),
    (f"{USER}/studyduel", None),
    (f"{USER}/vehicle-parking-app", None),
    (f"{USER}/Student-behaviour-xai-model", None),
    (f"{USER}/solar-forecasting-india", None),
    (f"{USER}/campus-city", None),
    (f"{USER}/build-an-agent", None),
    (f"{USER}/gate-dsa-tracker", "Personal GATE CS + DSA prep dashboard: syllabus progress, streaks, "
                                 "a consistency heatmap and daily plans."),
    (f"{USER}/interactive-canvas-app", None),
]

# "Top Projects I've Contributed To" pin cards.
CONTRIB = [
    ("saranda-webad/saranda_website_project", None),
    # The repo has no GitHub description; this one comes from its README
    ("arshanalikhan/reunite",
     "CodeQuest 2026 hackathon: AI family reunification for flood relief camps, "
     "with cross-camp face matching."),
    ("Ishika-codeit/student-dropout-marks-prediction-model",
     "Three ML models on MOOC survey data: dropout risk (XGBoost), marks range "
     "(Random Forest) and a study-effort recommender."),
]

LANG_COLORS = {
    "Python": "#3572A5", "JavaScript": "#F1E05A", "TypeScript": "#3178C6", "HTML": "#E34C26",
    "CSS": "#563D7C", "Jupyter Notebook": "#DA5B0B", "Java": "#B07219", "C++": "#F34B7D",
    "C": "#555555", "Shell": "#89E051", "Vue": "#41B883", "Dart": "#00B4AB",
}

# Screenshot thumbnails for the "currently working on" cards: name -> (png, crop box or None).
# `--thumbs DIR` re-cuts only the ones whose PNG is in DIR.
SHOT_W, SHOT_H = 288, 140
SHOTS = {
    "brick-kiln-india": ("kiln-map.png", (150, 40, 1250, 575)),
    "project-master": ("blueprint-live.png", None),
    "stale-context": ("stale-explainer.png", (100, 0, 1340, 603)),
    "role-divided": ("role-divided.png", (270, 30, 1170, 467)),
    "saranda": ("saranda.png", None),
}

# ---------------------------------------------------------------- helpers


def esc(s):
    return html.escape(str(s), quote=True)


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    old = path.read_text(encoding="utf-8") if path.exists() else None
    if old != content:
        path.write_text(content, encoding="utf-8", newline="\n")
        print(f"  wrote {path.relative_to(ROOT)}")


def api(path):
    req = urllib.request.Request(f"https://api.github.com{path}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "profile-readme-builder")
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def wrap(s, width, lines):
    out = textwrap.wrap(s, width)
    if len(out) > lines:
        out = out[:lines]
        out[-1] = out[-1][: width - 1].rstrip(" ,.;:+&-") + "…"
    return out


def style(extra=""):
    return (f"<style>.s{{font-family:{SANS}}}.m{{font-family:{MONO}}}{extra}</style>")


# ---------------------------------------------------------------- landing hero


def build_hero():
    W, H = 1000, 360
    cx, cy = 776, 198
    # x, y, label, colour, label above (-1) or below (+1)
    nodes = [
        (776, 114, "GATE CS 2026", AMBER_L, -1),
        (668, 144, "IIT MADRAS", INDIGO_L, -1),
        (884, 144, "IIT ROORKEE", EMERALD_L, -1),
        (656, 224, "MJPRU", SKY, 1),
        (896, 224, "U-TOKYO GCI", PINK_L, 1),
        (716, 274, "KAGGLE", SKY, 1),
        (836, 274, "WiDS MENTOR", AMBER_L, 1),
    ]
    cross = [(1, 3), (2, 4), (5, 6), (0, 1), (0, 2)]

    net = []
    for a, b in cross:
        (x1, y1, *_), (x2, y2, *_) = nodes[a], nodes[b]
        net.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#94A3B8" '
                   f'stroke-opacity=".16" stroke-dasharray="3 5"/>')
    for i, (x, y, label, col, side) in enumerate(nodes):
        dur = 2.4 + i * 0.37
        net.append(f'<line x1="{cx}" y1="{cy}" x2="{x}" y2="{y}" stroke="#94A3B8" stroke-opacity=".28"/>')
        net.append(
            f'<line x1="{cx}" y1="{cy}" x2="{x}" y2="{y}" stroke="{col}" stroke-width="2" '
            f'stroke-linecap="round" pathLength="100" stroke-dasharray="9 91">'
            f'<animate attributeName="stroke-dashoffset" values="100;0" dur="{dur:.2f}s" '
            f'repeatCount="indefinite"/></line>')
    for i, (x, y, label, col, side) in enumerate(nodes):
        ly = y - 15 if side < 0 else y + 23
        net.append(
            f'<circle cx="{x}" cy="{y}" r="12" fill="{col}" fill-opacity=".14"/>'
            f'<circle cx="{x}" cy="{y}" r="5" fill="none" stroke="{col}" stroke-width="1.5">'
            f'<animate attributeName="r" values="5;15" dur="3s" begin="{i * 0.43:.2f}s" repeatCount="indefinite"/>'
            f'<animate attributeName="stroke-opacity" values=".9;0" dur="3s" begin="{i * 0.43:.2f}s" repeatCount="indefinite"/>'
            f'</circle>'
            f'<circle cx="{x}" cy="{y}" r="5" fill="{col}"/>'
            f'<text x="{x}" y="{ly}" class="m lbl" text-anchor="middle">{esc(label)}</text>')

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-labelledby="t">
<title id="t">Hey, I’m Hira. Full-stack developer and ML explorer: AI/ML, full-stack and data science. Open to SDE and ML roles, class of 2027.</title>
<defs>
{style(".lbl{font-size:10px;font-weight:700;letter-spacing:1.2px;fill:#CBD5E1}")}
<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0B0F19"/><stop offset="1" stop-color="#111726"/></linearGradient>
<radialGradient id="g1" cx="0.88" cy="1.05" r="0.6"><stop offset="0" stop-color="{PINK}" stop-opacity=".30"/><stop offset="1" stop-color="{PINK}" stop-opacity="0"/></radialGradient>
<radialGradient id="g2" cx="0.02" cy="-0.05" r="0.55"><stop offset="0" stop-color="{INDIGO}" stop-opacity=".30"/><stop offset="1" stop-color="{INDIGO}" stop-opacity="0"/></radialGradient>
<radialGradient id="core" cx="0.35" cy="0.3" r="0.8"><stop offset="0" stop-color="{PINK_L}"/><stop offset="1" stop-color="{INDIGO}"/></radialGradient>
<linearGradient id="rule" x1="0" x2="1"><stop offset="0" stop-color="{PINK}"/><stop offset=".5" stop-color="{INDIGO_L}"/><stop offset="1" stop-color="{INDIGO_L}" stop-opacity="0"/></linearGradient>
<pattern id="dots" width="22" height="22" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r="1" fill="#FFFFFF" fill-opacity=".06"/></pattern>
<clipPath id="card"><rect width="{W}" height="{H}" rx="18"/></clipPath>
<clipPath id="typing"><rect x="40" y="160" height="34" width="0"><animate attributeName="width" from="0" to="470" begin="0.5s" dur="2.4s" fill="freeze"/></rect></clipPath>
</defs>
<g clip-path="url(#card)">
<rect width="{W}" height="{H}" fill="url(#bg)"/>
<rect width="{W}" height="{H}" fill="url(#dots)"/>
<rect width="{W}" height="{H}" fill="url(#g1)"><animate attributeName="opacity" values="1;.65;1" dur="9s" repeatCount="indefinite"/></rect>
<rect width="{W}" height="{H}" fill="url(#g2)"/>
</g>
<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="17.5" fill="none" stroke="#FFFFFF" stroke-opacity=".09"/>

<!-- status pill -->
<rect x="48" y="40" width="330" height="28" rx="14" fill="#FFFFFF" fill-opacity=".05" stroke="#FFFFFF" stroke-opacity=".14"/>
<circle cx="66" cy="54" r="4" fill="none" stroke="{EMERALD_L}" stroke-width="1.5"><animate attributeName="r" values="4;10" dur="2s" repeatCount="indefinite"/><animate attributeName="stroke-opacity" values=".9;0" dur="2s" repeatCount="indefinite"/></circle>
<circle cx="66" cy="54" r="4" fill="{EMERALD_L}"/>
<text x="80" y="58.5" class="m" font-size="12" fill="#CBD5E1">open to SDE / ML roles · class of 2027</text>

<!-- name -->
<text x="46" y="140" class="s" font-size="64" font-weight="800" letter-spacing="-1.5" fill="#F8FAFC">Hey, I’m Hira<tspan fill="{PINK}">.</tspan></text>

<!-- command line, typed once -->
<g clip-path="url(#typing)">
<text x="48" y="184" class="m" font-size="17" fill="#CBD5E1"><tspan fill="{EMERALD_L}" font-weight="700">~&gt;</tspan> turning messy data into useful tools<tspan fill="{PINK_L}"> ▍<animate attributeName="fill-opacity" values="1;1;0;0" keyTimes="0;.5;.5;1" dur="1.1s" repeatCount="indefinite"/></tspan></text>
</g>

<rect x="48" y="206" width="492" height="1.5" fill="url(#rule)"/>
<text x="48" y="234" class="s" font-size="13" font-weight="800" letter-spacing="2.6" fill="#E2E8F0">AI / ML  ×  FULL-STACK  ×  DATA SCIENCE</text>

<!-- operating principle -->
<rect x="48" y="252" width="512" height="64" rx="10" fill="#FFFFFF" fill-opacity=".04" stroke="#FFFFFF" stroke-opacity=".13"/>
<text x="66" y="275" class="m" font-size="10" font-weight="700" letter-spacing="2" fill="{PINK_L}">OPERATING PRINCIPLE</text>
<text x="66" y="300" class="s" font-size="14.5" font-weight="600" fill="#F1F5F9">Turn messy problems into clean tools people actually use.</text>
<text x="540" y="301" class="s" font-size="18" font-weight="700" fill="{PINK_L}" text-anchor="end">→</text>

<!-- network window -->
<rect x="600" y="40" width="352" height="276" rx="12" fill="#0A0E17" fill-opacity=".82" stroke="#FFFFFF" stroke-opacity=".12"/>
<circle cx="620" cy="60" r="5" fill="#FF5F57"/><circle cx="636" cy="60" r="5" fill="#FEBC2E"/><circle cx="652" cy="60" r="5" fill="#28C840"/>
<text x="936" y="64" class="m" font-size="11" fill="#64748B" text-anchor="end">~/hira/network</text>
<rect x="601" y="79" width="350" height="1" fill="#FFFFFF" fill-opacity=".08"/>
{"".join(net)}
<circle cx="{cx}" cy="{cy}" r="34" fill="none" stroke="#FFFFFF" stroke-opacity=".22" stroke-dasharray="2 6"><animateTransform attributeName="transform" type="rotate" from="0 {cx} {cy}" to="360 {cx} {cy}" dur="30s" repeatCount="indefinite"/></circle>
<circle cx="{cx}" cy="{cy}" r="22" fill="url(#core)"/>
<text x="{cx}" y="{cy + 4}" class="m" font-size="11" font-weight="800" letter-spacing="1" fill="#FFFFFF" text-anchor="middle">HIRA</text>

<text x="48" y="344" class="m" font-size="11" fill="#64748B">next.js · python · pytorch · flask · firebase</text>
<text x="952" y="344" class="m" font-size="11" fill="#64748B" text-anchor="end">github.com/{USER}</text>
</svg>
'''
    write(ASSETS / "hero.svg", svg)


# ---------------------------------------------------------------- "currently working on" cards

THEMES = {
    "dark": dict(
        stops=[("0", "#2E1065"), (".5", "#1E1B4B"), ("1", "#0F3B3A")],
        border=("#FFFFFF", ".10"), title="#F8FAFC", desc="#CBD5E1", path="#A5B4FC",
        chip_fill=("#FFFFFF", ".08"), chip_stroke=("#FFFFFF", ".16"), chip_text="#E2E8F0",
        domain="#94A3B8", bar="#0B1020", bar_text="#64748B",
    ),
    "light": dict(
        stops=[("0", "#FDF2F8"), (".5", "#EEF2FF"), ("1", "#ECFEFF")],
        border=("#0F172A", ".10"), title="#0F172A", desc="#334155", path="#6366F1",
        chip_fill=("#FFFFFF", ".85"), chip_stroke=("#0F172A", ".12"), chip_text="#334155",
        domain="#64748B", bar="#E2E8F0", bar_text="#64748B",
    ),
}

STATUS_COLORS = {"IN PROGRESS": AMBER, "LIVE": EMERALD, "CONTRIBUTING": INDIGO_L}


def build_now_card(card, theme_name):
    t = THEMES[theme_name]
    W, H = 1000, 200
    ix, iy = 680, 20  # screenshot frame
    shot = (ASSETS / "shots" / f"{card['shot']}.jpg").read_bytes()
    b64 = base64.b64encode(shot).decode()
    owner, name = card["repo"].split("/")
    domain = re.sub(r"^https?://|/$", "", card["live"] or f"github.com/{card['repo']}")
    host = domain.split("/")[0]
    shown = card.get("shown") or (domain if card["live"] and len(domain) <= 38 else host)
    # The address in the screenshot's browser bar: the whole link text, or its path if that is too long
    bar_text = shown if len(shown) <= 40 else "…/" + shown.split("/", 1)[1]
    link_left = 648 - (len(shown) + 2) * 7.3  # where the right-aligned link text starts
    status = card["status"]
    scol = STATUS_COLORS[status]

    chips, x = [], 36
    for tag in card["tags"]:
        w = round(len(tag) * 6.7 + 20)
        if x + w > link_left - 16:  # leave out tags that would run into the link text
            print(f"  note: tag '{tag}' left off the {card['slug']} card, no room")
            break
        chips.append(
            f'<rect x="{x}" y="152" width="{w}" height="24" rx="12" fill="{t["chip_fill"][0]}" '
            f'fill-opacity="{t["chip_fill"][1]}" stroke="{t["chip_stroke"][0]}" stroke-opacity="{t["chip_stroke"][1]}"/>'
            f'<text x="{x + w / 2:.1f}" y="168" class="m" font-size="11" fill="{t["chip_text"]}" '
            f'text-anchor="middle">{esc(tag)}</text>')
        x += w + 8

    desc = "".join(
        f'<text x="36" y="{114 + i * 21}" class="s" font-size="14" fill="{t["desc"]}">{esc(line)}</text>'
        for i, line in enumerate(wrap(card["desc"], 84, 2)))
    status_w = round(len(status) * 7.2 + 32)

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-labelledby="t">
<title id="t">{esc(card["title"])}. {esc(card["desc"])}</title>
<defs>
{style()}
<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">{"".join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in t["stops"])}</linearGradient>
<clipPath id="card"><rect width="{W}" height="{H}" rx="14"/></clipPath>
<clipPath id="shot"><rect x="{ix}" y="{iy}" width="{SHOT_W}" height="{SHOT_H + 20}" rx="10"/></clipPath>
</defs>
<g clip-path="url(#card)"><rect width="{W}" height="{H}" fill="url(#bg)"/></g>
<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="13.5" fill="none" stroke="{t["border"][0]}" stroke-opacity="{t["border"][1]}"/>

<text x="36" y="46" class="m" font-size="13" fill="{t["path"]}">{esc(owner)} / <tspan font-weight="700">{esc(name)}</tspan></text>
<rect x="{648 - status_w}" y="30" width="{status_w}" height="22" rx="11" fill="{scol}" fill-opacity=".14" stroke="{scol}" stroke-opacity=".45"/>
<circle cx="{648 - status_w + 13}" cy="41" r="3.5" fill="{scol}"><animate attributeName="fill-opacity" values="1;.25;1" dur="2s" repeatCount="indefinite"/></circle>
<text x="{648 - status_w + 22}" y="45" class="m" font-size="10.5" font-weight="700" letter-spacing="1" fill="{scol}">{status}</text>

<text x="36" y="84" class="s" font-size="24" font-weight="700" fill="{t["title"]}">{esc(card["title"])}</text>
{desc}
{"".join(chips)}
<text x="648" y="169" class="m" font-size="12" fill="{t["domain"]}" text-anchor="end">↗ {esc(shown)}</text>

<g clip-path="url(#shot)">
<rect x="{ix}" y="{iy}" width="{SHOT_W}" height="{SHOT_H + 20}" fill="{t["bar"]}"/>
<image x="{ix}" y="{iy + 20}" width="{SHOT_W}" height="{SHOT_H}" preserveAspectRatio="xMidYMin slice" href="data:image/jpeg;base64,{b64}" xlink:href="data:image/jpeg;base64,{b64}"/>
<circle cx="{ix + 12}" cy="{iy + 10}" r="3.5" fill="#FF5F57"/><circle cx="{ix + 24}" cy="{iy + 10}" r="3.5" fill="#FEBC2E"/><circle cx="{ix + 36}" cy="{iy + 10}" r="3.5" fill="#28C840"/>
<text x="{ix + SHOT_W - 10}" y="{iy + 14}" class="m" font-size="9.5" fill="{t["bar_text"]}" text-anchor="end">{esc(bar_text)}</text>
</g>
<rect x="{ix + .5}" y="{iy + .5}" width="{SHOT_W - 1}" height="{SHOT_H + 19}" rx="9.5" fill="none" stroke="{t["border"][0]}" stroke-opacity="{t["border"][1]}"/>
</svg>
'''
    write(ASSETS / "now" / f"{card['slug']}.svg", svg)


def build_now_cards():
    for i, card in enumerate(NOW):
        if not (ASSETS / "shots" / f"{card['shot']}.jpg").exists():
            print(f"  WARNING: assets/shots/{card['shot']}.jpg is missing, so the {card['slug']} card was not rebuilt")
            continue
        build_now_card(card, "dark" if i % 2 == 0 else "light")


# ---------------------------------------------------------------- pin cards (live data)

ICON_REPO = ('<path d="M3.5 1.5h9v10h-9a1.5 1.5 0 0 0-1.5 1.5V3a1.5 1.5 0 0 1 1.5-1.5Z M2 13a1.5 1.5 0 0 0 1.5 1.5h9v-3" '
             'fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/>')
ICON_STAR = ('<path d="M8 1.2 10 5.4l4.6.6-3.3 3.2.8 4.6L8 11.6 3.9 13.8l.8-4.6L1.4 6l4.6-.6Z" fill="none" '
             'stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/>')
ICON_FORK = ('<g fill="none" stroke="currentColor" stroke-width="1.4"><circle cx="4" cy="3" r="1.7"/><circle cx="12" cy="3" r="1.7"/>'
             '<circle cx="8" cy="13" r="1.7"/><path d="M4 4.7v.8c0 1.4.8 2.2 2.2 2.2h3.6c1.4 0 2.2-.8 2.2-2.2v-.8M8 7.7v3.6"/></g>')


def pin_svg(full_name, info, desc_override):
    W, H = 400, 124
    owner, name = full_name.split("/")
    desc = desc_override or info.get("description") or "No description yet."
    lang = info.get("language")
    stars, forks = info.get("stargazers_count", 0), info.get("forks_count", 0)
    title = name if owner == USER else f"{owner}/{name}"
    if len(title) > 40:
        title = name if len(name) <= 40 else name[:39] + "…"
    lines = "".join(
        f'<text x="20" y="{58 + i * 18}" class="s" font-size="12.5" fill="#C9D1D9">{esc(l)}</text>'
        for i, l in enumerate(wrap(desc, 60, 2)))

    row, x = [], 20
    if lang:
        col = LANG_COLORS.get(lang, "#8B949E")
        row.append(f'<circle cx="{x + 6}" cy="102" r="6" fill="{col}"/>'
                   f'<text x="{x + 17}" y="106.5" class="s" font-size="12" fill="#C9D1D9">{esc(lang)}</text>')
        x += 17 + round(len(lang) * 6.8) + 18
    row.append(f'<g transform="translate({x} 94)" color="{AMBER_L}">{ICON_STAR}</g>'
               f'<text x="{x + 21}" y="106.5" class="s" font-size="12" fill="#C9D1D9">{stars}</text>')
    x += 21 + len(str(stars)) * 7 + 18
    row.append(f'<g transform="translate({x} 94)" color="{AMBER_L}">{ICON_FORK}</g>'
               f'<text x="{x + 21}" y="106.5" class="s" font-size="12" fill="#C9D1D9">{forks}</text>')

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-labelledby="t">
<title id="t">{esc(full_name)}: {esc(desc)}</title>
<defs>{style()}</defs>
<rect width="{W}" height="{H}" rx="8" fill="#161B22"/>
<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="7.5" fill="none" stroke="#FFFFFF" stroke-opacity=".06"/>
<g transform="translate(18 18)" color="#8B949E">{ICON_REPO}</g>
<text x="42" y="31" class="s" font-size="15" font-weight="600" fill="{PINK_L}">{esc(title)}</text>
{lines}
{"".join(row)}
</svg>
'''


def build_pins():
    ok = 0
    for full_name, desc in PINS + CONTRIB:
        try:
            info = api(f"/repos/{full_name}")
        except (urllib.error.URLError, TimeoutError) as err:
            print(f"  skip pin {full_name}: {err}")
            continue
        name = full_name.split("/")[1].lower()
        write(ASSETS / "pins" / f"{name}.svg", pin_svg(full_name, info, desc))
        ok += 1
    print(f"  {ok} pin cards")


# ---------------------------------------------------------------- recent activity (live data)

START, END = "<!--START_SECTION:activity-->", "<!--END_SECTION:activity-->"


def build_activity(limit=5):
    events = api(f"/users/{USER}/events/public?per_page=100")
    out, pushed = [], set()
    for e in events:
        repo = e["repo"]["name"]
        if repo.lower() == f"{USER}/{USER}".lower():
            continue
        kind, p = e["type"], e.get("payload") or {}
        link = f"[{repo}](https://github.com/{repo})"
        line = None
        if kind == "PushEvent":
            if repo in pushed:
                continue
            pushed.add(repo)
            n = p.get("size")
            line = f"⬆️ Pushed {n} commit{'s' if n != 1 else ''} to {link}" if n else f"⬆️ Pushed to {link}"
        elif kind == "CreateEvent" and p.get("ref_type") == "repository":
            line = f"🆕 Created repository {link}"
        elif kind == "PullRequestEvent":
            pr = p.get("pull_request") or {}
            num = p.get("number") or pr.get("number")
            ref = f"[#{num}](https://github.com/{repo}/pull/{num})"
            if p.get("action") == "opened":
                line = f"💪 Opened PR {ref} in {link}"
            elif p.get("action") == "closed" and pr.get("merged"):
                line = f"🎉 Merged PR {ref} in {link}"
            elif p.get("action") == "closed":
                line = f"❌ Closed PR {ref} in {link}"
        elif kind == "IssuesEvent" and p.get("action") in ("opened", "closed"):
            num = (p.get("issue") or {}).get("number")
            ref = f"[#{num}](https://github.com/{repo}/issues/{num})"
            line = f"❗ {p['action'].capitalize()} issue {ref} in {link}"
        elif kind == "IssueCommentEvent":
            num = (p.get("issue") or {}).get("number")
            line = f"🗣 Commented on [#{num}](https://github.com/{repo}/issues/{num}) in {link}"
        elif kind == "ReleaseEvent":
            tag = (p.get("release") or {}).get("tag_name", "a release")
            line = f"🚀 Released {esc(tag)} in {link}"
        elif kind == "ForkEvent":
            line = f"🍴 Forked {link}"
        elif kind == "WatchEvent":
            line = f"⭐ Starred {link}"
        if line:
            out.append(line)
        if len(out) >= limit:
            break

    body = "\n".join(f"{i}. {l}" for i, l in enumerate(out, 1)) or "No public activity yet."
    text = README.read_text(encoding="utf-8")
    new = re.sub(re.escape(START) + r".*?" + re.escape(END),
                 lambda _: f"{START}\n\n{body}\n\n{END}", text, flags=re.S)
    write(README, new)
    print(f"  {len(out)} activity lines")


# ---------------------------------------------------------------- badge board


def sticker_shape(kind):
    if kind == "hex":
        return '<path d="M0-56 48.5-28v56L0 56-48.5 28v-56Z"/>'
    if kind == "circle":
        return '<circle r="52"/>'
    if kind == "square":
        return '<rect x="-48" y="-48" width="96" height="96" rx="22"/>'
    return '<path d="M0-56 47-38V4c0 27-20 43-47 53C-27 47-47 31-47 4v-42Z"/>'  # shield


STICKERS = [
    # shape, gradient from, to, text colour, top, big, bottom, big font size
    ("hex", "#FDE68A", "#F97316", "#1F2937", "GATE · 2026", "CS·IT", "QUALIFIED", 22),
    ("circle", INDIGO, SKY, "#FFFFFF", "GCI WORLD", "2026", "U-TOKYO", 26),
    ("square", PINK, VIOLET, "#FFFFFF", "WiDS", "MENTOR", "AGENTIC AI", 16.5),
    ("circle", "#1D4ED8", VIOLET, "#FFFFFF", "GOOGLE", "GEMINI", "CERTIFIED", 18),
    ("shield", "#0EA5E9", EMERALD, "#FFFFFF", "GOOGLE CLOUD", "SILVER", "LEAGUE", 19),
    ("hex", "#7DD3FC", "#0369A1", "#FFFFFF", "KAGGLE", "PYTHON", "CODER", 17.5),
    ("square", EMERALD, "#0F766E", "#FFFFFF", "IIT ROORKEE", "INTERN", "AI/ML · WEB", 19),
    ("circle", "#F43F5E", AMBER, "#FFFFFF", "IITM BS", "WEBOPS", "SARANDA", 19),
]


def build_badges():
    W, H = 1000, 250
    tilts = [-7, 5, -4, 7, -6, 4, -7, 6]
    parts, defs = [], []
    for i, (kind, c1, c2, fg, top, big, bottom, size) in enumerate(STICKERS):
        x = round(70 + i * (W - 140) / 7)
        y = 116 if i % 2 == 0 else 136
        defs.append(f'<linearGradient id="s{i}" x1="0" y1="0" x2="1" y2="1">'
                    f'<stop offset="0" stop-color="{c1}"/><stop offset="1" stop-color="{c2}"/></linearGradient>')
        shape = sticker_shape(kind)
        big_y = 8 if kind != "shield" else 6
        extra = ""
        if big == "GEMINI":  # four-point sparkle above the word
            extra = f'<path d="M0-38c1.6 7 4 9.4 11 11-7 1.6-9.4 4-11 11-1.6-7-4-9.4-11-11 7-1.6 9.4-4 11-11Z" fill="{fg}"/>'
            big_y = 14
        parts.append(f'''<g transform="translate({x} {y}) rotate({tilts[i]})"><g>
<animateTransform attributeName="transform" type="translate" values="0 0;0 -5;0 0" dur="{4 + i * 0.35:.2f}s" repeatCount="indefinite"/>
<g filter="url(#shadow)" fill="url(#s{i})" stroke="#F8FAFC" stroke-width="6" stroke-linejoin="round">{shape}</g>
<g transform="scale(.84)" fill="none" stroke="{fg}" stroke-opacity=".35" stroke-width="1.5">{shape}</g>
{extra}
<text y="{-18 if big != "GEMINI" else -14}" class="m" font-size="9" font-weight="800" letter-spacing="{0.7 if len(top) > 10 else 1.2}" fill="{fg}" text-anchor="middle">{esc(top) if big != "GEMINI" else ""}</text>
<text y="{big_y}" class="s" font-size="{size}" font-weight="900" fill="{fg}" text-anchor="middle">{esc(big)}</text>
<text y="{26 if big != "GEMINI" else 30}" class="m" font-size="8.5" font-weight="800" letter-spacing="1.1" fill="{fg}" fill-opacity=".9" text-anchor="middle">{esc(bottom)}</text>
</g></g>''')

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-labelledby="t">
<title id="t">Badges: GATE CS/IT 2026 qualified, GCI World 2026 University of Tokyo, WiDS mentor, Google Gemini certified student, Google Cloud Silver League, Kaggle Python Coder, IIT Roorkee AI/ML intern, IIT Madras BS WebOps.</title>
<defs>
{style()}
<pattern id="dots" width="20" height="20" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r="1" fill="#FFFFFF" fill-opacity=".07"/></pattern>
<filter id="shadow" x="-30%" y="-30%" width="160%" height="160%"><feDropShadow dx="0" dy="5" stdDeviation="5" flood-color="#000000" flood-opacity=".5"/></filter>
{"".join(defs)}
</defs>
<rect width="{W}" height="{H}" rx="16" fill="#0D1117"/>
<rect width="{W}" height="{H}" rx="16" fill="url(#dots)"/>
<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="15.5" fill="none" stroke="#FFFFFF" stroke-opacity=".08"/>
{"".join(parts)}
</svg>
'''
    write(ASSETS / "badges.svg", svg)


# ---------------------------------------------------------------- footer


def build_footer():
    W, H = 1000, 70
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="Thanks for stopping by">
<defs>
{style()}
<linearGradient id="line" x1="0" x2="1"><stop offset="0" stop-color="{PINK}" stop-opacity="0"/><stop offset=".3" stop-color="{PINK}"/><stop offset=".6" stop-color="{INDIGO_L}"/><stop offset="1" stop-color="{EMERALD}" stop-opacity="0"/></linearGradient>
</defs>
<rect x="0" y="18" width="{W}" height="2" fill="url(#line)"/>
<circle cx="0" cy="19" r="3" fill="{PINK_L}"><animate attributeName="cx" values="60;940;60" dur="12s" repeatCount="indefinite"/></circle>
<text x="{W / 2}" y="52" class="m" font-size="13" fill="#8B949E" text-anchor="middle"><tspan fill="{EMERALD}">~/hira $</tspan> echo "thanks for stopping by"</text>
</svg>
'''
    write(ASSETS / "footer.svg", svg)


# ---------------------------------------------------------------- thumbnails


def make_thumbs(src_dir):
    from PIL import Image  # only needed for this step

    for name, (png, box) in SHOTS.items():
        if not (Path(src_dir) / png).exists():
            print(f"  kept assets/shots/{name}.jpg ({png} not in {src_dir})")
            continue
        im = Image.open(Path(src_dir) / png).convert("RGB")
        if box is None:
            box = (0, 0, im.width, min(im.height, round(im.width * SHOT_H / SHOT_W)))
        im = im.crop(box).resize((SHOT_W * 2, SHOT_H * 2), Image.LANCZOS)
        out = ASSETS / "shots" / f"{name}.jpg"
        out.parent.mkdir(parents=True, exist_ok=True)
        im.save(out, quality=82, optimize=True)
        print(f"  wrote {out.relative_to(ROOT)} ({out.stat().st_size // 1024} KB)")


def remove_unlisted():
    """Delete generated cards and thumbnails that the lists above no longer name."""
    keep = {
        "now": {f"{c['slug']}.svg" for c in NOW},
        "pins": {f"{r.split('/')[1].lower()}.svg" for r, _ in PINS + CONTRIB},
        "shots": {f"{c['shot']}.jpg" for c in NOW},
    }
    for folder, names in keep.items():
        for f in sorted((ASSETS / folder).glob("*.svg" if folder != "shots" else "*.jpg")):
            if f.name not in names:
                f.unlink()
                print(f"  removed {f.relative_to(ROOT)}")


def main():
    if "--thumbs" in sys.argv:
        make_thumbs(sys.argv[sys.argv.index("--thumbs") + 1])
    print("static cards")
    build_hero()
    build_now_cards()
    build_badges()
    build_footer()
    print("live cards")
    build_pins()
    remove_unlisted()
    try:
        build_activity()
    except (urllib.error.URLError, TimeoutError, KeyError) as err:
        print(f"  activity skipped: {err}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Generate Living Scene SVG cards for a GitHub profile README.

Produces three SVGs in ./assets/:
  1. living-scene.svg   - Live Cape Town weather sky + weekly contribution garden
  2. garden-beds.svg    - Top repository languages styled as garden beds
  3. growing-season.svg - 26-week contribution heatmap + streak metrics

Uses only the Python standard library so GitHub Actions needs zero pip installs.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import math
import os
import random
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# Default profile configuration for owsspaceship (University of Cape Town)
DEFAULT_USERNAME = "owsspaceship"
DEFAULT_LOCATION_LABEL = "CAPE TOWN, SOUTH AFRICA"
DEFAULT_LAT = -33.9249
DEFAULT_LON = 18.4241
DEFAULT_TZ = "Africa/Johannesburg"

LANGUAGE_COLORS: dict[str, str] = {
    "Python": "#3572A5",
    "Jupyter Notebook": "#DA5B0B",
    "R": "#198CE7",
    "C++": "#F34B7D",
    "C": "#555555",
    "Julia": "#A270BA",
    "MATLAB": "#E16737",
    "TeX": "#3D6117",
    "SQL": "#E38C00",
    "TypeScript": "#3178C6",
    "JavaScript": "#F1E05A",
    "Rust": "#DEA584",
    "Shell": "#89E051",
    "HTML": "#E34C26",
    "CSS": "#563D7C",
}


def fetch_json(url: str, headers: dict[str, str] | None = None, body: dict | None = None) -> Any:
    """Perform an HTTP GET or POST request and parse JSON response."""
    req_headers = {"User-Agent": "living-scene-profile-generator"}
    if headers:
        req_headers.update(headers)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    if data is not None:
        req_headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=req_headers)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def map_wmo_weather(code: int) -> tuple[str, str]:
    """Map WMO weather code to (label, category)."""
    if code == 0:
        return "CLEAR", "clear"
    if code in (1, 2):
        return "PARTLY CLOUDY", "partly_cloudy"
    if code == 3:
        return "OVERCAST", "cloudy"
    if code in (45, 48):
        return "MISTY", "cloudy"
    if code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82):
        return "RAIN", "rain"
    if code in (71, 73, 75, 77, 85, 86):
        return "SNOW", "cloudy"
    if code in (95, 96, 99):
        return "STORM", "storm"
    return "CLEAR", "clear"


def get_tz(tz_name: str, fallback_offset_hours: int = 2) -> dt.tzinfo:
    """Return ZoneInfo for tz_name, falling back to a fixed UTC offset on Windows without tzdata."""
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return dt.timezone(dt.timedelta(hours=fallback_offset_hours))


def fetch_weather(lat: float, lon: float, tz_name: str) -> dict[str, Any]:
    """Fetch live weather and sunrise/sunset from Open-Meteo (no API key needed)."""
    now_local = dt.datetime.now(get_tz(tz_name))
    url = (
        f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
        "&current=temperature_2m,weather_code,is_day"
        "&daily=sunrise,sunset"
        f"&timezone={urllib.parse.quote(tz_name)}"
        "&forecast_days=1"
    )
    try:
        payload = fetch_json(url)
        current = payload.get("current", {})
        daily = payload.get("daily", {})
        temp_c = round(float(current.get("temperature_2m", 18)))
        code = int(current.get("weather_code", 0))
        is_day = bool(current.get("is_day", 1))
        label, category = map_wmo_weather(code)

        sunrise_hour = 6.0
        sunset_hour = 19.0
        if daily.get("sunrise") and daily.get("sunset"):
            sr = dt.datetime.fromisoformat(daily["sunrise"][0])
            ss = dt.datetime.fromisoformat(daily["sunset"][0])
            sunrise_hour = sr.hour + sr.minute / 60.0
            sunset_hour = ss.hour + ss.minute / 60.0

        return {
            "temp_c": temp_c,
            "label": label,
            "category": category,
            "is_day": is_day,
            "hour": now_local.hour + now_local.minute / 60.0,
            "time_str": now_local.strftime("%H:%M"),
            "sunrise_hour": sunrise_hour,
            "sunset_hour": sunset_hour,
        }
    except Exception:
        hour = now_local.hour + now_local.minute / 60.0
        return {
            "temp_c": 19,
            "label": "CLEAR",
            "category": "clear",
            "is_day": 6.5 <= hour <= 19.5,
            "hour": hour,
            "time_str": now_local.strftime("%H:%M"),
            "sunrise_hour": 6.0,
            "sunset_hour": 19.5,
        }


def compute_streaks(days: list[dict[str, Any]], today: dt.date) -> tuple[int, int]:
    """Compute (current_streak, longest_streak) from chronological contribution days."""
    ordered = sorted(days, key=lambda d: d["date"])
    longest = 0
    run = 0
    for day in ordered:
        if day["count"] > 0:
            run += 1
            if run > longest:
                longest = run
        else:
            run = 0

    by_date = {d["date"]: d["count"] for d in ordered}
    current = 0
    cursor = today
    # If today has 0 commits yet, allow streak ending yesterday
    if by_date.get(cursor.isoformat(), 0) == 0:
        cursor = cursor - dt.timedelta(days=1)
    while by_date.get(cursor.isoformat(), 0) > 0:
        current += 1
        cursor = cursor - dt.timedelta(days=1)
    return current, longest


def fetch_github_stats(username: str, token: str | None, tz_name: str) -> dict[str, Any]:
    """Fetch contributions and repository languages via GitHub GraphQL API."""
    if not token:
        raise RuntimeError("No GITHUB_TOKEN provided")

    today = dt.datetime.now(get_tz(tz_name)).date()
    from_date = (today - dt.timedelta(days=370)).isoformat() + "T00:00:00Z"
    to_date = today.isoformat() + "T23:59:59Z"

    query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
              }
            }
          }
        }
        repositories(
          first: 50
          ownerAffiliations: OWNER
          isFork: false
          orderBy: {field: PUSHED_AT, direction: DESC}
        ) {
          nodes {
            languages(first: 8, orderBy: {field: SIZE, direction: DESC}) {
              edges {
                size
                node {
                  name
                  color
                }
              }
            }
          }
        }
      }
    }
    """
    payload = fetch_json(
        "https://api.github.com/graphql",
        headers={"Authorization": f"Bearer {token}"},
        body={"query": query, "variables": {"login": username, "from": from_date, "to": to_date}},
    )
    if "errors" in payload and not payload.get("data", {}).get("user"):
        raise RuntimeError(f"GraphQL error: {payload['errors']}")

    user = payload["data"]["user"]
    if user is None:
        raise RuntimeError(f"GitHub user '{username}' not found")

    cal = user["contributionsCollection"]["contributionCalendar"]
    weeks = cal["weeks"]
    all_days = [
        {"date": d["date"], "count": int(d["contributionCount"])}
        for w in weeks
        for d in w["contributionDays"]
    ]
    weekly_totals = [sum(int(d["contributionCount"]) for d in w["contributionDays"]) for w in weeks]

    year_prefix = f"{today.year}-"
    year_total = sum(d["count"] for d in all_days if d["date"].startswith(year_prefix))
    if year_total == 0:
        year_total = int(cal["totalContributions"])

    current_streak, longest_streak = compute_streaks(all_days, today)

    # Aggregate language bytes across owned non-fork repositories
    lang_totals: dict[str, dict[str, Any]] = {}
    for repo in user["repositories"]["nodes"]:
        for edge in repo["languages"]["edges"]:
            name = edge["node"]["name"]
            color = edge["node"].get("color") or LANGUAGE_COLORS.get(name, "#64748B")
            size = int(edge["size"])
            if name not in lang_totals:
                lang_totals[name] = {"name": name, "color": color, "size": 0}
            lang_totals[name]["size"] += size

    total_bytes = sum(v["size"] for v in lang_totals.values())
    languages = []
    if total_bytes > 0:
        sorted_langs = sorted(lang_totals.values(), key=lambda x: x["size"], reverse=True)[:5]
        for item in sorted_langs:
            pct = max(1, round(item["size"] * 100 / total_bytes))
            languages.append({"name": item["name"], "color": item["color"], "pct": pct})

    return {
        "weeks": weeks,
        "weekly_totals": weekly_totals[-52:],
        "year_total": year_total,
        "current_streak": current_streak,
        "longest_streak": longest_streak,
        "languages": languages,
    }


def build_demo_stats(tz_name: str) -> dict[str, Any]:
    """Build deterministic realistic data for local preview or fallback."""
    rng = random.Random(42)
    today = dt.datetime.now(get_tz(tz_name)).date()
    start = today - dt.timedelta(days=52 * 7 - 1)
    # Align start to Sunday
    start = start - dt.timedelta(days=(start.weekday() + 1) % 7)

    weeks = []
    all_days = []
    cursor = start
    for w_idx in range(52):
        days = []
        base = 2 + int(3 * math.sin(w_idx / 4.0) + 3)
        for d_idx in range(7):
            active = rng.random() < (0.72 if d_idx < 6 else 0.55)
            count = rng.randint(1, base + 4) if active else 0
            if active and rng.random() < 0.08:
                count += rng.randint(6, 12)
            entry = {"date": cursor.isoformat(), "contributionCount": count}
            days.append(entry)
            all_days.append({"date": cursor.isoformat(), "count": count})
            cursor += dt.timedelta(days=1)
        weeks.append({"contributionDays": days})

    weekly_totals = [sum(d["contributionCount"] for d in w["contributionDays"]) for w in weeks]
    year_total = sum(d["count"] for d in all_days if d["date"].startswith(f"{today.year}-"))
    current_streak, longest_streak = compute_streaks(all_days, today)

    return {
        "weeks": weeks,
        "weekly_totals": weekly_totals,
        "year_total": year_total or sum(weekly_totals),
        "current_streak": current_streak or 6,
        "longest_streak": longest_streak or 26,
        "languages": [
            {"name": "Python", "color": "#3572A5", "pct": 54},
            {"name": "Jupyter Notebook", "color": "#DA5B0B", "pct": 21},
            {"name": "R", "color": "#198CE7", "pct": 12},
            {"name": "C++", "color": "#F34B7D", "pct": 8},
            {"name": "TeX", "color": "#3D6117", "pct": 5},
        ],
    }


def get_sky_palette(weather: dict[str, Any]) -> dict[str, Any]:
    """Determine sky colors and celestial mode from local time and weather."""
    hour = weather["hour"]
    sr = weather["sunrise_hour"]
    ss = weather["sunset_hour"]
    cat = weather["category"]

    is_twilight = (sr - 0.8 <= hour <= sr + 0.8) or (ss - 0.8 <= hour <= ss + 0.8)
    is_night = hour < sr - 0.8 or hour > ss + 0.8

    if cat in ("rain", "storm"):
        return {
            "mode": "rain" if cat == "rain" else "storm",
            "is_night": is_night,
            "sky_top": "#0b1320" if is_night else "#1e293b",
            "sky_bottom": "#1e293b" if is_night else "#475569",
            "hill_back": "#192434" if is_night else "#334155",
            "hill_front": "#121b28" if is_night else "#1e293b",
            "tree_color": "#5c3416" if is_night else "#2f4f2f",
            "ground_top": "#1c2611",
            "ground_bottom": "#121a0a",
            "window_glow": True,
        }

    if is_night:
        return {
            "mode": "night",
            "is_night": True,
            "sky_top": "#070e1a",
            "sky_bottom": "#18273e",
            "hill_back": "#23334c",
            "hill_front": "#192539",
            "tree_color": "#8c4a14",
            "ground_top": "#2b3711",
            "ground_bottom": "#1b2409",
            "window_glow": True,
        }

    if is_twilight:
        return {
            "mode": "twilight",
            "is_night": False,
            "sky_top": "#1e1b4b",
            "sky_bottom": "#c2410c",
            "hill_back": "#3b2840",
            "hill_front": "#23192d",
            "tree_color": "#7c2d12",
            "ground_top": "#2b3512",
            "ground_bottom": "#182008",
            "window_glow": True,
        }

    if cat in ("cloudy", "partly_cloudy"):
        return {
            "mode": "cloudy",
            "is_night": False,
            "sky_top": "#1e3a5f",
            "sky_bottom": "#64748b",
            "hill_back": "#2c4658",
            "hill_front": "#1e3240",
            "tree_color": "#3f6212",
            "ground_top": "#365314",
            "ground_bottom": "#1f320a",
            "window_glow": False,
        }

    # Clear daytime sky
    return {
        "mode": "day",
        "is_night": False,
        "sky_top": "#0c4a6e",
        "sky_bottom": "#38bdf8",
        "hill_back": "#2c5f78",
        "hill_front": "#1e4559",
        "tree_color": "#4d7c0f",
        "ground_top": "#3f6212",
        "ground_bottom": "#253b09",
        "window_glow": False,
    }


def render_living_scene(
    username: str,
    location_label: str,
    weather: dict[str, Any],
    stats: dict[str, Any],
) -> str:
    """Render the main Living Scene SVG (900 x 390)."""
    w, h = 900, 390
    pal = get_sky_palette(weather)
    rng = random.Random(101)
    daylight = not pal["is_night"] and pal["mode"] != "twilight"
    sea_top = "#4b8fa0" if daylight else "#1c4358"
    sea_bottom = "#176477" if daylight else "#102b3e"
    beach_top = "#ead8b1" if daylight else "#827866"
    beach_bottom = "#c5b28d" if daylight else "#625c50"
    city_color = "#ded8c9" if daylight else "#89949a"
    city_shadow = "#71828b" if daylight else "#35434d"
    window_color = "#fde68a" if pal["window_glow"] else "#dbeafe"

    hud_text = (
        f"{location_label} · {weather['temp_c']}°C · "
        f"{weather['label']} · {weather['time_str']}"
    )
    footer_right = f"each plant is a week of contributions · {stats['year_total']:,} this year"

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="Living Scene for {html.escape(username)}">',
        "<defs>",
        '  <clipPath id="cardClip"><rect x="1" y="1" width="898" height="388" rx="16"/></clipPath>',
        '  <linearGradient id="skyGrad" x1="0" y1="0" x2="0" y2="1">',
        f'    <stop offset="0%" stop-color="{pal["sky_top"]}"/>',
        f'    <stop offset="100%" stop-color="{pal["sky_bottom"]}"/>',
        "  </linearGradient>",
        '  <linearGradient id="groundGrad" x1="0" y1="0" x2="0" y2="1">',
        f'    <stop offset="0%" stop-color="{pal["ground_top"]}"/>',
        f'    <stop offset="100%" stop-color="{pal["ground_bottom"]}"/>',
        "  </linearGradient>",
        '  <linearGradient id="seaGrad" x1="0" y1="0" x2="0" y2="1">',
        f'    <stop offset="0%" stop-color="{sea_top}"/>',
        f'    <stop offset="100%" stop-color="{sea_bottom}"/>',
        "  </linearGradient>",
        '  <linearGradient id="beachGrad" x1="0" y1="0" x2="0" y2="1">',
        f'    <stop offset="0%" stop-color="{beach_top}"/>',
        f'    <stop offset="100%" stop-color="{beach_bottom}"/>',
        "  </linearGradient>",
        '  <radialGradient id="sunGlow" cx="50%" cy="50%" r="50%">',
        '    <stop offset="0%" stop-color="#fef08a" stop-opacity="0.95"/>',
        '    <stop offset="45%" stop-color="#fde047" stop-opacity="0.4"/>',
        '    <stop offset="100%" stop-color="#fde047" stop-opacity="0"/>',
        "  </radialGradient>",
        '  <filter id="softGlow" x="-40%" y="-40%" width="180%" height="180%">',
        '    <feGaussianBlur stdDeviation="3" result="blur"/>',
        '    <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>',
        "  </filter>",
        "</defs>",
        '<g clip-path="url(#cardClip)">',
        f'  <rect x="0" y="0" width="{w}" height="{h}" fill="url(#skyGrad)"/>',
    ]

    # Celestial elements (stars & moon at night, sun / clouds by day)
    if pal["is_night"] and pal["mode"] not in ("rain", "storm"):
        for _ in range(70):
            sx = rng.randint(20, w - 20)
            sy = rng.randint(18, 220)
            sr = round(rng.uniform(0.7, 1.7), 2)
            op = round(rng.uniform(0.35, 0.95), 2)
            parts.append(f'  <circle cx="{sx}" cy="{sy}" r="{sr}" fill="#f8fafc" opacity="{op}"/>')

        # Crescent moon peeking above the right hill
        mx, my = 720, 178
        parts.append(f'  <circle cx="{mx}" cy="{my}" r="22" fill="#fef9c3" filter="url(#softGlow)"/>')
        parts.append(f'  <circle cx="{mx + 9}" cy="{my - 4}" r="20" fill="{pal["sky_bottom"]}"/>')
    elif pal["mode"] in ("day", "twilight"):
        sx, sy = (720, 92) if pal["mode"] == "day" else (720, 185)
        parts.append(f'  <circle cx="{sx}" cy="{sy}" r="52" fill="url(#sunGlow)"/>')
        parts.append(f'  <circle cx="{sx}" cy="{sy}" r="22" fill="#fef08a"/>')

    # Clouds for cloudy / partly_cloudy / rain / storm
    if weather["category"] in ("partly_cloudy", "cloudy", "rain", "storm"):
        cloud_color = "#94a3b8" if pal["is_night"] else "#e2e8f0"
        cloud_op = "0.22" if pal["is_night"] else "0.45"
        for cx, cy, scale in [(190, 95, 1.0), (470, 75, 1.25), (710, 110, 0.95)]:
            parts.append(
                f'  <g transform="translate({cx},{cy}) scale({scale})" opacity="{cloud_op}" fill="{cloud_color}">'
                '<ellipse cx="0" cy="0" rx="46" ry="18"/>'
                '<ellipse cx="-24" cy="4" rx="28" ry="14"/>'
                '<ellipse cx="26" cy="5" rx="30" ry="13"/>'
                "</g>"
            )

    # Camps Bay sea, backed by the Table Mountain range and Lion's Head.
    parts.append(
        '  <path d="M0,222 Q220,228 430,221 T900,224 L900,334 L0,334 Z" fill="url(#seaGrad)"/>'
    )
    parts.append(
        f'  <path d="M0,246 L40,228 L78,211 L113,189 L149,170 L187,158 '
        f'L222,153 L270,151 L316,153 L350,161 L379,175 L406,195 L433,220 '
        f'L463,239 L500,248 Z" fill="{pal["hill_back"]}"/>'
    )
    parts.append(
        f'  <path d="M398,246 Q449,230 490,220 L535,214 L572,203 L610,193 '
        f'L643,180 L667,166 L686,172 L704,190 L732,208 L774,219 L830,225 L900,226 '
        f'L900,255 L398,260 Z" fill="{pal["hill_front"]}"/>'
    )
    parts.append(
        f'  <path d="M154,173 Q227,157 316,160 M175,184 Q245,169 338,173 '
        f'M470,231 Q535,218 584,207 M700,198 Q739,216 784,223" '
        f'fill="none" stroke="{pal["hill_back"]}" stroke-width="2" opacity="0.58"/>'
    )

    # A small band of Camps Bay homes sits between the mountain and the shore.
    buildings = [
        (36, 238, 18, 12), (61, 232, 15, 17), (84, 235, 21, 14),
        (115, 229, 17, 18), (145, 232, 23, 16), (178, 226, 18, 20),
        (209, 231, 20, 15), (243, 224, 17, 22), (274, 227, 24, 19),
        (312, 230, 19, 16), (345, 224, 22, 21), (381, 229, 18, 16),
        (420, 232, 24, 16), (457, 226, 20, 21), (491, 231, 17, 15),
        (523, 229, 23, 18), (563, 233, 17, 14), (595, 229, 24, 17),
        (635, 233, 18, 14), (669, 230, 22, 18), (710, 234, 17, 14),
        (743, 230, 23, 17), (785, 234, 18, 13), (817, 231, 24, 15),
    ]
    for idx, (bx, by, bw, bh) in enumerate(buildings):
        body = city_color if idx % 3 else "#f0e9d8"
        parts.append(f'  <rect x="{bx}" y="{by}" width="{bw}" height="{bh}" fill="{body}" opacity="0.94"/>')
        parts.append(
            f'  <path d="M{bx - 2},{by} L{bx + bw / 2},{by - 4} L{bx + bw + 2},{by}" '
            f'fill="{city_shadow}" opacity="0.9"/>'
        )
        for wx in range(bx + 4, bx + bw - 2, 7):
            parts.append(
                f'  <rect x="{wx}" y="{by + 4}" width="2.5" height="3" '
                f'fill="{window_color}" opacity="0.8"/>'
            )

    # A pale crescent of sand and a thin line of surf frame the bay.
    parts.append(
        '  <path d="M0,270 Q150,266 285,273 T570,269 T900,263 L900,334 L0,334 Z" '
        'fill="url(#beachGrad)"/>'
    )
    parts.append(
        '  <path d="M0,270 Q150,266 285,273 T570,269 T900,263" '
        'fill="none" stroke="#e0f2f1" stroke-width="2" opacity="0.72"/>'
    )
    for rx, ry, rw, rh in [(156, 258, 13, 4), (366, 255, 18, 5), (788, 256, 14, 4)]:
        parts.append(
            f'  <ellipse cx="{rx}" cy="{ry}" rx="{rw}" ry="{rh}" '
            f'fill="{pal["hill_front"]}" opacity="0.72"/>'
        )

    # Keep the contribution garden in the foreground as a coastal green.
    parts.append(
        f'  <path d="M0,303 Q195,296 385,303 T900,300 L900,334 L0,334 Z" '
        f'fill="{pal["ground_top"]}"/>'
    )
    parts.append(f'  <rect x="0" y="334" width="{w}" height="56" fill="url(#groundGrad)"/>')

    # Plants: one per week of contributions across the garden
    weekly = stats["weekly_totals"]
    num_weeks = max(len(weekly), 1)
    max_week = max(weekly) if any(weekly) else 1
    x_start, x_end = 96, 854
    step_x = (x_end - x_start) / max(num_weeks - 1, 1)
    base_y = 305

    for idx, count in enumerate(weekly):
        px = round(x_start + idx * step_x, 1)
        if count <= 0:
            # Dormant seed / tiny sprout
            parts.append(f'  <circle cx="{px}" cy="{base_y - 1}" r="1.8" fill="#4d7c0f" opacity="0.7"/>')
            continue

        ratio = min(1.0, count / max(max_week, 1))
        stem_h = round(20 + ratio * 58, 1)
        top_y = round(base_y - stem_h, 1)
        stem_color = "#15803d" if ratio > 0.45 else "#166534"

        # Stem
        parts.append(
            f'  <line x1="{px}" y1="{base_y}" x2="{px}" y2="{top_y}" '
            f'stroke="{stem_color}" stroke-width="2" stroke-linecap="round"/>'
        )

        # Leaves along stem
        leaf_levels = 3 if stem_h > 55 else (2 if stem_h > 35 else 1)
        for lvl in range(1, leaf_levels + 1):
            ly = round(base_y - (stem_h * lvl / (leaf_levels + 1)), 1)
            side = 1 if (idx + lvl) % 2 == 0 else -1
            parts.append(
                f'  <path d="M{px},{ly} Q{px + 5 * side},{ly - 5} {px + 8 * side},{ly - 2} '
                f'Q{px + 4 * side},{ly + 2} {px},{ly}" fill="#22c55e" opacity="0.85"/>'
            )

        # Bloom / bud at top of stem
        if ratio >= 0.75:
            bloom_color = "#f59e0b"
            bloom_r = 4.2
        elif ratio >= 0.35:
            bloom_color = "#c2410c"
            bloom_r = 3.5
        else:
            bloom_color = "#9a3412"
            bloom_r = 2.8
        parts.append(f'  <circle cx="{px}" cy="{top_y}" r="{bloom_r}" fill="{bloom_color}"/>')

    # Silhouette cat on the left edge of the garden
    cx, cy = 54, 304
    parts.append(
        f'  <g fill="#090d16">'
        f'<ellipse cx="{cx}" cy="{cy - 4}" rx="10" ry="6"/>'
        f'<circle cx="{cx + 9}" cy="{cy - 9}" r="4.5"/>'
        f'<polygon points="{cx + 6},{cy - 12} {cx + 7},{cy - 18} {cx + 10},{cy - 13}"/>'
        f'<polygon points="{cx + 10},{cy - 12} {cx + 13},{cy - 18} {cx + 13},{cy - 12}"/>'
        f'<path d="M{cx - 9},{cy - 5} Q{cx - 19},{cy - 15} {cx - 14},{cy - 22}" stroke="#090d16" stroke-width="2.5" fill="none" stroke-linecap="round"/>'
        f'<rect x="{cx - 6}" y="{cy - 1}" width="2.5" height="6" rx="1"/>'
        f'<rect x="{cx + 3}" y="{cy - 1}" width="2.5" height="6" rx="1"/>'
        f"</g>"
    )

    # Rain overlay if raining or storming
    if pal["mode"] in ("rain", "storm"):
        parts.append('  <g stroke="#bae6fd" stroke-width="1.2" opacity="0.35">')
        for _ in range(55):
            rx = rng.randint(15, w - 15)
            ry = rng.randint(35, 310)
            parts.append(f'    <line x1="{rx}" y1="{ry}" x2="{rx - 6}" y2="{ry + 16}"/>')
        parts.append("  </g>")

    # HUD & Footer typography
    parts.append(
        f'  <text x="34" y="42" fill="#f1f5f9" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" '
        f'font-size="13" font-weight="600" letter-spacing="1.6">{html.escape(hud_text)}</text>'
    )
    parts.append(
        f'  <text x="34" y="366" fill="#94a3b8" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" '
        f'font-size="12" letter-spacing="0.4">github.com/{html.escape(username)}</text>'
    )
    parts.append(
        f'  <text x="{w - 34}" y="366" text-anchor="end" fill="#cbd5e1" '
        f'font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" '
        f'font-size="12" letter-spacing="0.3">{html.escape(footer_right)}</text>'
    )

    parts.append("</g>")
    parts.append(
        f'<rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" fill="none" stroke="#1e293b" stroke-width="1.5"/>'
    )
    parts.append("</svg>")
    return "\n".join(parts)


def render_garden_beds(stats: dict[str, Any]) -> str:
    """Render the Garden Beds (top languages) SVG card (442 x 250)."""
    w, h = 442, 250
    langs = stats["languages"] or [
        {"name": "Python", "color": "#3572A5", "pct": 100},
    ]

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="Garden Beds - Top Languages">',
        "<defs>",
        '  <linearGradient id="bedsBg" x1="0" y1="0" x2="1" y2="1">',
        '    <stop offset="0%" stop-color="#0f1722"/>',
        '    <stop offset="100%" stop-color="#13222b"/>',
        "  </linearGradient>",
        "</defs>",
        f'<rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="14" fill="url(#bedsBg)" stroke="#21313f" stroke-width="1.5"/>',
        # Header icon + label
        '<circle cx="29" cy="30" r="4" fill="none" stroke="#86efac" stroke-width="1.8"/>',
        '<text x="40" y="34" fill="#86efac" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" '
        'font-size="11.5" font-weight="700" letter-spacing="1.4">GARDEN BEDS</text>',
    ]

    start_y = 66
    row_gap = 34
    bar_x = 160
    bar_max_w = 212

    for idx, lang in enumerate(langs[:5]):
        y = start_y + idx * row_gap
        name = lang["name"]
        if len(name) > 14:
            name = name[:13] + "…"
        color = lang["color"]
        pct = max(1, min(100, int(lang["pct"])))
        fill_w = max(8, round(bar_max_w * pct / 100.0, 1))

        parts.append(f'<circle cx="29" cy="{y + 5}" r="4.5" fill="{color}"/>')
        parts.append(
            f'<text x="42" y="{y + 9}" fill="#e2e8f0" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, sans-serif" '
            f'font-size="12.5" font-weight="500">{html.escape(name)}</text>'
        )
        parts.append(
            f'<rect x="{bar_x}" y="{y}" width="{bar_max_w}" height="10" rx="5" fill="#1e293b"/>'
        )
        parts.append(
            f'<rect x="{bar_x}" y="{y}" width="{fill_w}" height="10" rx="5" fill="{color}"/>'
        )
        parts.append(
            f'<text x="{w - 24}" y="{y + 9}" text-anchor="end" fill="#94a3b8" '
            f'font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12">{pct}%</text>'
        )

    parts.append("</svg>")
    return "\n".join(parts)


def heatmap_color(count: int, max_count: int) -> str:
    """Return dark-garden heatmap cell color."""
    if count <= 0:
        return "#253137"
    ratio = count / max(max_count, 1)
    if ratio >= 0.82:
        return "#fcd34d"  # Golden bloom for peak days
    if ratio >= 0.55:
        return "#84cc51"
    if ratio >= 0.30:
        return "#5a9a3b"
    if ratio >= 0.12:
        return "#3b6930"
    return "#2b4a29"


def render_growing_season(stats: dict[str, Any]) -> str:
    """Render the Growing Season (26 weeks) SVG card (442 x 250)."""
    w, h = 442, 250
    weeks = stats["weeks"][-26:]
    all_counts = [int(d["contributionCount"]) for wk in weeks for d in wk["contributionDays"]]
    max_count = max(all_counts) if any(all_counts) else 1

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="Growing Season - 26 Weeks">',
        "<defs>",
        '  <clipPath id="seasonClip"><rect x="1" y="1" width="440" height="248" rx="14"/></clipPath>',
        '  <linearGradient id="seasonBg" x1="0" y1="0" x2="1" y2="1">',
        '    <stop offset="0%" stop-color="#111d24"/>',
        '    <stop offset="100%" stop-color="#172c1d"/>',
        "  </linearGradient>",
        "</defs>",
        '<g clip-path="url(#seasonClip)">',
        f'  <rect x="0" y="0" width="{w}" height="{h}" fill="url(#seasonBg)"/>',
        '  <circle cx="29" cy="30" r="4" fill="none" stroke="#86efac" stroke-width="1.8"/>',
        '  <text x="40" y="34" fill="#86efac" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" '
        'font-size="11.5" font-weight="700" letter-spacing="1.4">GROWING SEASON · 26 WEEKS</text>',
    ]

    # 26-column x 7-row contribution grid
    grid_x, grid_y = 24, 64
    cell = 8.5
    gap = 2.5
    for col, wk in enumerate(weeks):
        for row, day in enumerate(wk["contributionDays"][:7]):
            cx = round(grid_x + col * (cell + gap), 1)
            cy = round(grid_y + row * (cell + gap), 1)
            color = heatmap_color(int(day["contributionCount"]), max_count)
            parts.append(f'  <rect x="{cx}" y="{cy}" width="{cell}" height="{cell}" rx="2" fill="{color}"/>')

    # Right-side streak & annual metrics
    stat_x = 326
    metrics = [
        ("WATERED IN A ROW", f"{stats['current_streak']} days", 68),
        ("LONGEST BLOOM", f"{stats['longest_streak']} days", 118),
        ("SEEDS THIS YEAR", f"{stats['year_total']:,}", 168),
    ]
    for label, value, my in metrics:
        parts.append(
            f'  <text x="{stat_x}" y="{my}" fill="#94a3b8" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" '
            f'font-size="9.5" letter-spacing="0.9">{label}</text>'
        )
        parts.append(
            f'  <text x="{stat_x}" y="{my + 20}" fill="#f8fafc" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, sans-serif" '
            f'font-size="19" font-weight="700">{html.escape(value)}</text>'
        )

    # Decorative grass blades at the bottom edge
    parts.append('  <g stroke="#3f6b29" stroke-width="1.4" fill="none" stroke-linecap="round" opacity="0.85">')
    for gx in range(14, w, 24):
        bend = 5 if (gx // 24) % 2 == 0 else -4
        height = 18 if (gx // 24) % 3 == 0 else 13
        parts.append(f'    <path d="M{gx},{h} Q{gx + bend},{h - height // 2} {gx + bend + 2},{h - height}"/>')
    parts.append("  </g>")
    parts.append("</g>")
    parts.append(
        f'<rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="14" fill="none" stroke="#22362a" stroke-width="1.5"/>'
    )
    parts.append("</svg>")
    return "\n".join(parts)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Living Scene GitHub profile SVGs.")
    parser.add_argument("--username", default=os.getenv("GITHUB_USER", DEFAULT_USERNAME))
    parser.add_argument("--location", default=os.getenv("SCENE_LOCATION", DEFAULT_LOCATION_LABEL))
    parser.add_argument("--lat", type=float, default=float(os.getenv("SCENE_LAT", DEFAULT_LAT)))
    parser.add_argument("--lon", type=float, default=float(os.getenv("SCENE_LON", DEFAULT_LON)))
    parser.add_argument("--tz", default=os.getenv("SCENE_TZ", DEFAULT_TZ))
    parser.add_argument("--out-dir", default="assets")
    parser.add_argument("--demo", action="store_true", help="Force deterministic demo stats")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    weather = fetch_weather(args.lat, args.lon, args.tz)
    token = os.getenv("GH_STATS_TOKEN") or os.getenv("GITHUB_TOKEN")

    if args.demo or not token:
        if not args.demo:
            print("No GITHUB_TOKEN/GH_STATS_TOKEN found; generating preview with demo stats.")
        stats = build_demo_stats(args.tz)
    else:
        try:
            stats = fetch_github_stats(args.username, token, args.tz)
        except Exception as exc:
            print(f"GitHub API fetch failed ({exc}); falling back to demo stats.")
            stats = build_demo_stats(args.tz)

    (out_dir / "living-scene.svg").write_text(
        render_living_scene(args.username, args.location, weather, stats), encoding="utf-8"
    )
    (out_dir / "garden-beds.svg").write_text(render_garden_beds(stats), encoding="utf-8")
    (out_dir / "growing-season.svg").write_text(render_growing_season(stats), encoding="utf-8")
    print(f"Generated SVGs in {out_dir.resolve()} for @{args.username}")


if __name__ == "__main__":
    main()

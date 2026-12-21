#!/usr/bin/env python3
"""
Generate an original monochrome-dark space-shooter GIF driven by
MohdMaaz000's actual GitHub 52-week contribution matrix.

Output: assets/contribution-shooter.gif
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parent.parent
OUTPUT_GIF = ROOT / "assets" / "contribution-shooter.gif"

# Palette (Monochrome Dark + Restrained Blue)
BG_COLOR = (8, 10, 15)
PANEL_COLOR = (13, 18, 28)
BORDER_COLOR = (30, 41, 59)
TEXT_PRIMARY = (241, 245, 249)
TEXT_MUTED = (100, 116, 139)
ACCENT_BLUE = (59, 130, 246)
ACCENT_LIGHT = (96, 165, 250)
LASER_COLOR = (147, 197, 253)

LEVEL_COLORS = {
    0: (19, 25, 36),
    1: (30, 58, 95),
    2: (37, 99, 235),
    3: (96, 165, 250),
    4: (226, 232, 240),
}

LEVEL_MAP_GQL = {
    "NONE": 0,
    "FIRST_QUARTILE": 1,
    "SECOND_QUARTILE": 2,
    "THIRD_QUARTILE": 3,
    "FOURTH_QUARTILE": 4,
}


def fetch_contributions_graphql(username: str, token: str) -> tuple[list[list[int]], int]:
    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                contributionLevel
                date
              }
            }
          }
        }
      }
    }
    """
    payload = json.dumps({"query": query, "variables": {"login": username}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "User-Agent": "MohdMaaz000-Shooter-Gen/1.0",
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "errors" in data:
        raise RuntimeError(f"GraphQL error: {data['errors']}")

    cal = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    total = int(cal["totalContributions"])
    grid: list[list[int]] = []
    for week in cal["weeks"]:
        col = [LEVEL_MAP_GQL.get(d["contributionLevel"], 0) for d in week["contributionDays"]]
        while len(col) < 7:
            col.append(0)
        grid.append(col[:7])
    return grid, total


def fetch_contributions_html(username: str) -> tuple[list[list[int]], int]:
    req = urllib.request.Request(
        f"https://github.com/users/{username}/contributions",
        headers={"User-Agent": "MohdMaaz000-Shooter-Gen/1.0"},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        html_text = resp.read().decode("utf-8", errors="replace")

    total_match = re.search(r"([\d,]+)\s+contributions?\s+in\s+the\s+last\s+year", html_text, re.I)
    total = int(total_match.group(1).replace(",", "")) if total_match else 0

    # Extract all day cells with data-date and data-level
    day_matches = re.findall(
        r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="(\d)"',
        html_text,
    )
    if not day_matches:
        day_matches = re.findall(
            r'data-level="(\d)"[^>]*data-date="(\d{4}-\d{2}-\d{2})"',
            html_text,
        )
        day_matches = [(d, lvl) for lvl, d in day_matches]

    if not day_matches:
        raise RuntimeError("No contribution day cells found in HTML")

    # Sort chronologically and group into 7-day Sunday-Saturday weeks
    parsed = sorted((datetime.strptime(d, "%Y-%m-%d").date(), int(lvl)) for d, lvl in day_matches)
    grid: list[list[int]] = []
    current_col = [0] * 7
    started = False
    for dt, lvl in parsed:
        # GitHub Sunday = 0 .. Saturday = 6 -> Python weekday(): Mon=0..Sun=6
        dow = (dt.weekday() + 1) % 7
        if started and dow == 0:
            grid.append(current_col)
            current_col = [0] * 7
        current_col[dow] = lvl
        started = True
    if started:
        grid.append(current_col)

    return grid, total


def load_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    candidates = [
        "C:/Windows/Fonts/consolab.ttf",
        "C:/Windows/Fonts/consola.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
    return ImageFont.load_default()


def draw_ship(draw: ImageDraw.ImageDraw, cx: float, cy: float, frame_idx: int) -> None:
    x = int(round(cx))
    y = int(round(cy))
    # Thruster flame flicker
    flame_h = 6 + (frame_idx % 3) * 2
    draw.polygon([(x - 4, y + 8), (x + 4, y + 8), (x, y + 8 + flame_h)], fill=ACCENT_BLUE)
    draw.polygon([(x - 2, y + 8), (x + 2, y + 8), (x, y + 8 + flame_h - 2)], fill=LASER_COLOR)

    # Interceptor hull (monochrome silver + blue cockpit)
    draw.polygon(
        [(x, y - 10), (x + 12, y + 6), (x + 4, y + 4), (x + 3, y + 8), (x - 3, y + 8), (x - 4, y + 4), (x - 12, y + 6)],
        fill=(226, 232, 240),
        outline=(100, 116, 139),
    )
    # Cockpit
    draw.polygon([(x, y - 5), (x + 3, y + 2), (x - 3, y + 2)], fill=ACCENT_BLUE)


def generate_gif(grid: list[list[int]], total_contributions: int, output_path: Path) -> None:
    width, height = 900, 290
    cols = len(grid)
    rows = 7
    cell = 12
    gap = 3
    step = cell + gap
    grid_w = cols * step - gap
    start_x = (width - grid_w) // 2
    start_y = 56

    font_hud = load_font(12)
    font_small = load_font(11)

    # Collect all active targets in sweep order (bottom-up per column, left-to-right)
    active_targets: list[tuple[int, int]] = []
    for c in range(cols):
        for r in range(rows - 1, -1, -1):
            if grid[c][r] > 0:
                active_targets.append((c, r))

    total_active = len(active_targets)
    # Build simulation state
    board = [col[:] for col in grid]
    ship_x = float(start_x + (cols * step) // 2)
    ship_y = 252.0

    # To keep GIF crisp and compact (~90-130 frames), fire bursts across targets
    # Grouping into waves if there are many active cells
    batch_size = max(1, (total_active + 79) // 80)
    waves = [active_targets[i : i + batch_size] for i in range(0, len(active_targets), batch_size)]

    frames: list[Image.Image] = []
    particles: list[list[float]] = []  # [x, y, vx, vy, life]
    lasers: list[list[float]] = []     # [x, y, target_y, c, r]
    cleared = 0
    frame_idx = 0

    def render_frame() -> Image.Image:
        img = Image.new("RGB", (width, height), BG_COLOR)
        draw = ImageDraw.Draw(img)

        # Outer border & HUD header
        draw.rounded_rectangle([1, 1, width - 2, height - 2], radius=10, fill=BG_COLOR, outline=BORDER_COLOR)
        draw.rectangle([16, 12, width - 16, 40], fill=PANEL_COLOR, outline=BORDER_COLOR)
        draw.text((28, 20), "CONTRIBUTION MATRIX // INTERCEPTOR", fill=ACCENT_LIGHT, font=font_hud)
        hud_right = f"CLEARED {cleared:03d}/{total_active:03d}  |  1Y CONTRIBUTIONS: {total_contributions}"
        bbox = draw.textbbox((0, 0), hud_right, font=font_small)
        draw.text((width - 28 - (bbox[2] - bbox[0]), 20), hud_right, fill=TEXT_PRIMARY, font=font_small)

        # Subtle baseline
        draw.line([(24, 272), (width - 24, 272)], fill=(23, 31, 46), width=1)

        # Draw contribution grid
        for c in range(cols):
            for r in range(rows):
                x0 = start_x + c * step
                y0 = start_y + r * step
                lvl = board[c][r]
                if lvl == -1:
                    # Cleared cell
                    draw.rounded_rectangle([x0, y0, x0 + cell, y0 + cell], radius=2, fill=(11, 15, 23), outline=(24, 34, 52))
                else:
                    fill_col = LEVEL_COLORS.get(lvl, LEVEL_COLORS[1])
                    draw.rounded_rectangle([x0, y0, x0 + cell, y0 + cell], radius=2, fill=fill_col)

        # Draw lasers
        for lx, ly, _, _, _ in lasers:
            draw.line([(int(lx), int(ly)), (int(lx), int(ly) + 12)], fill=LASER_COLOR, width=2)

        # Draw particles
        for px, py, _, _, life in particles:
            col = ACCENT_LIGHT if life > 2 else (148, 163, 184)
            draw.rectangle([int(px), int(py), int(px) + 2, int(py) + 2], fill=col)

        # Draw ship
        draw_ship(draw, ship_x, ship_y, frame_idx)
        return img

    def step_effects() -> None:
        nonlocal cleared
        new_lasers = []
        for lx, ly, ty, tc, tr in lasers:
            ly -= 28
            if ly <= ty:
                if board[tc][tr] > 0:
                    board[tc][tr] = -1
                    cleared += 1
                    cx = start_x + tc * step + cell / 2
                    cy = start_y + tr * step + cell / 2
                    for dx, dy in [(-2.5, -2.0), (2.5, -2.0), (-2.0, 2.0), (2.0, 2.0)]:
                        particles.append([cx, cy, dx, dy, 4])
            else:
                new_lasers.append([lx, ly, ty, tc, tr])
        lasers[:] = new_lasers

        new_particles = []
        for p in particles:
            p[0] += p[2]
            p[1] += p[3]
            p[4] -= 1
            if p[4] > 0:
                new_particles.append(p)
        particles[:] = new_particles

    # Initial pause frames
    for _ in range(5):
        frames.append(render_frame())
        frame_idx += 1

    # Sweep through waves
    for wave in waves:
        avg_c = sum(c for c, _ in wave) / len(wave)
        target_x = start_x + avg_c * step + cell / 2
        # Smooth glide toward target column
        ship_x = ship_x + (target_x - ship_x) * 0.65
        if abs(target_x - ship_x) < 1.5:
            ship_x = target_x

        for c, r in wave:
            lx = start_x + c * step + cell / 2
            ty = start_y + r * step + cell / 2
            lasers.append([lx, ship_y - 14, ty, c, r])

        step_effects()
        frames.append(render_frame())
        frame_idx += 1

    # Drain remaining lasers & particles
    while lasers or particles:
        step_effects()
        frames.append(render_frame())
        frame_idx += 1

    # End celebration hold
    for _ in range(10):
        frames.append(render_frame())
        frame_idx += 1

    output_path.parent.mkdir(parents=True, exist_ok=True)
    # Quantize to 32-color adaptive palette for clean edges & compact size
    pal_frames = [f.convert("P", palette=Image.Palette.ADAPTIVE, colors=32) for f in frames]
    pal_frames[0].save(
        output_path,
        save_all=True,
        append_images=pal_frames[1:],
        duration=75,
        loop=0,
        optimize=True,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate contribution space-shooter GIF.")
    parser.add_argument("--user", default=os.environ.get("GITHUB_USERNAME", "MohdMaaz000"))
    parser.add_argument("--output", default=str(OUTPUT_GIF))
    args = parser.parse_args()

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or None

    try:
        if token:
            grid, total = fetch_contributions_graphql(args.user, token)
        else:
            grid, total = fetch_contributions_html(args.user)
    except (urllib.error.URLError, TimeoutError, RuntimeError, KeyError) as exc:
        print(f"[error] Failed to fetch contributions for {args.user}: {exc}", file=sys.stderr)
        if Path(args.output).exists():
            print("[info] Preserving existing GIF.", file=sys.stderr)
            return 0
        return 1

    generate_gif(grid, total, Path(args.output))
    size_kb = Path(args.output).stat().st_size / 1024
    print(f"[ok] Generated {args.output} ({size_kb:.1f} KB, 1Y contributions={total}, weeks={len(grid)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

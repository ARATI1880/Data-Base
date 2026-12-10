#!/usr/bin/env python3
"""Render a data-interpretation `figure` object as deterministic inline SVG.

Supported figure types: table, pie, bar, line. The SVG is a pure function of the
figure data so it can be regenerated and compared against the stored copy.

Usage:
    python scripts/figure_svg.py data/assam_history.json --check
"""
from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path

PALETTE = ["#4f46e5", "#0e7490", "#f59e0b", "#10b981", "#ef4444", "#8b5cf6", "#64748b"]
INK = "#1f2937"
MUTED = "#5b6675"
GRID = "#d7dde6"
HEAD_FILL = "#eef2ff"
FONT = "font-family='Inter,system-ui,-apple-system,Segoe UI,Roboto,sans-serif'"


def esc(value) -> str:
    return html.escape(str(value), quote=True)


def num(value) -> str:
    if isinstance(value, float):
        text = f"{value:.2f}".rstrip("0").rstrip(".")
        return text or "0"
    return str(value)


def frame(width: int, height: int, body: str) -> str:
    return (
        f'<svg viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg" '
        f'role="img" preserveAspectRatio="xMidYMid meet">'
        f'<rect x="0" y="0" width="{width}" height="{height}" rx="10" fill="#ffffff" '
        f'stroke="{GRID}"/>' + body + "</svg>"
    )


def title_block(fig: dict) -> tuple[str, int, int]:
    text = (fig.get("title") or {}).get("en", "")
    if not text:
        return "", 10, 0
    return (
        f'<text x="12" y="22" font-size="13" font-weight="600" fill="{INK}" {FONT}>{esc(text)}</text>',
        34,
        26 + int(7.7 * len(text)),
    )


def render_table(fig: dict) -> str:
    spec = fig["table"]
    cols = spec["columns"]
    rows = spec["rows"]
    keys = [c["key"] for c in cols]
    heads = [(c.get("label") or {}).get("en", c["key"]) for c in cols]

    def cell_w(text: str) -> int:
        return max(58, min(150, 13 + 7 * len(text)))

    widths = [max(cell_w(h), *[cell_w(num(r.get(k, ""))) for r in rows]) for h, k in zip(heads, keys)]
    left_pad = 12
    total_w = left_pad * 2 + sum(widths)
    row_h = 26
    head_h = 30
    title_svg, top, title_w = title_block(fig)
    total_w = max(total_w, title_w)
    height = top + head_h + row_h * len(rows) + 12

    parts = [title_svg]
    y = top
    parts.append(f'<rect x="{left_pad}" y="{y}" width="{sum(widths)}" height="{head_h}" fill="{HEAD_FILL}"/>')
    x = left_pad
    for head, w in zip(heads, widths):
        parts.append(
            f'<text x="{x + w / 2:.1f}" y="{y + 20}" font-size="11.5" font-weight="600" '
            f'text-anchor="middle" fill="{INK}" {FONT}>{esc(head)}</text>'
        )
        x += w
    for i, row in enumerate(rows):
        ry = y + head_h + i * row_h
        if i % 2:
            parts.append(f'<rect x="{left_pad}" y="{ry}" width="{sum(widths)}" height="{row_h}" fill="#f8fafc"/>')
        x = left_pad
        for j, (key, w) in enumerate(zip(keys, widths)):
            value = num(row.get(key, ""))
            weight = "600" if j == 0 else "400"
            parts.append(
                f'<text x="{x + w / 2:.1f}" y="{ry + 17}" font-size="11.5" font-weight="{weight}" '
                f'text-anchor="middle" fill="{INK if j == 0 else MUTED}" {FONT}>{esc(value)}</text>'
            )
            x += w
    parts.append(
        f'<line x1="{left_pad}" y1="{y + head_h}" x2="{left_pad + sum(widths)}" y2="{y + head_h}" '
        f'stroke="{GRID}" stroke-width="1"/>'
    )
    parts.append(
        f'<rect x="{left_pad}" y="{y}" width="{sum(widths)}" height="{head_h + row_h * len(rows)}" '
        f'fill="none" stroke="{GRID}"/>'
    )
    return frame(int(total_w), int(height), "".join(parts))


def nice_max(value: float) -> float:
    import math

    if value <= 0:
        return 1
    exp = 10 ** math.floor(math.log10(value))
    for m in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10):
        if m * exp >= value:
            return m * exp
    return 10 * exp


def polar(cx: float, cy: float, r: float, deg: float) -> tuple[float, float]:
    import math

    rad = math.radians(deg - 90)
    return cx + r * math.cos(rad), cy + r * math.sin(rad)


def render_pie(fig: dict) -> str:
    spec = fig["pie"]
    slices = spec["slices"]
    total = spec.get("total") or sum(s["value"] for s in slices) or 1
    cx, cy, r = 86.0, 96.0, 64.0
    title_svg, top, title_w = title_block(fig)
    width = max(380, title_w)
    height = max(top + 150, 196)
    parts = [title_svg]
    angle = 0.0
    for i, sl in enumerate(slices):
        sweep = 360.0 * sl["value"] / total
        color = PALETTE[i % len(PALETTE)]
        if sweep >= 359.999:
            parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{color}"/>')
        else:
            x1, y1 = polar(cx, cy, r, angle)
            x2, y2 = polar(cx, cy, r, angle + sweep)
            large = 1 if sweep > 180 else 0
            parts.append(
                f'<path d="M{cx:.1f} {cy:.1f} L{x1:.1f} {y1:.1f} '
                f'A{r:.1f} {r:.1f} 0 {large} 1 {x2:.1f} {y2:.1f} Z" fill="{color}" '
                f'stroke="#ffffff" stroke-width="1"/>'
            )
        mid = angle + sweep / 2
        if sweep >= 24:
            tx, ty = polar(cx, cy, r * 0.62, mid)
            parts.append(
                f'<text x="{tx:.1f}" y="{ty + 3:.1f}" font-size="10.5" font-weight="600" '
                f'text-anchor="middle" fill="#ffffff" {FONT}>{sweep / 360 * 100:.0f}%</text>'
            )
        angle += sweep
    ly = top + 10
    for i, sl in enumerate(slices):
        color = PALETTE[i % len(PALETTE)]
        label = (sl.get("label") or {}).get("en", "")
        share = sl["value"] / total * 100
        parts.append(f'<rect x="176" y="{ly}" width="10" height="10" rx="2" fill="{color}"/>')
        parts.append(
            f'<text x="192" y="{ly + 9}" font-size="11" fill="{INK}" {FONT}>'
            f"{esc(label)} · {num(sl['value'])} ({share:.1f}%)</text>"
        )
        ly += 18
    return frame(width, int(max(height, ly + 8)), "".join(parts))


def render_axis_chart(fig: dict, kind: str) -> str:
    spec = fig[kind]
    cats = spec.get("categories") if kind == "bar" else spec.get("x")
    cats = [str(c) for c in cats]
    series = spec["series"]
    values = [v for s in series for v in s["values"]]
    vmax = nice_max(max(values) if values else 1)

    width, height = 400, 210
    left, right, top_pad, bottom = 44, 12, 34, 44
    plot_w = width - left - right
    plot_h = height - top_pad - bottom
    title_svg, top, title_w = title_block(fig)
    width = max(width, title_w)
    plot_w = width - left - right
    top_pad = max(top_pad, top + 6)
    plot_h = height - top_pad - bottom

    parts = [title_svg]

    steps = 4 if vmax % 4 == 0 else 5
    for i in range(steps + 1):
        val = vmax * i / steps
        y = top_pad + plot_h - plot_h * i / steps
        parts.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left + plot_w}" y2="{y:.1f}" stroke="{GRID}" stroke-width="1"/>')
        parts.append(
            f'<text x="{left - 6}" y="{y + 3:.1f}" font-size="9.5" text-anchor="end" fill="{MUTED}" {FONT}>'
            f"{val:.0f}</text>"
        )
    parts.append(
        f'<line x1="{left}" y1="{top_pad}" x2="{left}" y2="{top_pad + plot_h}" stroke="{MUTED}" stroke-width="1"/>'
    )

    slot = plot_w / max(1, len(cats))
    if kind == "bar":
        group_w = slot * 0.72
        bar_w = group_w / max(1, len(series))
        for ci, cat in enumerate(cats):
            gx = left + slot * ci + (slot - group_w) / 2
            for si, s in enumerate(series):
                v = s["values"][ci]
                h = plot_h * v / vmax
                bx = gx + bar_w * si
                by = top_pad + plot_h - h
                parts.append(
                    f'<rect x="{bx:.1f}" y="{by:.1f}" width="{max(2.0, bar_w - 2):.1f}" height="{h:.1f}" '
                    f'rx="2" fill="{PALETTE[si % len(PALETTE)]}"/>'
                )
            parts.append(
                f'<text x="{left + slot * ci + slot / 2:.1f}" y="{top_pad + plot_h + 14}" font-size="10" '
                f'text-anchor="middle" fill="{MUTED}" {FONT}>{esc(cat)}</text>'
            )
    else:
        for si, s in enumerate(series):
            pts = []
            for ci, v in enumerate(s["values"]):
                px = left + slot * ci + slot / 2
                py = top_pad + plot_h - plot_h * v / vmax
                pts.append((px, py))
            path = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
            color = PALETTE[si % len(PALETTE)]
            parts.append(
                f'<polyline points="{path}" fill="none" stroke="{color}" stroke-width="2" '
                f'stroke-linejoin="round"/>'
            )
            for x, y in pts:
                parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.6" fill="{color}"/>')
        for ci, cat in enumerate(cats):
            parts.append(
                f'<text x="{left + slot * ci + slot / 2:.1f}" y="{top_pad + plot_h + 14}" font-size="10" '
                f'text-anchor="middle" fill="{MUTED}" {FONT}>{esc(cat)}</text>'
            )

    lx = left
    for si, s in enumerate(series):
        name = (s.get("name") or {}).get("en", "")
        color = PALETTE[si % len(PALETTE)]
        parts.append(f'<rect x="{lx}" y="{height - 14}" width="9" height="9" rx="2" fill="{color}"/>')
        parts.append(
            f'<text x="{lx + 13}" y="{height - 6}" font-size="10" fill="{INK}" {FONT}>{esc(name)}</text>'
        )
        lx += 22 + 6.2 * len(name)
    return frame(width, height, "".join(parts))


def render(fig: dict) -> str:
    kind = fig.get("type")
    if kind == "table":
        return render_table(fig)
    if kind == "pie":
        return render_pie(fig)
    if kind in ("bar", "line"):
        return render_axis_chart(fig, kind)
    raise ValueError(f"unknown figure type: {kind}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("path", help="question JSON to read figures from")
    ap.add_argument("--write", help="write the shared figure bundle to this path")
    ap.add_argument("--check", help="compare the bundle at this path with a fresh render")
    args = ap.parse_args()

    data = json.loads(Path(args.path).read_text(encoding="utf-8"))
    bundle: dict[str, dict] = {}
    for rec in data:
        fig = rec.get("figure")
        if not fig:
            continue
        bundle[fig["id"]] = {
            "type": fig["type"],
            "title": fig.get("title", {}),
            "alt": fig.get("alt", {}),
            "svg": render(fig),
        }

    if args.write:
        Path(args.write).write_text(
            json.dumps({"count": len(bundle), "figures": bundle}, ensure_ascii=False, indent=1) + "\n",
            encoding="utf-8",
        )
        print(f"wrote {len(bundle)} figures to {args.write}")
        return 0

    if args.check:
        stored = json.loads(Path(args.check).read_text(encoding="utf-8")).get("figures", {})
        missing = sorted(set(bundle) - set(stored))
        extra = sorted(set(stored) - set(bundle))
        stale = [fid for fid in bundle if fid in stored and stored[fid].get("svg") != bundle[fid]["svg"]]
        print(f"figures {len(bundle)} stored {len(stored)} · missing {len(missing)} extra {len(extra)} stale {len(stale)}")
        if missing or extra or stale:
            print("  missing:", missing[:5], "extra:", extra[:5], "stale:", stale[:5])
            return 1
        return 0

    print(f"figures {len(bundle)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

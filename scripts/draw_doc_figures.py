"""Draw the explanatory figures used in the documentation.

Run ``uv run python scripts/draw_doc_figures.py`` to write the SVG files in ``docs/assets``. They
contain symbols but no words, so the English and Japanese pages share them. The area curves in
``section-area.svg`` are calculated by cadmetrics from the model drawn above them.
"""

from __future__ import annotations

import argparse
import math
import tempfile
from collections.abc import Iterable
from pathlib import Path

import numpy as np
import trimesh

from cadmetrics import sections

ROOT = Path(__file__).resolve().parents[1]

INK = "#334155"
GUIDE = "#64748b"
BODY = 'fill="#dbe7f3" stroke="#7b94ad" stroke-width="1.5"'
ACCENT = "#c2410c"
BLUE = "#1d6fb8"

Points = Iterable[tuple[float, float]]


def path(points: Points, *, close: bool = False) -> str:
    return "M" + " ".join(f"{x:.1f} {y:.1f}" for x, y in points) + ("Z" if close else "")


def line(x1: float, y1: float, x2: float, y2: float, style: str) -> str:
    return f'<path d="{path([(x1, y1), (x2, y2)])}" {style}/>'


def text(x: float, y: float, label: str, color: str = INK, anchor: str = "middle") -> str:
    return f'<text x="{x:.1f}" y="{y:.1f}" fill="{color}" text-anchor="{anchor}">{label}</text>'


def arrow(x1: float, y1: float, x2: float, y2: float, color: str = INK) -> str:
    name = "ink" if color == INK else "accent"
    style = f'stroke="{color}" stroke-width="2" marker-end="url(#{name})"'
    return line(x1, y1, x2, y2, style)


def svg(width: int, height: int, items: list[str]) -> str:
    markers = "".join(
        f'<marker id="{name}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
        f'markerHeight="7" orient="auto"><path d="M0 0 10 5 0 10z" fill="{color}"/></marker>'
        for name, color in (("ink", INK), ("accent", ACCENT))
    )
    return "\n".join(
        [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
            f'width="{width}" height="{height}" font-family="Helvetica, Arial, sans-serif" '
            'font-size="20">',
            f"<defs>{markers}</defs>",
            f'<rect width="{width}" height="{height}" rx="8" fill="#ffffff"/>',
            *items,
            "</svg>",
            "",
        ]
    )


def cutting_planes() -> str:
    """Planes normal to the flow, Mach planes leaning toward +Y, and the roll angle theta."""

    def airplane(cx: float, cy: float) -> str:
        half = [(-90, 0), (-70, 9), (-40, 12), (-15, 12), (24, 62), (42, 62), (30, 12), (62, 12)]
        half += [(76, 30), (88, 30), (82, 0)]
        outline = half + [(x, -y) for x, y in reversed(half[1:-1])]
        return f'<path d="{path([(cx + x, cy - y) for x, y in outline], close=True)}" {BODY}/>'

    cy, reach = 130.0, 74.0
    plane_style = f'stroke="{ACCENT}" stroke-width="2"'
    items = []
    # Above Mach 1 the planes are x = x0 + slope * y for theta = 0.
    for cx, mach in ((130.0, 1.0), (390.0, 1.6)):
        slope = math.sqrt(mach * mach - 1.0)
        items += [airplane(cx, cy), arrow(cx - 118, cy, cx + 122, cy)]
        items += [text(cx + 114, cy + 26, "X"), text(cx, 34, "M = 1" if mach == 1 else "M &gt; 1")]
        for x0 in (-60, -30, 0, 30, 60):
            shift = slope * reach
            items.append(
                line(cx + x0 - shift, cy + reach, cx + x0 + shift, cy - reach, plane_style)
            )
        if mach > 1:
            # The Mach angle, between the flow and the last plane.
            mu, radius, x0 = math.asin(1 / mach), 34.0, cx + 60
            end = (x0 + radius * math.cos(mu), cy - radius * math.sin(mu))
            items.append(
                f'<path d="M{x0 + radius:.1f} {cy:.1f}A{radius} {radius} 0 0 0 {end[0]:.1f} '
                f'{end[1]:.1f}" fill="none" stroke="{ACCENT}" stroke-width="2"/>'
            )
            items.append(text(x0 + 47, cy - 11, "μ", ACCENT))

    # From behind, looking forward: +Y to the right and +Z up.
    cx, theta = 610.0, math.radians(35)
    wings = [(-62, -4), (62, -4), (62, 4), (-62, 4)]
    items += [
        f'<path d="{path([(cx + x, cy + y) for x, y in wings], close=True)}" {BODY}/>',
        f'<path d="{path([(cx - 4, cy), (cx - 4, cy - 36), (cx + 4, cy - 36), (cx + 4, cy)])}" '
        f"{BODY}/>",
        f'<circle cx="{cx}" cy="{cy}" r="12" {BODY}/>',
        arrow(cx, cy, cx + 84, cy),
        arrow(cx, cy, cx, cy - 78),
        text(cx + 80, cy + 26, "Y"),
        text(cx, cy - 86, "Z"),
        arrow(cx, cy, cx + 78 * math.cos(theta), cy - 78 * math.sin(theta), ACCENT),
        f'<path d="M{cx + 44:.1f} {cy:.1f}A44 44 0 0 0 {cx + 44 * math.cos(theta):.1f} '
        f'{cy - 44 * math.sin(theta):.1f}" fill="none" stroke="{ACCENT}" stroke-width="2"/>',
        text(cx + 58, cy - 12, "θ", ACCENT),
    ]
    return svg(720, 230, items)


def section_area() -> str:
    """A body with wings above its section area, with the body alone as a dashed line."""

    length, radius = 10.0, 0.6
    wing_root, wing_tip, half_span = (3.6, 6.4), (5.8, 6.9), 1.9
    stations = np.linspace(0.0, length, 201)
    fraction = stations / length
    radii = radius * (4 * fraction * (1 - fraction)) ** 0.75
    body = trimesh.creation.revolve(np.column_stack([radii, stations]), sections=96)
    # Revolve turns the profile about Z; the model needs it along X.
    body.apply_transform([[0, 0, 1, 0], [1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 0, 1]])

    def wing(side: float) -> trimesh.Trimesh:
        """A swept wing with a diamond-shaped section."""
        points: list[tuple[float, float, float]] = []
        for (front, rear), y in ((wing_root, 0.0), (wing_tip, side * half_span)):
            middle, half_thickness = (front + rear) / 2, 0.08 * (rear - front)
            points += [(front, y, 0), (middle, y, half_thickness)]
            points += [(rear, y, 0), (middle, y, -half_thickness)]
        faces = [(0, 1, 2), (0, 2, 3), (4, 6, 5), (4, 7, 6)]
        for a, b in ((0, 1), (1, 2), (2, 3), (3, 0)):
            faces += [(a, a + 4, b), (b, a + 4, b + 4)]
        mesh = trimesh.Trimesh(points, faces)
        if mesh.volume < 0:
            mesh.invert()
        return mesh

    curves = []
    with tempfile.TemporaryDirectory() as folder:
        for name, parts in (("body", [body]), ("all", [body, wing(1.0), wing(-1.0)])):
            file = Path(folder) / f"{name}.stl"
            trimesh.util.concatenate(parts).export(file)
            series = sections(file, section_count=201).series[0]
            curves.append((np.asarray(series.x), np.asarray(series.area)))

    left, scale, axis_y, center_y = 80.0, 56.0, 370.0, 128.0
    peak = max(area.max() for _, area in curves)

    def at(x: float) -> float:
        return left + scale * x

    hull = [(at(x), center_y - scale * r) for x, r in zip(stations, radii, strict=True)]
    hull += [(x, 2 * center_y - y) for x, y in reversed(hull)]
    items = []
    for side in (1, -1):
        tip = center_y - side * scale * half_span
        corners = [(wing_root[0], center_y), (wing_tip[0], tip), (wing_tip[1], tip)]
        corners.append((wing_root[1], center_y))
        items.append(f'<path d="{path([(at(x), y) for x, y in corners], close=True)}" {BODY}/>')
    items.append(f'<path d="{path(hull, close=True)}" {BODY}/>')
    # Where the leading edge comes out of the body, and the rear end of the wing.
    leading_edge = np.interp(stations, (wing_root[0], wing_tip[0]), (0.0, half_span))
    wing_start = stations[np.argmax(leading_edge > radii)]
    guide = f'stroke="{GUIDE}" stroke-width="1.5" stroke-dasharray="5 4"'
    items += [line(at(x), 24, at(x), axis_y, guide) for x in (wing_start, wing_tip[1])]
    for (x, area), style in zip(
        curves,
        (
            f'stroke="{GUIDE}" stroke-width="2" stroke-dasharray="7 5"',
            f'stroke="{BLUE}" stroke-width="3"',
        ),
        strict=True,
    ):
        points = [(at(a), axis_y - 110 * b / peak) for a, b in zip(x, area, strict=True)]
        items.append(f'<path d="{path(points)}" fill="none" {style}/>')
    items += [
        arrow(left, axis_y, at(length) + 36, axis_y),
        arrow(left, axis_y, left, axis_y - 128),
        text(at(length) + 46, axis_y + 7, "x", anchor="start"),
        text(left - 14, axis_y - 116, "S", anchor="end"),
    ]
    return svg(720, 390, items)


def mesh_error() -> str:
    """A disk and a hole with coarse and fine meshes; orange marks the area error."""

    radius, cy = 58.0, 92.0

    def polygon(cx: float, count: int) -> str:
        angles = [2 * math.pi * (i + 0.5) / count for i in range(count)]
        return path(
            [(cx + radius * math.cos(a), cy + radius * math.sin(a)) for a in angles], close=True
        )

    def circle(cx: float) -> str:
        return f"M{cx - radius} {cy}a{radius} {radius} 0 1 0 {2 * radius} 0a{radius} {radius} 0 1 0 {-2 * radius} 0Z"

    items = []
    for cx, count, hole in ((90, 7, False), (250, 20, False), (470, 7, True), (630, 20, True)):
        mesh = polygon(cx, count)
        error = f'<path d="{circle(cx)}{mesh}" fill="#f59e0b" fill-rule="evenodd"/>'
        if hole:
            plate = path(
                [(cx + a * 72, cy + b * 72) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))],
                close=True,
            )
            items.append(f'<path d="{plate}{circle(cx)}" fill="#dbe7f3" fill-rule="evenodd"/>')
            items.append(f'<path d="{plate}" fill="none" stroke="#7b94ad" stroke-width="1.5"/>')
        else:
            items.append(f'<path d="{mesh}" fill="#dbe7f3"/>')
        items.append(error)
        items.append(f'<path d="{mesh}" fill="none" stroke="#7b94ad" stroke-width="1.5"/>')
        items.append(f'<path d="{circle(cx)}" fill="none" stroke="{INK}" stroke-width="1.5"/>')
    items += [
        f'<text x="{x}" y="206" fill="{ACCENT}" font-size="30" text-anchor="middle">{sign}</text>'
        for x, sign in ((170, "−"), (550, "+"))
    ]
    return svg(720, 222, items)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "docs" / "assets")
    output = parser.parse_args().output
    output.mkdir(parents=True, exist_ok=True)
    for name, draw in (
        ("cutting-planes", cutting_planes),
        ("section-area", section_area),
        ("mesh-error", mesh_error),
    ):
        file = output / f"{name}.svg"
        file.write_text(draw(), encoding="utf-8")
        print(f"{file.name}: {file.stat().st_size / 1000:.0f} kB")


if __name__ == "__main__":
    main()

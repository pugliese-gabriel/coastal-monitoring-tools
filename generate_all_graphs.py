#!/usr/bin/env python3
import argparse
import csv
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime, timedelta, date
from pathlib import Path


@dataclass
class Row:
    dt: datetime
    v: float


@dataclass
class Extremum:
    dt: datetime
    v: float
    kind: str  # "max" or "min"


def parse_tide_rows(path: Path, offset: float) -> list[Row]:
    rows: list[Row] = []
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            raise ValueError("CSV de maré sem cabeçalho")
        for r in reader:
            dt = datetime.strptime(r["Data e hora"], "%d-%m-%Y %H:%M")
            v = float(r["Previsto (m)"]) - offset
            rows.append(Row(dt=dt, v=v))
    if not rows:
        raise ValueError("CSV de maré sem dados")
    rows.sort(key=lambda r: r.dt)
    return rows


def parse_wave_rows(path: Path) -> list[Row]:
    lines = path.read_text(encoding="utf-8").splitlines()
    header_idx = None
    for i, line in enumerate(lines):
        if line.startswith("time,"):
            header_idx = i
            break
    if header_idx is None:
        raise ValueError("CSV de ondas sem cabecalho 'time'")

    rows: list[Row] = []
    reader = csv.DictReader(lines[header_idx:])
    for r in reader:
        time_str = r.get("time")
        if not time_str or time_str == "time" or "T" not in time_str:
            continue
        try:
            dt = datetime.strptime(time_str, "%Y-%m-%dT%H:%M")
        except ValueError:
            continue
        try:
            wave = float(r.get("wave_height (m)", 0.0))
            swell = float(r.get("swell_wave_height (m)", 0.0))
        except ValueError:
            continue
        v = max(wave, swell)
        rows.append(Row(dt=dt, v=v))

    if not rows:
        raise ValueError("CSV de ondas sem dados válidos")
    rows.sort(key=lambda r: r.dt)
    return rows


def find_extrema_indices(values: list[float]) -> list[tuple[int, str]]:
    extrema: list[tuple[int, str]] = []
    last_sign = 0
    flat_start = None
    for i in range(1, len(values)):
        diff = values[i] - values[i - 1]
        if diff > 0:
            sign = 1
        elif diff < 0:
            sign = -1
        else:
            sign = 0

        if sign == 0:
            if flat_start is None:
                flat_start = i - 1
            continue

        if last_sign == 0:
            last_sign = sign
            flat_start = None
            continue

        if sign != last_sign:
            if flat_start is not None:
                idx = (flat_start + (i - 1)) // 2
            else:
                idx = i - 1
            extrema.append((idx, "max" if last_sign > 0 else "min"))
            last_sign = sign
            flat_start = None
        else:
            flat_start = None
    return extrema


def refine_extremum(rows: list[Row], idx: int) -> tuple[datetime, float]:
    if idx <= 0 or idx >= len(rows) - 1:
        return rows[idx].dt, rows[idx].v
    y1 = rows[idx - 1].v
    y0 = rows[idx].v
    y2 = rows[idx + 1].v
    a = (y2 + y1 - 2 * y0) / 2.0
    b = (y2 - y1) / 2.0
    if a == 0:
        return rows[idx].dt, rows[idx].v
    x = -b / (2 * a)
    if x < -1.0 or x > 1.0:
        return rows[idx].dt, rows[idx].v
    dt = rows[idx].dt + timedelta(hours=x)
    v = a * x * x + b * x + y0
    return dt, v


def daterange(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def format_time(dt: datetime) -> str:
    return dt.strftime("%H:%M")


def get_converter():
    if shutil.which("rsvg-convert"):
        return "rsvg"
    if shutil.which("inkscape"):
        return "inkscape"
    return None


def svg_to_png(svg_path: Path, png_path: Path, width_px: int):
    converter = get_converter()
    if converter == "rsvg":
        subprocess.run(
            ["rsvg-convert", "-w", str(width_px), "-o", str(png_path), str(svg_path)],
            check=True,
        )
    elif converter == "inkscape":
        subprocess.run(
            [
                "inkscape",
                str(svg_path),
                "--export-type=png",
                f"--export-width={width_px}",
                f"--export-filename={png_path}",
            ],
            check=True,
        )
    else:
        raise RuntimeError("Nenhum conversor SVG->PNG encontrado (rsvg-convert ou inkscape)")


def build_daily_tide_svg(
    rows: list[Row],
    out_path: Path,
    day: date,
    extrema_points: list[Extremum],
):
    width, height = 1200, 700
    margin_left, margin_right = 120, 40
    margin_top, margin_bottom = 70, 70
    bg_color = "#ffffff"
    grid_color = "#e5e7eb"
    axis_color = "#111827"
    line_color = "#2563eb"
    text_color = "#374151"
    title_color = "#111827"
    extrema_text_color = "#111827"
    circle_fill = "#ffffff"
    circle_stroke = "#111827"
    font_family = "Arial"
    grid_width = 1
    axis_width = 4
    line_width = 8
    circle_stroke_width = 1.6
    tick_cross_size = 8
    tick_cross_width = 2
    tick_cross_color = axis_color
    title_font_size = 40
    title_y = 50
    axis_label_font_size = 35
    y_label_x = 35
    tick_font_size = 35
    extrema_font_size = 40
    x_tick_hours = 3
    circle_radius = 10
    extrema_line_gap = 40
    extrema_offset_up = 54
    extrema_offset_down = 38
    label_pad_x = 8
    y_min_fixed = 0
    y_max_fixed = 3.2

    plot_w = width - margin_left - margin_right
    plot_h = height - margin_top - margin_bottom

    day_start = datetime.combine(day, datetime.min.time())
    day_end = day_start + timedelta(hours=23)

    plot_map: dict[datetime, float] = {r.dt: r.v for r in rows}
    for ex in extrema_points:
        if day_start <= ex.dt <= day_end:
            plot_map[ex.dt] = ex.v
    plot_points = sorted(plot_map.items(), key=lambda p: p[0])

    values = [v for _, v in plot_points]
    min_v = min(values)
    max_v = max(values)
    v_range = max_v - min_v
    pad = v_range * 0.08 if v_range > 0 else 0.5
    y_min = min_v - pad
    y_max = max_v + pad
    if y_min_fixed is not None and y_max_fixed is not None and y_max_fixed > y_min_fixed:
        y_min = y_min_fixed
        y_max = y_max_fixed
    y_range = y_max - y_min

    t_range = (day_end - day_start).total_seconds() or 1.0

    def x_for(t: datetime):
        return margin_left + ((t - day_start).total_seconds() / t_range) * plot_w

    def y_for(v: float):
        return margin_top + ((y_max - v) / y_range) * plot_h

    path_parts = []
    for i, (dt, v) in enumerate(plot_points):
        x = x_for(dt)
        y = y_for(v)
        cmd = "M" if i == 0 else "L"
        path_parts.append(f"{cmd} {x:.2f} {y:.2f}")
    line_path = " ".join(path_parts)

    y_ticks = 6
    y_step = y_range / (y_ticks - 1)
    y_tick_values = [y_min + i * y_step for i in range(y_ticks)]
    x_ticks = [day_start + timedelta(hours=h) for h in range(0, 24, x_tick_hours)]

    svg: list[str] = []
    svg.append(
        f"<svg xmlns='http://www.w3.org/2000/svg' width='{width}' height='{height}' viewBox='0 0 {width} {height}'>"
    )
    svg.append(f"<style>text {{ font-family: {font_family}; }}</style>")
    svg.append(f"<rect width='100%' height='100%' fill='{bg_color}' />")

    for v in y_tick_values:
        y = y_for(v)
        svg.append(
            f"<line x1='{margin_left}' y1='{y:.2f}' x2='{width - margin_right}' y2='{y:.2f}' stroke='{grid_color}' stroke-width='{grid_width}' />"
        )
        svg.append(
            f"<text x='{margin_left - 10}' y='{y + 4:.2f}' text-anchor='end' font-size='{tick_font_size}' fill='{text_color}'>{v:.2f}</text>"
        )

    for t in x_ticks:
        x = x_for(t)
        svg.append(
            f"<line x1='{x:.2f}' y1='{margin_top}' x2='{x:.2f}' y2='{height - margin_bottom}' stroke='{grid_color}' stroke-width='{grid_width}' />"
        )
        label = t.strftime("%H:%M")
        svg.append(
            f"<text x='{x:.2f}' y='{height - margin_bottom + 38}' text-anchor='middle' font-size='{tick_font_size}' fill='{text_color}'>{label}</text>"
        )

    svg.append(
        f"<line x1='{margin_left}' y1='{margin_top}' x2='{margin_left}' y2='{height - margin_bottom}' stroke='{axis_color}' stroke-width='{axis_width}' />"
    )
    svg.append(
        f"<line x1='{margin_left}' y1='{height - margin_bottom}' x2='{width - margin_right}' y2='{height - margin_bottom}' stroke='{axis_color}' stroke-width='{axis_width}' />"
    )

    for v in y_tick_values:
        y = y_for(v)
        cx = margin_left
        svg.append(
            f"<line x1='{cx - tick_cross_size/2:.2f}' y1='{y:.2f}' x2='{cx + tick_cross_size/2:.2f}' y2='{y:.2f}' stroke='{tick_cross_color}' stroke-width='{tick_cross_width}' />"
        )
        svg.append(
            f"<line x1='{cx:.2f}' y1='{y - tick_cross_size/2:.2f}' x2='{cx:.2f}' y2='{y + tick_cross_size/2:.2f}' stroke='{tick_cross_color}' stroke-width='{tick_cross_width}' />"
        )
    for t in x_ticks:
        x = x_for(t)
        cy = height - margin_bottom
        svg.append(
            f"<line x1='{x - tick_cross_size/2:.2f}' y1='{cy:.2f}' x2='{x + tick_cross_size/2:.2f}' y2='{cy:.2f}' stroke='{tick_cross_color}' stroke-width='{tick_cross_width}' />"
        )
        svg.append(
            f"<line x1='{x:.2f}' y1='{cy - tick_cross_size/2:.2f}' x2='{x:.2f}' y2='{cy + tick_cross_size/2:.2f}' stroke='{tick_cross_color}' stroke-width='{tick_cross_width}' />"
        )

    svg.append(f"<path d='{line_path}' fill='none' stroke='{line_color}' stroke-width='{line_width}' />")

    for ex in extrema_points:
        if ex.dt.date() != day:
            continue
        x = x_for(ex.dt)
        y = y_for(ex.v)
        svg.append(
            f"<circle cx='{x:.2f}' cy='{y:.2f}' r='{circle_radius}' fill='{circle_fill}' stroke='{circle_stroke}' stroke-width='{circle_stroke_width}' />"
        )
        time_label = format_time(ex.dt)
        value_label = f"{ex.v:.2f} m"
        max_len = max(len(time_label), len(value_label))
        label_width = max_len * extrema_font_size * 0.6
        x_label = x
        anchor = "middle"
        if x - label_width / 2 < margin_left + label_pad_x:
            anchor = "start"
            x_label = margin_left + label_pad_x
        elif x + label_width / 2 > width - margin_right - label_pad_x:
            anchor = "end"
            x_label = width - margin_right - label_pad_x

        ty = y - extrema_offset_up
        svg.append(
            f"<text x='{x_label:.2f}' y='{ty:.2f}' text-anchor='{anchor}' font-size='{extrema_font_size}' fill='{extrema_text_color}' font-weight='700'>"
            f"<tspan x='{x_label:.2f}' dy='0'>{time_label}</tspan>"
            f"<tspan x='{x_label:.2f}' dy='{extrema_line_gap}'>{value_label}</tspan>"
            f"</text>"
        )

    title = f"Tábua de Maré - Salvador | {day.strftime('%d/%m/%Y')}"
    svg.append(
        f"<text x='{width / 2:.1f}' y='{title_y}' text-anchor='middle' font-size='{title_font_size}' font-weight='600' fill='{title_color}'>{title}</text>"
    )
    svg.append(
        f"<text x='{y_label_x}' y='{height / 2:.1f}' text-anchor='middle' font-size='{axis_label_font_size}' fill='{text_color}' transform='rotate(-90 {y_label_x} {height / 2:.1f})'>Altura (m)</text>"
    )

    svg.append("</svg>")
    out_path.write_text("\n".join(svg), encoding="utf-8")


def build_compiled_tide_svg(
    days: list[date],
    rows_by_day: dict[date, list[Row]],
    all_rows: list[Row],
    extrema_by_day: dict[date, list[Extremum]],
    out_path: Path,
):
    width, height = 1600, 900
    margin_left, margin_right = 90, 40
    margin_top, margin_bottom = 80, 80
    bg_color = "#ffffff"
    grid_color = "#e5e7eb"
    axis_color = "#111827"
    line_color = "#2563eb"
    text_color = "#374151"
    title_color = "#111827"
    extrema_text_color = "#111827"
    circle_fill = "#ffffff"
    circle_stroke = "#111827"
    font_family = "Arial"
    grid_width = 1
    axis_width = 4
    line_width = 8
    circle_stroke_width = 1.6

    title_font_size = 40
    title_y = 50
    axis_label_font_size = 28
    y_label_x = 35
    tick_font_size = 22
    extrema_font_size = 20
    tick_cross_size = 8
    tick_cross_width = 2
    tick_cross_color = axis_color
    x_tick_hours = 12
    circle_radius = 10
    extrema_line_gap = 18
    extrema_offset_up = 30
    extrema_offset_down = 30
    day_label_font_size = tick_font_size
    day_label_color = text_color
    y_min_fixed = -0.3
    y_max_fixed = 3.2

    plot_w = width - margin_left - margin_right
    plot_h = height - margin_top - margin_bottom

    pre_start_hours = 3
    post_end_hours = 3
    t0 = datetime.combine(days[0], datetime.min.time()) - timedelta(hours=pre_start_hours)
    t1 = datetime.combine(days[-1], datetime.min.time()) + timedelta(hours=23 + post_end_hours)

    rows_window = [r for r in all_rows if t0 <= r.dt <= t1]
    if not rows_window:
        raise ValueError("Sem dados para compilado")

    plot_map: dict[datetime, float] = {r.dt: r.v for r in rows_window}
    for d in days:
        for ex in extrema_by_day.get(d, []):
            plot_map[ex.dt] = ex.v
    plot_points = sorted(plot_map.items(), key=lambda p: p[0])

    values = [v for _, v in plot_points]
    min_v = min(values)
    max_v = max(values)
    v_range = max_v - min_v
    pad = v_range * 0.08 if v_range > 0 else 0.5
    y_min = min_v - pad
    y_max = max_v + pad
    if y_min_fixed is not None and y_max_fixed is not None and y_max_fixed > y_min_fixed:
        y_min = y_min_fixed
        y_max = y_max_fixed
    y_range = y_max - y_min

    t_range = (t1 - t0).total_seconds() or 1.0

    def x_for(t: datetime):
        return margin_left + ((t - t0).total_seconds() / t_range) * plot_w

    def y_for(v: float):
        return margin_top + ((y_max - v) / y_range) * plot_h

    path_parts = []
    for i, (dt, v) in enumerate(plot_points):
        x = x_for(dt)
        y = y_for(v)
        cmd = "M" if i == 0 else "L"
        path_parts.append(f"{cmd} {x:.2f} {y:.2f}")
    line_path = " ".join(path_parts)

    y_ticks = 6
    y_step = y_range / (y_ticks - 1)
    y_tick_values = [y_min + i * y_step for i in range(y_ticks)]

    x_ticks = []
    d = datetime.combine(days[0], datetime.min.time())
    tick_end = datetime.combine(days[-1], datetime.min.time()) + timedelta(hours=23)
    while d <= tick_end:
        x_ticks.append(d)
        d += timedelta(hours=x_tick_hours)

    svg: list[str] = []
    svg.append(
        f"<svg xmlns='http://www.w3.org/2000/svg' width='{width}' height='{height}' viewBox='0 0 {width} {height}'>"
    )
    svg.append(f"<style>text {{ font-family: {font_family}; }}</style>")
    svg.append(f"<rect width='100%' height='100%' fill='{bg_color}' />")

    # Faixas de periodo (12-16 verde claro, 17-18 laranja)
    shade_green = "#a7f3d0"
    shade_orange = "#fdba74"
    shade_opacity = 0.25
    shade_start_green = t0
    shade_start_orange = datetime.combine(days[0], datetime.min.time()) + timedelta(days=5)
    shade_end_orange = t1
    xg0 = x_for(shade_start_green)
    xg1 = x_for(shade_start_orange)
    xo0 = x_for(shade_start_orange)
    xo1 = x_for(shade_end_orange)
    svg.append(
        f"<rect x='{xg0:.2f}' y='{margin_top}' width='{(xg1 - xg0):.2f}' height='{plot_h}' fill='{shade_green}' fill-opacity='{shade_opacity}' />"
    )
    svg.append(
        f"<rect x='{xo0:.2f}' y='{margin_top}' width='{(xo1 - xo0):.2f}' height='{plot_h}' fill='{shade_orange}' fill-opacity='{shade_opacity}' />"
    )

    for v in y_tick_values:
        y = y_for(v)
        svg.append(
            f"<line x1='{margin_left}' y1='{y:.2f}' x2='{width - margin_right}' y2='{y:.2f}' stroke='{grid_color}' stroke-width='{grid_width}' />"
        )
        svg.append(
            f"<text x='{margin_left - 10}' y='{y + 4:.2f}' text-anchor='end' font-size='{tick_font_size}' fill='{text_color}'>{v:.2f}</text>"
        )

    for t in x_ticks:
        x = x_for(t)
        svg.append(
            f"<line x1='{x:.2f}' y1='{margin_top}' x2='{x:.2f}' y2='{height - margin_bottom}' stroke='{grid_color}' stroke-width='{grid_width}' />"
        )
        label = t.strftime("%H:%M")
        svg.append(
            f"<text x='{x:.2f}' y='{height - margin_bottom + 22}' text-anchor='middle' font-size='{tick_font_size}' fill='{text_color}'>{label}</text>"
        )

    day_label_y = height - margin_bottom + 45
    for d in days:
        x = x_for(datetime.combine(d, datetime.min.time()))
        svg.append(
            f"<line x1='{x:.2f}' y1='{margin_top}' x2='{x:.2f}' y2='{height - margin_bottom}' stroke='#000000' stroke-width='1' stroke-dasharray='4 4' />"
        )
        svg.append(
            f"<text x='{x:.2f}' y='{day_label_y}' text-anchor='middle' font-size='{day_label_font_size}' fill='{day_label_color}' font-weight='700'>{d.strftime('%d/%m')}</text>"
        )

    svg.append(
        f"<line x1='{margin_left}' y1='{margin_top}' x2='{margin_left}' y2='{height - margin_bottom}' stroke='{axis_color}' stroke-width='{axis_width}' />"
    )
    svg.append(
        f"<line x1='{margin_left}' y1='{height - margin_bottom}' x2='{width - margin_right}' y2='{height - margin_bottom}' stroke='{axis_color}' stroke-width='{axis_width}' />"
    )

    for v in y_tick_values:
        y = y_for(v)
        cx = margin_left
        svg.append(
            f"<line x1='{cx - tick_cross_size/2:.2f}' y1='{y:.2f}' x2='{cx + tick_cross_size/2:.2f}' y2='{y:.2f}' stroke='{tick_cross_color}' stroke-width='{tick_cross_width}' />"
        )
        svg.append(
            f"<line x1='{cx:.2f}' y1='{y - tick_cross_size/2:.2f}' x2='{cx:.2f}' y2='{y + tick_cross_size/2:.2f}' stroke='{tick_cross_color}' stroke-width='{tick_cross_width}' />"
        )
    for t in x_ticks:
        x = x_for(t)
        cy = height - margin_bottom
        svg.append(
            f"<line x1='{x - tick_cross_size/2:.2f}' y1='{cy:.2f}' x2='{x + tick_cross_size/2:.2f}' y2='{cy:.2f}' stroke='{tick_cross_color}' stroke-width='{tick_cross_width}' />"
        )
        svg.append(
            f"<line x1='{x:.2f}' y1='{cy - tick_cross_size/2:.2f}' x2='{x:.2f}' y2='{cy + tick_cross_size/2:.2f}' stroke='{tick_cross_color}' stroke-width='{tick_cross_width}' />"
        )

    svg.append(f"<path d='{line_path}' fill='none' stroke='{line_color}' stroke-width='{line_width}' />")

    def place_label_x(xc: float, boxes: list[tuple[float, float, float, float]]) -> float:
        dx = max(12.0, extrema_font_size * 0.8)
        candidates = [0, dx, -dx, 2 * dx, -2 * dx]
        for off in candidates:
            x_try = xc + off
            if all(x_try < b[0] or x_try > b[2] for b in boxes):
                return x_try
        return xc

    label_boxes: list[tuple[float, float, float, float]] = []
    for d in days:
        for ex in extrema_by_day.get(d, []):
            x = x_for(ex.dt)
            y = y_for(ex.v)
            svg.append(
                f"<circle cx='{x:.2f}' cy='{y:.2f}' r='{circle_radius}' fill='{circle_fill}' stroke='{circle_stroke}' stroke-width='{circle_stroke_width}' />"
            )
            time_label = format_time(ex.dt)
            value_label = f"{ex.v:.2f} m"
            ty = y - extrema_offset_up if ex.kind == "max" else y + extrema_offset_down
            x_label = place_label_x(x, label_boxes)
            label_boxes.append((x_label - 20, x_label + 20, x_label + 20, x_label - 20))
            svg.append(
                f"<text x='{x_label:.2f}' y='{ty:.2f}' text-anchor='middle' font-size='{extrema_font_size}' fill='{extrema_text_color}' font-weight='700'>"
                f"<tspan x='{x_label:.2f}' dy='0'>{time_label}</tspan>"
                f"<tspan x='{x_label:.2f}' dy='{extrema_line_gap}'>{value_label}</tspan>"
                f"</text>"
            )

    title = f"Tábua de Maré - Salvador | {days[0].strftime('%d/%m/%Y')} a {days[-1].strftime('%d/%m/%Y')}"
    svg.append(
        f"<text x='{width / 2:.1f}' y='{title_y}' text-anchor='middle' font-size='{title_font_size}' font-weight='600' fill='{title_color}'>{title}</text>"
    )
    svg.append(
        f"<text x='{y_label_x}' y='{height / 2:.1f}' text-anchor='middle' font-size='{axis_label_font_size}' fill='{text_color}' transform='rotate(-90 {y_label_x} {height / 2:.1f})'>Altura (m)</text>"
    )

    svg.append("</svg>")
    out_path.write_text("\n".join(svg), encoding="utf-8")


def build_compiled_wave_svg(
    rows: list[Row],
    start_date: date,
    end_date: date,
    out_path: Path,
    y_min_fixed: float | None,
    y_max_fixed: float | None,
):
    width, height = 1600, 900
    margin_left, margin_right = 90, 40
    margin_top, margin_bottom = 80, 80
    bg_color = "#ffffff"
    grid_color = "#e5e7eb"
    axis_color = "#111827"
    line_color = "#2563eb"
    text_color = "#374151"
    title_color = "#111827"
    font_family = "Arial"
    grid_width = 1
    axis_width = 4
    line_width = 8

    title_font_size = 40
    title_y = 50
    axis_label_font_size = 28
    y_label_x = 35
    tick_font_size = 22
    tick_cross_size = 8
    tick_cross_width = 2
    tick_cross_color = axis_color
    x_tick_hours = 12
    day_label_font_size = tick_font_size
    day_label_color = text_color

    plot_w = width - margin_left - margin_right
    plot_h = height - margin_top - margin_bottom

    pre_start_hours = 3
    post_end_hours = 3
    t0 = datetime.combine(start_date, datetime.min.time()) - timedelta(hours=pre_start_hours)
    t1 = datetime.combine(end_date, datetime.min.time()) + timedelta(hours=23 + post_end_hours)

    rows_window = [r for r in rows if t0 <= r.dt <= t1]
    if not rows_window:
        raise ValueError("Sem dados para o periodo solicitado")

    values = [r.v for r in rows_window]
    min_v = min(values)
    max_v = max(values)
    v_range = max_v - min_v
    pad = v_range * 0.08 if v_range > 0 else 0.5
    y_min = min_v - pad
    y_max = max_v + pad
    if y_min_fixed is not None:
        y_min = y_min_fixed
    if y_max_fixed is not None:
        y_max = y_max_fixed
    y_range = y_max - y_min

    t_range = (t1 - t0).total_seconds() or 1.0

    def x_for(t: datetime):
        return margin_left + ((t - t0).total_seconds() / t_range) * plot_w

    def y_for(v: float):
        return margin_top + ((y_max - v) / y_range) * plot_h

    path_parts = []
    for i, r in enumerate(rows_window):
        x = x_for(r.dt)
        y = y_for(r.v)
        cmd = "M" if i == 0 else "L"
        path_parts.append(f"{cmd} {x:.2f} {y:.2f}")
    line_path = " ".join(path_parts)

    y_ticks = 6
    y_step = y_range / (y_ticks - 1)
    y_tick_values = [y_min + i * y_step for i in range(y_ticks)]

    x_ticks = []
    d = datetime.combine(start_date, datetime.min.time())
    tick_end = datetime.combine(end_date, datetime.min.time()) + timedelta(hours=23)
    while d <= tick_end:
        x_ticks.append(d)
        d += timedelta(hours=x_tick_hours)

    svg: list[str] = []
    svg.append(
        f"<svg xmlns='http://www.w3.org/2000/svg' width='{width}' height='{height}' viewBox='0 0 {width} {height}'>"
    )
    svg.append(f"<style>text {{ font-family: {font_family}; }}</style>")
    svg.append(f"<rect width='100%' height='100%' fill='{bg_color}' />")

    for v in y_tick_values:
        y = y_for(v)
        svg.append(
            f"<line x1='{margin_left}' y1='{y:.2f}' x2='{width - margin_right}' y2='{y:.2f}' stroke='{grid_color}' stroke-width='{grid_width}' />"
        )
        svg.append(
            f"<text x='{margin_left - 10}' y='{y + 4:.2f}' text-anchor='end' font-size='{tick_font_size}' fill='{text_color}'>{v:.2f}</text>"
        )

    for t in x_ticks:
        x = x_for(t)
        svg.append(
            f"<line x1='{x:.2f}' y1='{margin_top}' x2='{x:.2f}' y2='{height - margin_bottom}' stroke='{grid_color}' stroke-width='{grid_width}' />"
        )
        label = t.strftime("%H:%M")
        svg.append(
            f"<text x='{x:.2f}' y='{height - margin_bottom + 22}' text-anchor='middle' font-size='{tick_font_size}' fill='{text_color}'>{label}</text>"
        )

    day_label_y = height - margin_bottom + 45
    for d in daterange(start_date, end_date):
        x = x_for(datetime.combine(d, datetime.min.time()))
        svg.append(
            f"<line x1='{x:.2f}' y1='{margin_top}' x2='{x:.2f}' y2='{height - margin_bottom}' stroke='#000000' stroke-width='1' stroke-dasharray='4 4' />"
        )
        svg.append(
            f"<text x='{x:.2f}' y='{day_label_y}' text-anchor='middle' font-size='{day_label_font_size}' fill='{day_label_color}' font-weight='700'>{d.strftime('%d/%m')}</text>"
        )

    svg.append(
        f"<line x1='{margin_left}' y1='{margin_top}' x2='{margin_left}' y2='{height - margin_bottom}' stroke='{axis_color}' stroke-width='{axis_width}' />"
    )
    svg.append(
        f"<line x1='{margin_left}' y1='{height - margin_bottom}' x2='{width - margin_right}' y2='{height - margin_bottom}' stroke='{axis_color}' stroke-width='{axis_width}' />"
    )

    for v in y_tick_values:
        y = y_for(v)
        cx = margin_left
        svg.append(
            f"<line x1='{cx - tick_cross_size/2:.2f}' y1='{y:.2f}' x2='{cx + tick_cross_size/2:.2f}' y2='{y:.2f}' stroke='{tick_cross_color}' stroke-width='{tick_cross_width}' />"
        )
        svg.append(
            f"<line x1='{cx:.2f}' y1='{y - tick_cross_size/2:.2f}' x2='{cx:.2f}' y2='{y + tick_cross_size/2:.2f}' stroke='{tick_cross_color}' stroke-width='{tick_cross_width}' />"
        )
    for t in x_ticks:
        x = x_for(t)
        cy = height - margin_bottom
        svg.append(
            f"<line x1='{x - tick_cross_size/2:.2f}' y1='{cy:.2f}' x2='{x + tick_cross_size/2:.2f}' y2='{cy:.2f}' stroke='{tick_cross_color}' stroke-width='{tick_cross_width}' />"
        )
        svg.append(
            f"<line x1='{x:.2f}' y1='{cy - tick_cross_size/2:.2f}' x2='{x:.2f}' y2='{cy + tick_cross_size/2:.2f}' stroke='{tick_cross_color}' stroke-width='{tick_cross_width}' />"
        )

    svg.append(f"<path d='{line_path}' fill='none' stroke='{line_color}' stroke-width='{line_width}' />")

    title = f"Ondas - Salvador | {start_date.strftime('%d/%m/%Y')} a {end_date.strftime('%d/%m/%Y')}"
    svg.append(
        f"<text x='{width / 2:.1f}' y='{title_y}' text-anchor='middle' font-size='{title_font_size}' font-weight='600' fill='{title_color}'>{title}</text>"
    )
    svg.append(
        f"<text x='{y_label_x}' y='{height / 2:.1f}' text-anchor='middle' font-size='{axis_label_font_size}' fill='{text_color}' transform='rotate(-90 {y_label_x} {height / 2:.1f})'>Altura (m)</text>"
    )

    svg.append("</svg>")
    out_path.write_text("\n".join(svg), encoding="utf-8")


def build_combined_svg(
    tide_rows: list[Row],
    wave_rows: list[Row],
    start_date: date,
    end_date: date,
    out_path: Path,
    tide_y_min: float | None,
    tide_y_max: float | None,
    wave_y_min: float | None,
    wave_y_max: float | None,
):
    width, height = 1600, 900
    margin_left, margin_right = 90, 90
    margin_top, margin_bottom = 80, 80
    bg_color = "#ffffff"
    grid_color = "#e5e7eb"
    axis_color = "#111827"
    tide_color = "#2563eb"
    wave_color = "#f97316"
    text_color = "#374151"
    title_color = "#111827"
    extrema_text_color = "#111827"
    circle_fill = "#ffffff"
    circle_stroke = "#111827"
    font_family = "Arial"
    grid_width = 1
    axis_width = 4
    line_width = 8
    circle_stroke_width = 1.6

    title_font_size = 40
    title_y = 50
    axis_label_font_size = 28
    y_label_left_x = 35
    y_label_right_x = width - 35
    tick_font_size = 22
    extrema_font_size = 20
    tick_cross_size = 8
    tick_cross_width = 2
    tick_cross_color = axis_color
    x_tick_hours = 12
    day_label_font_size = tick_font_size
    day_label_color = text_color
    circle_radius = 10
    extrema_line_gap = 18
    extrema_offset_up = 30
    extrema_offset_down = 30

    plot_w = width - margin_left - margin_right
    plot_h = height - margin_top - margin_bottom

    pre_start_hours = 3
    post_end_hours = 3
    t0 = datetime.combine(start_date, datetime.min.time()) - timedelta(hours=pre_start_hours)
    t1 = datetime.combine(end_date, datetime.min.time()) + timedelta(hours=23 + post_end_hours)

    tide_window = [r for r in tide_rows if t0 <= r.dt <= t1]
    wave_window = [r for r in wave_rows if t0 <= r.dt <= t1]
    if not tide_window or not wave_window:
        raise ValueError("Sem dados suficientes para o período solicitado")

    tide_values = [r.v for r in tide_window]
    tide_extrema: list[Extremum] = []
    for idx, kind in find_extrema_indices(tide_values):
        dt, v = refine_extremum(tide_window, idx)
        if datetime.combine(start_date, datetime.min.time()) <= dt <= datetime.combine(end_date, datetime.min.time()) + timedelta(hours=23):
            tide_extrema.append(Extremum(dt=dt, v=v, kind=kind))

    def compute_range(values: list[float], y_min_fixed: float | None, y_max_fixed: float | None):
        min_v = min(values)
        max_v = max(values)
        v_range = max_v - min_v
        pad = v_range * 0.08 if v_range > 0 else 0.5
        y_min = min_v - pad
        y_max = max_v + pad
        if y_min_fixed is not None:
            y_min = y_min_fixed
        if y_max_fixed is not None:
            y_max = y_max_fixed
        return y_min, y_max

    tide_y_min_calc, tide_y_max_calc = compute_range([r.v for r in tide_window], tide_y_min, tide_y_max)
    wave_y_min_calc, wave_y_max_calc = compute_range([r.v for r in wave_window], wave_y_min, wave_y_max)

    tide_range = tide_y_max_calc - tide_y_min_calc
    wave_range = wave_y_max_calc - wave_y_min_calc
    t_range = (t1 - t0).total_seconds() or 1.0

    def x_for(t: datetime):
        return margin_left + ((t - t0).total_seconds() / t_range) * plot_w

    def y_tide(v: float):
        return margin_top + ((tide_y_max_calc - v) / tide_range) * plot_h

    def y_wave(v: float):
        return margin_top + ((wave_y_max_calc - v) / wave_range) * plot_h

    tide_path = []
    for i, r in enumerate(tide_window):
        x = x_for(r.dt)
        y = y_tide(r.v)
        cmd = "M" if i == 0 else "L"
        tide_path.append(f"{cmd} {x:.2f} {y:.2f}")
    wave_path = []
    for i, r in enumerate(wave_window):
        x = x_for(r.dt)
        y = y_wave(r.v)
        cmd = "M" if i == 0 else "L"
        wave_path.append(f"{cmd} {x:.2f} {y:.2f}")

    y_ticks = 6
    tide_step = tide_range / (y_ticks - 1)
    wave_step = wave_range / (y_ticks - 1)
    tide_tick_values = [tide_y_min_calc + i * tide_step for i in range(y_ticks)]
    wave_tick_values = [wave_y_min_calc + i * wave_step for i in range(y_ticks)]

    x_ticks = []
    d = datetime.combine(start_date, datetime.min.time())
    tick_end = datetime.combine(end_date, datetime.min.time()) + timedelta(hours=23)
    while d <= tick_end:
        x_ticks.append(d)
        d += timedelta(hours=x_tick_hours)

    svg: list[str] = []
    svg.append(
        f"<svg xmlns='http://www.w3.org/2000/svg' width='{width}' height='{height}' viewBox='0 0 {width} {height}'>"
    )
    svg.append(f"<style>text {{ font-family: {font_family}; }}</style>")
    svg.append(f"<rect width='100%' height='100%' fill='{bg_color}' />")

    for i, v in enumerate(tide_tick_values):
        y = y_tide(v)
        svg.append(
            f"<line x1='{margin_left}' y1='{y:.2f}' x2='{width - margin_right}' y2='{y:.2f}' stroke='{grid_color}' stroke-width='{grid_width}' />"
        )
        svg.append(
            f"<text x='{margin_left - 10}' y='{y + 4:.2f}' text-anchor='end' font-size='{tick_font_size}' fill='{text_color}'>{v:.2f}</text>"
        )
        cx = margin_left
        svg.append(
            f"<line x1='{cx - tick_cross_size/2:.2f}' y1='{y:.2f}' x2='{cx + tick_cross_size/2:.2f}' y2='{y:.2f}' stroke='{tick_cross_color}' stroke-width='{tick_cross_width}' />"
        )
        svg.append(
            f"<line x1='{cx:.2f}' y1='{y - tick_cross_size/2:.2f}' x2='{cx:.2f}' y2='{y + tick_cross_size/2:.2f}' stroke='{tick_cross_color}' stroke-width='{tick_cross_width}' />"
        )

        v_right = wave_tick_values[i]
        svg.append(
            f"<text x='{width - margin_right + 10}' y='{y + 4:.2f}' text-anchor='start' font-size='{tick_font_size}' fill='{text_color}'>{v_right:.2f}</text>"
        )
        cxr = width - margin_right
        svg.append(
            f"<line x1='{cxr - tick_cross_size/2:.2f}' y1='{y:.2f}' x2='{cxr + tick_cross_size/2:.2f}' y2='{y:.2f}' stroke='{tick_cross_color}' stroke-width='{tick_cross_width}' />"
        )
        svg.append(
            f"<line x1='{cxr:.2f}' y1='{y - tick_cross_size/2:.2f}' x2='{cxr:.2f}' y2='{y + tick_cross_size/2:.2f}' stroke='{tick_cross_color}' stroke-width='{tick_cross_width}' />"
        )

    for t in x_ticks:
        x = x_for(t)
        svg.append(
            f"<line x1='{x:.2f}' y1='{margin_top}' x2='{x:.2f}' y2='{height - margin_bottom}' stroke='{grid_color}' stroke-width='{grid_width}' />"
        )
        label = t.strftime("%H:%M")
        svg.append(
            f"<text x='{x:.2f}' y='{height - margin_bottom + 22}' text-anchor='middle' font-size='{tick_font_size}' fill='{text_color}'>{label}</text>"
        )
        cy = height - margin_bottom
        svg.append(
            f"<line x1='{x - tick_cross_size/2:.2f}' y1='{cy:.2f}' x2='{x + tick_cross_size/2:.2f}' y2='{cy:.2f}' stroke='{tick_cross_color}' stroke-width='{tick_cross_width}' />"
        )
        svg.append(
            f"<line x1='{x:.2f}' y1='{cy - tick_cross_size/2:.2f}' x2='{x:.2f}' y2='{cy + tick_cross_size/2:.2f}' stroke='{tick_cross_color}' stroke-width='{tick_cross_width}' />"
        )

    day_label_y = height - margin_bottom + 45
    for d in daterange(start_date, end_date):
        x = x_for(datetime.combine(d, datetime.min.time()))
        svg.append(
            f"<line x1='{x:.2f}' y1='{margin_top}' x2='{x:.2f}' y2='{height - margin_bottom}' stroke='#000000' stroke-width='1' stroke-dasharray='4 4' />"
        )
        svg.append(
            f"<text x='{x:.2f}' y='{day_label_y}' text-anchor='middle' font-size='{day_label_font_size}' fill='{day_label_color}' font-weight='700'>{d.strftime('%d/%m')}</text>"
        )

    svg.append(
        f"<line x1='{margin_left}' y1='{margin_top}' x2='{margin_left}' y2='{height - margin_bottom}' stroke='{axis_color}' stroke-width='{axis_width}' />"
    )
    svg.append(
        f"<line x1='{width - margin_right}' y1='{margin_top}' x2='{width - margin_right}' y2='{height - margin_bottom}' stroke='{axis_color}' stroke-width='{axis_width}' />"
    )
    svg.append(
        f"<line x1='{margin_left}' y1='{height - margin_bottom}' x2='{width - margin_right}' y2='{height - margin_bottom}' stroke='{axis_color}' stroke-width='{axis_width}' />"
    )

    svg.append(f"<path d='{' '.join(tide_path)}' fill='none' stroke='{tide_color}' stroke-width='{line_width}' />")
    svg.append(f"<path d='{' '.join(wave_path)}' fill='none' stroke='{wave_color}' stroke-width='{line_width}' />")

    def place_label_x(xc: float, boxes: list[tuple[float, float, float, float]]) -> float:
        dx = max(12.0, extrema_font_size * 0.8)
        candidates = [0, dx, -dx, 2 * dx, -2 * dx]
        for off in candidates:
            x_try = xc + off
            if all(x_try < b[0] or x_try > b[2] for b in boxes):
                return x_try
        return xc

    label_boxes: list[tuple[float, float, float, float]] = []
    for ex in tide_extrema:
        x = x_for(ex.dt)
        y = y_tide(ex.v)
        svg.append(
            f"<circle cx='{x:.2f}' cy='{y:.2f}' r='{circle_radius}' fill='{circle_fill}' stroke='{circle_stroke}' stroke-width='{circle_stroke_width}' />"
        )
        time_label = format_time(ex.dt)
        value_label = f"{ex.v:.2f} m"
        ty = y - extrema_offset_up if ex.kind == "max" else y + extrema_offset_down
        x_label = place_label_x(x, label_boxes)
        label_boxes.append((x_label - 20, x_label + 20, x_label + 20, x_label - 20))
        svg.append(
            f"<text x='{x_label:.2f}' y='{ty:.2f}' text-anchor='middle' font-size='{extrema_font_size}' fill='{extrema_text_color}' font-weight='700'>"
            f"<tspan x='{x_label:.2f}' dy='0'>{time_label}</tspan>"
            f"<tspan x='{x_label:.2f}' dy='{extrema_line_gap}'>{value_label}</tspan>"
            f"</text>"
        )

    title = f"Maré e Ondas - Salvador | {start_date.strftime('%d/%m/%Y')} a {end_date.strftime('%d/%m/%Y')}"
    svg.append(
        f"<text x='{width / 2:.1f}' y='{title_y}' text-anchor='middle' font-size='{title_font_size}' font-weight='600' fill='{title_color}'>{title}</text>"
    )
    svg.append(
        f"<text x='{y_label_left_x}' y='{height / 2:.1f}' text-anchor='middle' font-size='{axis_label_font_size}' fill='{text_color}' transform='rotate(-90 {y_label_left_x} {height / 2:.1f})'>Maré (m)</text>"
    )
    svg.append(
        f"<text x='{y_label_right_x}' y='{height / 2:.1f}' text-anchor='middle' font-size='{axis_label_font_size}' fill='{text_color}' transform='rotate(90 {y_label_right_x} {height / 2:.1f})'>Ondas (m)</text>"
    )

    legend_x = width - margin_right - 200
    legend_y = margin_top + 10
    svg.append(
        f"<line x1='{legend_x}' y1='{legend_y}' x2='{legend_x + 40}' y2='{legend_y}' stroke='{tide_color}' stroke-width='{line_width}' />"
    )
    svg.append(
        f"<text x='{legend_x + 50}' y='{legend_y + 6}' font-size='{tick_font_size}' fill='{text_color}'>Maré</text>"
    )
    legend_y2 = legend_y + 26
    svg.append(
        f"<line x1='{legend_x}' y1='{legend_y2}' x2='{legend_x + 40}' y2='{legend_y2}' stroke='{wave_color}' stroke-width='{line_width}' />"
    )
    svg.append(
        f"<text x='{legend_x + 50}' y='{legend_y2 + 6}' font-size='{tick_font_size}' fill='{text_color}'>Ondas</text>"
    )

    svg.append("</svg>")
    out_path.write_text("\n".join(svg), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tide-csv", type=Path, required=True)
    parser.add_argument("--wave-csv", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--start", type=str, default="2026-02-12")
    parser.add_argument("--end", type=str, default="2026-02-18")
    parser.add_argument("--offset", type=float, default=5.860)
    parser.add_argument("--width", type=int, default=2000)
    parser.add_argument("--format", type=str, choices=["svg", "png"], default="png")
    parser.add_argument("--no-daily", action="store_true")
    parser.add_argument("--no-compiled-tide", action="store_true")
    parser.add_argument("--no-compiled-wave", action="store_true")
    parser.add_argument("--no-combined", action="store_true")
    parser.add_argument("--tide-y-min", type=float, default=-0.3)
    parser.add_argument("--tide-y-max", type=float, default=3.2)
    parser.add_argument("--wave-y-min", type=float, default=None)
    parser.add_argument("--wave-y-max", type=float, default=None)
    args = parser.parse_args()

    tide_rows = parse_tide_rows(args.tide_csv, args.offset)
    wave_rows = parse_wave_rows(args.wave_csv)
    start_date = datetime.strptime(args.start, "%Y-%m-%d").date()
    end_date = datetime.strptime(args.end, "%Y-%m-%d").date()

    args.out_dir.mkdir(parents=True, exist_ok=True)

    # Index rows by day
    by_day: dict[date, list[Row]] = {}
    for r in tide_rows:
        by_day.setdefault(r.dt.date(), []).append(r)

    # Extrema por dia (com 1h de padding)
    extrema_by_day: dict[date, list[Extremum]] = {}
    all_rows = tide_rows
    for d in daterange(start_date, end_date):
        day_rows = by_day.get(d, [])
        if not day_rows:
            continue
        day_start = datetime.combine(d, datetime.min.time())
        day_end = day_start + timedelta(hours=23)
        ext_rows = [r for r in all_rows if day_start - timedelta(hours=1) <= r.dt <= day_end + timedelta(hours=1)]
        ext_rows.sort(key=lambda r: r.dt)
        ext_values = [r.v for r in ext_rows]
        ext_extrema = find_extrema_indices(ext_values)

        extrema_points: list[Extremum] = []
        for ex_i, ex_kind in ext_extrema:
            ex_row = ext_rows[ex_i]
            if day_start <= ex_row.dt <= day_end:
                dt, v = refine_extremum(ext_rows, ex_i)
                extrema_points.append(Extremum(dt=dt, v=v, kind=ex_kind))

        if not extrema_points:
            values = [r.v for r in day_rows]
            fallback = find_extrema_indices(values)
            for idx, kind in fallback:
                dt, v = refine_extremum(day_rows, idx)
                extrema_points.append(Extremum(dt=dt, v=v, kind=kind))

        extrema_by_day[d] = extrema_points

        if not args.no_daily:
            svg_path = args.out_dir / f"mare_{d.strftime('%Y-%m-%d')}.svg"
            build_daily_tide_svg(day_rows, svg_path, d, extrema_points=extrema_points)
            if args.format == "png":
                png_path = args.out_dir / f"mare_{d.strftime('%Y-%m-%d')}.png"
                svg_to_png(svg_path, png_path, args.width)
                svg_path.unlink(missing_ok=True)

    days = [d for d in daterange(start_date, end_date) if d in by_day]
    if days and not args.no_compiled_tide:
        compiled_svg = args.out_dir / f"mare_compilado_{start_date.strftime('%Y-%m-%d')}_a_{end_date.strftime('%Y-%m-%d')}.svg"
        build_compiled_tide_svg(days, by_day, tide_rows, extrema_by_day, compiled_svg)
        if args.format == "png":
            compiled_png = args.out_dir / f"mare_compilado_{start_date.strftime('%Y-%m-%d')}_a_{end_date.strftime('%Y-%m-%d')}.png"
            svg_to_png(compiled_svg, compiled_png, args.width)
            compiled_svg.unlink(missing_ok=True)

    if not args.no_compiled_wave:
        wave_svg = args.out_dir / f"ondas_compilado_{start_date.strftime('%Y-%m-%d')}_a_{end_date.strftime('%Y-%m-%d')}.svg"
        build_compiled_wave_svg(wave_rows, start_date, end_date, wave_svg, args.wave_y_min, args.wave_y_max)
        if args.format == "png":
            wave_png = args.out_dir / f"ondas_compilado_{start_date.strftime('%Y-%m-%d')}_a_{end_date.strftime('%Y-%m-%d')}.png"
            svg_to_png(wave_svg, wave_png, args.width)
            wave_svg.unlink(missing_ok=True)

    if not args.no_combined:
        combo_svg = args.out_dir / f"mare_ondas_compilado_{start_date.strftime('%Y-%m-%d')}_a_{end_date.strftime('%Y-%m-%d')}.svg"
        build_combined_svg(
            tide_rows,
            wave_rows,
            start_date,
            end_date,
            combo_svg,
            args.tide_y_min,
            args.tide_y_max,
            args.wave_y_min,
            args.wave_y_max,
        )
        if args.format == "png":
            combo_png = args.out_dir / f"mare_ondas_compilado_{start_date.strftime('%Y-%m-%d')}_a_{end_date.strftime('%Y-%m-%d')}.png"
            svg_to_png(combo_svg, combo_png, args.width)
            combo_svg.unlink(missing_ok=True)

    print(f"Saidas em: {args.out_dir.resolve()}")


if __name__ == "__main__":
    main()

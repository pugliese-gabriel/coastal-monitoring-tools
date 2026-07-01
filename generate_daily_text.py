#!/usr/bin/env python3
import argparse
import csv
from dataclasses import dataclass
from datetime import datetime, timedelta, date
from pathlib import Path


@dataclass
class TideRow:
    dt: datetime
    v: float


@dataclass
class WaveRow:
    dt: datetime
    wave: float
    swell: float
    direction: float | None


@dataclass
class Extremum:
    dt: datetime
    v: float
    kind: str  # "max" or "min"


def parse_tide_rows(path: Path, offset: float) -> list[TideRow]:
    rows: list[TideRow] = []
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            raise ValueError("CSV de maré sem cabeçalho")
        for r in reader:
            dt = datetime.strptime(r["Data e hora"], "%d-%m-%Y %H:%M")
            v = float(r["Previsto (m)"]) - offset
            rows.append(TideRow(dt=dt, v=v))
    if not rows:
        raise ValueError("CSV de maré sem dados")
    rows.sort(key=lambda r: r.dt)
    return rows


def parse_wave_rows(path: Path) -> list[WaveRow]:
    rows: list[WaveRow] = []
    with path.open("r", encoding="utf-8") as f:
        lines = f.read().splitlines()
    header_idx = None
    for i, line in enumerate(lines):
        if line.startswith("time,"):
            header_idx = i
            break
    if header_idx is None:
        raise ValueError("CSV de ondas sem cabeçalho 'time'")
    reader = csv.DictReader(lines[header_idx:])
    for r in reader:
        if not r.get("time") or r.get("time") == "time":
            continue
        time_str = r["time"]
        if "T" not in time_str:
            continue
        try:
            dt = datetime.strptime(time_str, "%Y-%m-%dT%H:%M")
        except ValueError:
            continue
        wave = float(r.get("wave_height (m)", 0.0))
        swell = float(r.get("swell_wave_height (m)", 0.0))
        direction = None
        if "wave_direction (°)" in r and r.get("wave_direction (°)") not in (None, ""):
            try:
                direction = float(r["wave_direction (°)"])
            except ValueError:
                direction = None
        rows.append(WaveRow(dt=dt, wave=wave, swell=swell, direction=direction))
    if not rows:
        raise ValueError("CSV de ondas sem dados")
    rows.sort(key=lambda r: r.dt)
    return rows


def find_extrema_indices(values: list[float]) -> list[tuple[int, str]]:
    # Detecta máximos/mínimos locais pela troca de sinal da diferença.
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


def refine_extremum(rows: list[TideRow], idx: int) -> tuple[datetime, float]:
    # Interpolação parabólica para refinar o horário do extremo (dados horários).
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


def build_tide_extrema(rows: list[TideRow]) -> list[Extremum]:
    values = [r.v for r in rows]
    extrema_indices = find_extrema_indices(values)
    extrema: list[Extremum] = []
    for idx, kind in extrema_indices:
        dt, v = refine_extremum(rows, idx)
        extrema.append(Extremum(dt=dt, v=v, kind=kind))
    return extrema


def group_by_day(items: list, dt_attr: str):
    out: dict[date, list] = {}
    for item in items:
        dt = getattr(item, dt_attr)
        out.setdefault(dt.date(), []).append(item)
    return out


def fmt_m(v: float) -> str:
    return f"{v:.2f}".replace(".", ",")


def fmt_time(dt: datetime) -> str:
    return dt.strftime("%H:%M")


def daterange(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def find_wave_peaks(day_rows: list[WaveRow]) -> list[WaveRow]:
    if not day_rows:
        return []
    values = [max(r.wave, r.swell) for r in day_rows]
    extrema = find_extrema_indices(values)
    peaks = [day_rows[idx] for idx, kind in extrema if kind == "max"]
    if not peaks:
        # Se não houver máximo local, usa o máximo diário.
        peaks = [max(day_rows, key=lambda r: max(r.wave, r.swell))]
    # Mantém os 2 maiores picos
    peaks.sort(key=lambda r: max(r.wave, r.swell), reverse=True)
    return peaks[:2]


def match_peaks_with_high_tides(
    high_tides: list[Extremum],
    wave_peaks: list[WaveRow],
    window_minutes: int,
) -> list[tuple[Extremum, WaveRow]]:
    matches: list[tuple[Extremum, WaveRow]] = []
    for ht in high_tides:
        best = None
        best_diff = None
        for wp in wave_peaks:
            diff = abs((wp.dt - ht.dt).total_seconds()) / 60.0
            if best_diff is None or diff < best_diff:
                best_diff = diff
                best = wp
        if best is not None and best_diff is not None and best_diff <= window_minutes:
            matches.append((ht, best))
    return matches


def deg_to_compass_pt(deg: float | None) -> str | None:
    if deg is None:
        return None
    directions = ["Norte", "Nordeste", "Leste", "Sudeste", "Sul", "Sudoeste", "Oeste", "Noroeste"]
    idx = int(((deg % 360) + 22.5) // 45) % 8
    return directions[idx]


def circular_mean_deg(values: list[float]) -> float | None:
    if not values:
        return None
    import math
    x = 0.0
    y = 0.0
    for v in values:
        rad = math.radians(v % 360)
        x += math.cos(rad)
        y += math.sin(rad)
    if x == 0.0 and y == 0.0:
        return None
    ang = math.degrees(math.atan2(y, x))
    return ang % 360


def build_daily_text(
    day: date,
    tide_min: float,
    tide_max: float,
    tide_amp: float,
    wave_max: float,
    high_tides: list[Extremum],
    wave_peaks: list[WaveRow],
    window_minutes: int,
    closing: str,
    mode: str,
    wave_high: float,
    tide_high_threshold: float | None,
    coincidence_with_max_wave: bool,
    wave_dir_label: str | None,
) -> str:
    # Texto-base do dia
    parts: list[str] = []
    if wave_dir_label:
        parts.append(
            f"Para amanhã ({day.strftime('%d/%m')}), espera-se ondas de {wave_dir_label} com altura de até {fmt_m(wave_max)} m."
        )
    else:
        parts.append(
            f"Para amanhã ({day.strftime('%d/%m')}), espera-se ondas com altura de até {fmt_m(wave_max)} m."
        )

    matches = match_peaks_with_high_tides(high_tides, wave_peaks, window_minutes)

    if mode == "detalhado":
        parts.append(
            f"A maré terá variação de {fmt_m(tide_amp)} m (mínima de {fmt_m(tide_min)} m e"
            f" máxima de {fmt_m(tide_max)} m) ao longo do dia."
        )
        if matches:
            times = ", ".join(fmt_time(ht.dt) for ht, _ in matches)
            best_peak = max((wp for _, wp in matches), key=lambda r: r.wave)
            parts.append(
                f"Picos de onda próximos às marés altas de {times}"
                f" (onda {fmt_m(best_peak.wave)} m, swell {fmt_m(best_peak.swell)} m)."
            )
        else:
            parts.append(
                f"Não há pico de onda coincidindo com maré alta dentro de {window_minutes} min."
            )
    else:
        # Modo resumido com foco em defesa civil (sem amplitude numérica da maré)
        tide_very_high = tide_high_threshold is not None and tide_max >= tide_high_threshold
        wave_is_high = wave_max >= wave_high

        if tide_very_high and wave_is_high:
            parts.append("Maré e ondas elevadas.")
        elif tide_very_high and not wave_is_high:
            parts.append("Maré com valores altos, mas ondas dentro da normalidade.")
        elif wave_is_high and not tide_very_high:
            parts.append("Maré dentro da normalidade, mas ondas elevadas.")
        else:
            parts.append("Maré e ondas com valores dentro da normalidade.")

        if coincidence_with_max_wave:
            parts.append("Há coincidência entre pico de onda e maré alta.")
        else:
            parts.append("Não há coincidência entre pico de onda e maré alta.")

        if coincidence_with_max_wave:
            risk = "alto" if (tide_very_high and wave_is_high) else "moderado"
        else:
            risk = "moderado" if tide_very_high else "baixo"

        parts.append(f"Risco {risk}.")

    if closing:
        parts.append(closing)

    return " ".join(p.strip() for p in parts if p.strip())


def main():
    parser = argparse.ArgumentParser(description="Gera textos diários cruzando ondas e maré.")
    parser.add_argument("tide_csv", type=Path, help="CSV da maré (IBGE)")
    parser.add_argument("wave_csv", type=Path, help="CSV de ondas (Open-Meteo)")
    parser.add_argument("--start", type=str, required=True, help="Data inicial (YYYY-MM-DD)")
    parser.add_argument("--end", type=str, required=True, help="Data final (YYYY-MM-DD)")
    parser.add_argument("--offset", type=float, default=5.860, help="Offset da maré")
    parser.add_argument("--window-minutes", type=int, default=90, help="Janela para cruzar pico com maré alta")
    parser.add_argument("--wave-high", type=float, default=1.5, help="Limiar de onda alta (m)")
    parser.add_argument(
        "--tide-high-percentile",
        type=float,
        default=0.80,
        help="Percentil para considerar maré muito alta (0-1, aplicado ao período)",
    )
    parser.add_argument(
        "--mode",
        type=str,
        choices=["civil", "detalhado"],
        default="civil",
        help="Formato do texto (civil = resumido, detalhado = inclui amplitude da maré)",
    )
    parser.add_argument(
        "--closing",
        type=str,
        default="",
        help="Frase final do texto (opcional)",
    )
    parser.add_argument("--out", type=Path, default=None, help="Arquivo de saída (opcional)")

    args = parser.parse_args()
    start = datetime.strptime(args.start, "%Y-%m-%d").date()
    end = datetime.strptime(args.end, "%Y-%m-%d").date()

    tide_rows = parse_tide_rows(args.tide_csv, args.offset)
    wave_rows = parse_wave_rows(args.wave_csv)

    tide_extrema = build_tide_extrema(tide_rows)
    tide_by_day = group_by_day(tide_rows, "dt")
    wave_by_day = group_by_day(wave_rows, "dt")

    # Calcula referência de maré muito alta no período analisado
    daily_high_tides: list[float] = []
    for d in daterange(start, end):
        day_extrema = [ex for ex in tide_extrema if ex.kind == "max" and ex.dt.date() == d]
        if day_extrema:
            daily_high_tides.append(max(ex.v for ex in day_extrema))
    tide_high_threshold = None
    if daily_high_tides:
        daily_high_tides.sort()
        p = max(0.0, min(1.0, args.tide_high_percentile))
        k = (len(daily_high_tides) - 1) * p
        f = int(k)
        c = min(f + 1, len(daily_high_tides) - 1)
        if f == c:
            tide_high_threshold = daily_high_tides[f]
        else:
            tide_high_threshold = daily_high_tides[f] * (c - k) + daily_high_tides[c] * (k - f)

    lines: list[str] = []
    for d in daterange(start, end):
        tide_day = tide_by_day.get(d, [])
        wave_day = wave_by_day.get(d, [])
        if not tide_day or not wave_day:
            continue
        tide_vals = [r.v for r in tide_day]
        tide_min = min(tide_vals)
        tide_max = max(tide_vals)
        tide_amp = tide_max - tide_min
        wave_vals = [r.wave for r in wave_day]
        wave_eff_vals = [max(r.wave, r.swell) for r in wave_day]
        wave_max = max(wave_eff_vals)
        high_tides = [ex for ex in tide_extrema if ex.kind == "max" and ex.dt.date() == d]
        wave_peaks = find_wave_peaks(wave_day)
        wave_max_times = [r.dt for r in wave_day if abs(max(r.wave, r.swell) - wave_max) < 1e-6]
        wave_dir_label = None
        wave_max_dirs = [r.direction for r in wave_day if abs(max(r.wave, r.swell) - wave_max) < 1e-6 and r.direction is not None]
        mean_dir = circular_mean_deg([d for d in wave_max_dirs if d is not None])
        wave_dir_label = deg_to_compass_pt(mean_dir)
        coincidence_with_max_wave = False
        if high_tides and wave_max_times:
            for ht in high_tides:
                if any(abs((t - ht.dt).total_seconds()) / 60.0 <= args.window_minutes for t in wave_max_times):
                    coincidence_with_max_wave = True
                    break

        text = build_daily_text(
            d,
            tide_min,
            tide_max,
            tide_amp,
            wave_max,
            high_tides,
            wave_peaks,
            args.window_minutes,
            args.closing,
            args.mode,
            args.wave_high,
            tide_high_threshold,
            coincidence_with_max_wave,
            wave_dir_label,
        )
        lines.append(text)

    output = "\n".join(lines)
    if args.out:
        args.out.write_text(output + "\n", encoding="utf-8")
    else:
        print(output)


if __name__ == "__main__":
    main()

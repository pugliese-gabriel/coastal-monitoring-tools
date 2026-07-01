# Coastal Monitoring Tools

Python tools for tide and wave chart generation and Civil Defense risk bulletins. Built for real-time coastal hazard monitoring during mass events.

These scripts were used during the Carnival 2026 monitoring operation in Salvador, Bahia, Brazil, supporting Civil Defense teams with daily tide/wave visualizations and automated risk summaries.

---

## Scripts

### `generate_all_graphs.py` — Chart Generator

Generates tide and wave charts as SVG or PNG from public data sources. Four output types:

- **Daily tide charts** — one per day, with annotated high/low tide times and heights (parabolic interpolation for sub-hour precision)
- **Compiled tide chart** — all days in a single view, with per-day shading and high/low tide labels
- **Compiled wave chart** — effective wave height (max of wind wave and swell) over the full period
- **Combined tide + wave chart** — dual Y-axis overlay with legend

Requires `rsvg-convert` (from `librsvg`) or `inkscape` for PNG export. SVG output works without any external tools.

**Usage:**

```bash
python generate_all_graphs.py \
  --tide-csv data/tide_ibge_salvador_sample.csv \
  --wave-csv data/waves_openmeteo_salvador_sample.csv \
  --out-dir output/ \
  --start 2026-02-12 \
  --end 2026-02-18
```

**Key options:**

| Flag | Default | Description |
|------|---------|-------------|
| `--offset` | `5.860` | Datum offset (m) subtracted from IBGE raw values. `5.860` is the RMPG gauge offset for Salvador. |
| `--format` | `png` | Output format: `png` or `svg`. |
| `--width` | `2000` | Output width in pixels (PNG only). |
| `--tide-y-min` / `--tide-y-max` | `-0.3` / `3.2` | Fixed Y-axis range for tide charts. |
| `--wave-y-min` / `--wave-y-max` | auto | Y-axis range for wave chart. |
| `--no-daily` | — | Skip daily tide charts. |
| `--no-compiled-tide` | — | Skip compiled tide chart. |
| `--no-compiled-wave` | — | Skip compiled wave chart. |
| `--no-combined` | — | Skip combined tide+wave chart. |

---

### `generate_daily_text.py` — Risk Bulletin Generator

Generates daily Portuguese-language risk bulletins for Civil Defense teams, crossing tidal extrema with wave peaks to flag coincidence events and classify risk levels.

**Two modes:**

- `civil` (default) — concise format: wave height, tide/wave status, coincidence flag, risk level (`baixo` / `moderado` / `alto`)
- `detalhado` — includes tidal amplitude and per-peak wave details

**Usage:**

```bash
python generate_daily_text.py \
  data/tide_ibge_salvador_sample.csv \
  data/waves_openmeteo_salvador_sample.csv \
  --start 2026-02-12 \
  --end 2026-02-18
```

**Key options:**

| Flag | Default | Description |
|------|---------|-------------|
| `--offset` | `5.860` | Datum offset (m) for IBGE tide values. |
| `--mode` | `civil` | Output mode: `civil` or `detalhado`. |
| `--wave-high` | `1.5` | Threshold (m) above which waves are considered high. |
| `--tide-high-percentile` | `0.80` | Percentile of daily high tides used to define "very high tide". |
| `--window-minutes` | `90` | Time window (minutes) to consider a wave peak coincident with high tide. |
| `--closing` | — | Optional closing sentence appended to each day's bulletin. |
| `--out` | stdout | Output file path (optional). |

**Example output (civil mode):**

```
Para amanhã (13/02), espera-se ondas de Sudeste com altura de até 0,92 m. Maré e ondas com valores dentro da normalidade. Não há coincidência entre pico de onda e maré alta. Risco baixo.
Para amanhã (14/02), espera-se ondas de Sudeste com altura de até 1,10 m. Maré com valores altos, mas ondas dentro da normalidade. Há coincidência entre pico de onda e maré alta. Risco moderado.
```

---

## Data Sources

### Tide Data — IBGE

Hourly tidal predictions from Brazil's official gauge network, downloaded from the [IBGE Tidal Predictions portal](https://www.ibge.gov.br/geociencias/informacoes-ambientais/oceanografia/15762-mare.html).

Expected CSV format (with BOM header, semicolon or comma separated):

```
Data e hora,Previsto (m)
12-02-2026 00:00,7.340
12-02-2026 01:00,7.180
...
```

The raw IBGE values are relative to the local gauge datum. Subtract the station's offset to convert to MSL. For Salvador's RMPG station: `--offset 5.860`.

### Wave Data — Open-Meteo

Hourly wave forecasts from the [Open-Meteo Marine API](https://open-meteo.com/en/docs/marine-weather-api) (free, no API key required). The effective wave height used by the scripts is `max(wave_height, swell_wave_height)`.

Expected CSV format (Open-Meteo export):

```
latitude,longitude,...
...
time,wave_height (m),wave_direction (°),swell_wave_height (m)
2026-02-12T00:00,0.92,128,0.74
...
```

---

## Requirements

- Python 3.10+
- For PNG output: `rsvg-convert` or `inkscape`
  - macOS: `brew install librsvg`
  - Ubuntu/Debian: `sudo apt install librsvg2-bin`

No Python package dependencies — stdlib only.

---

## Example Outputs

The `examples/` directory contains real outputs from the Carnival 2026 operation:

### Daily tide chart
![Daily tide chart — Feb 14, 2026](examples/mare_2026-02-14.png)

### Compiled tide chart (full period)
![Compiled tide — Feb 12–18, 2026](examples/mare_compilado_2026-02-12_a_2026-02-18.png)

### Combined tide + wave chart
![Combined tide and wave — Feb 12–18, 2026](examples/mare_ondas_compilado_2026-02-12_a_2026-02-18.png)

### Civil Defense bulletins
Real bulletins generated for the operation (`examples/bulletins_carnival_2026.txt`):

```
Para amanhã (14/02), espera-se ondas de Sudeste com altura de até 1,10 m. Maré e ondas com valores dentro da normalidade. Há coincidência entre pico de onda e maré alta. Risco moderado.
Para amanhã (17/02), espera-se ondas de Sudeste com altura de até 0,92 m. Maré com valores altos, mas ondas dentro da normalidade. Há coincidência entre pico de onda e maré alta. Risco moderado.
```

---

## Sample Data

The `data/` directory contains sample files from the Carnival 2026 operation covering Salvador, Bahia (Feb 12–18, 2026):

- `tide_ibge_salvador_sample.csv` — IBGE tidal predictions for Salvador (gauge RMPG)
- `waves_openmeteo_salvador_sample.csv` — Open-Meteo marine forecast for coordinates 12.96°S 38.46°W

These files are public data and included here for reproducibility.

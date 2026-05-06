# tour-brief

A backcountry ski touring weather briefing tool. Single-point GFS forecast → freeze verification → corn window estimate → readable synopsis.

**Phase 1.** Coordinates and a date in. Freeze story out.

## Install

Python 3.7+. No external dependencies — uses only the standard library.

```
git clone <wherever>     # or just download tour_brief.py
cd tour-brief
python3 tour_brief.py --help
```

That's it. No `pip install`, no API keys.

## Quick start

```bash
# Sulphide Glacier on Mt. Shuksan, Saturday May 9 2026
python3 tour_brief.py \
    --lat 48.80 --lon -121.60 --date 2026-05-09 \
    --name "Mt Shuksan / Sulphide" \
    --aspect SW --top-elev 8500 --bottom-elev 5500 \
    --refreeze-elev 5000 --refreeze-hours 6
```

Defaults to a generic spring objective if you don't pass aspect/elevation flags:

```bash
python3 tour_brief.py --lat 48.80 --lon -121.60 --date 2026-05-09
```

## What it tells you

1. **Overnight FZL evolution table** — every 2 hours from 6 PM the day before through 8 AM the trip day, showing freezing level, 850 mb temperature, cloud cover, and wind at 850.
1. **Verification flag** — checks whether the freezing level dropped below your threshold for at least N consecutive hours overnight. Returns PASS / MARGINAL / FAIL.
1. **Morning warm-up rate** — how fast the FZL rises between 5 AM and 11 AM. Classified as GENTLE / MODERATE / FAST.
1. **Corn window per elevation band** — rough estimate of when each 1000-ft band on your line opens to corn and closes to mush, based on aspect and warm-up rate.
1. **Synopsis** — a few paragraphs of plain-English read on what the data is saying and what to verify before locking in.

## Verification flag

You set two thresholds:

- `--refreeze-elev` (default 5000 ft) — the maximum FZL value that counts as "frozen" for your trip. For a glaciated route with a sun-exposed approach traverse, set this to the elevation of the most consequential terrain. For a treeline tour, set it higher.
- `--refreeze-hours` (default 6) — the minimum consecutive hours the FZL must hold below your threshold to count as a real freeze.

Status logic:

- `PASS` — sustained ≥ N hours below threshold
- `MARGINAL` — sustained N-2 to N-1 hours
- `FAIL` — less than N-2 hours

These map to my own field-tested rules: I won't go on glaciated terrain unless the FZL holds below the consequential elevation for at least 6 hours overnight. Adjust to your tolerance.

## Output formats

Default is a colored terminal report. Two flags modify this:

- `--no-color` — strip ANSI codes (useful for piping to a file)
- `--json` — structured output for programmatic use

## Caveats — read this before trusting the output

**This is a single-model forecast.** GFS only. Skill drops sharply past 7 days out. Re-run 24 hours before the trip with the latest model run.

**Aspect timing is approximate.** First-sun times are based on a static lookup table for ~48°N latitude in May. For other latitudes, seasons, or sub-aspects, treat corn window estimates as ±30 min uncertain.

**Field calibration always wins.** A clean PASS on paper still requires you to verify with telemetry the night before (Pan Dome for the N. Cascades; whichever station applies for your zone) and read recent trip reports. Roller balls, axe-punch tests, and ski-crampon bite are the actual corn check — this tool gets you to the right *day*, your eyes get you through the *day*.

**Wet-loose hazard is not modeled.** A passing flag doesn't mean the saddle is safe. Cornice failures, glide cracks, snow bridge integrity — all require separate judgment.

## What's coming in later phases

**Phase 2:**

- ECMWF pull alongside GFS for model agreement scoring
- NWAC telemetry scrape (Pan Dome, Heather Meadows) for ground-truth verification of model freeze
- Confidence rating based on model agreement and station match

**Phase 3:**

- GPX file input — auto-extract elevation profile and aspect breakdown from a route
- Multi-aspect handling (a tour with both SW saddle and S glacier gets analyzed for both)
- YAML trip configs with saved verification flag profiles per trip type

**Phase 4:**

- LLM-generated synopsis (replacing the current rule-based template)
- Trip history database — track forecast vs actual conditions to build a personal calibration record
- Automated daily monitoring with email/SMS when forecast verification flag flips status

## File layout

- `tour_brief.py` — the entire tool, single file
- `test_offline.py` — synthetic-data tests for the analysis logic, no network required

## Data source

Forecast data from [Open-Meteo](https://open-meteo.com/), which serves GFS hourly and pressure-level fields without an API key. They also serve ECMWF, ICON, and other models — easy to extend.

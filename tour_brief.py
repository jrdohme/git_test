#!/usr/bin/env python3
"""
tour-brief: a single-point backcountry weather briefing for ski touring.

Pulls GFS forecast soundings from Open-Meteo, computes the overnight freeze
evolution and morning warm-up rate, checks user-configurable safety flags,
and prints a synopsis.

Phase 1: single point, GFS only, freeze verification + corn window estimate.

No external dependencies — standard library only.

Usage:
python tour_brief.py --lat 48.80 --lon -121.60 --date 2026-05-09 \
--name "Mt Shuksan / Sulphide" --aspect SW \
--top-elev 8500 --bottom-elev 5500 \
--refreeze-elev 5000 --refreeze-hours 6
"""

import argparse
import json
import sys
import textwrap
from datetime import datetime, timedelta, time
from urllib.request import urlopen
from urllib.parse import urlencode

# ===== Constants =====

METERS_TO_FEET = 3.28084

# Aspect → first-sun time table for ~48°N latitude in early-to-mid May.
# Approximate; for Phase 2 we'd compute from solar position via pvlib.
ASPECT_FIRST_SUN = {
    "NE":  5.5,
    "E":   6.0,
    "SE":  7.0,
    "S":   8.5,
    "SW":  10.5,
    "W":   12.5,
    "NW":  14.0,
    "N":   None,  # indirect only
}

# ===== ANSI colors (auto-disabled if not a TTY) =====

class C:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    RED = "\033[31m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    CYAN = "\033[36m"

    @classmethod
    def disable(cls):
        for attr in dir(cls):
            if attr.isupper() and not attr.startswith("_"):
                setattr(cls, attr, "")

# ===== Helpers =====

def m_to_ft(m):
    return m * METERS_TO_FEET if m is not None else None

def wind_dir_to_compass(deg):
    if deg is None:
        return "?"
    dirs = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    return dirs[int((deg + 22.5) / 45) % 8]

def hour_to_str(decimal_hour):
    """Convert 9.5 → '9:30 am'."""
    h = int(decimal_hour)
    m = int(round((decimal_hour - h) * 60))
    if m == 60:
        h += 1
        m = 0
    period = "am" if h < 12 else "pm"
    h12 = h if h <= 12 else h - 12
    if h12 == 0:
        h12 = 12
    return f"{h12}:{m:02d} {period}"

# ===== Data fetch =====

def fetch_gfs_forecast(lat, lon, start_date, end_date):
    """Pull GFS hourly forecast from Open-Meteo. No API key required."""
    base_url = "https://api.open-meteo.com/v1/gfs"
    params = {
        "latitude": lat,
        "longitude": lon,
        "hourly": ",".join([
            "temperature_2m",
            "freezing_level_height",
            "temperature_850hPa",
            "temperature_700hPa",
            "temperature_500hPa",
            "wind_speed_850hPa",
            "wind_direction_850hPa",
            "cloud_cover",
            "relative_humidity_2m",
            "precipitation",
        ]),
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "timezone": "America/Los_Angeles",
        "wind_speed_unit": "kn",
        "temperature_unit": "celsius",
    }
    url = f"{base_url}?{urlencode(params)}"

    try:
        with urlopen(url, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        print(f"{C.RED}Error fetching forecast: {e}{C.RESET}", file=sys.stderr)
        sys.exit(1)

def parse_hourly(data):
    """Convert the parallel hourly arrays into a list of dict rows."""
    h = data["hourly"]
    rows = []
    for i, t_str in enumerate(h["time"]):
        rows.append({
            "time": datetime.fromisoformat(t_str),
            "temp_2m": h["temperature_2m"][i],
            "fzl_m": h["freezing_level_height"][i],
            "fzl_ft": m_to_ft(h["freezing_level_height"][i]),
            "t_850": h["temperature_850hPa"][i],
            "t_700": h["temperature_700hPa"][i],
            "t_500": h["temperature_500hPa"][i],
            "wind_850_kt": h["wind_speed_850hPa"][i],
            "wind_850_dir": h["wind_direction_850hPa"][i],
            "cloud": h["cloud_cover"][i],
            "rh": h["relative_humidity_2m"][i],
            "precip": h["precipitation"][i],
        })
    return rows

# ===== Analysis =====

def find_overnight_window(rows, trip_date):
    """Rows from 6 PM the day before trip → 8 AM trip day."""
    start = datetime.combine(trip_date - timedelta(days=1), time(18, 0))
    end = datetime.combine(trip_date, time(8, 0))
    return [r for r in rows if start <= r["time"] <= end]

def find_day_window(rows, trip_date):
    """Rows for the trip day, 4 AM → 6 PM."""
    start = datetime.combine(trip_date, time(4, 0))
    end = datetime.combine(trip_date, time(18, 0))
    return [r for r in rows if start <= r["time"] <= end]

def find_fzl_min(rows):
    """Lowest freezing level row in the window."""
    valid = [r for r in rows if r["fzl_ft"] is not None]
    return min(valid, key=lambda r: r["fzl_ft"]) if valid else None

def verify_refreeze(overnight_rows, threshold_ft, min_hours):
    """Find longest consecutive block where FZL <= threshold_ft."""
    longest = 0
    current = 0
    longest_block = []
    current_block = []

    for r in overnight_rows:
        if r["fzl_ft"] is not None and r["fzl_ft"] <= threshold_ft:
            current += 1
            current_block.append(r)
            if current > longest:
                longest = current
                longest_block = list(current_block)
        else:
            current = 0
            current_block = []

    if longest >= min_hours:
        status = "PASS"
    elif longest >= min_hours - 2:
        status = "MARGINAL"
    else:
        status = "FAIL"

    return {
        "longest_hours": longest,
        "min_hours_required": min_hours,
        "threshold_ft": threshold_ft,
        "status": status,
        "block_start": longest_block[0]["time"] if longest_block else None,
        "block_end": longest_block[-1]["time"] if longest_block else None,
    }

def compute_warmup_rate(day_rows, start_hour=5, end_hour=11):
    """FZL change between two hours of the trip day. Classifies as GENTLE/MODERATE/FAST."""
    start_row = next((r for r in day_rows if r["time"].hour == start_hour), None)
    end_row = next((r for r in day_rows if r["time"].hour == end_hour), None)
    if not start_row or not end_row:
        return None
    if start_row["fzl_ft"] is None or end_row["fzl_ft"] is None:
        return None

    rise_ft = end_row["fzl_ft"] - start_row["fzl_ft"]
    if rise_ft < 1500:
        classification = "GENTLE"
    elif rise_ft < 3000:
        classification = "MODERATE"
    else:
        classification = "FAST"

    return {
        "start_hour": start_hour,
        "end_hour": end_hour,
        "start_fzl": start_row["fzl_ft"],
        "end_fzl": end_row["fzl_ft"],
        "rise_ft": rise_ft,
        "classification": classification,
    }

def compute_corn_window(top_ft, bottom_ft, aspect, warmup):
    """Estimate corn window per 1000-ft elevation band."""
    first_sun = ASPECT_FIRST_SUN.get(aspect.upper())
    if first_sun is None:
        return {"error": f"No first-sun timing for aspect '{aspect}' in this latitude/season."}

    if warmup is None or warmup["classification"] == "GENTLE":
        soften_lag_hr = 1.5
        window_width_hr = 2.5
    elif warmup["classification"] == "MODERATE":
        soften_lag_hr = 1.25
        window_width_hr = 2.0
    else:  # FAST
        soften_lag_hr = 1.0
        window_width_hr = 1.5

    bands = []
    elev = top_ft
    while elev >= bottom_ft:
        # Lower elevations soften ~30 min earlier per 1000 ft below top
        elev_offset_hr = (top_ft - elev) / 1000 * 0.3
        opens = first_sun + soften_lag_hr - elev_offset_hr
        closes = opens + window_width_hr - (elev_offset_hr * 0.3)
        bands.append({
            "elev_ft": elev,
            "opens": opens,
            "closes": closes,
        })
        elev -= 1000

    return {"aspect": aspect.upper(), "bands": bands}

# ===== Output =====

def render_report(args, trip_date, rows, overnight, day, fzl_min, refreeze, warmup, corn):
    print(f"\n{C.BOLD}{C.CYAN}═══ TOUR BRIEF ═══{C.RESET}")
    if args.name:
        print(f"{C.BOLD}Objective:{C.RESET} {args.name}")
    print(f"{C.BOLD}Location:{C.RESET}  {args.lat:.4f}°, {args.lon:.4f}°")
    print(f"{C.BOLD}Trip:{C.RESET}      {trip_date.strftime('%A, %B %d %Y')}")
    print(f"{C.BOLD}Model:{C.RESET}     GFS via Open-Meteo")
    print(f"{C.BOLD}Pulled:{C.RESET}    {datetime.now().strftime('%Y-%m-%d %H:%M')} local")

    # Overnight evolution table
    print(f"\n{C.BOLD}{C.CYAN}OVERNIGHT FREEZE EVOLUTION{C.RESET}")
    print(f"{C.DIM}(6 PM Friday → 8 AM Saturday, every 2h){C.RESET}")
    print(f"{'Time':<14} {'FZL':>9} {'850mb':>8} {'Cloud':>7} {'Wind 850':>11}")
    print("─" * 54)
    for r in overnight:
        if r["time"].hour % 2 == 0:
            wind = (
                f"{r['wind_850_kt']:.0f}kt {wind_dir_to_compass(r['wind_850_dir'])}"
                if r["wind_850_kt"] is not None else "—"
            )
            t850 = f"{r['t_850']:>+5.1f}°C" if r["t_850"] is not None else "    —"
            fzl = f"{r['fzl_ft']:>6,.0f}ft" if r["fzl_ft"] is not None else "     —"
            cloud = f"{r['cloud']:>4.0f}%" if r["cloud"] is not None else "   —"
            print(
                f"{r['time'].strftime('%a %I %p'):<14} "
                f"{fzl:>9} "
                f"{t850:>8} "
                f"{cloud:>6}  "
                f"{wind:>11}"
            )

    if fzl_min:
        print(
            f"\n{C.BOLD}Overnight FZL minimum:{C.RESET} "
            f"{fzl_min['fzl_ft']:,.0f} ft at {fzl_min['time'].strftime('%a %I:%M %p')}"
        )

    # Verification flag
    print(f"\n{C.BOLD}{C.CYAN}VERIFICATION FLAG{C.RESET}")
    print(f"Required: FZL ≤ {refreeze['threshold_ft']:,} ft for ≥ {refreeze['min_hours_required']} consecutive hours")
    print(f"Observed: {refreeze['longest_hours']} consecutive hours below threshold")
    if refreeze["block_start"]:
        print(
            f"Window:   {refreeze['block_start'].strftime('%a %I %p')} → "
            f"{refreeze['block_end'].strftime('%a %I %p')}"
        )
    color = (
        C.GREEN if refreeze["status"] == "PASS"
        else C.YELLOW if refreeze["status"] == "MARGINAL"
        else C.RED
    )
    print(f"Status:   {color}{C.BOLD}{refreeze['status']}{C.RESET}")

    # Warm-up
    if warmup:
        print(f"\n{C.BOLD}{C.CYAN}MORNING WARM-UP{C.RESET}")
        print(f"FZL at {warmup['start_hour']:02d}:00:  {warmup['start_fzl']:,.0f} ft")
        print(f"FZL at {warmup['end_hour']:02d}:00:  {warmup['end_fzl']:,.0f} ft")
        print(f"Rise:        {warmup['rise_ft']:+,.0f} ft over {warmup['end_hour']-warmup['start_hour']} hours")
        c = (
            C.GREEN if warmup["classification"] == "GENTLE"
            else C.YELLOW if warmup["classification"] == "MODERATE"
            else C.RED
        )
        print(f"Class:       {c}{C.BOLD}{warmup['classification']}{C.RESET}")

    # Corn window
    if corn and "bands" in corn:
        print(f"\n{C.BOLD}{C.CYAN}CORN WINDOW BY ELEVATION{C.RESET}")
        print(f"Aspect: {corn['aspect']}")
        print(f"{'Elev':>8}  {'Opens':>10}  {'Closes':>10}")
        print("─" * 34)
        for b in corn["bands"]:
            print(f"{b['elev_ft']:>6,}ft  {hour_to_str(b['opens']):>10}  {hour_to_str(b['closes']):>10}")
        print(f"\n{C.DIM}Lowest band closes first → drives turnaround time on descent.{C.RESET}")

    # Synopsis
    print(f"\n{C.BOLD}{C.CYAN}SYNOPSIS{C.RESET}")
    for paragraph in generate_synopsis(refreeze, warmup, fzl_min, corn).split("\n\n"):
        print(textwrap.fill(paragraph, width=78))
        print()

def generate_synopsis(refreeze, warmup, fzl_min, corn):
    parts = []

    # Freeze story
    if refreeze["status"] == "PASS":
        parts.append(
            f"Overnight freeze meets the verification threshold. Freezing level "
            f"reaches {fzl_min['fzl_ft']:,.0f} ft at "
            f"{fzl_min['time'].strftime('%I %p').lstrip('0').lower()}, "
            f"with {refreeze['longest_hours']} consecutive hours below "
            f"{refreeze['threshold_ft']:,} ft. Clean refreeze on the upper mountain "
            f"and at the threshold elevation."
        )
    elif refreeze["status"] == "MARGINAL":
        parts.append(
            f"Overnight freeze is marginal. Freezing level dips to "
            f"{fzl_min['fzl_ft']:,.0f} ft but only sustains below "
            f"{refreeze['threshold_ft']:,} ft for {refreeze['longest_hours']} hours "
            f"(threshold {refreeze['min_hours_required']}). Trip is conditional on "
            f"telemetry confirmation the night before — actual sub-freezing temps "
            f"need to hold at the threshold elevation through 5 AM."
        )
    else:
        parts.append(
            f"Freeze verification FAILS. Freezing level minimum is "
            f"{fzl_min['fzl_ft']:,.0f} ft, only {refreeze['longest_hours']} hours below "
            f"{refreeze['threshold_ft']:,} ft. Airmass is too warm for a corn-skiing "
            f"setup at this objective. Postpone or pivot."
        )

    # Warm-up story
    if warmup:
        if warmup["classification"] == "GENTLE":
            parts.append(
                f"Morning warm-up is gentle: FZL rises only {warmup['rise_ft']:+,.0f} ft "
                f"between {warmup['start_hour']:02d}:00 and {warmup['end_hour']:02d}:00. "
                f"Corn window holds longer than typical; flexibility on turnaround."
            )
        elif warmup["classification"] == "MODERATE":
            parts.append(
                f"Morning warm-up is moderate: FZL rises {warmup['rise_ft']:+,.0f} ft "
                f"between {warmup['start_hour']:02d}:00 and {warmup['end_hour']:02d}:00. "
                f"Standard spring timing — off lowest exposed terrain by 11 AM."
            )
        else:
            parts.append(
                f"Morning warm-up is FAST: FZL rises {warmup['rise_ft']:+,.0f} ft "
                f"between {warmup['start_hour']:02d}:00 and {warmup['end_hour']:02d}:00. "
                f"Narrow corn window. Strict alpine start; turnaround 9–10 AM."
            )

    # Corn window summary
    if corn and "bands" in corn and corn["bands"]:
        narrowest = min(corn["bands"], key=lambda b: b["closes"])
        parts.append(
            f"Tightest corn window is at {narrowest['elev_ft']:,} ft "
            f"({corn['aspect']}), opening {hour_to_str(narrowest['opens'])} and "
            f"closing {hour_to_str(narrowest['closes'])}. That's the turnaround "
            f"constraint — be above this band by then on descent."
        )

    # Standing verification asks
    parts.append(
        "Before locking in: (1) re-run 24h out for updated model run, "
        "(2) cross-check with ECMWF if available, (3) verify telemetry the night "
        "before — actual sub-freezing temps held at the threshold elevation, "
        "(4) read recent trip reports. Forecast says go-on-paper; field "
        "calibration always wins."
    )

    return "\n\n".join(parts)

# ===== Main =====

def main():
    parser = argparse.ArgumentParser(
        description="Backcountry ski tour weather briefing (Phase 1: GFS, single point).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  Sulphide Glacier on Mt. Shuksan:
    %(prog)s --lat 48.80 --lon -121.60 --date 2026-05-09 \\
             --name "Mt Shuksan / Sulphide" --aspect SW \\
             --top-elev 8500 --bottom-elev 5500 \\
             --refreeze-elev 5000 --refreeze-hours 6

  Quick check on any point with defaults:
    %(prog)s --lat 48.80 --lon -121.60 --date 2026-05-09
"""
    )
    parser.add_argument("--lat", type=float, required=True, help="Latitude in decimal degrees")
    parser.add_argument("--lon", type=float, required=True, help="Longitude in decimal degrees (negative for W)")
    parser.add_argument("--date", required=True, help="Trip date in YYYY-MM-DD")
    parser.add_argument("--name", help="Optional objective name for display")
    parser.add_argument("--aspect", default="SW",
                        choices=["N", "NE", "E", "SE", "S", "SW", "W", "NW"],
                        help="Aspect of main ski terrain (default SW)")
    parser.add_argument("--top-elev", type=int, default=8000,
                        help="Top of ski terrain in feet (default 8000)")
    parser.add_argument("--bottom-elev", type=int, default=5500,
                        help="Bottom of ski terrain in feet (default 5500)")
    parser.add_argument("--refreeze-elev", type=int, default=5000,
                        help="Verification: max FZL for refreeze (default 5000 ft)")
    parser.add_argument("--refreeze-hours", type=int, default=6,
                        help="Verification: min consecutive hours of refreeze (default 6)")
    parser.add_argument("--no-color", action="store_true", help="Disable color output")
    parser.add_argument("--json", action="store_true", help="Output JSON instead of text report")

    args = parser.parse_args()

    if args.no_color or not sys.stdout.isatty():
        C.disable()

    try:
        trip_date = datetime.strptime(args.date, "%Y-%m-%d").date()
    except ValueError:
        print(f"Invalid date format: {args.date}. Use YYYY-MM-DD.", file=sys.stderr)
        sys.exit(1)

    today = datetime.now().date()
    days_out = (trip_date - today).days
    if days_out < 0:
        print(f"Trip date {args.date} is in the past.", file=sys.stderr)
        sys.exit(1)
    if days_out > 14:
        print(f"Warning: trip is {days_out} days out; GFS skill drops sharply after 7 days.",
              file=sys.stderr)

    start_date = trip_date - timedelta(days=1)
    end_date = trip_date + timedelta(days=1)

    print(f"Fetching GFS forecast for {args.lat:.4f}, {args.lon:.4f} "
          f"({start_date} to {end_date})...", file=sys.stderr)

    data = fetch_gfs_forecast(args.lat, args.lon, start_date, end_date)
    rows = parse_hourly(data)

    overnight = find_overnight_window(rows, trip_date)
    day = find_day_window(rows, trip_date)

    fzl_min = find_fzl_min(overnight)
    refreeze = verify_refreeze(overnight, args.refreeze_elev, args.refreeze_hours)
    warmup = compute_warmup_rate(day)
    corn = compute_corn_window(args.top_elev, args.bottom_elev, args.aspect, warmup)

    if args.json:
        out = {
            "lat": args.lat,
            "lon": args.lon,
            "date": args.date,
            "name": args.name,
            "fzl_min": (
                {"ft": fzl_min["fzl_ft"], "time": fzl_min["time"].isoformat()}
                if fzl_min else None
            ),
            "refreeze": {
                "threshold_ft": refreeze["threshold_ft"],
                "min_hours_required": refreeze["min_hours_required"],
                "longest_hours": refreeze["longest_hours"],
                "status": refreeze["status"],
                "block_start": refreeze["block_start"].isoformat() if refreeze["block_start"] else None,
                "block_end": refreeze["block_end"].isoformat() if refreeze["block_end"] else None,
            },
            "warmup": warmup,
            "corn": corn,
        }
        print(json.dumps(out, indent=2, default=str))
    else:
        render_report(args, trip_date, rows, overnight, day, fzl_min, refreeze, warmup, corn)


if __name__ == "__main__":
    main()

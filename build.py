"""Builds data/records.json: the daily temperature records broken or tied at Northeast ThreadEx and ASOS/AWOS stations over the last weeks.

    python build.py --out site/data --cache cache

Optional flags for ASOS/AWOS:
    --no-asos              only pull ThreadEx long-record stations
    --asos-min-years 20    override the minimum earlier-year threshold for ASOS/AWOS (defaults to --min-years)
    --max-asos 150         cap ASOS/AWOS stations (keeps the longest-record sites first; 0 = unlimited)

What it does, per station:
  1. The table of records for every calendar day comes from the whole period of record up to two years back.  It is built once and kept in --cache; a build then only downloads the
     years after it (about 15 months).  The cache is rebuilt from scratch when it is more than three years old, or with --refresh.
  2. Every day of the last --lookback days is compared with the records as they stood BEFORE that day's year (records.py).
  3. Days that beat a record are "broken", days that equal one are "tied".
Only days that are over in Eastern standard time are used (a day still in progress would show a partial maximum).  A station is kept when it reported in the last 30 days.
"""
import argparse
import datetime as dt
import json
import math
import re
import sys
from pathlib import Path

from acis import Acis, AcisError, threadex_sid
from records import baseline_obs_hour, build_table, find_events, sanitize_rows, table_from_json, table_to_json
from stations import LOCATIONS

# Postal codes the page covers: New England, New York, New Jersey, Pennsylvania, Delaware, Maryland and D.C.
STATES = ["CT", "DC", "DE", "MA", "MD", "ME", "NH", "NJ", "NY", "PA", "RI", "VT"]

# Station discovery (StnMeta by state) is the main way stations are found.  The ids in stations.py are tried as well, so a ThreadEx station the lookup misses is not lost.
SEEDS = [code + "thr" for code in LOCATIONS]

KEEP_UPPER = {
    "AFB", "NAS", "AAF", "MCAS", "CGAS", "AWOS", "ASOS", "US", "NWS",
    "JFK", "LGA", "DCA", "BWI", "EWR", "BOS", "PHL", "PIT", "ALB", "BDL", "PVD", "BTV", "NYC",
    "II", "III", "IV", "NE", "NW", "SE", "SW",
}
ABBR_MAP = {
    "INTL": "Intl",
    "RGNL": "Regional",
    "MUNI": "Municipal",
    "ARPT": "Airport",
    "AP": "Airport",
    "FLD": "Field",
    "MEM": "Memorial",
    "CO": "County",
    "MT": "Mt",
    "ST": "St",
    "FT": "Ft",
}
MINOR_WORDS = {"of", "at", "and", "the", "by", "in", "de"}


def est_today(now=None):
    """Today's date in Eastern standard time (UTC-5 all year, which is how ACIS dates its days)."""
    now = now or dt.datetime.now(dt.timezone.utc)
    return (now - dt.timedelta(hours=5)).date()


def log(*a):
    print(*a, flush=True)


def dist_km(lat1, lon1, lat2, lon2):
    """Great-circle distance in km."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def format_station_name(name, src="thr"):
    """Clean up ALL-CAPS ACIS airport names while leaving mixed-case ThreadEx names intact."""
    n = (name or "").strip()
    if src == "thr":
        return n.removesuffix(" Area")
    if n == n.upper():
        parts = re.split(r"([\s\-/]+)", n)
        out = []
        word_idx = 0
        for p in parts:
            if not p or re.match(r"^[\s\-/]+$", p):
                out.append(p)
                continue
            bare = p.rstrip(".")
            dot = p[len(bare):]
            up = bare.upper()
            if up in KEEP_UPPER:
                out.append(up + dot)
            elif up in ABBR_MAP:
                out.append(ABBR_MAP[up] + dot)
            elif word_idx > 0 and bare.lower() in MINOR_WORDS:
                out.append(bare.lower() + dot)
            else:
                out.append(bare.capitalize() + dot)
            word_idx += 1
        n = "".join(out)
    return n


def is_duplicate_of_thr(cand, thr_codes, thr_uids, thr_coords, max_km=1.0):
    """True if an ASOS/AWOS candidate represents the same site as a ThreadEx station."""
    uid = cand.get("uid")
    if uid is not None and uid in thr_uids:
        return True
    faa = (cand.get("faa") or "").upper()
    code = (cand.get("code") or cand.get("sid", "").split()[0]).upper()
    if faa and faa in thr_codes:
        return True
    if code in thr_codes or (len(code) == 4 and code.startswith("K") and code[1:] in thr_codes):
        return True
    lat, lon = cand.get("lat"), cand.get("lon")
    if lat is not None and lon is not None:
        for tlat, tlon in thr_coords:
            if dist_km(lat, lon, tlat, tlon) <= max_km:
                return True
    return False


# ---------------------------------------------------------------------------------------------- one station
def cache_write_path(cache_dir, sid):
    return Path(cache_dir) / (sid.replace(" ", "_") + ".json")


def cache_read_path(cache_dir, sid, src="thr"):
    p = cache_write_path(cache_dir, sid)
    if p.is_file():
        return p
    if src == "thr":
        legacy = Path(cache_dir) / (sid.split()[0] + ".json")
        if legacy.is_file():
            return legacy
    return p


def _fetch_daily(acis, sid, sdate, edate):
    """Request ACIS obs-time codes when supported; fall back for older stand-ins returning 3-tuples."""
    try:
        return acis.daily(sid, sdate, edate, include_obs_time=True)
    except TypeError:
        return acis.daily(sid, sdate, edate)


def _settled_obs_hour(rows, through, year, from_cache=False):
    """Station's usual settled ACIS obs-time code, preferring recent settled years over old COOP eras or the current year."""
    if not from_cache:
        code = baseline_obs_hour([r for r in rows if int(r[0][:4]) == through], min_samples=300)
        if code is not None:
            return code
        code = baseline_obs_hour([r for r in rows if through - 4 <= int(r[0][:4]) <= through], min_samples=30)
        if code is not None:
            return code
    code = baseline_obs_hour([r for r in rows if int(r[0][:4]) == through + 1], min_samples=30)
    if code is not None:
        return code
    return baseline_obs_hour([r for r in rows if int(r[0][:4]) < year], min_samples=30)


def load_station(acis, sid, cache_dir, year, last_complete, refresh=False, src="thr"):
    """-> dict(sid, src, meta, table, through, recent, obs_times, settled_t, por, max_obs_years) or raises AcisError."""
    read_path = cache_read_path(cache_dir, sid, src)
    write_path = cache_write_path(cache_dir, sid)
    cached = None
    if read_path.is_file() and not refresh:
        try:
            cached = json.loads(read_path.read_text())
            table, through = table_from_json(cached)
            if through < year - 3:
                cached = None
        except (ValueError, KeyError):
            cached = None
    if cached:
        meta, rows = _fetch_daily(acis, sid, f"{through + 1}-01-01", last_complete)
        if src == "asos":
            rows = sanitize_rows(rows)
        raw_t = cached.get("obs_t")
        settled_t = raw_t if isinstance(raw_t, int) and not isinstance(raw_t, bool) and raw_t > 0 else None
        if settled_t is None:
            settled_t = _settled_obs_hour(rows, through, year, from_cache=True)
        por = cached.get("por")
        meta = {**cached.get("meta", {}), **{k: v for k, v in meta.items() if v is not None}}
    else:
        meta, rows = _fetch_daily(acis, sid, "por", "por")
        if src == "asos":
            rows = sanitize_rows(rows)
        through = year - 2
        table = build_table(rows, through)
        settled_t = _settled_obs_hour(rows, through, year, from_cache=False)
        first = next((r[0][:4] for r in rows if r[1] is not None or r[2] is not None), None)
        por = int(first) if first else None
        write_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {**table_to_json(table, through), "por": por, "meta": meta}
        if settled_t is not None:
            payload["obs_t"] = settled_t
        write_path.write_text(json.dumps(payload, separators=(",", ":")))
    recent = {}
    obs_times = {}
    for r in rows:
        d, a, b = r[0], r[1], r[2]
        if int(d[:4]) > through and d <= last_complete and (a is not None or b is not None):
            recent[d] = (a, b)
            if len(r) >= 5:
                obs_times[d] = (r[3], r[4])
    max_obs_years = max((max(v["nx"], v["nn"]) for v in table.values()), default=0)
    return {
        "sid": sid,
        "src": src,
        "meta": meta,
        "table": table,
        "through": through,
        "recent": recent,
        "obs_times": obs_times,
        "settled_t": settled_t,
        "por": por,
        "max_obs_years": max_obs_years,
    }


# ---------------------------------------------------------------------------------------------- the whole build
def build(
    acis,
    out_dir,
    cache_dir,
    states=STATES,
    lookback=45,
    min_years=30,
    refresh=False,
    discover=True,
    seeds=SEEDS,
    include_asos=True,
    asos_min_years=None,
    max_asos=0,
    now=None,
):
    today = est_today(now)
    last_complete = (today - dt.timedelta(days=1)).isoformat()
    active_cutoff = (dt.date.fromisoformat(last_complete) - dt.timedelta(days=30)).isoformat()
    year = today.year
    asos_min = min_years if asos_min_years is None else asos_min_years

    thr_found = {}
    asos_raw = []
    if discover:
        try:
            if hasattr(acis, "station_catalog"):
                cat = acis.station_catalog(states, include_asos=include_asos)
                for s in cat.get("threadex", []):
                    thr_found[s["sid"]] = s
                asos_raw = cat.get("asos", []) if include_asos else []
            else:
                for s in acis.stations(states):
                    thr_found[s["sid"]] = s
            msg = f"station lookup: {len(thr_found)} ThreadEx"
            if include_asos:
                msg += f", {len(asos_raw)} ASOS/AWOS candidates"
            log(f"{msg} in {','.join(states)}")
        except AcisError as e:
            log(f"station lookup failed ({e}); using the built-in ThreadEx list only")

    for s in seeds:
        sid = threadex_sid(s + " 9") if " " not in s else threadex_sid(s)
        if sid and sid not in thr_found:
            thr_found[sid] = {"sid": sid, "src": "thr"}

    # Build ThreadEx dedup indexes including hand-kept coordinates from LOCATIONS.
    thr_codes = {sid.split()[0][:-3].upper() for sid in thr_found}
    thr_uids = {v["uid"] for v in thr_found.values() if v.get("uid") is not None}
    thr_coords = []
    for sid, v in thr_found.items():
        loc = LOCATIONS.get(sid.split()[0][:-3])
        if loc:
            thr_coords.append(loc[2])
        elif v.get("lat") is not None and v.get("lon") is not None:
            thr_coords.append((v["lat"], v["lon"]))

    # Pre-filter ASOS/AWOS candidates before making any StnData requests.
    asos_found = {}
    pre_duped = pre_short = pre_stale = 0
    for c in asos_raw:
        if c.get("state") not in states or c.get("lat") is None or c.get("lon") is None:
            continue
        if is_duplicate_of_thr(c, thr_codes, thr_uids, thr_coords):
            pre_duped += 1
            continue
        vdr_start, vdr_end = c.get("vdr_start"), c.get("vdr_end")
        if vdr_start and int(vdr_start[:4]) > year - asos_min:
            pre_short += 1
            continue
        if vdr_end and vdr_end < active_cutoff:
            pre_stale += 1
            continue
        asos_found[c["sid"]] = c

    if max_asos and len(asos_found) > max_asos:
        ordered = sorted(asos_found.values(), key=lambda c: (c.get("vdr_start") or "9999-99-99", c["sid"]))
        asos_found = {c["sid"]: c for c in ordered[:max_asos]}

    if include_asos and asos_raw:
        log(f"ASOS/AWOS filter: {len(asos_found)} kept ({pre_duped} matched ThreadEx, {pre_short} <{asos_min}y POR, {pre_stale} stale)")

    work = [(sid, thr_found[sid], "thr") for sid in sorted(thr_found)] + [
        (sid, asos_found[sid], "asos") for sid in sorted(asos_found)
    ]
    log(f"{len(work)} stations to read ({len(thr_found)} ThreadEx, {len(asos_found)} ASOS/AWOS)")

    loaded, failed = [], []
    short_after_load = 0
    for i, (sid, info, src) in enumerate(work, 1):
        try:
            st = load_station(acis, sid, cache_dir, year, last_complete, refresh, src=src)
        except AcisError as e:
            failed.append(sid)
            log(f"  {sid}: skipped ({e})")
            continue
        m = {
            **{k: v for k, v in info.items() if k in ("name", "state", "lat", "lon", "code") and v is not None},
            **{k: v for k, v in st["meta"].items() if v is not None},
        }
        if src == "thr":
            loc = LOCATIONS.get(sid.split()[0][:-3])
            if loc:                                      # hand-kept coordinates win: ACIS has none for a threaded station
                m["state"] = m.get("state") or loc[0]
                m["name"] = m.get("name") or loc[1]
                m["lat"], m["lon"] = loc[2]
        if m.get("state") not in states or m.get("lat") is None or m.get("lon") is None:
            log(f"  {sid}: not in the area ({m.get('state')}), dropped")
            continue
        if not st["recent"]:
            log(f"  {sid}: no data after {st['through']}, dropped")
            continue
        eff_min = min_years if src == "thr" else asos_min
        if st["max_obs_years"] + max(0, year - 1 - st["through"]) < eff_min:
            short_after_load += 1
            continue
        st["meta"] = m
        loaded.append(st)
        if i % 25 == 0:
            log(f"  {i}/{len(work)} read")

    if short_after_load:
        log(f"dropped {short_after_load} stations with fewer than the required observation years")
    if not loaded:
        log("no station could be read: nothing to publish")
        return None

    # which days are complete enough to show: the newest day that at least 40% of the recently active stations reported
    active = [s for s in loaded if max(s["recent"]) >= active_cutoff]
    if not active:
        log("no station has reported in the last 30 days")
        return None
    per_day = {}
    for s in active:
        for d in s["recent"]:
            per_day[d] = per_day.get(d, 0) + 1
    need = max(3, int(0.4 * len(active)))
    full = [d for d, n in per_day.items() if n >= need]
    last_date = dt.date.fromisoformat(max(full) if full else max(per_day))
    dates = [(last_date - dt.timedelta(days=k)).isoformat() for k in range(lookback - 1, -1, -1)]

    stations, events = [], []
    for s in sorted(active, key=lambda s: (s["meta"]["state"], format_station_name(s["meta"].get("name") or s["sid"], s["src"]))):
        idx = len(stations)
        src = s["src"]
        eff_min = min_years if src == "thr" else asos_min
        entry = {
            "id": s["sid"].split()[0],
            "n": format_station_name(s["meta"].get("name") or s["sid"], src),
            "st": s["meta"]["state"],
            "lat": round(s["meta"]["lat"], 4),
            "lon": round(s["meta"]["lon"], 4),
            "por": s["por"],
            "last": max(s["recent"]),
            "src": src,
        }
        if src == "asos":
            entry["code"] = s["meta"].get("code") or s["sid"].split()[0]
        stations.append(entry)
        for e in find_events(
            s["table"],
            s["through"],
            s["recent"],
            dates,
            eff_min,
            obs_times=s.get("obs_times"),
            settled_t=s.get("settled_t"),
        ):
            e["s"] = idx
            events.append(e)
    events.sort(key=lambda e: (e["d"], e["s"], e["t"]))
    reporting = [sum(1 for s in active if d in s["recent"]) for d in dates]
    reporting_by_src = {
        src: [sum(1 for s in active if s["src"] == src and d in s["recent"]) for d in dates]
        for src in ("thr", "asos")
    }

    out = {
        "version": 1,
        "generated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "through": last_date.isoformat(),
        "min_years": min_years,
        "asos_min_years": asos_min,
        "dates": dates,
        "reporting": reporting,
        "reporting_by_src": reporting_by_src,
        "stations": stations,
        "events": events,
    }
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "records.json").write_text(json.dumps(out, separators=(",", ":")))
    n_thr = sum(1 for s in stations if s["src"] == "thr")
    n_asos = sum(1 for s in stations if s["src"] == "asos")
    broken = sum(1 for e in events if not e["tie"])
    log(
        f"wrote {out_dir / 'records.json'}: {len(stations)} stations ({n_thr} ThreadEx, {n_asos} ASOS/AWOS), "
        f"{len(dates)} days to {last_date}, {broken} records broken and {len(events) - broken} tied; "
        f"{len(failed)} ids skipped; {acis.calls} ACIS calls"
    )
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="site/data")
    ap.add_argument("--cache", default="cache")
    ap.add_argument("--lookback", type=int, default=45, help="days shown, ending at the newest complete day")
    ap.add_argument("--min-years", type=int, default=30, help="minimum earlier years for ThreadEx (and default for ASOS/AWOS)")
    ap.add_argument("--asos-min-years", type=int, default=None, help="override minimum earlier years for ASOS/AWOS stations")
    ap.add_argument("--no-asos", action="store_true", help="only include ThreadEx stations")
    ap.add_argument("--max-asos", type=int, default=0, help="optional cap on ASOS/AWOS stations (0 = unlimited)")
    ap.add_argument("--states", default=",".join(STATES))
    ap.add_argument("--refresh", action="store_true", help="rebuild every station's record table from the full period of record")
    ap.add_argument("--no-discovery", action="store_true", help="skip the StnMeta lookup and use only the built-in station list")
    ap.add_argument("--pause", type=float, default=0.2, help="seconds between ACIS calls")
    a = ap.parse_args(argv)
    res = build(
        Acis(pause=a.pause),
        a.out,
        a.cache,
        a.states.split(","),
        a.lookback,
        a.min_years,
        a.refresh,
        not a.no_discovery,
        include_asos=not a.no_asos,
        asos_min_years=a.asos_min_years,
        max_asos=a.max_asos,
    )
    return 0 if res else 2


if __name__ == "__main__":
    sys.exit(main())

"""Builds data/records.json: the daily temperature records broken or tied at Northeast ThreadEx stations over the last weeks.

    python build.py --out site/data --cache cache

What it does, per station (ThreadEx = NOAA's threaded, long-record daily extremes, the same series xmACIS2 reads from ACIS):
  1. The table of records for every calendar day comes from the whole period of record up to two years back.  It is built once and kept in --cache; a build then only downloads the
     years after it (about 15 months), so a normal run is a few hundred KB per station.  The cache is rebuilt from scratch when it is more than three years old, or with --refresh.
  2. Every day of the last --lookback days is compared with the records as they stood BEFORE that day's year (records.py).
  3. Days that beat a record are "broken", days that equal one are "tied".
Only days that are over in Eastern standard time are used (a day still in progress would show a partial maximum).  A station is kept when it reported in the last 30 days.
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

from acis import Acis, AcisError, threadex_sid
from records import find_events, build_table, table_from_json, table_to_json
from stations import LOCATIONS

# Postal codes the page covers: New England, New York, New Jersey, Pennsylvania, Delaware, Maryland and D.C.
STATES = ["CT", "DC", "DE", "MA", "MD", "ME", "NH", "NJ", "NY", "PA", "RI", "VT"]

# Station discovery (StnMeta by state) is the main way stations are found.  The ids in stations.py are tried as well, so a station the lookup misses is not lost; an id ACIS does not know
# is logged and skipped, and a station outside STATES is dropped.
SEEDS = [code + "thr" for code in LOCATIONS]


def est_today(now=None):
    """Today's date in Eastern standard time (UTC-5 all year, which is how ACIS dates its days)."""
    now = now or dt.datetime.now(dt.timezone.utc)
    return (now - dt.timedelta(hours=5)).date()


def log(*a):
    print(*a, flush=True)


# ---------------------------------------------------------------------------------------------- one station
def load_station(acis, sid, cache_dir, year, last_complete, refresh=False):
    """-> dict(sid, meta, table, through, recent, por) or raises AcisError.  `recent` = {'YYYY-MM-DD': (maxt, mint)} for the years after the cached table."""
    path = Path(cache_dir) / (sid.split()[0] + ".json")
    cached = None
    if path.is_file() and not refresh:
        try:
            cached = json.loads(path.read_text())
            table, through = table_from_json(cached)
            if through < year - 3:
                cached = None
        except (ValueError, KeyError):
            cached = None
    if cached:
        meta, rows = acis.daily(sid, f"{through + 1}-01-01", last_complete)
        por = cached.get("por")
        meta = {**cached.get("meta", {}), **{k: v for k, v in meta.items() if v is not None}}
    else:
        meta, rows = acis.daily(sid, "por", "por")
        through = year - 2
        table = build_table(rows, through)
        first = next((r[0][:4] for r in rows if r[1] is not None or r[2] is not None), None)
        por = int(first) if first else None
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({**table_to_json(table, through), "por": por, "meta": meta}, separators=(",", ":")))
    recent = {d: (a, b) for d, a, b in rows if int(d[:4]) > through and d <= last_complete and (a is not None or b is not None)}
    return {"sid": sid, "meta": meta, "table": table, "through": through, "recent": recent, "por": por}


# ---------------------------------------------------------------------------------------------- the whole build
def build(acis, out_dir, cache_dir, states=STATES, lookback=45, min_years=30, refresh=False, discover=True, seeds=SEEDS, now=None):
    today = est_today(now)
    last_complete = (today - dt.timedelta(days=1)).isoformat()
    year = today.year

    found = {}
    if discover:
        try:
            for s in acis.stations(states):
                found[s["sid"]] = s
            log(f"station lookup: {len(found)} ThreadEx stations in {','.join(states)}")
        except AcisError as e:
            log(f"station lookup failed ({e}); using the built-in list only")
    for s in seeds:
        sid = threadex_sid(s + " 9") if " " not in s else threadex_sid(s)
        if sid and sid not in found:
            found[sid] = {"sid": sid}
    log(f"{len(found)} stations to read")

    loaded, failed = [], []
    for i, sid in enumerate(sorted(found), 1):
        try:
            st = load_station(acis, sid, cache_dir, year, last_complete, refresh)
        except AcisError as e:
            failed.append(sid)
            log(f"  {sid}: skipped ({e})")
            continue
        m = {**{k: v for k, v in found[sid].items() if k in ("name", "state", "lat", "lon") and v is not None}, **{k: v for k, v in st["meta"].items() if v is not None}}
        loc = LOCATIONS.get(sid.split()[0][:-3])
        if loc:                                          # the hand-kept coordinates win: ACIS has none for a threaded station
            m["state"] = m.get("state") or loc[0]
            m["name"] = m.get("name") or loc[1]
            m["lat"], m["lon"] = loc[2]
        if m.get("state") not in states or m.get("lat") is None or m.get("lon") is None:
            log(f"  {sid}: not in the area ({m.get('state')}), dropped")
            continue
        if not st["recent"]:
            log(f"  {sid}: no data after {st['through']}, dropped")
            continue
        st["meta"] = m
        loaded.append(st)
        if i % 10 == 0:
            log(f"  {i}/{len(found)} read")

    if not loaded:
        log("no station could be read: nothing to publish")
        return None

    # which days are complete enough to show: the newest day that at least 40% of the recently active stations reported
    active = [s for s in loaded if max(s["recent"]) >= (dt.date.fromisoformat(last_complete) - dt.timedelta(days=30)).isoformat()]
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
    for s in sorted(active, key=lambda s: (s["meta"]["state"], s["meta"].get("name") or s["sid"])):
        idx = len(stations)
        stations.append({"id": s["sid"].split()[0], "n": (s["meta"].get("name") or s["sid"]).removesuffix(" Area"), "st": s["meta"]["state"], "lat": round(s["meta"]["lat"], 4), "lon": round(s["meta"]["lon"], 4),
                         "por": s["por"], "last": max(s["recent"])})
        for e in find_events(s["table"], s["through"], s["recent"], dates, min_years):
            e["s"] = idx
            events.append(e)
    events.sort(key=lambda e: (e["d"], e["s"], e["t"]))
    reporting = [sum(1 for s in active if d in s["recent"]) for d in dates]

    out = {
        "version": 1,
        "generated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "through": last_date.isoformat(),
        "min_years": min_years,
        "dates": dates,
        "reporting": reporting,
        "stations": stations,
        "events": events,
    }
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "records.json").write_text(json.dumps(out, separators=(",", ":")))
    broken = sum(1 for e in events if not e["tie"])
    log(f"wrote {out_dir / 'records.json'}: {len(stations)} stations, {len(dates)} days to {last_date}, {broken} records broken and {len(events) - broken} tied; {len(failed)} ids skipped; {acis.calls} ACIS calls")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="site/data")
    ap.add_argument("--cache", default="cache")
    ap.add_argument("--lookback", type=int, default=45, help="days shown, ending at the newest complete day")
    ap.add_argument("--min-years", type=int, default=30, help="a calendar day needs this many years of data before it can be called a record")
    ap.add_argument("--states", default=",".join(STATES))
    ap.add_argument("--refresh", action="store_true", help="rebuild every station's record table from the full period of record")
    ap.add_argument("--no-discovery", action="store_true", help="skip the StnMeta lookup and use only the built-in station list")
    ap.add_argument("--pause", type=float, default=0.2, help="seconds between ACIS calls")
    a = ap.parse_args(argv)
    res = build(Acis(pause=a.pause), a.out, a.cache, a.states.split(","), a.lookback, a.min_years, a.refresh, not a.no_discovery)
    return 0 if res else 2


if __name__ == "__main__":
    sys.exit(main())

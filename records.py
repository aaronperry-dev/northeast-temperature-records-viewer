"""Daily temperature records from a station's daily series: the table of records for every calendar day, and the days that beat or tied them.

Four kinds of record, as the National Weather Service keeps them (T = the day's temperature, so max is the daytime high and min the overnight low):
  hx  record high             the highest daily maximum for the calendar day
  ln  record low              the lowest daily minimum
  hn  record warm low         the highest daily minimum   ("record high minimum")
  lx  record cold high        the lowest daily maximum    ("record low maximum")

A day beats a record only against the years BEFORE it: the record for 14 December 2026 is the extreme of 14 December in 1872 .. 2025, so a day can never be compared with itself.
To keep the download small the table is built once from the whole period of record up to a cut-off year and cached; the years after the cut-off come in fresh with every build and are
folded in (prior()) when a day is checked.
"""
from collections import Counter, defaultdict

TYPES = ("hx", "ln", "hn", "lx")


def _blank():
    return {"hx": None, "lx": None, "hn": None, "ln": None, "nx": 0, "nn": 0}


def _valid_obs_t(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else None


def baseline_obs_hour(rows, min_samples=30):
    """Most common valid ACIS observation-time code (> 0) for non-missing temps in `rows`, or None."""
    counts = Counter()
    for r in rows:
        if len(r) < 5:
            continue
        tx, tn, tx_t, tn_t = r[1], r[2], _valid_obs_t(r[3]), _valid_obs_t(r[4])
        if tx is not None and tx_t is not None:
            counts[tx_t] += 1
        if tn is not None and tn_t is not None:
            counts[tn_t] += 1
    if not counts:
        return None
    code, n = min(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return code if n >= min_samples else None


def sanitize_rows(rows, lo=-65.0, hi=135.0):
    """Drop physically implausible spikes and inverted maxt < mint pairs (common un-QC'd AWOS glitches).

    Accepts 3-tuples (date, maxt, mint) or 5-tuples (date, maxt, mint, maxt_t, mint_t); clears the matching
    observation-time code when a temperature is dropped.
    """
    out = []
    for r in rows:
        d, tx, tn = r[0], r[1], r[2]
        has_t = len(r) >= 5
        tx_t, tn_t = (r[3], r[4]) if has_t else (None, None)
        if tx is not None and not (lo <= tx <= hi):
            tx = None
            tx_t = None
        if tn is not None and not (lo <= tn <= hi):
            tn = None
            tn_t = None
        if tx is not None and tn is not None and tx < tn:
            tx, tn = None, None
            tx_t, tn_t = None, None
        out.append((d, tx, tn, tx_t, tn_t) if has_t else (d, tx, tn))
    return out


def _upd(e, tx, tn, year):
    """Fold one year's values for one calendar day into its entry. A value equal to the record adds its year to the record's list (a tie in the past)."""
    if tx is not None:
        e["nx"] += 1
        for key, better in (("hx", tx > (e["hx"][0] if e["hx"] else -1e9)), ("lx", tx < (e["lx"][0] if e["lx"] else 1e9))):
            cur = e[key]
            if cur is None or better:
                e[key] = [tx, [year]]
            elif tx == cur[0]:
                cur[1].append(year)
    if tn is not None:
        e["nn"] += 1
        for key, better in (("hn", tn > (e["hn"][0] if e["hn"] else -1e9)), ("ln", tn < (e["ln"][0] if e["ln"] else 1e9))):
            cur = e[key]
            if cur is None or better:
                e[key] = [tn, [year]]
            elif tn == cur[0]:
                cur[1].append(year)


def build_table(rows, through_year):
    """rows: (date, maxt, mint[, ...]) in date order, any years; only years <= through_year are used.  -> {'MM-DD': entry}"""
    t = defaultdict(_blank)
    for r in rows:
        d, tx, tn = r[0], r[1], r[2]
        y = int(d[:4])
        if y <= through_year:
            _upd(t[d[5:]], tx, tn, y)
    return dict(t)


def prior(table, recent, mmdd, year, through_year):
    """The records for a calendar day as they stood before `year`: the cached table (years <= through_year) plus the fresh series for the years in between.
    recent: {'YYYY-MM-DD': (maxt, mint)}.  Returns a new entry; the table is not changed."""
    base = table.get(mmdd)
    e = _blank() if base is None else {k: ([v[0], list(v[1])] if isinstance(v, list) else v) for k, v in base.items()}
    for y in range(through_year + 1, year):
        row = recent.get(f"{y}-{mmdd}")
        if row:
            _upd(e, row[0], row[1], y)
    return e


def check_day(e, tx, tn, min_years):
    """Compare one observed day with the prior records `e`.  -> [(type, value, previous record, [its years], tied)]"""
    out = []
    if tx is not None and e["nx"] >= min_years:
        if e["hx"] and tx >= e["hx"][0]:
            out.append(("hx", tx, e["hx"][0], e["hx"][1], tx == e["hx"][0]))
        if e["lx"] and tx <= e["lx"][0]:
            out.append(("lx", tx, e["lx"][0], e["lx"][1], tx == e["lx"][0]))
    if tn is not None and e["nn"] >= min_years:
        if e["hn"] and tn >= e["hn"][0]:
            out.append(("hn", tn, e["hn"][0], e["hn"][1], tn == e["hn"][0]))
        if e["ln"] and tn <= e["ln"][0]:
            out.append(("ln", tn, e["ln"][0], e["ln"][1], tn == e["ln"][0]))
    return out


def find_events(table, through_year, recent, dates, min_years=30, obs_times=None, settled_t=None):
    """Every record broken or tied on `dates` ('YYYY-MM-DD' strings).

    When `obs_times` ({date: (maxt_t, mint_t)}) and `settled_t` (station's usual settled ACIS obs-time code)
    are given, events whose element obs-time code (> 0) differs from `settled_t` are tagged with
    prelim=True, obs_t=<code>, and settled_t=<baseline>.
    """
    baseline = _valid_obs_t(settled_t)
    events = []
    for d in dates:
        row = recent.get(d)
        if not row:
            continue
        e = prior(table, recent, d[5:], int(d[:4]), through_year)
        ot = obs_times.get(d) if obs_times else None
        for t, v, p, years, tied in check_day(e, row[0], row[1], min_years):
            ev = {"d": d, "t": t, "v": _clean(v), "p": _clean(p), "y": sorted(years)[-3:], "tie": tied}
            if baseline is not None and ot is not None:
                obs_t = _valid_obs_t(ot[0] if t in ("hx", "lx") else ot[1])
                if obs_t is not None and obs_t != baseline:
                    ev["prelim"] = True
                    ev["obs_t"] = obs_t
                    ev["settled_t"] = baseline
            events.append(ev)
    return events


def _clean(x):
    return int(x) if float(x).is_integer() else x


# ---------------------------------------------------------------------------------------------- the cache
def table_to_json(table, through_year):
    return {"through": through_year, "table": table}


def table_from_json(j):
    return j["table"], j["through"]

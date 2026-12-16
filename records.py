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
from collections import defaultdict

TYPES = ("hx", "ln", "hn", "lx")


def _blank():
    return {"hx": None, "lx": None, "hn": None, "ln": None, "nx": 0, "nn": 0}


def sanitize_rows(rows, lo=-65.0, hi=135.0):
    """Drop physically implausible spikes and inverted maxt < mint pairs (common un-QC'd AWOS glitches)."""
    out = []
    for d, tx, tn in rows:
        if tx is not None and not (lo <= tx <= hi):
            tx = None
        if tn is not None and not (lo <= tn <= hi):
            tn = None
        if tx is not None and tn is not None and tx < tn:
            tx, tn = None, None
        out.append((d, tx, tn))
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
    """rows: (date, maxt, mint) in date order, any years; only years <= through_year are used.  -> {'MM-DD': entry}"""
    t = defaultdict(_blank)
    for d, tx, tn in rows:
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


def find_events(table, through_year, recent, dates, min_years=30):
    """Every record broken or tied on `dates` ('YYYY-MM-DD' strings).  -> [{'d', 't', 'v', 'p', 'y', 'tie'}]"""
    events = []
    for d in dates:
        row = recent.get(d)
        if not row:
            continue
        e = prior(table, recent, d[5:], int(d[:4]), through_year)
        for t, v, p, years, tied in check_day(e, row[0], row[1], min_years):
            events.append({"d": d, "t": t, "v": _clean(v), "p": _clean(p), "y": sorted(years)[-3:], "tie": tied})
    return events


def _clean(x):
    return int(x) if float(x).is_integer() else x


# ---------------------------------------------------------------------------------------------- the cache
def table_to_json(table, through_year):
    return {"through": through_year, "table": table}


def table_from_json(j):
    return j["table"], j["through"]

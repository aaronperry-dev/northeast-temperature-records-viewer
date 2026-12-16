"""A small client for the ACIS Web Services (https://docs.rcc-acis.org/acisws/), the data service behind xmACIS2.

Calls used by this project:
  station_catalog(states)     StnMeta: ThreadEx long-record stations plus ASOS/AWOS airport stations in a list of states
  stations(states)            StnMeta: ThreadEx stations only (kept for compatibility)
  daily(sid, sdate, edate)    StnData: daily maximum and minimum temperature for one station

ThreadEx ids look like "BOSthr" and carry ACIS id-type code 9 ("BOSthr 9").
ASOS/AWOS airport ids use ICAO code type 5 (e.g. "KBOS 5") or, rarely, FAA code type 3 with a WBAN (1) id.
ACIS takes a JSON body by POST. A failed request is retried with a growing wait; an error ACIS reports in its own reply is not retried.
"""
import re
import time

import requests

BASE = "https://data.rcc-acis.org"
USER_AGENT = "northeast-temperature-records-viewer (github.com/aaronperry-dev/northeast-temperature-records-viewer)"
WBAN_CODE = "1"
FAA_CODE = "3"
ICAO_CODE = "5"
THREADEX_CODE = "9"

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ICAO_RE = re.compile(r"^(K[A-Z0-9]{3})\s+" + ICAO_CODE + r"$")
FAA_RE = re.compile(r"^([A-Z0-9]{3,4})\s+" + FAA_CODE + r"$")
AIRPORT_NAME_RE = re.compile(
    r"\b(AIRPORT|ARPT|AP|FLD|FIELD|JETPORT|AWOS|ASOS|AFB|NAS|AAF|CGAS|MCAS|MUNI|RGNL|INTL|HELIPORT)\b",
    re.IGNORECASE,
)


class AcisError(RuntimeError):
    pass


def num(v):
    """'72' -> 72.0; 'M', '', None and anything unreadable -> None."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    m = re.match(r"^\s*(-?\d+(?:\.\d+)?)", str(v))
    return float(m.group(1)) + 0.0 if m else None          # + 0.0 turns "-0" into 0


def unpack_cell(cell):
    """Parse an ACIS StnData cell -> (value_or_None, obs_time_int_or_None).

    Handles add="t" (['44', 7]), add="t,f" (['44', 7, ' ']), missing (['M', 0, 'M']), and plain strings ('44').
    """
    if isinstance(cell, (list, tuple)):
        val = num(cell[0]) if cell else None
        raw_t = cell[1] if len(cell) > 1 else None
        obs_t = raw_t if isinstance(raw_t, int) and not isinstance(raw_t, bool) else None
        return val, obs_t
    return num(cell), None


def threadex_sid(s):
    """The ThreadEx id in an ACIS 'sids' entry such as 'BOSthr 9', in the form to send back ('BOSthr 9'), or None."""
    m = re.match(r"^([A-Za-z0-9]{3,6}thr)\s+" + THREADEX_CODE + r"$", str(s).strip())
    return f"{m.group(1)} {THREADEX_CODE}" if m else None


def parse_valid_daterange(vdr):
    """ACIS StnMeta valid_daterange -> (earliest_start, latest_end) as 'YYYY-MM-DD' strings, or (None, None)."""
    starts, ends = [], []
    if not isinstance(vdr, list):
        return None, None
    for item in vdr:
        if isinstance(item, list) and len(item) >= 2:
            s, e = str(item[0] or ""), str(item[1] or "")
            if DATE_RE.match(s):
                starts.append(s)
            if DATE_RE.match(e):
                ends.append(e)
    return (min(starts) if starts else None), (max(ends) if ends else None)


def asos_sid_from_meta(m):
    """Return (sid, code, faa) for an ASOS/AWOS airport station in a StnMeta entry, or (None, None, None)."""
    sids = m.get("sids") or []
    if any(threadex_sid(s) for s in sids):
        return None, None, None
    icao = None
    faa = None
    has_wban = False
    for s in sids:
        t = str(s).strip()
        if t.endswith(f" {ICAO_CODE}"):
            match = ICAO_RE.match(t)
            if match and icao is None:
                icao = match.group(1)
        elif t.endswith(f" {FAA_CODE}"):
            match = FAA_RE.match(t)
            if match and faa is None:
                faa = match.group(1)
        elif t.endswith(f" {WBAN_CODE}"):
            has_wban = True
    if icao:
        return f"{icao} {ICAO_CODE}", icao, faa
    if faa and has_wban and AIRPORT_NAME_RE.search(m.get("name") or ""):
        return f"{faa} {FAA_CODE}", faa, faa
    return None, None, None


class Acis:
    def __init__(self, base=BASE, session=None, pause=0.2, retries=4, timeout=180):
        self.base, self.pause, self.retries, self.timeout = base.rstrip("/"), pause, retries, timeout
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})
        self.calls = 0

    def call(self, endpoint, params):
        last = None
        for attempt in range(self.retries):
            if attempt:
                time.sleep(2 ** attempt)
            time.sleep(self.pause)
            self.calls += 1
            try:
                r = self.session.post(f"{self.base}/{endpoint}", json=params, timeout=self.timeout)
            except requests.RequestException as e:
                last = e
                continue
            if r.status_code in (429, 500, 502, 503, 504):
                last = AcisError(f"{endpoint}: HTTP {r.status_code}")
                continue
            try:
                j = r.json()
            except ValueError:
                last = AcisError(f"{endpoint}: HTTP {r.status_code}, reply is not JSON")
                continue
            if isinstance(j, dict) and j.get("error"):
                raise AcisError(f"{endpoint}: {j['error']}")
            return j
        raise AcisError(f"{endpoint} failed after {self.retries} tries: {last}")

    # ---------------------------------------------------------------------------------------------- stations
    def station_catalog(self, states, include_asos=True):
        """Query StnMeta once -> {'threadex': [...], 'asos': [...]} with ThreadEx deduplication applied."""
        j = self.call("StnMeta", {
            "state": ",".join(states),
            "meta": "uid,name,state,ll,sids,valid_daterange",
            "elems": ["maxt", "mint"],
        })
        entries = j.get("meta", [])
        faa_ll = {}
        for m in entries:
            if m.get("ll"):
                for s in m.get("sids", []):
                    t = str(s).strip()
                    if t.endswith(f" {FAA_CODE}"):
                        faa_ll.setdefault(t.split()[0], m["ll"])

        thr = {}
        thr_codes = set()
        thr_uids = set()
        for m in entries:
            for s in m.get("sids", []):
                sid = threadex_sid(s)
                if not sid:
                    continue
                base = sid.split()[0][:-3].upper()
                ll = m.get("ll") or faa_ll.get(sid[:3])
                uid = m.get("uid")
                thr[sid] = {
                    "sid": sid,
                    "src": "thr",
                    "uid": uid,
                    "name": m.get("name") or sid,
                    "state": m.get("state"),
                    "lat": ll[1] if ll else None,
                    "lon": ll[0] if ll else None,
                }
                thr_codes.add(base)
                if uid is not None:
                    thr_uids.add(uid)

        asos = {}
        if include_asos:
            for m in entries:
                sid, code, faa = asos_sid_from_meta(m)
                if not sid:
                    continue
                uid = m.get("uid")
                if uid is not None and uid in thr_uids:
                    continue
                if (faa and faa.upper() in thr_codes) or code.upper() in thr_codes or (
                    len(code) == 4 and code.startswith("K") and code[1:].upper() in thr_codes
                ):
                    continue
                ll = m.get("ll")
                vdr_start, vdr_end = parse_valid_daterange(m.get("valid_daterange"))
                key = f"uid:{uid}" if uid is not None else sid
                asos[key] = {
                    "sid": sid,
                    "src": "asos",
                    "code": code,
                    "faa": faa,
                    "uid": uid,
                    "name": m.get("name") or code,
                    "state": m.get("state"),
                    "lat": ll[1] if ll else None,
                    "lon": ll[0] if ll else None,
                    "vdr_start": vdr_start,
                    "vdr_end": vdr_end,
                }

        return {"threadex": list(thr.values()), "asos": list(asos.values())}

    def stations(self, states):
        """ThreadEx stations only (kept for backward compatibility)."""
        return self.station_catalog(states, include_asos=False)["threadex"]

    # ---------------------------------------------------------------------------------------------- data
    def daily(self, sid, sdate="por", edate="por", include_obs_time=False):
        """-> (meta, rows) with meta = {'name', 'state', 'lat', 'lon'}.

        Default rows are (date, maxt, mint). When include_obs_time=True, ACIS is queried with add="t"
        and rows are (date, maxt, mint, maxt_t, mint_t), where *_t is the integer observation-time code or None.
        """
        elems = [{"name": "maxt", "add": "t"}, {"name": "mint", "add": "t"}] if include_obs_time else ["maxt", "mint"]
        j = self.call("StnData", {"sid": sid, "sdate": sdate, "edate": edate, "elems": elems, "meta": "name,state,ll"})
        m = j.get("meta") or {}
        meta = {"name": m.get("name"), "state": m.get("state")}
        if m.get("ll"):
            meta["lon"], meta["lat"] = m["ll"][0], m["ll"][1]
        rows = []
        for r in j.get("data", []):
            if len(r) >= 3 and DATE_RE.match(str(r[0])):
                tx, tx_t = unpack_cell(r[1])
                tn, tn_t = unpack_cell(r[2])
                if include_obs_time:
                    rows.append((r[0], tx, tn, tx_t, tn_t))
                else:
                    rows.append((r[0], tx, tn))
        return meta, rows

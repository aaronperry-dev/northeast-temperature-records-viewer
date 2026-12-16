"""A small client for the ACIS Web Services (https://docs.rcc-acis.org/acisws/), the data service behind xmACIS2.

Only the two calls this project needs:
  stations(states)            StnMeta: the ThreadEx (threaded, long-record) stations in a list of states
  daily(sid, sdate, edate)    StnData: daily maximum and minimum temperature for one station

ThreadEx ids look like "BOSthr" and carry ACIS id-type code 9, so they are always sent as "BOSthr 9".
ACIS takes a JSON body by POST. A failed request is retried with a growing wait; an error ACIS reports in its own reply (a bad id, say) is not retried.
"""
import re
import time

import requests

BASE = "https://data.rcc-acis.org"
USER_AGENT = "ne-temperature-records (github.com/aaronperry-dev/ne-temperature-records)"
THREADEX_CODE = "9"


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


def threadex_sid(s):
    """The ThreadEx id in an ACIS 'sids' entry such as 'BOSthr 9', in the form to send back ('BOSthr 9'), or None."""
    m = re.match(r"^([A-Za-z0-9]{3,6}thr)\s+" + THREADEX_CODE + r"$", str(s).strip())
    return f"{m.group(1)} {THREADEX_CODE}" if m else None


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
    def stations(self, states):
        """The ThreadEx stations whose metadata says they are in one of the states: [{'sid', 'name', 'state', 'lat', 'lon'}].  May be empty.

        ACIS lists a threaded station (BOSthr 9) with a name and a state but NO coordinates.  So lat/lon here are a guess taken from the ordinary station in the same reply whose FAA code
        is the first three letters of the id (BOS), or None; build.py prefers the hand-kept table in stations.py.
        """
        j = self.call("StnMeta", {"state": ",".join(states), "meta": "name,state,ll,sids", "elems": ["maxt", "mint"]})
        faa = {}
        for m in j.get("meta", []):
            if m.get("ll"):
                for s in m.get("sids", []):
                    if s.endswith(" 3"):
                        faa.setdefault(s.split()[0], m["ll"])
        out = {}
        for m in j.get("meta", []):
            for s in m.get("sids", []):
                sid = threadex_sid(s)
                if not sid:
                    continue
                ll = m.get("ll") or faa.get(sid[:3])
                out[sid] = {"sid": sid, "name": m.get("name") or sid, "state": m.get("state"), "lat": ll[1] if ll else None, "lon": ll[0] if ll else None}
        return list(out.values())

    # ---------------------------------------------------------------------------------------------- data
    def daily(self, sid, sdate="por", edate="por"):
        """-> (meta, rows) with rows = [(date 'YYYY-MM-DD', maxt or None, mint or None), ...] and meta = {'name', 'state', 'lat', 'lon'} (any may be missing)."""
        j = self.call("StnData", {"sid": sid, "sdate": sdate, "edate": edate, "elems": ["maxt", "mint"], "meta": "name,state,ll"})
        m = j.get("meta") or {}
        meta = {"name": m.get("name"), "state": m.get("state")}
        if m.get("ll"):
            meta["lon"], meta["lat"] = m["ll"][0], m["ll"][1]
        rows = []
        for r in j.get("data", []):
            if len(r) >= 3 and re.match(r"^\d{4}-\d{2}-\d{2}$", str(r[0])):
                rows.append((r[0], num(r[1]), num(r[2])))
        return meta, rows

"""Offline tests: the record logic, the ACIS reply parsing and a whole build against a fake ACIS (no network).   python -m pytest -q"""
import datetime as dt
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import acis as acis_mod  # noqa: E402
import build as B  # noqa: E402
import records as R  # noqa: E402

NOW = dt.datetime(2026, 12, 16, 15, 0, tzinfo=dt.timezone.utc)      # 10:00 EST on 16 Dec: the 15th is the newest complete day


def series(first=1950, last="2026-12-16", seed=1, special=None):
    """Synthetic daily (date, maxt, mint) rows from `first` to `last`; `special` overrides single days."""
    special = special or {}
    rng = random.Random(seed)
    rows, d = [], dt.date(first, 1, 1)
    end = dt.date.fromisoformat(last)
    while d <= end:
        doy = d.timetuple().tm_yday
        base = 52 + 28 * (1 - abs(doy - 200) / 165.0 if abs(doy - 200) < 165 else -0.2)
        tx = round(base + rng.randint(-9, 9))
        tn = tx - rng.randint(8, 20)
        rows.append((d.isoformat(), special.get(d.isoformat(), (tx, tn))[0], special.get(d.isoformat(), (tx, tn))[1]))
        d += dt.timedelta(days=1)
    return rows


class FakeAcis:
    """Stands in for acis.Acis: station lookup and StnData over synthetic series."""
    def __init__(self, stations, data):
        self._stations, self.data, self.calls, self.log = stations, data, 0, []

    def stations(self, states):
        return [s for s in self._stations if s["state"] in states]

    def daily(self, sid, sdate="por", edate="por", include_obs_time=False):
        self.calls += 1
        self.log.append((sid, sdate, edate))
        if sid not in self.data:
            raise acis_mod.AcisError(f"StnData: invalid sid {sid}")
        meta, rows = self.data[sid]
        lo = "0000-00-00" if sdate == "por" else sdate
        hi = "9999-99-99" if edate == "por" else edate
        out = [r for r in rows if lo <= r[0] <= hi]
        if not include_obs_time:
            out = [r[:3] for r in out]
        return meta, out


# ---------------------------------------------------------------------------------------------- parsing
def test_num_reads_acis_values():
    assert acis_mod.num("72") == 72.0
    assert acis_mod.num("-4") == -4.0
    assert acis_mod.num("33.5") == 33.5
    assert acis_mod.num("M") is None and acis_mod.num("") is None and acis_mod.num(None) is None
    assert acis_mod.num(70) == 70.0


def test_threadex_sid():
    assert acis_mod.threadex_sid("BOSthr 9") == "BOSthr 9"
    assert acis_mod.threadex_sid("BOSthr") is None                  # needs the id type
    assert acis_mod.threadex_sid("KBOS 5") is None
    assert acis_mod.threadex_sid("725090 1") is None


# ---------------------------------------------------------------------------------------------- the record logic
def test_table_holds_extremes_and_years():
    rows = [("1990-12-14", 40, 30), ("2001-12-14", 45, 20), ("2010-12-14", 45, 35), ("2015-12-14", 30, 20)]
    e = R.build_table(rows, 2020)["12-14"]
    assert e["hx"] == [45, [2001, 2010]]                       # a tie in the past keeps both years
    assert e["lx"] == [30, [2015]]
    assert e["hn"] == [35, [2010]] and e["ln"] == [20, [2001, 2015]]
    assert e["nx"] == 4 and e["nn"] == 4


def test_table_ignores_years_after_the_cutoff():
    rows = [("2000-12-14", 40, 30), ("2025-12-14", 90, -20)]
    e = R.build_table(rows, 2024)["12-14"]
    assert e["hx"][0] == 40 and e["ln"][0] == 30


def test_a_day_is_never_compared_with_itself_or_later_years():
    rows = series(1950, "2024-12-31")
    table = R.build_table(rows, 2024)
    recent = {"2025-12-14": (99, -40), "2026-12-14": (98, -39)}
    ev = R.find_events(table, 2024, recent, ["2025-12-14", "2026-12-14"], 30)
    by = {(e["d"], e["t"]): e for e in ev}
    assert by[("2025-12-14", "hx")]["v"] == 99 and not by[("2025-12-14", "hx")]["tie"]
    # 2026 is checked against the table AND 2025, so 98 does not beat 99
    assert ("2026-12-14", "hx") not in by and ("2026-12-14", "ln") not in by
    assert by[("2025-12-14", "ln")]["v"] == -40


def test_broken_tied_and_all_four_kinds():
    base = series(1950, "2025-12-31", seed=3)
    table = R.build_table(base, 2024)
    e = R.prior(table, {k[0]: (k[1], k[2]) for k in base if k[0].startswith("2025")}, "12-14", 2026, 2024)
    recent = {
        "2026-12-14": (e["hx"][0] + 3, e["ln"][0] - 4),            # record high and record low
        "2026-12-13": (None, None),
    }
    e13 = R.prior(table, {k[0]: (k[1], k[2]) for k in base if k[0].startswith("2025")}, "12-13", 2026, 2024)
    recent["2026-12-13"] = (e13["hx"][0], e13["hn"][0] + 1)        # tied high; record warm low
    e12 = R.prior(table, {k[0]: (k[1], k[2]) for k in base if k[0].startswith("2025")}, "12-12", 2026, 2024)
    recent["2026-12-12"] = (e12["lx"][0] - 1, e12["ln"][0] + 5)    # record cold high only
    ev = R.find_events(table, 2024, recent, ["2026-12-12", "2026-12-13", "2026-12-14"], 30)
    got = {(x["d"], x["t"]): x for x in ev}
    assert got[("2026-12-14", "hx")]["v"] - got[("2026-12-14", "hx")]["p"] == 3
    assert got[("2026-12-14", "ln")]["p"] - got[("2026-12-14", "ln")]["v"] == 4
    assert got[("2026-12-13", "hx")]["tie"] is True
    assert got[("2026-12-13", "hn")]["tie"] is False
    assert got[("2026-12-12", "lx")]["tie"] is False
    assert ("2026-12-12", "ln") not in got and ("2026-12-12", "hx") not in got


def test_short_records_are_not_called_records():
    table = R.build_table([("2020-12-14", 40, 30), ("2021-12-14", 41, 31)], 2024)
    assert R.find_events(table, 2024, {"2026-12-14": (99, 99)}, ["2026-12-14"], 30) == []
    assert len(R.find_events(table, 2024, {"2026-12-14": (99, 99)}, ["2026-12-14"], 2)) == 2


def test_leap_day():
    rows = [("1952-02-29", 50, 30), ("1956-02-29", 55, 35), ("1960-02-29", 40, 25)]
    table = R.build_table(rows, 2024)
    assert table["02-29"]["hx"] == [55, [1956]]
    ev = R.find_events(table, 2024, {"2028-02-29": (60, 20)}, ["2028-02-29"], 3)
    assert {e["t"] for e in ev} == {"hx", "ln"}


# ---------------------------------------------------------------------------------------------- a whole build
def make_fake():
    special = {"2026-12-15": (95, -45), "2026-12-16": (120, -90)}          # the 16th is today: must not count
    stations = [
        {"sid": "AAAthr 9", "name": "Alpha Area", "state": "ME", "lat": 44.8, "lon": -68.8},
        {"sid": "BBBthr 9", "name": "Bravo Area", "state": "MA", "lat": 42.36, "lon": -71.0},
        {"sid": "CCCthr 9", "name": "Far Away", "state": "CA", "lat": 34.0, "lon": -118.0},
    ]
    data = {
        "AAAthr 9": ({"name": "Alpha Area", "state": "ME", "lat": 44.8, "lon": -68.8}, series(seed=1, special=special)),
        "BBBthr 9": ({"name": "Bravo Area", "state": "MA", "lat": 42.36, "lon": -71.0}, series(seed=2)),
        "CCCthr 9": ({"name": "Far Away", "state": "CA", "lat": 34.0, "lon": -118.0}, series(seed=3)),
    }
    return FakeAcis(stations, data)


def test_build_end_to_end_and_cache(tmp_path):
    fake = make_fake()
    out = B.build(fake, tmp_path / "out", tmp_path / "cache", states=["ME", "MA"], lookback=10, seeds=["ZZZthr"], now=NOW)
    assert out["through"] == "2026-12-15"                          # the 16th (today) is not complete
    assert out["dates"][-1] == "2026-12-15" and len(out["dates"]) == 10
    assert [s["id"] for s in out["stations"]] == ["BBBthr", "AAAthr"] or [s["id"] for s in out["stations"]] == ["AAAthr", "BBBthr"]
    ids = {s["id"] for s in out["stations"]}
    assert ids == {"AAAthr", "BBBthr"}                             # the California station and the unknown seed are left out
    alpha = [s for s in out["stations"] if s["id"] == "AAAthr"][0]
    idx = out["stations"].index(alpha)
    ev = {(e["d"], e["t"]): e for e in out["events"] if e["s"] == idx}
    assert ev[("2026-12-15", "hx")]["v"] == 95 and not ev[("2026-12-15", "hx")]["tie"]
    assert ev[("2026-12-15", "ln")]["v"] == -45
    assert not any(e["d"] == "2026-12-16" for e in out["events"])
    assert len(out["reporting"]) == 10 and out["reporting"][-1] == 2
    assert json.loads((tmp_path / "out" / "records.json").read_text())["events"] == out["events"]
    assert (tmp_path / "cache" / "AAAthr_9.json").is_file()

    # second run: uses the cache, only asks for the years after it, and gets the same answer
    fake2 = make_fake()
    out2 = B.build(fake2, tmp_path / "out2", tmp_path / "cache", states=["ME", "MA"], lookback=10, seeds=[], now=NOW)
    assert out2["events"] == out["events"]
    asked = [c for c in fake2.log if c[0] == "AAAthr 9"]
    assert asked == [("AAAthr 9", "2025-01-01", "2026-12-15")]


def test_build_with_no_stations_returns_none(tmp_path):
    fake = FakeAcis([], {})
    assert B.build(fake, tmp_path / "o", tmp_path / "c", seeds=["QQQthr"], now=NOW) is None


def test_build_survives_a_failed_lookup(tmp_path):
    fake = make_fake()

    def boom(states):
        raise acis_mod.AcisError("StnMeta: nope")
    fake.stations = boom
    out = B.build(fake, tmp_path / "o", tmp_path / "c", states=["ME", "MA"], lookback=5, seeds=["AAAthr", "BBBthr"], now=NOW)
    assert {s["id"] for s in out["stations"]} == {"AAAthr", "BBBthr"}


def test_est_today():
    assert B.est_today(dt.datetime(2026, 12, 16, 4, 59, tzinfo=dt.timezone.utc)) == dt.date(2026, 12, 15)
    assert B.est_today(dt.datetime(2026, 12, 16, 5, 0, tzinfo=dt.timezone.utc)) == dt.date(2026, 12, 16)


# ---------------------------------------------------------------------------------------------- ACIS replies, as the live service sends them
class FakeSession:
    def __init__(self, reply, status=200):
        self.reply, self.status, self.headers = reply, status, {}
        self.sent = []

    def post(self, url, json=None, timeout=None):
        self.sent.append((url, json))
        outer = self

        class R:
            status_code = outer.status

            def json(self_):
                return outer.reply
        return R()


def test_stations_finds_threadex_without_coordinates():
    reply = {"meta": [
        {"state": "MA", "sids": ["14739 1", "BOS 3", "KBOS 5"], "ll": [-71.00975, 42.36057], "name": "BOSTON LOGAN INTERNATIONAL AIRPORT"},
        {"state": "MA", "sids": ["BOSthr 9"], "name": "Boston Area"},                 # no ll, as ACIS sends it
        {"state": "NJ", "sids": ["BELN4thr 9"], "name": "Belvidere Area"},            # a 5-character id
        {"state": "NY", "sids": ["725090 1"], "ll": [-70.0, 40.0], "name": "Not threaded"},
    ]}
    a = acis_mod.Acis(session=FakeSession(reply), pause=0)
    got = {s["sid"]: s for s in a.stations(["MA", "NJ"])}
    assert set(got) == {"BOSthr 9", "BELN4thr 9"}
    assert (got["BOSthr 9"]["lat"], got["BOSthr 9"]["lon"]) == (42.36057, -71.00975)      # from the airport with the same FAA code
    assert got["BELN4thr 9"]["lat"] is None


def test_daily_parses_rows_and_meta():
    reply = {"meta": {"name": "Boston Area", "state": "MA"}, "data": [["2026-12-14", "59", "43"], ["2026-12-15", "65", "M"], ["bad", "1", "2"]]}
    a = acis_mod.Acis(session=FakeSession(reply), pause=0)
    meta, rows = a.daily("BOSthr 9", "2026-12-14", "2026-12-15")
    assert meta["name"] == "Boston Area" and "lat" not in meta
    assert rows == [("2026-12-14", 59.0, 43.0), ("2026-12-15", 65.0, None)]


def test_an_acis_error_is_raised_not_retried():
    s = FakeSession({"error": "Invalid sid"})
    a = acis_mod.Acis(session=s, pause=0, retries=3)
    try:
        a.daily("XXXthr 9")
        assert False, "should raise"
    except acis_mod.AcisError as e:
        assert "Invalid sid" in str(e)
    assert len(s.sent) == 1


def test_num_negative_zero():
    assert str(acis_mod.num("-0")) == "0.0"


def test_locations_cover_the_states_and_ids_parse():
    import stations
    assert len(stations.LOCATIONS) >= 50
    for code, (st, name, (lat, lon)) in stations.LOCATIONS.items():
        assert acis_mod.threadex_sid(code + "thr 9"), code
        assert 36 < lat < 48 and -83 < lon < -66, code


# ---------------------------------------------------------------------------------------------- ASOS/AWOS support
def test_station_catalog_finds_and_deduplicates_asos():
    reply = {"meta": [
        {"uid": 1, "state": "MA", "sids": ["14739 1", "BOS 3", "KBOS 5"], "ll": [-71.00975, 42.36057], "name": "BOSTON LOGAN INTERNATIONAL AIRPORT", "valid_daterange": [["1936-01-01", "2026-12-15"], ["1936-01-01", "2026-12-15"]]},
        {"uid": 2, "state": "MA", "sids": ["BOSthr 9"], "name": "Boston Area"},
        {"uid": 3, "state": "ME", "sids": ["54772 1", "IZG 3", "KIZG 5"], "ll": [-70.9478, 43.9911], "name": "EASTERN SLOPES REGIONAL AIRPORT", "valid_daterange": [["1995-03-01", "2026-12-15"], ["1995-03-01", "2026-12-15"]]},
        {"uid": 4, "state": "CT", "sids": ["99999 1", "4B8 3"], "ll": [-72.86, 41.69], "name": "ROBERTSON FIELD", "valid_daterange": [["1994-01-01", "2026-12-15"], ["1994-01-01", "2026-12-15"]]},
        {"uid": 5, "state": "ME", "sids": ["12345 1", "ABC 3"], "ll": [-70.0, 44.0], "name": "TOWN WATER PLANT", "valid_daterange": [["1980-01-01", "2026-12-15"], ["1980-01-01", "2026-12-15"]]},
        {"uid": 6, "state": "ME", "sids": ["170100 2"], "ll": [-70.1, 44.1], "name": "COOP ONLY SITE", "valid_daterange": [["1950-01-01", "2026-12-15"], ["1950-01-01", "2026-12-15"]]},
    ]}
    a = acis_mod.Acis(session=FakeSession(reply), pause=0)
    cat = a.station_catalog(["MA", "ME", "CT"], include_asos=True)
    assert {s["sid"] for s in cat["threadex"]} == {"BOSthr 9"}
    assert {s["sid"] for s in cat["asos"]} == {"KIZG 5", "4B8 3"}


def test_build_includes_asos_dedups_and_prefilters(tmp_path):
    class CatalogAcis(FakeAcis):
        def __init__(self, thr, asos, data):
            super().__init__(thr, data)
            self._asos = asos

        def station_catalog(self, states, include_asos=True):
            return {
                "threadex": [s for s in self._stations if s["state"] in states],
                "asos": [s for s in self._asos if s["state"] in states] if include_asos else [],
            }

    thr = [{"sid": "AAAthr 9", "src": "thr", "uid": 10, "name": "Alpha Area", "state": "ME", "lat": 44.8, "lon": -68.8}]
    asos = [
        {"sid": "KAAA 5", "src": "asos", "code": "KAAA", "faa": "AAA", "uid": 11, "name": "ALPHA INTL ARPT", "state": "ME", "lat": 44.8, "lon": -68.8, "vdr_start": "1950-01-01", "vdr_end": "2026-12-15"},
        {"sid": "KIZG 5", "src": "asos", "code": "KIZG", "faa": "IZG", "uid": 12, "name": "EASTERN SLOPES RGNL ARPT", "state": "ME", "lat": 43.99, "lon": -70.95, "vdr_start": "1990-01-01", "vdr_end": "2026-12-15"},
        {"sid": "KSHRT 5", "src": "asos", "code": "KSHRT", "faa": "SHRT", "uid": 13, "name": "NEW AWOS AIRPORT", "state": "ME", "lat": 44.1, "lon": -70.2, "vdr_start": "2010-01-01", "vdr_end": "2026-12-15"},
        {"sid": "KOLD 5", "src": "asos", "code": "KOLD", "faa": "OLD", "uid": 14, "name": "CLOSED AIRPORT", "state": "ME", "lat": 44.2, "lon": -70.3, "vdr_start": "1980-01-01", "vdr_end": "2020-05-01"},
    ]
    data = {
        "AAAthr 9": ({"name": "Alpha Area", "state": "ME", "lat": 44.8, "lon": -68.8}, series(1950, seed=1)),
        "KIZG 5": ({"name": "EASTERN SLOPES RGNL ARPT", "state": "ME", "lat": 43.99, "lon": -70.95}, series(1990, seed=4, special={"2026-12-15": (100, -40)})),
        "KSHRT 5": ({"name": "NEW AWOS AIRPORT", "state": "ME", "lat": 44.1, "lon": -70.2}, series(2010, seed=5)),
    }
    fake = CatalogAcis(thr, asos, data)
    out = B.build(fake, tmp_path / "out", tmp_path / "cache", states=["ME"], lookback=5, seeds=[], now=NOW)
    assert {s["id"] for s in out["stations"]} == {"AAAthr", "KIZG"}
    assert out["reporting_by_src"]["thr"][-1] == 1 and out["reporting_by_src"]["asos"][-1] == 1
    asked_sids = {c[0] for c in fake.log}
    assert "KSHRT 5" not in asked_sids and "KOLD 5" not in asked_sids and "KAAA 5" not in asked_sids
    izg = next(s for s in out["stations"] if s["id"] == "KIZG")
    assert izg["src"] == "asos" and izg["code"] == "KIZG" and izg["n"] == "Eastern Slopes Regional Airport"

    # Lowering --asos-min-years pulls in KSHRT
    out_short = B.build(fake, tmp_path / "out2", tmp_path / "cache", states=["ME"], lookback=5, seeds=[], asos_min_years=15, now=NOW)
    assert {s["id"] for s in out_short["stations"]} == {"AAAthr", "KIZG", "KSHRT"}


def test_sanitize_rows_and_name_formatting():
    rows = [("2026-12-14", 190.0, 20.0), ("2026-12-15", 30.0, 40.0), ("2026-12-16", 45.0, 25.0)]
    assert R.sanitize_rows(rows) == [("2026-12-14", None, 20.0), ("2026-12-15", None, None), ("2026-12-16", 45.0, 25.0)]
    assert B.format_station_name("PORTLAND INTL JETPORT", "asos") == "Portland Intl Jetport"
    assert B.format_station_name("Boston Area", "thr") == "Boston"


def test_legacy_thr_cache_fallback(tmp_path):
    rows = series(1950, "2024-12-31", seed=1)
    legacy = tmp_path / "cache" / "AAAthr.json"
    legacy.parent.mkdir(parents=True)
    legacy.write_text(json.dumps({**R.table_to_json(R.build_table(rows, 2024), 2024), "por": 1950, "meta": {"name": "Alpha Area", "state": "ME", "lat": 44.8, "lon": -68.8}}))
    fake = make_fake()
    B.build(fake, tmp_path / "out", tmp_path / "cache", states=["ME"], lookback=5, seeds=[], include_asos=False, now=NOW)
    assert [c for c in fake.log if c[0] == "AAAthr 9"] == [("AAAthr 9", "2025-01-01", "2026-12-15")]


def test_find_events_keeps_most_recent_tied_years():
    rows = [(f"{y}-12-14", 50, 30) for y in (1950, 1965, 1980, 1995, 2010)] + [(f"{y}-12-14", 40, 35) for y in range(1951, 1985)]
    table = R.build_table(rows, 2024)
    ev = R.find_events(table, 2024, {"2026-12-14": (50, 32)}, ["2026-12-14"], 30)
    assert ev[0]["y"] == [1980, 1995, 2010] and ev[0]["tie"] is True


# ---------------------------------------------------------------------------------------------- observation-time / preliminary detection
def test_unpack_cell_and_daily_with_obs_time():
    assert acis_mod.unpack_cell("72") == (72.0, None)
    assert acis_mod.unpack_cell(["44", 7]) == (44.0, 7)
    assert acis_mod.unpack_cell(["38", 1, " "]) == (38.0, 1)
    assert acis_mod.unpack_cell(["M", 0, "M"]) == (None, 0)
    assert acis_mod.unpack_cell(["-0", 1]) == (0.0, 1)
    assert acis_mod.unpack_cell(["44", True]) == (44.0, None)

    reply = {
        "meta": {"name": "MOUNT WASHINGTON", "state": "NH", "ll": [-71.30336, 44.27018]},
        "data": [
            ["2025-12-13", ["7", 1, " "], ["-1", 1, " "]],
            ["2025-12-14", ["M", 0, "M"], ["-15", 1, " "]],
            ["2025-12-15", ["-2", 1, " "], ["M", 0, "M"]],
            ["2026-12-15", ["44", 7], ["39", 7]],
        ],
    }
    sess = FakeSession(reply)
    a = acis_mod.Acis(session=sess, pause=0)
    meta, rows = a.daily("KMWN 5", "2025-12-13", "2026-12-15", include_obs_time=True)
    assert sess.sent[0][1]["elems"] == [{"name": "maxt", "add": "t"}, {"name": "mint", "add": "t"}]
    assert meta["lat"] == 44.27018
    assert rows == [
        ("2025-12-13", 7.0, -1.0, 1, 1),
        ("2025-12-14", None, -15.0, 0, 1),
        ("2025-12-15", -2.0, None, 1, 0),
        ("2026-12-15", 44.0, 39.0, 7, 7),
    ]


def test_baseline_obs_hour_and_sanitize_preserve_obs_codes():
    kmwn_settled = [
        ("1992-12-15", 38.0, 34.0, 1, 1),
        ("2025-12-13", 7.0, -1.0, 1, 1),
        ("2025-12-14", None, -15.0, 0, 1),
        ("2025-12-15", -2.0, None, 1, 0),
    ]
    assert R.baseline_obs_hour(kmwn_settled, min_samples=3) == 1
    assert R.baseline_obs_hour(kmwn_settled, min_samples=10) is None
    # Missing-only rows (t=0) never form a baseline
    assert R.baseline_obs_hour([("2025-12-14", None, None, 0, 0)] * 40, min_samples=5) is None
    # COOP-style station settled at t=7 keeps 7 as baseline
    assert R.baseline_obs_hour([("2025-12-15", 30.0, 15.0, 7, 7)] * 20, min_samples=30) == 7

    san = R.sanitize_rows([
        ("2026-12-14", 190.0, 20.0, 7, 7),
        ("2026-12-15", 30.0, 40.0, 7, 7),
        ("2026-12-16", 44.0, 39.0, 7, 1),
    ])
    assert san == [
        ("2026-12-14", None, 20.0, None, 7),
        ("2026-12-15", None, None, None, None),
        ("2026-12-16", 44.0, 39.0, 7, 1),
    ]


def test_find_events_tags_prelim_per_element():
    rows = [(f"{y}-12-15", 38.0, 34.0) for y in range(1990, 2025)]
    table = R.build_table(rows, 2024)
    recent = {"2025-12-15": (-2.0, None), "2026-12-15": (44.0, 39.0)}
    # High (44) settled at t=1; warm low (39) preliminary at t=7
    obs_times = {"2026-12-15": (1, 7)}
    ev = R.find_events(table, 2024, recent, ["2026-12-15"], 30, obs_times=obs_times, settled_t=1)
    by_t = {e["t"]: e for e in ev}
    assert by_t["hn"]["prelim"] is True and by_t["hn"]["obs_t"] == 7 and by_t["hn"]["settled_t"] == 1
    assert "prelim" not in by_t["hx"]

    # COOP station whose settled_t is 7 does not false-positive on t=7
    ev_coop = R.find_events(table, 2024, recent, ["2026-12-15"], 30, obs_times={"2026-12-15": (7, 7)}, settled_t=7)
    assert all("prelim" not in e for e in ev_coop)


def test_build_detects_kmwn_prelim_from_fresh_and_legacy_cache(tmp_path):
    class CatalogAcis(FakeAcis):
        def station_catalog(self, states, include_asos=True):
            return {"threadex": [], "asos": self._stations if include_asos else []}

    kmwn_rows = []
    d = dt.date(1990, 1, 1)
    while d <= dt.date(2026, 12, 15):
        ds = d.isoformat()
        if ds == "1992-12-15":
            kmwn_rows.append((ds, 38.0, 34.0, 1, 1))
        elif ds == "2025-12-13":
            kmwn_rows.append((ds, 7.0, -1.0, 1, 1))
        elif ds == "2025-12-14":
            kmwn_rows.append((ds, None, -15.0, 0, 1))
        elif ds == "2025-12-15":
            kmwn_rows.append((ds, -2.0, None, 1, 0))
        elif ds == "2026-12-15":
            kmwn_rows.append((ds, 44.0, 39.0, 7, 7))
        elif ds.startswith("2026-12-"):
            kmwn_rows.append((ds, 25.0, 10.0, 7, 7))
        else:
            kmwn_rows.append((ds, 20.0, 5.0, 1, 1))
        d += dt.timedelta(days=1)

    stns = [{
        "sid": "KMWN 5", "src": "asos", "code": "KMWN", "faa": "MWN", "uid": 17642,
        "name": "MOUNT WASHINGTON", "state": "NH", "lat": 44.2702, "lon": -71.3034,
        "vdr_start": "1990-01-01", "vdr_end": "2026-12-15",
    }]
    data = {"KMWN 5": ({"name": "MOUNT WASHINGTON", "state": "NH", "lat": 44.2702, "lon": -71.3034}, kmwn_rows)}
    fake = CatalogAcis(stns, data)

    # Fresh build persists obs_t=1 in cache and flags 2026-12-15 warm low (39 vs 34 in 1992) as prelim
    out = B.build(fake, tmp_path / "out", tmp_path / "cache", states=["NH"], lookback=5, seeds=[], now=NOW)
    cache_json = json.loads((tmp_path / "cache" / "KMWN_5.json").read_text())
    assert cache_json["obs_t"] == 1
    hn = next(e for e in out["events"] if e["d"] == "2026-12-15" and e["t"] == "hn")
    assert hn["v"] == 39 and hn["p"] == 34 and hn["y"] == [1992]
    assert hn["prelim"] is True and hn["obs_t"] == 7 and hn["settled_t"] == 1

    # Cached run reuses saved obs_t=1 without needing full POR download
    out2 = B.build(fake, tmp_path / "out2", tmp_path / "cache", states=["NH"], lookback=5, seeds=[], now=NOW)
    assert out2["events"] == out["events"]

    # Legacy cache (no obs_t key) still derives baseline=1 from 2025 tail rows and flags 2026-12-15
    legacy_dir = tmp_path / "legacy_cache"
    legacy_dir.mkdir()
    del cache_json["obs_t"]
    (legacy_dir / "KMWN_5.json").write_text(json.dumps(cache_json))
    out3 = B.build(fake, tmp_path / "out3", legacy_dir, states=["NH"], lookback=5, seeds=[], now=NOW)
    assert out3["events"] == out["events"]

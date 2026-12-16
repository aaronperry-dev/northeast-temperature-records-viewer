# Northeast Temperature Records Dashboard

A map of the daily temperature records broken or tied across the Northeast in the last few weeks, for GitHub Pages. It uses the same self-drawn vector basemap as the other map pages (Leaflet 1.9.4 with `basemap.js` and `basemap.json`; no map tiles are requested from anywhere).

Data come from the **ThreadEx** long-record stations in NOAA's ACIS (Applied Climate Information System), the same series that xmACIS2 and the ThreadEx site read. A GitHub Action rebuilds `data/records.json` every few hours and deploys the page.

## What the page shows

| Marker | Kind | Meaning |
|---|---|---|
| red triangle up | Record High | highest daily maximum for that calendar day |
| orange diamond | Record Warm Low | highest daily minimum for that calendar day |
| blue triangle down | Record Low | lowest daily minimum for that calendar day |
| purple square | Record Cold High | lowest daily maximum for that calendar day |

- Marker size is how far the old record was beaten (1–2°, 3–5°, 6–9°, 10°+). A hollow marker is a tie.
- One marker per station: its biggest record in the chosen period. A number on the marker means more than one record at that station.
- Period (1 to 45 days or a single day), the kind of record, and ties on or off are all in the toolbar. The four tiles on the right also work as filters.
- The bar chart counts records per day. Click a bar to see that day, or tab to a bar and press Enter.
- Hover a marker (or tap it on a phone) for the dates, values and the old record with its year(s).
- Layers: light or dark basemap, borders, counties, place names, coastlines, grid, scale bar, legend, tied records, and the temperature printed beside each marker. Counties and temperatures are on when the page loads.
- The list has four columns: **New** (the temperature that set the record), **Previously set** (the old record and the year or years, for example `48° in 2019`), **Margin** (degrees beaten, or **Tied**).
- PNG exports the map as shown, with a title band and the credit line.
- The address keeps the view, so a link shares the same period, kind and zoom.

## How a record is decided

For every station the build downloads the whole period of record once and builds a table of the extremes for each calendar day (the four kinds above). A day in the last 45 days is a record if it beats the table **as it stood before that year**, so a day is never compared with itself or with a later year. A tie is flagged separately.

- A calendar day needs at least 30 earlier years of data before it can have a record (`--min-years`).
- Only days that are over in Eastern standard time are used, so a day still in progress cannot show a partial maximum.
- Missing values (`M`) are skipped. A trace-style `-0` is read as 0.
- The cache keeps each table up to two years back. A normal run downloads only the newest months, then folds those years in.
- I checked the table against ACIS's own per-calendar-day extremes (Boston, Dec 15 and Jul 4, all four kinds): the values and years agreed.

## Caveats

- **Preliminary data.** These are computed from ACIS daily data that can still be corrected. This is not the NWS official list of records, and a station can be revised later.
- **Stations.** ThreadEx stations are the long-record, merged sites (55 in the 12 states covered), not every ASOS or COOP site. A marker is placed at the airport or observatory the thread is named for.
- **Approximate coordinates.** ACIS gives no coordinates for ThreadEx stations. `stations.py` takes them from the ordinary station with the same FAA code. Thirteen with no such station (marked `# ~ placed by hand`, for example DCA, NYC, NAK, MQE, AVP) are placed by hand, good to a mile or two.
- A station can lag: the page lists how many stations reported on the newest day, and a station that stops reporting simply has no recent days.

## Set up

1. Create a repository and put every file here in it (keep `.github/workflows/`; a phone or browser upload may skip hidden folders, so add `update.yml` and `tests.yml` through "Add file" on GitHub if needed, with the path `.github/workflows/update.yml`).
2. **Settings > Pages > Source: GitHub Actions.**
3. **Actions > Update And Deploy > Run workflow.** The first run downloads each station's full record, about 90 seconds of ACIS calls. The page is live at `https://<user>.github.io/<repo>/` when it finishes.
4. It then updates on GitHub's own schedule (`25 */3 * * *`, which can run late) and on every push to `main`. To run on the minute instead, point a timer such as cron-job.org at the `workflow_dispatch` API, the same way as the other repos.

The cache lives in the Actions cache (`cache/`). If it is lost, the next run simply downloads everything again.

## Run it locally

```
pip install -r requirements.txt
python build.py --out site/data --cache cache          # about 90 s the first time, then about 40 s
python -m pytest -q                                      # offline tests
cp index.html style.css app.js leaflet.js leaflet.css basemap.js basemap.json site/
python stamp.py site                                     # fills the version tokens in index.html
python -m http.server --directory site 8000
```

Useful options for `build.py`: `--lookback 60` (days shown), `--min-years 40`, `--states CT,MA,ME`, `--refresh` (rebuild every table), `--no-discovery` (only the stations in `stations.py`).

## Change the area

`STATES` in `build.py` lists the 12 postal codes. ACIS is asked for the threaded stations in them. A new station is found automatically (its coordinates are matched by FAA code); add it to `stations.py` to set the name and position yourself. Then adjust the map bounds in `app.js` (`fitBounds` and `setMaxBounds` in `initMap`).

## Files

| File | What it is |
|---|---|
| `index.html`, `style.css`, `app.js` | the page |
| `basemap.js`, `basemap.json`, `leaflet.js`, `leaflet.css`, `LEAFLET-LICENSE` | the shared basemap and Leaflet |
| `build.py` | station discovery, download, cache, writes `data/records.json` |
| `acis.py` | ACIS Web Services client (StnMeta, StnData) |
| `records.py` | the record logic (calendar-day table, broken and tied) |
| `stations.py` | ThreadEx station names and positions |
| `stamp.py` | content-hashes the static files so the browser keeps unchanged ones |
| `tests/test_records.py` | offline tests |
| `.github/workflows/update.yml` | build and deploy to Pages |
| `.github/workflows/tests.yml` | runs the tests on pushes and pull requests |

## Data and credits

Records: NOAA Regional Climate Centers, ACIS Web Services and ThreadEx (https://threadex.rcc-acis.org/). Basemap: Natural Earth, US Census Bureau, GeoNames. Leaflet is BSD-2-Clause (see `LEAFLET-LICENSE`).

Data compiled and map created by Aaron Perry (aaronperry-dev.github.io)

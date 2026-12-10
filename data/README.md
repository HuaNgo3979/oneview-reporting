# data/

OneView reads campaign exports as CSV files, turns them into one JSON file
(`processed/oneview_data.json`), and injects that file into the dashboard template.

```
data/
  raw/        DiDi's extract as CSV (local only, gitignored, never committed)
  sample/     synthetic sample data, generated on demand (gitignored)
  processed/
    oneview_data.json   built from DiDi's extract; the same values as the published dashboard
```

`raw/` and `sample/` have the same shape, so every command works on either one.

## Data rules

- DiDi's extract is confidential. The extract files themselves (the workbooks and the
  CSVs in `raw/`) are never committed; only the SHA-256 hashes below are public.
  `processed/oneview_data.json` holds per-campaign, per-code and per-plan daily totals
  (summed over steps, cities, placements and versions). Where an entity ran in a single
  city, step or placement, its daily total equals the source row.
- `processed/oneview_data.json` holds exactly the values the published dashboard
  (`site/OneView_Dashboard_Prototype.html`) already embeds in its `CAMPAIGN_DB` and
  `DATA` blocks. It is committed so the dashboard can be rebuilt and checked without
  the extract.
- `sample/` is invented data with fictional names (`python3 oneview.py sample`).

## Folder layout and file headers

Each data folder (`raw/` or `sample/`) holds:

| File | From DiDi workbook | Columns (header row, in order) |
|---|---|---|
| `exports/pope_communications_export.csv` | `daily_email_data.xlsx` | `canvas_id, date(天), start date, end date, step id, step name, mail_arriver_cnt, mail_open_cnt, mail_click_cnt` |
| `exports/pope_push_export.csv` | `daily_push_data.xlsx` | `canvas_id, date(天), start date, end date, step id, step name, ipush_opush_arrive_cnt, ipush_opush_show_cnt, ipush_opush_click_cnt` |
| `exports/pope_sms_export.csv` | `daily_sms_data.xlsx` | `canvas_id, date(天), start date, end date, step id, step name, sms_request_cnt, sms_arriver_cnt, sms_arrive_contains_link_cnt, sms_link_click_cnt` |
| `exports/inapp_ads_promozone_export.csv` | `daily_in_app_ad_perf.xlsx` | `pt, city_name, resource_id, plan_id, plan_name, campaign_id, campaign_name, plan_start_time, plan_end_time, campaign_ver, show_pv, show_uv, click_pv, click_uv, resource_name, template_id` |
| `exports/promocode_redemptions_export.csv` | `promocode_perf.xlsx` | `promocode, city_name, date, redemption_count, usage_count` |
| `exports/pope_push_hourly_export.csv` | `sample_hourly_push_data.xlsx` | `campaign_id, step_id, request_hour, is_show, is_click` |
| `ref/canvas_lookup.csv` | `canvas_lookup.xlsx` | `canvas_id, canvas_name, source_files_present` |
| `ref/canvasid_cities.csv` | `canvasid_cities.xlsx` | `canvas_id, city_name` |

(The header cells are separated by plain commas in the files; the spaces above are for reading.)

Byte format: UTF-8 without BOM, CRLF line endings, minimal CSV quoting, the header
copied from the workbook unchanged (including `date(天)`), dates written as
`YYYY-MM-DD 00:00:00` (datetimes as `YYYY-MM-DD HH:MM:SS`), integers as plain digits,
empty cells as empty text. `request_hour` is text in the form `YYYY-MM-DD HH`. This is
the format the 2026 prototype's mock export console served; `import-xlsx` reproduces
those seven CSV files byte for byte from DiDi's workbooks.

The hourly file is optional: without it the heat map is empty. A missing or
header-only export counts as an empty channel.

## How to reproduce

From the repository root, with DiDi's workbook folder (`RMIT_data`) at hand:

```bash
python3 -m venv .venv                                        # a virtual environment, so pip works on Homebrew and Debian Python
.venv/bin/python -m pip install -r requirements-extract.txt  # openpyxl, only for this step
.venv/bin/python oneview.py import-xlsx /path/to/RMIT_data   # -> data/raw/exports, data/raw/ref
.venv/bin/python oneview.py build-data                       # -> data/processed/oneview_data.json
.venv/bin/python oneview.py build-dashboard                  # -> dist/OneView_Dashboard_Prototype.html
.venv/bin/python oneview.py verify                           # byte-for-byte checks
```

Without the extract, `verify` (and `python3 -m unittest discover -s tests`) still
rebuilds the dashboard from the committed `oneview_data.json` and checks it against
`site/OneView_Dashboard_Prototype.html`. The tests that need `data/raw` are skipped.

Expected results:

1. The eight CSVs from `import-xlsx` have the hashes listed below; seven of them are
   identical to the files the prototype ran on (the hourly sample was only a workbook then).
2. `build-data` on `data/raw` writes `oneview_data.json` with the hash below.
3. `build-dashboard` from that file writes a page identical to
   `site/OneView_Dashboard_Prototype.html`.

The modules can also be used directly: `oneview.import_xlsx.convert(xlsx_dir, out_dir)`,
`oneview.build_data.build(exports_dir, ref_dir, config=None)` with `write()` / `load()`, and
`oneview.build_dashboard.build(data_json, template, out, banner=None)`.

## SHA-256 of the real files (hashes only)

DiDi's workbooks (`RMIT_data/`):

| File | SHA-256 |
|---|---|
| `canvas_lookup.xlsx` | `182fda5dd7027969ac8f1e5931dd4c93bb981e809c1b37bf67fdee7bfdca14c7` |
| `canvasid_cities.xlsx` | `a42b5b15aaefaac4a2a453aaafe6e48b91756e14c4d1e3abac4d45b76f82d868` |
| `daily_email_data.xlsx` | `af205243af9269ef44cedf43eeb211c44453295a6b481fdab7cb149e7397ad6a` |
| `daily_in_app_ad_perf.xlsx` | `2c19c650d6d752fc6cf8d14c1179d05dd9816b470d3fb9bc595c3bb913b51814` |
| `daily_push_data.xlsx` | `62d9bf9080bf30810551ecc428957778613902d092a317c57d8513889005ec4d` |
| `daily_sms_data.xlsx` | `4088033a7ab3009c9bb64162b23474a350c405e8f97c1126cd972b0518ee910a` |
| `promocode_perf.xlsx` | `f8746b4295db2b50de11e6fccfd44dfa9a9155b897fcfe18446e7f205c5afe62` |
| `sample_hourly_push_data.xlsx` | `15bb4b258d31d18bdda0240fdc3f47b81f442b41bbb30920288c7d50e88694a4` |

The CSVs `import-xlsx` writes into `data/raw/`:

| File | Data rows | SHA-256 |
|---|---:|---|
| `exports/pope_communications_export.csv` | 60,438 | `dbde0551a040d1f7d17dc8b1259cbb70948bd499cd2a356f702eab3819a6bdbe` |
| `exports/pope_push_export.csv` | 23,350 | `f32a857b91bcafdaeb0325dfd8efbe4ae16450b8d3e26aa032c0f27bfea24d98` |
| `exports/pope_sms_export.csv` | 7,581 | `c8e06240214c08db6a1755dfe13b4e10ed470b4eeb93fe741b4318d7f989fe96` |
| `exports/inapp_ads_promozone_export.csv` | 80,589 | `c3c9e776c6b4e2b5c5af9ebee66b4267335467f504bb0a0d71ea3f5c011777e0` |
| `exports/promocode_redemptions_export.csv` | 6,295 | `98daaa585a8605a31d1fc082757081bae65f02d05f51f0455ff952f153b78d4b` |
| `exports/pope_push_hourly_export.csv` | 33,014 | `c808ffae54fe9e364a7497d7b12018aabdf6c7fa43dd38d3941164cb8302606d` |
| `ref/canvas_lookup.csv` | 3,764 | `e28f410b7fc36bc3a75eeec7f183ad7e08fe913460445e03f7fff260733428da` |
| `ref/canvasid_cities.csv` | 19,579 | `5e27036b2da7d6d802d89d2072fe227f8840521baad7ed30822cd6ab57de1216` |

All but the hourly file are byte-identical to the CSVs in the 2026 prototype
(the hourly sample only existed as a workbook then).

Built outputs (committed):

| File | SHA-256 |
|---|---|
| `data/processed/oneview_data.json` | `272e15b0cf034875a15409e7545f8bf0aa919de8d0f282b5d9f11157ba760b96` |
| `site/OneView_Dashboard_Prototype.html` | `3923952c4e718896c19b0adfba7cebd4aa8dc001381b9b31c520bf9c81e7ff1b` |

## What is in oneview_data.json

```
{
  "CAMPAIGN_DB": { day0, ndays, cities, res, c, h, hx, p, i, r, ic },
  "DATA":        { range, raw, serving, comms, inapp, promo, pushLeader, hourHeat, trends, dailyFull }
}
```

- `CAMPAIGN_DB` holds per-entity daily series: comms canvases (`c`), promo codes (`p`),
  in-app plans (`i`), in-app totals per resource (`r`) and per city (`ic`), plus the
  hourly push sample (`h` for canvases in `c`, `hx` for the rest). Daily arrays start at
  day index `d0` (day 0 = `day0`) and `null` means "no source row that day", never zero.
  The tag-scoped dashboard views re-add these series.
- `DATA` is the whole-extract summary the default views read: totals, rates, AU/NZ
  splits, weekday profiles, leaderboards, the weekday x 4-hour heat map, 8-week and
  monthly trends, and the full daily series.

The exact encoding of every field is documented at the top of `oneview/build_data.py`.
The file is written with stable formatting (objects expanded to two levels, one record
per line for the per-entity lists, compact below that) and a trailing newline.

## Build knobs and demo constants

`oneview/build_config.json` holds the non-data settings the build needs. The values
reproduce the published dashboard exactly; pass a `config` dict to
`build_data.build()` to override any of them (for example for synthetic data).

| Key | Value | Why |
|---|---|---|
| `serving_dup_demo_constant` | `1204` | **Demo constant, not data.** The dashboard's run log says "1,204 duplicate rows removed". No de-duplication step exists and the extract has no exact duplicate rows; the figure came from the prototype's demo text (the Annotation Guide already flags it as not cited). Set it to `null` to report the real count of exact duplicate rows instead (0 for DiDi's extract). |
| `pending_source_rows` | `2` | `serving.reporting_long` counts the long-form rows the pipeline transform writes (43,800 for the extract); that file ends with two "(pending source)" placeholder rows (paid media, H5 pages). |
| `cities_tail` | `["RoANZ", "Wellington", "Christchurch"]` | `CAMPAIGN_DB.cities` is the canvas-mapped cities A-Z (the comms city-mask bits) followed by this fixed list of promo and in-app markets. It is a literal: neither alphabetical nor first-appearance order. Any other in-app or promo city is appended A-Z after it. |
| `city_aliases` | `{"Christchurch City": "Christchurch"}` | In-app city name used everywhere in the output. |
| `city_display_names` | `{"RoANZ": "Other AU markets"}` | Display name in `DATA.promo.byCity` (and `inapp.byCity`). |
| `nz_cities` | `Wellington, Christchurch City, Christchurch` | Drives the AU/NZ splits. A comms canvas counts as AU when it is mapped to at least one city and to no NZ city. |
| `null_resource_name` | `"null"` | The literal `resource_name` of unlabelled in-app placements (resource index -1, `inapp.noResPv`). |
| `c_tiebreak_modulus` | `4096` | `CAMPAIGN_DB.c` is ordered by total delivered, descending. Ties go by `int(canvas_id) % 4096`, which reproduces the iteration order of the Python set the 2026 builder sorted (a 4,096-slot table for about 1,300 ids), then by the id itself. Set to `null` for plain id order. |
| `inapp_by_city_top_au` | `6` | `DATA.inapp.byCity` is curated: the top 6 AU cities plus every NZ city. The two smallest AU cities are left out on purpose; the tag-scoped views show all cities. |
| `promo_top_codes` | `10` | Length of `DATA.promo.topCodes`. |
| `push_leader_size` | `11` | Length of `DATA.pushLeader`. A canvas whose `canvas_name` is already listed is skipped. |
| `push_ctr_star_threshold` | `3.5` | `pushLeader` flag: `star` when CTR is at least 3.5 %, else `under` (the dashboard recomputes its own zones). |
| `push_aliases_file` | `push_aliases.json` | Display names for `pushLeader`: `canvas_name` mapped to the hand-written label the dashboard shows (both already appear in the published page). Names without an entry are shown unchanged, so synthetic data needs no aliases. |
| `sms_week_bar_basis` | `"delivered"` | As published, the weekly SMS bar uses delivered while the monthly bar and the daily series use the contains-link count (all under the label "Delivered"). Set to `"link"` for one basis everywhere. |
| `trend_weeks` | `8` | The weekly trend covers the 8 Monday-anchored weeks ending with the week of the last date. |
| `daily_ctr_null_when_zero_den` | `["sms"]` | In `dailyFull`, a day with rows but a zero denominator gives `null` for SMS and `0.0` for the other channels. |
| `canvas_name_overrides` | 2 entries | Public display names for two canvases whose source name is a person's name (one-off benefit emails). The build swaps in "Ambassador A" and "Ambassador B" so no individual is named; everything else in those rows is unchanged. |

Other fixed rules (in code, documented in `oneview/build_data.py`): rates are
`round(num / den * 100, dp)` with 2 decimals (1 for `noResPct`, `usageRate`, promo code
rates and the heat map, 4 for `dailyFull` CTRs); the email "rate" in trends and
`dailyFull` is the open rate; in-app plans are keyed by `(plan_name, campaign_name)`, not
plan id; promo codes and in-app plans are ordered by total descending with ties in file
order.

## Notes for synthetic data

- The dashboard script has two constants tied to the real window: `EXTRACT_MIN` /
  `EXTRACT_MAX` (`2025-07-01` to `2026-08-13`) and the first trend week (22 Jun 2026).
  Synthetic data that keeps the same window lines up with them.
- The overview's "actions & alerts" panel reads `DATA.pushLeader[3]` and
  `DATA.promo.topCodes[0]`, so the page needs at least 4 push canvases with distinct
  names and at least one promo code. With less (for example a tiny test fixture) the
  data still builds, but the page stops with a script error at start-up.
- Captions, highlights and comments in the page were written for DiDi's extract and
  will not match invented numbers; `build-dashboard --sample-banner` adds a notice bar.
- `serving.dup` stays at the demo constant 1204 unless the build config sets
  `serving_dup_demo_constant` to `null`.

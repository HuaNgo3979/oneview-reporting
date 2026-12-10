# Reproduce OneView

Step-by-step instructions for running everything in this repository, with the output and checksums to expect. Commands are for macOS or Linux; see [Windows](#windows) for PowerShell.

| You want to | Steps | Needs |
|---|---|---|
| Check the code works | [1](#1-get-the-code), [2](#2-run-the-tests) | Python 3.10+ |
| Build a dashboard from synthetic data | [3](#3-build-a-dashboard-from-synthetic-data) | Python 3.10+ |
| Rebuild the published dashboard and compare it byte for byte | [4](#4-rebuild-the-published-dashboard) | Python 3.10+ |
| Watch the RPA bot run the whole pipeline | [5](#5-run-the-pipeline-with-the-rpa-bot), [6](#6-the-live-console) | Playwright and Chromium |
| Rebuild the serving data from DiDi's extract | [7](#7-rebuild-the-serving-data-from-didis-extract-owners-only) | The extract (not public) and openpyxl |

## 1. Get the code

```bash
git clone https://github.com/HuaNgo3979/oneview-reporting.git oneview-reporting && cd oneview-reporting
python3 --version     # 3.10 or newer
```

Python 3.9 or older stops with `OneView needs Python 3.10 or newer (found 3.9).` Nothing needs installing for steps 2-4: the core is standard library only.

## 2. Run the tests

```bash
python3 -m unittest discover -s tests
```

Expected: `Ran 118 tests` and `OK`, with some tests skipped. How many depends on what is installed:

| Installed | Skipped | Which |
|---|---:|---|
| Python only | 10 | 4 need DiDi's extract in `data/raw`, 4 need Playwright, 2 need openpyxl |
| Python + openpyxl (`requirements-extract.txt`) | 8 | the extract and Playwright tests |
| Python + Playwright (`requirements.txt`) | 6 | the extract and openpyxl tests |

The run takes about 8 seconds (about 15 with the bot end-to-end tests).

## 3. Build a dashboard from synthetic data

```bash
python3 oneview.py sample
python3 oneview.py build-data --data data/sample --out out/sample/oneview_data.json
python3 oneview.py build-dashboard --data-json out/sample/oneview_data.json --out dist/OneView_Dashboard_Sample.html --sample-banner
open dist/OneView_Dashboard_Sample.html     # Linux: xdg-open
```

`sample` writes about 3.8 MB of invented data into `data/sample/` (seed 2026; pass `--seed N` for another set), plus a `SYNTHETIC.txt` marker. Every campaign name, promo code and ID is fictional, and any dashboard the pipeline builds from a folder with the marker carries the synthetic-data banner. `build-dashboard` puts a copy of the Metrics & Method Guide next to the page so its Explain button works. The data rows per file:

```
exports/pope_communications_export.csv: 5569
exports/pope_push_export.csv: 4156
exports/pope_sms_export.csv: 702
exports/inapp_ads_promozone_export.csv: 9173
exports/promocode_redemptions_export.csv: 12691
exports/pope_push_hourly_export.csv: 4610
ref/canvas_lookup.csv: 429
ref/canvasid_cities.csv: 1445
```

The output is identical on every platform and run. With the default seed and `--sample-banner`, the SHA-256 hashes are (CI checks them against [`docs/sample.sha256`](sample.sha256)):

| File | SHA-256 |
|---|---|
| `data/sample/exports/pope_communications_export.csv` | `c50c62296624495812b061d9260743dc1dfb8763ef85c87885cc8b182d19397d` |
| `data/sample/exports/pope_push_export.csv` | `be8d02041466d211b5e8270e722399d346679fdcbf6310f17143d9c1de9608f0` |
| `data/sample/exports/pope_sms_export.csv` | `f52c8db66b26bff6c20affd855aca6f64aa79dbca8113112a777119cb1a84284` |
| `data/sample/exports/inapp_ads_promozone_export.csv` | `f11aab7a839a3f3f725866de8aee80a1daf8a436140cc17f160faff404c9463a` |
| `data/sample/exports/promocode_redemptions_export.csv` | `7144966f3e4ba43b980f75b29fe54b9aa74da1e600c8a6d3fa3621a7ed974898` |
| `data/sample/exports/pope_push_hourly_export.csv` | `ec6542b11203524ed9aa2b35b074a56935e762dd1060c22806ab6652b006812e` |
| `data/sample/ref/canvas_lookup.csv` | `c67303029d2619281d94b766bac793523abf8e504151fd8c3a18aac4969718f8` |
| `data/sample/ref/canvasid_cities.csv` | `f211394e1f34581d3d4e66f5e4218acd784b32d39bba997bda7850a1b6e13540` |
| `out/sample/oneview_data.json` | `2b7d567b70443f2d9eaf814ebd845f3778a61ece2385e346379202446230e3aa` |
| `dist/OneView_Dashboard_Sample.html` | `e69152106f3da09e338a980429cc2774108bcc5675d8e1b78274bed5cdba5181` |

Notes:

- `build-data` needs `--out` here. Without it the command refuses to overwrite the committed `data/processed/oneview_data.json` with sample data and exits with code 2.
- Charts and tables come from the invented numbers, but the template's fixed text (captions, highlights, the curated campaign register and the header row count) was written for DiDi's extract and stays as published. The banner says so.
- The page needs at least four push campaigns and one promo code to load fully; `build-dashboard` warns when the data has fewer than four push campaigns (it does not check promo codes).

## 4. Rebuild the published dashboard

```bash
python3 oneview.py verify
```

Expected:

```
verify: rebuild the committed outputs and compare byte for byte
  MATCH   dashboard from oneview_data.json: site/OneView_Dashboard_Prototype.html  sha256 3923952c4e718896c19b0adfba7cebd4aa8dc001381b9b31c520bf9c81e7ff1b
  SKIP    oneview_data.json from data/raw (data/raw not present; DiDi's extract is not public)
verify: OK
```

`verify` fills `dashboard/template.html` from `data/processed/oneview_data.json` and compares the result with `site/OneView_Dashboard_Prototype.html`, the published page the [live demo](https://oneview-deploy.vercel.app/OneView_Dashboard_Prototype.html) is deployed from. `verify` writes its rebuilt copies to the gitignored `out/verify/` folder. To keep a copy of the rebuilt page:

```bash
python3 oneview.py build-dashboard          # -> dist/OneView_Dashboard_Prototype.html
cmp dist/OneView_Dashboard_Prototype.html site/OneView_Dashboard_Prototype.html && echo identical
```

## 5. Run the pipeline with the RPA bot

The bot needs Playwright and a Chromium build. Install them in a virtual environment:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m playwright install chromium     # on Linux: add --with-deps
.venv/bin/python oneview.py demo
open dist/OneView_Dashboard_Demo.html               # Linux: xdg-open
```

A first install downloads Playwright (about 40 MB) and Chromium (roughly 150-200 MB). `demo` regenerates the sample, then runs four steps:

```
>> [1/4] collect: data/sample/exports -> out/intake/<run-id>/
        mock POPE up at http://127.0.0.1:8765
[..] STEP 1  open POPE console  http://127.0.0.1:8765
[..] STEP 2  enter credentials + log in
[..] STEP 3.1  click Export -> POPE - Email
...
[..] Analyst touch this run: 0 clicks (bot did login + all exports).
>> [2/4] transform: out/intake/<run-id>/ -> out/transform/
  base tables: comms=10427  placement=9173  redemption=12691
  long-form  : out/transform/reporting_long.csv (13722 rows), the long-form serving table
  issues     : none
>> [3/4] build-data: out/intake/<run-id>/ + data/sample/ref/ -> out/oneview_data.json
>> [4/4] build-dashboard -> dist/OneView_Dashboard_Demo.html
>> done. Open dist/OneView_Dashboard_Demo.html in a browser.
```

It takes about 4 seconds. Where things land:

| Path | Contents |
|---|---|
| `out/intake/<run-id>/` | The six CSVs the bot downloaded |
| `out/logs/rpa_<run-id>.log` | The bot's timestamped run log |
| `out/transform/` | `comms_events.csv`, `placement_events.csv`, `redemption_events.csv`, `reporting_long.csv`, `_transform_report.txt` |
| `out/oneview_data.json` | Serving data built from the run folder |
| `dist/OneView_Dashboard_Demo.html` | The dashboard, with the synthetic-data banner (its own name, so it never replaces the stage-2 rebuild in step 4) |

Options:

| Command | Effect |
|---|---|
| `.venv/bin/python oneview.py demo --headed` | Shows the browser while the bot works (slowed down so you can follow it) |
| `.venv/bin/python oneview.py demo --run-id 2026-08-13` | Names the run folder (default: `$RUN_DATE`, else today's date) |
| `python3 oneview.py demo` | Without Playwright: prints a note and copies the exports instead of using the bot; the other steps are the same |
| `.venv/bin/python oneview.py pipeline --data data/sample` | The pipeline alone, on an existing data folder (`--port` changes the mock console's port from 8765) |

Each step also runs on its own:

```bash
python3 -m oneview.pipeline.mock_pope --data data/sample                  # console at http://127.0.0.1:8765 (login analyst / didi2026, mock only)
.venv/bin/python -m oneview.pipeline.rpa_bot --run-id 2026-08-13          # in a second terminal, while the console runs
python3 -m oneview.pipeline.transform --exports out/intake/2026-08-13 --ref data/sample/ref --check   # validate only, write nothing
python3 -m oneview.pipeline.transform --exports out/intake/2026-08-13 --ref data/sample/ref           # write out/transform/
```

## 6. The live console

```bash
.venv/bin/python oneview.py console
```

Then open http://127.0.0.1:8000. The page has three buttons that run the real scripts on your machine and stream their output:

- **Run now**: the bot logs in to the mock console and exports all six sources to `out/intake/<run-id>/`.
- **Test run**: the transform validates every source and writes nothing (run it after Run now).
- **Run transform**: writes `out/transform/reporting_long.csv` and the base tables.

Stop it with Ctrl+C. It listens on 127.0.0.1 only and is meant for local demos and screen recordings, not for deployment. `--port` and `--pope-port` change the ports.

## 7. Rebuild the serving data from DiDi's extract (owners only)

DiDi's extract is confidential and is not in this repository. If you hold it (the `RMIT_data` folder: 8 data workbooks; the glossary workbook is not needed):

```bash
python3 -m venv .venv                                        # skip if you made it in section 5
.venv/bin/python -m pip install -r requirements-extract.txt  # openpyxl, only for this step
.venv/bin/python oneview.py import-xlsx /path/to/RMIT_data   # -> data/raw/exports and data/raw/ref (gitignored)
.venv/bin/python oneview.py verify
```

`import-xlsx` prints each CSV with its row count and SHA-256 (about 11 seconds). `verify` now runs both stages:

```
  MATCH   dashboard from oneview_data.json: site/OneView_Dashboard_Prototype.html  sha256 3923952c4e718896c19b0adfba7cebd4aa8dc001381b9b31c520bf9c81e7ff1b
  MATCH   oneview_data.json from data/raw: data/processed/oneview_data.json  sha256 272e15b0cf034875a15409e7545f8bf0aa919de8d0f282b5d9f11157ba760b96
verify: OK
```

The expected SHA-256 of every workbook and every converted CSV is listed in [`data/README.md`](../data/README.md#sha-256-of-the-real-files-hashes-only). With `data/raw` present, the four extract tests also run, including the check that the synthetic sample shares no campaign name, promo code or ID with the real files.

You can also run the bot on the extract (`.venv/bin/python oneview.py pipeline --data data/raw`): the transform then maps 178,253 export rows into 43,800 long-form rows. Outputs go to the gitignored `out/` and `dist/` folders. Never commit `data/raw/` or anything built from it other than `data/processed/oneview_data.json`.

## Windows

The commands have not been tested on Windows. In PowerShell, use `py -3` (or `python`) for `python3` and the `Scripts` folder of the virtual environment:

```powershell
git -c core.autocrlf=false clone https://github.com/HuaNgo3979/oneview-reporting.git
cd oneview-reporting
py -3 -m unittest discover -s tests
py -3 oneview.py sample
py -3 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m playwright install chromium
.venv\Scripts\python oneview.py demo
start dist\OneView_Dashboard_Demo.html
```

- `.gitattributes` (`* -text`) keeps every file byte for byte as committed, so `verify` works with any `core.autocrlf` setting; the `-c core.autocrlf=false` flag is only an extra safeguard.
- Use `--run-id 2026-08-13` instead of setting `RUN_DATE` in front of the command.
- The live console stops a running step with `taskkill /T` on Windows.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `refusing to overwrite data/processed/oneview_data.json` | Pass `--out FILE` when building from anything other than `data/raw` |
| `the RPA bot needs Playwright` | Install `requirements.txt` and run `python -m playwright install chromium`, or add `--no-browser` |
| `cannot start mock POPE on 127.0.0.1:8765` | Another program uses the port: pass `--port` (and `--pope-port` for the console) |
| `data/sample has no exports/ and ref/ folders` | Run `python3 oneview.py sample` first |
| The dashboard shows system fonts | It loads its web fonts from Google Fonts; offline it falls back to system fonts and works the same |
| `verify` reports `DIFFER` | Check that the files were checked out without line-ending conversion, and that `site/` and `dashboard/` are unmodified |

## Timings

Measured on an Apple silicon Mac with Python 3.14:

| Step | Time |
|---|---|
| `sample` | 0.2 s |
| `build-data` on the sample | 0.25 s |
| `build-dashboard` | 0.07 s |
| `verify` (without / with `data/raw`) | 0.08 s / 1.5 s |
| `demo` with the bot / without | 3.6 s / 0.6 s |
| Unit tests (without / with Playwright) | about 8 s / about 15 s |
| `import-xlsx` on the 8 data workbooks | about 11 s |

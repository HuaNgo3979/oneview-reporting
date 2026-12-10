# Architecture

OneView has two halves that meet at one file:

- **CRDA (Campaign Reporting Data Automation)**, the data pipeline: an export console with no API, an RPA bot that drives it, a transform that validates and standardises the exports, and builders that produce the dashboard's serving data.
- **The OneView dashboard**: one self-contained HTML file. Its two data blocks (`CAMPAIGN_DB` and `DATA`) are filled from `oneview_data.json`, and everything else (charts, benchmarks, tagging, the Control Panel) runs in the browser.

Everything in this repository is a prototype. The [production design](#production-design-not-built) at the end shows what the same layers would run on inside DiDi's Microsoft tenant.

## Data flow

```mermaid
flowchart LR
  subgraph S1["Stage 1: serving data (needs DiDi's extract)"]
    X["DiDi xlsx extract<br/>8 data workbooks, not in the repo"] -->|import-xlsx| RAW["data/raw/<br/>exports + ref CSVs<br/>gitignored"]
    RAW -->|build-data| PJ["data/processed/<br/>oneview_data.json<br/>committed"]
  end
  subgraph S2["Stage 2: dashboard (anyone can run)"]
    PJ -->|build-dashboard| DOUT["dist/OneView_Dashboard_Prototype.html"]
    DOUT -.->|verify: same bytes| SITE["site/OneView_Dashboard_Prototype.html<br/>published page, deployed as the live demo"]
    T["dashboard/template.html"] -->|build-dashboard| DOUT
  end
  subgraph P["Pipeline demo on synthetic data"]
    SAMPLE["data/sample/<br/>from sample"] --> POPE["mock POPE console<br/>mock_pope.py"]
    POPE -->|log in and click each Export| BOT["RPA bot<br/>rpa_bot.py"]
    BOT --> INTAKE["out/intake/RUN_ID/"]
    INTAKE --> TR["transform.py"]
    TR --> LONG["out/transform/<br/>reporting_long.csv"]
    INTAKE -->|build-data| OJ["out/oneview_data.json"]
    OJ -->|build-dashboard with banner| DIST["dist/OneView_Dashboard_Demo.html"]
  end
```

`python3 oneview.py verify` checks Stage 2 on every machine (and Stage 1 where `data/raw` exists). `python3 oneview.py demo` runs the whole pipeline box from a fresh clone. The two paths share the same builders, so the demo dashboard is the published template filled with invented numbers; its fixed text (captions, highlights, the curated campaign register) stays as published, and its banner says so.

## Components

| Component | File | What it does | Dependencies |
|---|---|---|---|
| Command line | `oneview.py`, `oneview/cli.py` | One entry point for every step: `sample`, `import-xlsx`, `build-data`, `build-dashboard`, `pipeline`, `console`, `verify`, `demo` | stdlib |
| Paths | `oneview/paths.py` | Every path, derived from the repository root, so commands work from any folder and OS | stdlib |
| xlsx importer | `oneview/import_xlsx.py` | Converts DiDi's 8 data workbooks into the 8 CSVs of the data layout; seven are byte-identical to the CSVs the 2026 prototype's export console served (the hourly sample was only a workbook then) | openpyxl |
| Sample generator | `oneview/sample_data.py` | Writes a synthetic data set in the same layout (fictional campaigns, invented numbers, seed 2026, about 3.8 MB) | stdlib |
| Mock POPE console | `oneview/pipeline/mock_pope.py` | A stand-in for DiDi's campaign console: a login page, a portal with six Export buttons that download CSVs, and `/healthz`. Listens on 127.0.0.1 only. Mock login `analyst` / `didi2026` | stdlib |
| RPA bot | `oneview/pipeline/rpa_bot.py` | Opens the console in Chromium, logs in, clicks every Export, saves each file into `out/intake/<run-id>/` and writes a timestamped log to `out/logs/rpa_<run-id>.log`. A failed export is logged and the bot moves on; the run then ends with an error naming the failed sources | Playwright |
| Transform | `oneview/pipeline/transform.py` | Validates each export, maps email, push, SMS, in-app and promo rows to a canonical schema and writes base tables plus one long-form table. `--check` validates and writes nothing | stdlib |
| Serving-data builder | `oneview/build_data.py` (+ `build_config.json`, `push_aliases.json`) | Aggregates the exports into the dashboard's `CAMPAIGN_DB` (per-entity daily series) and `DATA` (whole-extract summaries) and writes `oneview_data.json` with stable formatting | stdlib |
| Dashboard builder | `oneview/build_dashboard.py` | Fills the `{{PATH \| FORMAT}}` placeholders in `dashboard/template.html` from `oneview_data.json`; `--banner` adds a notice bar for synthetic data | stdlib |
| Live console | `oneview/pipeline/demo_console.py` | A local web page (127.0.0.1:8000) whose Run now, Test run and Run transform buttons run the bot and the transform as child processes and stream their output. It also hosts the mock console | stdlib (bot needs Playwright) |
| Dashboard | `site/OneView_Dashboard_Prototype.html` | The published single-file dashboard and Control Panel (vanilla JavaScript, no framework, no server; opens from disk) | browser only; web fonts from Google Fonts, system fonts offline |
| Guide and walkthrough | `site/OneView_Annotation_Guide.html`, `site/walkthrough/` | The Metrics & Method Guide and the 51-slide annotated walkthrough (with a PDF) | browser only |
| Console mockups | `mockups/*.html` | Static design mockups of the production RPA console (sign-in, console, configure, transform, run history); figures on them are illustrative | browser only |

## Data layout

`data/raw/` (DiDi's extract, local only) and `data/sample/` (synthetic) have the same shape, so every command works on either:

```
<data>/exports/pope_communications_export.csv   email, one row per canvas x day x step
<data>/exports/pope_push_export.csv             push, same grain
<data>/exports/pope_sms_export.csv              SMS, same grain
<data>/exports/inapp_ads_promozone_export.csv   in-app placements, per day x city x plan x placement
<data>/exports/promocode_redemptions_export.csv promo codes, per code x city x day
<data>/exports/pope_push_hourly_export.csv      hourly push sample (heat map only, optional)
<data>/ref/canvas_lookup.csv                    canvas id -> campaign name
<data>/ref/canvasid_cities.csv                  canvas id -> target city
```

The headers, byte format and the shape of `oneview_data.json` are documented in [`data/README.md`](../data/README.md).

## The transform's long-form table

`out/transform/reporting_long.csv` has one row per campaign x market x channel x metric x period:

```
campaign,market,channel,metric,period,value,unit,status
```

- `status` is `actual` for counted values and `pending` for the two placeholder rows of sources DiDi has not supplied yet (paid media and QuickBolt H5 pages), so a missing source is visible, not silently absent.
- Rates are written only when the denominator is non-zero, so zero, missing and not applicable stay distinct.
- A source whose file is missing, unreadable or lacks an expected header is quarantined: it is skipped, listed in `_transform_report.txt`, and the other sources are still published. Exit code 0 means clean, 1 means issues were recorded, 2 means the input folder was not found.
- Base tables `comms_events.csv`, `placement_events.csv` and `redemption_events.csv` hold the row-level mapping (one row per source row).

On DiDi's extract the transform maps 178,253 export rows into 43,800 long-form rows, the figure the dashboard's freshness badge shows. On the default synthetic sample it writes 13,722 rows.

## Inside the dashboard

The dashboard is one HTML file of about 1.6 MB and 8,400 lines: styles, an icon sprite, markup for both workspaces, the two data blocks and about 6,400 lines of JavaScript.

- **Two workspaces.** Dashboard (Overview, Channel Performance, Campaign Explorer, Audience & Market) and Control Panel (Create Workflow, Configure, History & Logs, Reporting Model). See the [dashboard tour](dashboard-tour.md).
- **One filter state.** The header filters (Market, Channel, Period, Date, Campaign search) and the Campaign tags row apply to every Dashboard page.
- **Activities.** In the browser, related sends, promo codes and in-app plans are grouped into activities (719 on DiDi's extract), auto-tagged from their names (offer, comms type, context, audience, city) and given an intent badge.
- **Benchmarks.** Each activity is scored against comparable activities (same lead channel, same comms type, offer versus non-offer, shared context), separately for engagement and conversion, with the median or P75 as the bar and a configurable minimum peer count before it falls back to all activities.
- **Settings.** Thresholds, benchmark bands, the rate card, budgets and tag overrides are saved in the browser's localStorage and apply live. Nothing is sent to a server.
- **Honest labels.** Cost and return figures carry a `modelled` tag; rule-based outputs carry "Prototype model" chips.

## Determinism and checks

- Same input, same bytes: the sample generator draws only from `random.Random(seed)`, the builders use stable ordering, and no generated data file contains a timestamp or an absolute path.
- `verify` rebuilds the dashboard from the committed serving data and compares it byte for byte with `site/`; with `data/raw` present it also rebuilds the serving data and compares it with `data/processed/oneview_data.json`. The SHA-256 of every real input and committed output is listed in [`data/README.md`](../data/README.md#sha-256-of-the-real-files-hashes-only).
- 118 unit tests cover the builders, the importer, the sample (including checks that it shares no campaign ID, name or promo code with the published serving data, and with DiDi's files where `data/raw` exists), the transform, the mock console, the live console, the command line and the bot end to end. Tests that need DiDi's data or Playwright skip themselves.
- CI (`.github/workflows/ci.yml`) fails if any spreadsheet, archive or non-fixture CSV is tracked, runs the tests and builds on Python 3.10 and 3.12, checks determinism and the published checksums, and runs the full demo with the bot in headless Chromium.

## Design choices

| Choice | Why |
|---|---|
| One HTML file for the dashboard | DiDi's team can open it, email it or host it anywhere, with no server, build step or install. It also made the prototype easy to demo live and to publish |
| Standard library for the core | The tests and both build stages run on a plain Python 3.10+ install; only the bot (Playwright) and the xlsx importer (openpyxl) need packages |
| An RPA bot instead of an API client | DiDi's tools export through a web UI and the brief ruled out live APIs. The bot repeats an analyst's clicks; in production the same flow would run in Power Automate Desktop |
| Playwright for the prototype bot | Cross-platform and scriptable, so the demo runs on macOS, Linux and in CI |
| A long-form fact table | One row per campaign x market x channel x metric x period absorbs any campaign structure: a campaign that skips a channel simply has no rows for it |
| Rules before models | Every status, benchmark and insight is a transparent rule with its formula on hover. Predictive models are a later phase, once outcome data exists |
| Serving data separate from the template | The published dashboard can be rebuilt and checked by anyone, while the extract it came from stays private |

## Production design (not built)

The Control Panel's Create Workflow page and the static mockups show the production version the team recommended, built on DiDi's existing Microsoft stack:

```mermaid
flowchart LR
  SRC["Source consoles<br/>POPE, in-app ads, promo codes"] --> PAD["Power Automate Desktop bot<br/>vaulted view-only credential, MFA pause"]
  PAD --> RAWL["OneLake raw folder<br/>one dated batch per run"]
  RAWL --> NB["Scheduled Fabric notebook<br/>validate, standardise, de-duplicate, map"]
  NB --> LAKE["Lakehouse Delta tables<br/>long-form fact and dimensions"]
  LAKE --> BI["Power BI or intranet pages<br/>behind Entra ID single sign-on"]
  LAKE --> NOTE["Files to SharePoint<br/>Teams notification"]
```

| Aspect | Prototype (this repository) | Production (designed) |
|---|---|---|
| Hosting and access | Static files on public Vercel for the demo; the "signed in" badge is static | Inside DiDi's Microsoft tenant, behind Entra ID single sign-on |
| Data | Aggregated extract embedded in the page | Serving tables refreshed daily at 07:00 |
| Extraction | Playwright bot on a mock console | Power Automate Desktop bot with a vaulted, view-only credential; API connectors for paid media in a later phase |
| Transform | Python, run locally | Scheduled Fabric notebook, with a de-duplication rule added |
| Configuration | Saved per browser | Shared, governed configuration tables with a change log |
| Access and roles | Roles stored, not enforced | Enforced through Entra ID groups and row-level security |
| Reconciliation | Illustrative panel | A source-to-model reconciliation job (Phase 1 target: at least 99%) |
| Alerts and actions | Fixed alert texts; 2 of 5 recommended actions use thresholds | A rule engine re-evaluated on every run |

The final report estimated A$42,000 to build this and US$5,793.60 a year to run it at Microsoft's US list prices (one Fabric F2 capacity, one Power Automate Process licence and five Power BI Pro viewers), assuming DiDi already holds Microsoft 365 E3; AU-region pricing and GST were left to confirm with DiDi IT. Those are estimates for planning, not quotes.

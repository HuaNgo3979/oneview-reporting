# OneView: campaign reporting for DiDi ANZ

One view of campaign performance across email, push, SMS, in-app placements and promo codes: a data pipeline prototype and a single-file dashboard, built with DiDi ANZ in a 14-week RMIT capstone project.

[![CI](https://github.com/HuaNgo3979/oneview-reporting/actions/workflows/ci.yml/badge.svg)](https://github.com/HuaNgo3979/oneview-reporting/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab)](https://www.python.org/downloads/)
[![Licence](https://img.shields.io/github/license/HuaNgo3979/oneview-reporting?label=licence)](LICENSE)

**[Live demo](https://oneview-deploy.vercel.app)** | **[Annotated walkthrough](https://oneview-deploy.vercel.app/walkthrough/)** | **[36-second explainer](#in-36-seconds)** | [Dashboard tour](docs/dashboard-tour.md) | [Architecture](docs/architecture.md) | [Requirements](docs/requirements.md) | [Reproduce](docs/reproduce.md) | [Timeline](docs/timeline.md)

![OneView Executive Overview: filter bar, campaign tags and the five-card Reach-to-Outcome funnel](docs/img/02-overview-funnel.png)

## In 36 seconds

<p align="center">
  <img src="docs/video/oneview-explainer.gif" width="420" alt="Animated explainer in six steps. Problem: analysts export from each console and combine files by hand. Fairness: one pooled average flatters 50%-off offers and undervalues 10% offers and safety reminders. Why: Uber, Lyft and Grab share one lesson, standardise into one governed layer. Collect: a bot and a daily run build one long-form table. Compare: each activity is judged against comparable peers. Outcome: 92 of 568 verdicts change and 12 of 27 offers rise from Below.">
</p>

The problem, why the framework was built and what it changes. [Download the MP4](docs/video/oneview-explainer.mp4?raw=true) (3 MB, silent, with on-screen text) to pause or replay it. "12 of 27 offers" counts the offer activities that have their own peer group.

## Overview

OneView is a campaign reporting framework for DiDi ANZ's marketing team, in two parts:

- **CRDA (Campaign Reporting Data Automation)**, a pipeline that collects each channel's export without an API, validates it and maps it to one long-form table.
- **The OneView dashboard**, one HTML file with a Dashboard workspace for reading performance and a Control Panel that shows the designed pipeline run (a scripted replay in the prototype; `python3 oneview.py console` runs the real bot) and changes rules, budgets and assumptions without code.

It is built for the people who set marketing priorities, plan campaigns and prepare the reporting data. It was delivered by Team 8 in RMIT's ISYS3303 capstone with industry partner DiDi ANZ, from 21 Jul to 26 Oct 2026.

OneView is a student capstone project, not an official DiDi product.

This repository holds the code behind the [live demo](https://oneview-deploy.vercel.app): the builders that produce the published dashboard byte for byte, the pipeline prototype, and a generator of synthetic data that anyone can run it on.

## The problem

DiDi ANZ markets to riders through five channels, reported from three separate tools:

| Channel | Source | What the export measures |
|---|---|---|
| Email | POPE campaign console | delivered, opened, clicked |
| Push | POPE | arrived, shown, clicked (plus an hourly sample) |
| SMS | POPE | requested, delivered, delivered with a link, link clicks |
| In-app placements | Promo Zone in-app ads | impressions and clicks by city, plan and placement |
| Promo codes | Promo-code redemptions | redemptions and rides by city and day |

A picture of one campaign across channels is assembled from separate exports, so channels, offers, markets and periods take effort to compare consistently. DiDi's brief asked four questions: what one best-practice dashboard looks like, how to measure promo codes, how to combine communication and paid-media metrics, and how to build a template that copes with any campaign structure. The discovery workshop on 30 Jul added two constraints: batch exports only (no live APIs) and a small, mostly non-technical team.

At the prototype review on 1 Oct 2026, DiDi sharpened the question: did a campaign beat campaigns *like it*? One pooled average flatters a deep discount and undervalues a safety reminder or a modest offer that drives steadier rides.

## What the analysis found

The team profiled DiDi's extract (8 tables, 1 Jul 2025 - 13 Aug 2026, 178,253 rows across the five channel exports) before designing screens. The findings shaped the build:

| Finding | What OneView does |
|---|---|
| No cost or spend field in any source | Cost, ROI and budget spent are modelled from an editable rate card and labelled `modelled` |
| Promo-code rows carry no send ID; no voucher count or customer ID | Codes link to sends provisionally (code in the name, overlapping dates); usage rate (56.4% across 175 codes) stands in for redemption rate |
| Campaign meaning lives in free-text names | A rule-based auto-tagger reads offer, comms type, context, audience and city; a naming convention is proposed for new campaigns |
| 44.3% of in-app impressions have no placement label; 6 codes show more rides than redemptions | Reported as data-quality checks, not hidden |
| New Zealand appears only in in-app placements | Shown as a coverage finding on the Audience & Market page |
| One pooled average misjudges offers of different depth | Each activity is judged against comparable activities, separately for engagement and conversion |

## What we built

1. **Pipeline (CRDA).** A mock export console stands in for DiDi's tools. A Playwright RPA bot signs in and clicks each Export button, a transform validates the exports and writes one long-form table, and the builders turn the exports into the dashboard's serving data. A source with a changed header is quarantined and the rest still publish. See [architecture](docs/architecture.md).
2. **Dashboard.** One HTML file (vanilla JavaScript, no framework, no server). Dashboard workspace: Overview, Channel Performance, Campaign Explorer, Audience & Market. Control Panel: Create Workflow, Configure, History & Logs, Reporting Model. See the [tour](docs/dashboard-tour.md).
3. **Metrics & Method Guide.** Every formula, status rule, data source and requirement behind the screens.
4. **Annotated walkthrough.** 51 annotated slides (also as a PDF); the 48 screen slides open the same screen in the live dashboard ("Try it live").

| | |
|---|---|
| ![Campaign leaderboard with pinned campaigns, intent badges and status pills](docs/img/03-overview-leaderboard.png) | ![Activity Comparison of three activities with a like-for-like check and metrics against benchmark](docs/img/10-campaign-compare.png) |
| **Leaderboard**: intent badges, status pills, pinned campaigns | **Compare**: 2-5 activities side by side, judged like for like |
| ![Control Panel Create Workflow page with the designed pipeline and its settings](docs/img/12-control-workflow.png) | ![Annotated walkthrough slide with numbered notes on the funnel](docs/img/18-walkthrough.png) |
| **Control Panel**: schedule, sources, rules and budgets without code | **Walkthrough**: every screen explained, with a live mode |

## Value

- **Like-for-like verdicts, measured on DiDi's data.** Judged against comparable activities as well as the pooled average, 92 of 568 benchmarked activities (16%) get a different engagement verdict, and 33 of them rise from Below.
- **One table from five exports.** On DiDi's extract, the pipeline maps 178,253 export rows into 43,800 long-form rows with no analyst clicks (against the mock console).
- **Self-service.** Thresholds, benchmark bands, the rate card, budgets and tags change in the Control Panel, and every status shows its formula on hover.
- **Traceable figures.** Modelled figures are labelled, data problems are reported, and `verify` rebuilds the published dashboard byte for byte from the committed serving data.
- **Time savings are not measured yet.** The final report set a modelled break-even to test in a pilot (9.3 analyst hours a week in year one) and estimated A$42,000 to build and US$5,793.60 a year to run at Microsoft's US list prices, assuming DiDi already holds Microsoft 365 E3 (AU pricing and GST not included).

## How it meets DiDi's requirements

Of the 10 research-question and stakeholder-requirement rows, 3 are met and 7 partly met; of the 16 sub-requirements the team derived from DiDi's six prototype-review requests (F1-F6), 11 are met and 5 partly met. Each "partly met" traces to a gap in the source data or to prototype scope. Full traceability: [docs/requirements.md](docs/requirements.md).

| ID | DiDi asked for | Where in OneView | Status |
|---|---|---|---|
| Q1 / R1 | One dashboard for communications, promotions and paid media | Overview funnel and leaderboard; one filter bar for all pages; long-form table | Met |
| Q2 / R2 | Promo-code measurement by week, month and year | Explorer promo tab and quadrant; city, day and hour views | Partly: no voucher count or customer ID |
| Q3 / R3 | Which channels drive engagement and redemption | Channel cards, trend, bottleneck heatmap, channel drawer | Partly: no paid-media data supplied |
| Q4 / R4 | A template for any campaign structure | Canonical long-form schema; schema mapping | Met |
| R5 | Compare markets and periods | Market, Period and Date filters; AU vs NZ card | Partly: NZ only in in-app data |
| R6 | Support optimisation | Statuses, quadrants, actions, insights | Partly: rule-based |
| R7 | Batch exports, no live API | Mock console, RPA bot, transform; `pipeline`, `console` | Partly: mock console only |
| R8 | Usable by a small, non-technical team | Configure; formula tooltips; guide | Met |
| R9 | Consistent, traceable figures | Quarantine, test run, run log, `modelled` labels, `verify` | Partly: no de-duplication step |
| R10 | Aggregated, de-identified data only | Aggregated daily counts; raw extract never committed | Partly: roles not enforced |
| F1 | Tag filters, presets, auto-tagging | Campaign tags row, 4 presets, auto-tagger with overrides | Met |
| F2 | Like-for-like benchmarks; compare 2-5 | Judge against, Window and Bar chips; Compare tab | Met (F2.3 partly) |
| F3 | Separate engagement and conversion; fair offers; intent | Two status columns; usage per 1% off; intent badges | Met (F3.2 partly) |
| F4 | Budget, configurable thresholds, labelled models | Budget & spend; status rules; Prototype model chips | Met (F4.1 partly) |
| F5 | Audience tier and normalised rates | Audience filter and pop-up tab | Partly: no audience size |
| F6 | Top-performer insights and export | Insights card; Export CSV; spec template | Met |

## Quick start

You need Python 3.10 or newer; nothing else until the bot step. Tested on macOS with Python 3.11 and 3.14; CI runs on Linux with 3.10 and 3.12.

```bash
git clone https://github.com/HuaNgo3979/oneview-reporting.git oneview-reporting && cd oneview-reporting
python3 -m unittest discover -s tests     # stdlib only; tests that need DiDi data or Playwright skip
python3 oneview.py sample                 # synthetic data -> data/sample (about 3.8 MB, seed 2026)
python3 oneview.py build-data --data data/sample --out out/sample/oneview_data.json
python3 oneview.py build-dashboard --data-json out/sample/oneview_data.json --out dist/OneView_Dashboard_Sample.html --sample-banner
python3 oneview.py verify                 # rebuilds site/OneView_Dashboard_Prototype.html byte for byte
```

The full demo runs sample data through the mock console, the RPA bot, the transform and both builders:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m playwright install chromium     # on Linux: add --with-deps
.venv/bin/python oneview.py demo                    # -> dist/OneView_Dashboard_Demo.html (with a sample banner)
open dist/OneView_Dashboard_Demo.html               # Linux: xdg-open
```

- `.venv/bin/python oneview.py demo --headed` shows the browser while the bot works; `python3 oneview.py demo` without Playwright copies the exports instead of using the bot.
- `.venv/bin/python oneview.py console` starts a local console at http://127.0.0.1:8000 whose buttons run the real bot and transform.
- `build-data` on sample data needs `--out`: it will not overwrite the committed `data/processed/oneview_data.json` (exit code 2).
- The run folder is `out/intake/<run-id>/`, where the run id is `--run-id`, else `$RUN_DATE`, else today's date.
- The dashboard loads web fonts from Google Fonts; offline it uses system fonts and works the same.
- To browse the published site locally (landing page, guide, walkthrough), serve it: `python3 -m http.server 8080 -d site`, then open http://127.0.0.1:8080/. The walkthrough needs a web server; the dashboard also opens straight from disk.

Expected output, checksums, Windows commands and troubleshooting: [docs/reproduce.md](docs/reproduce.md).

## Rebuild the dashboard

The published dashboard is built in two stages, and both can be checked byte for byte:

| Stage | Input | Output | Who can run it |
|---|---|---|---|
| 1. `build-data` | DiDi's extract as CSVs in `data/raw/` (not included) | `data/processed/oneview_data.json` (committed) | Holders of the extract |
| 2. `build-dashboard` | `data/processed/oneview_data.json` and `dashboard/template.html` | the dashboard HTML | Anyone |

```bash
python3 oneview.py build-dashboard   # stage 2 -> dist/OneView_Dashboard_Prototype.html
python3 oneview.py verify            # checks stage 2 (and stage 1 when data/raw exists)
```

Stage 2's output is identical to `site/OneView_Dashboard_Prototype.html` (SHA-256 `3923952c4e71...`), the published page the live demo is deployed from. Holders of the extract run `python3 oneview.py import-xlsx /path/to/RMIT_data` first (needs `requirements-extract.txt`); `verify` then also rebuilds `oneview_data.json` and compares it with the committed file. The hashes of every real input and output are in [data/README.md](data/README.md).

## Repository layout

```
oneview.py                  command line: sample, import-xlsx, build-data, build-dashboard, pipeline, console, verify, demo
oneview/
  build_data.py             exports + ref CSVs -> oneview_data.json (with build_config.json, push_aliases.json)
  build_dashboard.py        oneview_data.json + template -> single-file dashboard
  import_xlsx.py            DiDi's xlsx extract -> CSVs in data/raw (needs openpyxl)
  sample_data.py            synthetic sample data set
  pipeline/                 mock_pope.py, rpa_bot.py, transform.py, demo_console.py
dashboard/template.html     the published dashboard with its data blocks as placeholders
data/
  processed/oneview_data.json   serving data behind the published dashboard
  README.md                 file layouts, headers, SHA-256 hashes
site/                       the published site: dashboard, guide, walkthrough, landing page
mockups/                    static design mockups of the production RPA console
docs/                       architecture, reproduce, requirements, timeline, dashboard tour, images, explainer video
tests/                      118 unit tests (stdlib unittest)
.github/workflows/ci.yml    tests, builds, checksums, a raw-data guard and the bot demo, on pushes to main and pull requests
```

Generated folders (`data/sample/`, `data/raw/`, `out/`, `dist/`) are gitignored.

## Data notice

- DiDi's raw extract is confidential and is not in this repository, in line with the RMIT data brief. `data/raw/` is gitignored, and only SHA-256 hashes of the real files are published.
- The dashboard in `site/` and its aggregated serving data in `data/processed/oneview_data.json` are the version DiDi ANZ and the teaching team approved for the public demo. They hold aggregated daily counts, with no rider-level data. The signed-in user is a demo identity (`demo.analyst`), and two one-off campaigns whose names identified a person are shown as "Ambassador A" and "Ambassador B".
- Everything `python3 oneview.py sample` generates is synthetic: invented numbers and fictional names. Tests check that it shares no campaign ID, campaign name, plan name or promo code with the published serving data, and, wherever the extract is present, with the real files.

## Project timeline

The project ran for 14 weeks (21 Jul - 26 Oct 2026) in nine phases. It was planned and tracked in **Microsoft Project**: a work breakdown structure of more than 80 tasks with dependencies, role assignments and milestones, baselined at Gateway 1 and shown as a Gantt chart in every weekly status report. Day-to-day tasks were also tracked in **Jira**.

| Phase | Weeks | Dates (2026) |
|---|---|---|
| 1. Project initiation | 1-2 | 21 Jul - 29 Jul |
| 2. Discovery and planning | 2-3 | 29 Jul - 6 Aug |
| 3. Gateway 1: introduction, specification, draft background | 2-5 | 30 Jul - 20 Aug |
| 4. Background research and environmental scan | 4-7 | 10 Aug - 4 Sep |
| 5. Solution design and prototype | 6-8 | 24 Aug - 18 Sep |
| 6. Gateway 2: complete background and draft results | 7-9 | 7 Sep - 24 Sep |
| 7. Project pitch | 10-12 | 28 Sep - 16 Oct |
| 8. Final report | 11-14 | 5 Oct - 26 Oct |
| 9. Project management and governance | 1-14 | 20 Jul - 25 Oct |

Milestones: team charter signed (29 Jul), discovery workshop with DiDi (30 Jul), Gateway 1 draft (16 Aug), prototype v2 (18 Sep), Gateway 2 draft (20 Sep), DiDi's prototype review (1 Oct), pitch to DiDi (15 Oct), final report (26 Oct). The project was rated AMBER from 27 Aug to 17 Sep, when framework design and prototype v2 took longer than planned; the team caught up after Gateway 2 and no milestone moved.

![Microsoft Project Gantt chart, phases 1-3](docs/img/timeline/gantt-phase1-3.png)

Full phase table, status history and all three Gantt charts: [docs/timeline.md](docs/timeline.md).

## Team

RMIT ISYS3303 Team 8:

- **Tahari Hartono**: Project Manager
- **Ngo Hua Quoc Thinh**: Solution Consultant / Lead Analyst
- **Jun Jie Lim**: Project Documentation Manager
- **Yi Zhu**: Business Analyst
- **Jay Sameer Gangadia**: QA Leader

## Acknowledgements

Thank you to the teaching team, Ishpal Sandhu and Huan Vo-Tran (RMIT), for their guidance and gateway feedback; to DiDi ANZ's marketing team for the brief, the data and their reviews; and to RMIT University for the capstone program.

## Limitations and roadmap

- **No spend data.** Cost, ROI and budget spent are modelled from an editable rate card until DiDi supplies spend exports.
- **Mock console, not the live tools.** The bot is proven against a mock export console with demo credentials. Production would run Power Automate Desktop with a vaulted credential and an MFA pause, a scheduled Fabric transform and Power BI or intranet pages behind single sign-on ([production design](docs/architecture.md#production-design-not-built)).
- **Prototype governance.** Settings are saved per browser with no change log; roles are stored but not enforced; the dashboard's run history and reconciliation panel are illustrative; the transform has no de-duplication step yet.
- **Source gaps.** Promo codes carry no send ID, voucher count, customer ID or audience size; paid media and QuickBolt H5 pages are schema-ready but have no data; the extract covers just over a year.
- **Rules, not predictions.** Statuses, benchmarks, anomaly flags and insights are descriptive rules. Predictive models are a later phase.

## Licence

The MIT licence ([LICENSE](LICENSE)) covers the code and documentation written by Team 8. The aggregated DiDi ANZ campaign data in `data/processed/oneview_data.json` and embedded in `site/`, and the DiDi name and branding, are included with DiDi ANZ's permission for this public demo only. They are not covered by the MIT licence and may not be resold or sublicensed.

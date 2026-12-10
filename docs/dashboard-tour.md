# Dashboard tour

A page-by-page tour of the OneView dashboard, its Control Panel, the companion guide and walkthrough, and the pipeline console mockups. Every dashboard, guide and walkthrough screenshot is of the [published site](https://oneview-deploy.vercel.app) (`site/` in this repository), so the figures come from DiDi's aggregated extract (1 Jul 2025 - 13 Aug 2026). The last four are of the static mockups in `mockups/`, whose figures are illustrative. Cost and return figures marked `modelled` come from an editable rate card, because the extract has no spend field.

To follow along, open the [live dashboard](https://oneview-deploy.vercel.app/OneView_Dashboard_Prototype.html), or `site/OneView_Dashboard_Prototype.html` from a clone (it runs from disk with no server). The [annotated walkthrough](https://oneview-deploy.vercel.app/walkthrough/) covers the same screens in more depth, with numbered notes.

Requirement IDs (Q, R, F) refer to the [requirements traceability](requirements.md).

**Contents:** [Landing page](#landing-page) | [Header and filters](#header-and-filters) | [Overview](#overview) | [Channel Performance](#channel-performance) | [Campaign Explorer](#campaign-explorer) | [Campaign pop-up](#campaign-pop-up) | [Audience & Market](#audience--market) | [Control Panel](#control-panel) | [Metrics & Method Guide](#metrics--method-guide) | [Annotated walkthrough](#annotated-walkthrough) | [Pipeline console mockups](#pipeline-console-mockups)

## Landing page

![OneView landing page with links to the annotated walkthrough, the dashboard and the Metrics & Method Guide](img/01-landing.png)

The site's front door (`site/index.html`) offers three routes: the annotated walkthrough (start here), the dashboard itself, and the Metrics & Method Guide.

## Header and filters

Every Dashboard page shares one header. Its filters narrow every figure on all four pages (Q1, R5, F1.1, F1.2):

- **Market**: All ANZ, Australia, New Zealand.
- **Channel**: Email, Push, SMS, In-app, Promo, plus QuickBolt and Paid Media shown as pending sources (no data supplied yet).
- **Period**: Hourly, Daily, Weekly, Monthly, Quarterly, Year-on-year, Weekday; **Date** presets and a custom range; **Campaign** search by name or code.
- **Campaign tags**: Offer, Comms type, Context, Audience and City dropdowns with live counts, one-click presets (Weather, Airport, Major events, Partnerships) and a `#tag` search. Tags come from a rule-based auto-tagger that reads campaign names and promo codes (F1.3).

The header also holds the freshness badge (rows in the serving layer), Compare campaigns, Explain (opens the Metrics & Method Guide), a dark theme and Run pipeline.

## Overview

![Executive Overview: global filter bar, campaign-tag row and the five-card Reach-to-Outcome funnel](img/02-overview-funnel.png)

**Executive Overview: Reach-to-Outcome funnel** (Q1, R1). Five connected cards read the whole portfolio as one funnel: Reach (email delivered, push shown, SMS with a link, in-app impressions), Engage (opens and clicks), Convert (promo-code redemptions), Cost and ROI. Cost and ROI are labelled `modelled`. Each card has a weekly sparkline against its median or average, and the arrows between cards show the stage-to-stage ratio and its formula. A budget line appears on the Cost card once a budget is saved in the Control Panel (F4.1).

![Campaign leaderboard with three pinned campaigns, intent badges, channel dots and status pills](img/03-overview-leaderboard.png)

**Campaign leaderboard** (R6, F3.3). Every campaign with performance data, with an intent badge (Incentive, Partner, Promo, Always-on and others), channel dots, market, reach, CTR, conversions, ROI tier and a status pill (Star, Healthy, Optimise, Monitor, Review, Anomaly, Low coverage). Pin up to five campaigns to freeze them at the top; pinned campaigns feed the Compare campaigns button. The page also carries **Recommended actions** and **Alerts**, which stay portfolio-wide whatever the filters (two of the five actions use thresholds; the rest, and the alerts, are fixed text).

## Channel Performance

![Channel Performance: one health card per channel with status, efficiency, contribution, change versus prior period and a mini-funnel](img/04-channel-performance.png)

**Channel health & funnel** (Q3, R3). One card per channel (email, push, SMS, in-app) with a status, an efficiency index, its contribution, the change versus the prior period and a mini-funnel that names the main bottleneck. Clicking a card opens the channel drawer with Summary, Funnel, Trend & Drivers, Volume-Rate, Overlap, Campaign benchmark, Data Quality and Allocation tabs.

![All-channels trend: weekly volume bars with per-channel lines, period mean and band, and flagged anomaly drops](img/05-channel-trend.png)

**Performance trend**. Weekly volume bars with a line per channel, a baseline (period mean and band shown here) and flagged anomaly drops. Chips switch the metric, baseline, comparison and scope. Anomaly flags carry a "Prototype model" chip: they are rules, not machine learning (F4.3). The page also has a **Channel bottleneck heatmap**.

## Campaign Explorer

![Campaign Explorer quadrants: push canvas volume against CTR, and promo-code redemptions against usage rate](img/06-explorer-quadrants.png)

**Quadrants** (R6, Q2). Push canvases plotted by shown volume against CTR, and promo codes by redemptions against usage rate, split into Star, Hidden gem, Targeted spend and Needs attention. The rate line is the "Star" threshold set in Configure; the volume line is the median of the points in view. A **Top push canvases** list follows.

![Activities tab with like-for-like benchmark controls and the Top performer insights cards](img/07-explorer-insights.png)

**Activity register and benchmarks** (F2.1, F2.3, F6.1). Activities, Sends and Promo offers tabs. Related sends, promo codes and in-app plans are grouped into activities (719 on DiDi's extract). The **Judge against** chips choose the comparison pool (My tag cohort, Activities like each one, All activities), **Window** the period (Whole extract, Last 6 months, Rolling 90 days, Same period last year) and **Bar** the benchmark (Median or P75). **Top performer insights** summarise the best hour and weekday, channel, offer level and audience for the current cohort: observed patterns, not causes.

![Activities benchmark table: each activity's engagement against the median of comparable activities, with Above, At or Below status](img/08-explorer-activities-table.png)

**Benchmark table** (F3.1, F3.2). Each activity's engagement against the median of comparable activities, with separate Engagement status and Conversion status columns (Above, At benchmark, Below). The Promo offers tab adds usage rate and usage per 1% off. Tick 2-5 rows to compare them (F2.2); **Export CSV** downloads the rows in view with their tags, benchmark and status, and **Campaign spec template** downloads the top performer's setup (F6.2).

Judging like for like matters: on DiDi's extract, 92 of 568 benchmarked activities (16%) get a different engagement verdict than they would against one pooled average, and 33 of them rise from Below.

## Campaign pop-up

![Campaign pop-up, Trend tab: KPI strip, daily reach bars and the lead-channel rate against its own median](img/09-campaign-detail-trend.png)

Clicking a campaign anywhere opens its pop-up, with pinned campaigns as extra tabs. Seven tabs: **1. Trend** (shown: KPI strip, daily or weekly reach, the lead-channel rate against its own median, ranges from 7 days to year to date), 2. Channels, 3. Audience (F5.1, F5.2), 4. Timeline, 5. Benchmark, 6. Explorer and 7. Compare.

![Activity Comparison: three activities side by side with a like-for-like check and key metrics against benchmark](img/10-campaign-compare.png)

**7. Compare** (F2.2). Two to five activities side by side. A like-for-like check shows what matches and what differs (lead channel, comms type, offer, market, timing), then key metrics as bars with each activity's benchmark as a dashed tick and a star on the best in the selection. Add campaign and Suggest similar extend the selection.

## Audience & Market

![Audience & Market: promo redemptions by city and the Australia versus New Zealand coverage finding](img/11-audience-market.png)

**Redemptions by city**, with Day of week and Hour tabs (Q2, R5). **Australia vs New Zealand** reports a coverage finding rather than hiding it: in DiDi's extract, email, push, SMS and promo redemptions are Australia-only, and New Zealand appears only in in-app placements. The footer states the data source and that `modelled` figures come from editable assumptions.

## Control Panel

The second workspace is where the team would run and govern the pipeline (runs are a scripted replay in the prototype) and change settings without code (R7, R8, R9). Settings are saved in the browser and apply live to the Dashboard pages.

![Create Workflow: the designed pipeline from sources to dashboard, with trigger, authentication and source settings](img/12-control-workflow.png)

**Create Workflow.** The designed production pipeline as six stages (Sources, RPA bot, raw landing, transform, serving tables, dashboard), then the workflow settings: trigger and schedule, the console and vaulted credential the bot signs in with, an MFA pause, the sources to collect, validation and where results are published.

![Pipeline run: a simulated run with each stage ticked off and a log that ends with the serving-row count](img/13-control-run-console.png)

**Run now and Test run** open a run console that steps through extract, load, transform, load and reconcile. In the dashboard this is a scripted replay of the run on DiDi's extract (178,253 raw rows to 43,800 serving rows). To run the real bot and transform on your machine, use `.venv/bin/python oneview.py console` (see [reproduce](reproduce.md#6-the-live-console)).

![Configure: sources with schedule, row counts, health and on/off switches; classification thresholds; commercial assumptions](img/14-control-configure-sources.png)

**Configure, part 1.** Sources with schedule, rows, health and an on/off switch (paid media and QuickBolt H5 pages pending); **Classification thresholds** that drive the quadrants and recommended actions; **Commercial assumptions** (the rate card behind every `modelled` figure).

![Configure: campaign benchmark and status rules, and a budget for 1 Jul - 30 Sep 2026 tracked as spent, remaining and percentage used](img/15-control-configure-rules-budget.png)

**Configure, part 2.** **Campaign benchmark & status rules**: the Above and Below bands, minimum exposures, minimum redemptions and minimum comparable activities, with the status formula (rate divided by benchmark) spelled out (F4.2). **Budget & spend**: enter a budget for any date range and track spent, remaining and percentage used; spend is modelled until an actual figure is entered (F4.1). Further down: **Canonical schema mapping** (Q4, R4) and **Access & roles** (R10).

![History & Logs: run history, run detail log, KPI reconciliation and data-quality checks](img/16-control-history-logs.png)

**History & Logs.** Run history with trigger, duration, sources and result; a run detail log; **KPI reconciliation** between the serving layer and the base event layer; and **Data-quality checks** labelled "Prototype model". The checks report real findings in DiDi's extract (for example 6 promo codes with usage above redemptions, and 44.3% of in-app impressions without a placement label). The run history and the reconciliation figures are illustrative.

**Reporting Model** (no screenshot) shows the long-form fact table, the canonical schema, the auto-tagger rules and the proposed campaign naming convention with a data dictionary.

## Metrics & Method Guide

![Metrics & Method Guide: how OneView's numbers are defined, judged and sourced](img/17-metrics-method-guide.png)

The reference companion (`site/OneView_Annotation_Guide.html`, opened by the header's Explain button): how each metric is calculated, how a campaign is judged Above, At or Below its benchmark, where every figure comes from, what is measured and what is modelled, and which requirement each screen answers. A technical reference section lists every formula, parameter and limit.

## Annotated walkthrough

![Annotated walkthrough slide DB03 explaining the Reach-to-Outcome funnel with numbered notes](img/18-walkthrough.png)

51 annotated slides (`site/walkthrough/`, also downloadable as a PDF). Each slide marks a screen with numbered notes, lists the requirements it answers; the 48 screen slides also have a **Try it live** mode that opens the same screen in the dashboard.

## Pipeline console mockups

Static design mockups (`mockups/`) of the attended-RPA console the team proposed for DiDi's intranet. They show the production design; the figures and logs on them are illustrative. The working pipeline is the Python code in `oneview/pipeline/`.

| | |
|---|---|
| ![Mockup: intranet sign-in page for the Data Collector Bot console, with a mock demo login](img/20-pipeline-login.png) | ![Mockup: RPA console with bot status, sources, an SMS header change held for review, delivery and run activity](img/21-pipeline-console.png) |
| **Sign-in.** In production the intranet's single sign-on replaces it. | **RPA console.** Bot status, last and next run, per-source health, exceptions to handle (here a changed SMS header, quarantined while the other four sources are delivered) and the run timeline. |
| ![Mockup: create-workflow form with trigger, authentication and sources to export](img/22-pipeline-configure.png) | ![Mockup: run history and the full log of a partial run with one quarantined source](img/23-pipeline-logs.png) |
| **Create workflow.** Trigger, sign-in, which sources to export, validation and delivery. | **Run history and logs.** Every run with trigger, duration and result, and the full log for audit. |

The same behaviour runs for real in this repository: `transform.py` quarantines a source whose header changed and publishes the rest, and the bot writes a timestamped log for every run.

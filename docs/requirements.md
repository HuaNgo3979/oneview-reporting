# Requirements traceability

This page traces every requirement DiDi ANZ gave the team to the screen or script that answers it, with an honest status. The short version is in the [README](../README.md#how-it-meets-didis-requirements).

## The problem in one paragraph

DiDi ANZ's marketing team runs many campaigns at once across email, push, SMS, in-app placements and promo codes, and the channels report from three separate tools. A combined picture is assembled from separate CSV exports, so channels, offers, markets and periods take effort to compare consistently. A single pooled average can also mislead: a deep discount draws far more clicks than a safety reminder or a modest everyday offer, even when the modest offer drives steadier rides. The brief asked for a reporting framework that brings these sources into one view, measures promo-code performance, combines communication metrics with paid-media metrics and copes with any campaign structure. The discovery workshop added that it had to work with batch exports (no live APIs) and suit a small, mostly non-technical team.

OneView answers with two parts: a pipeline (CRDA, Campaign Reporting Data Automation) that collects the exports without an API, validates them and maps them to one long-form table, and a single-file dashboard with a self-service Control Panel.

## Where the requirements come from

- **Q1-Q4**: the four research questions in DiDi's project brief.
- **R1-R10**: stakeholder requirements drawn from the brief and the discovery workshop with DiDi's steering group (30 Jul 2026).
- **F1.1-F6.2**: sub-requirements the team derived from DiDi's six requests at the prototype review (1 Oct 2026), rated by the team as **P0** (must), **P1** (should) or **P2** (could).
- **Review**: a recommendation from the same review.

## How to read the table

**Status.** **Met**: built, and it works in this repository. **Partly met**: built, but limited by the data the source extract carries or by prototype scope. **Roadmap**: designed but not built. A status describes what the code does, not what any particular numbers show.

**Data.** The published dashboard (`site/`) and its serving data (`data/processed/oneview_data.json`) hold DiDi's aggregated extract, in the version DiDi ANZ and the teaching team approved for the public demo. Anything you generate with `python3 oneview.py sample` is synthetic. The raw extract is never in the repository.

**Locations.** UI paths read *Workspace > Page > Control*. The two workspaces are **Dashboard** (Overview, Channel Performance, Campaign Explorer, Audience & Market) and **Control Panel** (Create Workflow, Configure, History & Logs, Reporting Model). Pipeline steps name the module in `oneview/pipeline/`. The [dashboard tour](dashboard-tour.md) has a screenshot of each page.

## Research questions and stakeholder requirements

| ID | Requirement (paraphrased) | How OneView meets it | Status |
|---|---|---|---|
| Q1 / R1 | One best-practice dashboard that brings communications, promotions and paid media together | Dashboard > Overview (Executive Overview): Reach-to-Outcome funnel, Campaign leaderboard, Recommended actions, Alerts. One header filter bar (Market, Channel, Period, Date, Campaign search) and the Campaign tags row apply to all four Dashboard pages. Pipeline: `transform.py` maps every source onto one long-form table (`out/transform/reporting_long.csv`). | Met (paid media is covered under Q3) |
| Q2 / R2 | Measure promo codes: redemptions, usage, redemption rate, peak periods, usage per customer, by week, month and year | Campaign Explorer > Promo offers tab (redemptions, rides, usage rate, usage per 1% off, conversion status); Campaign Explorer > Promo code efficiency quadrant; Audience & Market > City / Day of week / Hour tabs; header Period chips (Hourly, Daily, Weekly, Monthly, Quarterly, Year-on-year, Weekday). | Partly met: the source has no issued-voucher count and no customer ID. A usage-to-redemption ratio stands in for redemption rate, and average usage per customer is not computed. Hour-of-day data covers push only |
| Q3 / R3 | Combine communication metrics with paid-media metrics to show which channels drive engagement and redemption | Channel Performance: Channel health & funnel cards, Performance trend (anomaly flags), Channel bottleneck heatmap. Clicking a card opens the channel drawer (Summary, Funnel, Trend & Drivers, Volume-Rate, Overlap, Campaign benchmark, Data Quality, Allocation). Paid Media and QuickBolt show as pending sources in the Channel filter, the canonical schema reserves a paid-media fact table, and `transform.py` writes `pending` rows for both. | Partly met: no paid-media data was supplied, and redemptions cannot be tied to a channel because promo-code rows carry no send ID |
| Q4 / R4 | A template that takes data from several systems and copes with any campaign structure (no promo code, no voucher, paid only, multi-week codes, some channels unused) | `transform.py` validates each export, maps it to a canonical schema and writes one row per campaign x market x channel x metric x period. A campaign that skips a channel simply has no rows for it, and rates are written only when the denominator is non-zero. Control Panel > Reporting Model shows the long-form fact table, the canonical schema and the rule that zero, missing and not-applicable stay distinct. Configure > Canonical schema mapping lets a user re-map fields. | Met |
| R5 | Compare markets (AU, NZ) and weekly, monthly and year-on-year periods | Header Market chips (All ANZ, Australia, New Zealand), Period chips, Date presets and custom range; Audience & Market > Australia vs New Zealand card; campaign pop-up > Trend tab (7 days to year to date, daily or weekly). | Partly met: a market split depends on which sources carry a city. In DiDi's extract New Zealand appears only in in-app placements, and year-on-year covers only months that have a prior-year pair |
| R6 | Support optimisation, not just reporting | Leaderboard status pills (Star, Healthy, Optimise, Monitor, Review, Anomaly, Low coverage) with Scale / Optimise / Review filters; engagement and conversion statuses against a like-for-like benchmark; Recommended actions; push and promo quadrants (Star, Hidden gem, Targeted spend, Needs attention); the channel drawer's diagnosis; Top performer insights. | Partly met: all of it is rule-based and descriptive. Two of the five recommended actions use thresholds; the other three and the alert list are fixed text |
| R7 | Work with one-off CSV exports and manual extracts; assume no live API | `mock_pope.py` (an export console with a login and Export CSV buttons, no API) > `rpa_bot.py` (Playwright signs in, clicks each Export and saves the files to `out/intake/<run-id>/`, with a run log in `out/logs/`) > `transform.py` (reads that run folder; `--check` validates without writing). `.venv/bin/python oneview.py pipeline` chains the steps, and `.venv/bin/python oneview.py console` runs them from buttons in a local web console. Control Panel > Create Workflow shows the designed schedule, MFA pause, destination folder and notification, plus Test run and Run now. | Partly met: proven against a mock console only. The dashboard's own run buttons replay a scripted log; the local console runs the real scripts |
| R8 | Usable and maintainable by a small, non-technical team | Control Panel > Configure: source on/off and schedules, Classification thresholds, Campaign benchmark & status rules, Commercial assumptions (rate card), Budget & spend, Canonical schema mapping. All apply live, with no code. Hover tooltips show each formula. The header Explain button opens the Metrics & Method Guide, and Edit tags corrects any campaign's tags. | Met (settings are saved per browser) |
| R9 | Consistent figures that can be traced back to source | When a source file is missing an expected header, `transform.py` quarantines that one source, publishes the rest and records the issue in `_transform_report.txt`. It also has a test-run mode, each run's files are kept in their own folder, and the bot writes a timestamped log. `python3 oneview.py verify` rebuilds the published dashboard from the committed serving data byte for byte (and the serving data from the extract, where it is present). Dashboard: `modelled` tags and "Prototype model" chips separate counted figures from modelled ones. Control Panel > History & Logs shows run history, run detail, KPI reconciliation and data-quality checks. | Partly met: the run history and the reconciliation figure are illustrative, and the transform has no de-duplication step yet |
| R10 | Keep only aggregated, de-identified data (AU and NZ privacy law) | The extract holds aggregated daily counts with no rider-level rows. The raw extract is never committed (`data/raw/` is gitignored), and only SHA-256 hashes of it are published. Configure > Access & roles holds a data-handling statement and the target role model. | Partly met: role levels are stored but not enforced, and the "signed in" badge is static |

## DiDi's prototype review (F1-F6)

| ID | Requirement (paraphrased) | How OneView meets it | Status |
|---|---|---|---|
| F1.1 (P0) | Multi-dimensional filter row: offer tier, comms type, context, city | Campaign tags row under the header filters, with Offer (Low, Medium, High, tier not recorded, Non-offer), Comms type, Context, Audience and City dropdowns showing live counts; a `#tag` or keyword search; a scope note. It narrows every figure on the four Dashboard pages. | Met |
| F1.2 (P1) | One-click context presets | Weather, Airport, Major events and Partnerships buttons in the Campaign tags row. | Met (a preset reads zero when no campaign name carries that context, and its tooltip says how to fix that) |
| F1.3 (P1) | Auto-tag past campaigns from their names | Rule-based tagger: regex rules over campaign names and promo codes, with naming-convention tokens read first. The rules are listed in Control Panel > Reporting Model > Auto-tagger rules. The Edit tags overlay overrides a tag, and Back to auto-tags undoes the override. | Met |
| F2.1 (P0) | Benchmark against a group of similar campaigns, with a toggle back to all campaigns | Campaign Explorer (Activities, Sends, Promo offers tabs) > Judge against chips (My tag cohort, Activities like each one, All activities) and Bar chips (Median, P75). The same benchmark appears in the campaign pop-up's Benchmark tab and the channel drawer's Campaign benchmark tab. When there are too few peers it falls back to all activities and says so (the minimum is configurable). | Met |
| F2.2 (P0) | Compare 2-5 similar campaigns side by side, best one highlighted | Tick 2-5 rows in Campaign Explorer and press Compare, or pin campaigns and use the header Compare campaigns button. The campaign pop-up's Compare tab shows a like-for-like check, key metrics against each campaign's benchmark, a star on the best in the selection, what differs, and takeaways. | Met |
| F2.3 (P2) | Rolling 90-day and same-period-last-year benchmarks | Window chips: Whole extract, Last 6 months, Rolling 90 days, Same period last year (Campaign Explorer and the pop-up's Benchmark tab). | Partly met: a last-year window needs a year of earlier history, so only recent launches have one |
| F3.1 (P0) | Score engagement and conversion separately | Separate Engagement status and Conversion status columns in Campaign Explorer, each judged against its own benchmark. | Met |
| F3.2 (P1) | Return per unit of discount, so a 10% and a 50% offer compare fairly | Campaign Explorer > Promo offers: Usage per 1% off (usage rate divided by offer %) and Cost / ride (modelled). | Partly met: it needs the offer % in the code or name. Cost per incremental ride needs real spend and a control group (Roadmap) |
| F3.3 (P1) | Intent badge next to each campaign name | A badge before each name (Incentive-driven, Informational, Partnership, Lifecycle, Promotional, Always-on placement, Unclassified), with a tooltip saying why it was given. | Met |
| F4.1 (P0) | Enter a budget per period and track spent and remaining | Control Panel > Configure > Budget & spend (from/to dates, total budget, optional actual spend, Spent / Remaining / % used bar); a budget line on the Overview funnel's Cost card. | Partly met: until actual spend is entered, spend is modelled from the rate card. The budget covers the whole portfolio for a date range and is saved per browser |
| F4.2 (P1) | Configurable status thresholds with the formula explained | Configure > Campaign benchmark & status rules (Above and Below bands in %, minimum exposures, redemptions and comparable activities) and Classification thresholds; status pills show their formula (value divided by benchmark) on hover. | Met |
| F4.3 (P0) | Label prototype or demo models clearly | "Prototype model" chips on anomaly flags, top performer insights, the Benchmark tab and data-quality checks; `modelled` tags on every cost and return figure; a footer note. No machine-learning model runs. | Met |
| F5.1 (P1) | Audience tier per campaign | Audience dropdown in the Campaign tags row (New, Active, Dormant / churned, All users, Not recorded); campaign pop-up > Audience tab. | Partly met: the tier is inferred from lifecycle words in names, and most historical names do not state one |
| F5.2 (P2) | Audience-normalised rates | The pop-up's Audience tab compares a campaign only with activities aimed at the same tier on the same lead channel. | Partly met: the source has no audience size, so rates cannot be normalised by audience size |
| F6.1 (P1) | Top-performer insights: best send time, channel, offer | Campaign Explorer > Top performer insights card for the current cohort: best hour and weekday, channel, offer level, audience. | Met (observed patterns, not causes) |
| F6.2 (P1) | Export filtered data, plus a campaign spec template | Campaign Explorer > Export CSV (rows for the current tags and filters, with tags, benchmark, status and index) and Campaign spec template (the top performer's setup). Both download real files. | Met (Export logs, Export timeline and Export snapshot only show a message) |
| Review | Propose a naming convention and data dictionary instead of relabelling history | Control Panel > Reporting Model > Campaign taxonomy card: the convention `[Type][Offer:%][Ctx:Context][Aud:Audience] Campaign name - CITY - YYMMDD`, a data dictionary with auto-tagger coverage, and the tagger rules. The synthetic sample uses this convention for a few recent campaigns. | Met (adoption is DiDi's decision) |

## Roadmap items

| Item | State | Status |
|---|---|---|
| Paid-media and QuickBolt (H5 pages) connectors | Schema-ready: pending sources in the filter and Configure, a reserved fact table, `pending` rows in `reporting_long.csv`. No connector is built. | Roadmap |
| Production run: scheduled enterprise RPA with a vaulted credential and MFA pause, cloud transform with de-duplication, shared governed settings with a change log, roles enforced through SSO groups, a real reconciliation job | Designed and shown in Create Workflow, Configure and History & Logs, and in the static mockups in `mockups/`; not built. See [architecture](architecture.md#production-design-not-built). | Roadmap |
| Predictive models (propensity, next-best-action) | Designed only; nothing runs in this repository. | Roadmap |

## Summary

| Group | Met | Partly met | Roadmap |
|---|---:|---:|---:|
| Research questions and stakeholder requirements (10 rows) | 3 | 7 | 0 |
| Prototype review sub-requirements F1.1-F6.2 (16) | 11 | 5 | 0 |
| Naming-convention recommendation (1) | 1 | 0 | 0 |
| Production and predictive items (3) | 0 | 0 | 3 |

Every "Partly met" traces to a gap in the source data (no cost field, no send ID on promo codes, no voucher count, customer ID or audience size, uneven market coverage, a short history) or to prototype scope (mock console, per-browser settings, rule-based logic).

## Known limitations

- **No cost field in the source.** Cost, ROI, cost per ride and budget "spent" are modelled from an editable rate card (Configure > Commercial assumptions) and tagged `modelled` wherever they appear. They are not DiDi figures.
- **Promo codes are not linked to sends.** With no shared send ID, redemptions match sends only provisionally (code in the name plus overlapping dates), so conversion cannot be split by channel.
- **Promo measurement gaps.** With no issued-voucher count and no customer ID, there is no true redemption rate and no average usage per customer.
- **Some sources were never supplied.** Paid media and QuickBolt H5 pages are schema-ready but have no data.
- **Tags depend on campaign names.** Offer %, weather context and audience tier are rarely written into historical names, so some tag values and presets stay thin until the naming convention is used for new campaigns.
- **Short history.** The extract covers 1 Jul 2025 - 13 Aug 2026, which limits year-on-year views and same-period-last-year benchmarks.
- **Prototype, not production.** The bot runs against a mock console with demo credentials (`analyst` / `didi2026`, mock only). The dashboard's Run pipeline, Run now and Test run buttons replay a scripted log, and its de-duplication line is illustrative because the transform has no such step. Run history is sample data, and the reconciliation panel is illustrative.
- **Settings are per browser.** Thresholds, rate card, budgets and tag edits live in the browser's localStorage (key `oneview_config_v2`), with no shared configuration or change log. Roles are stored but not enforced.
- **Rule-based, not predictive.** Statuses, benchmarks, anomaly flags and insights are descriptive statistics, not machine learning and not causal claims. Three of the five recommended actions and all the alerts are fixed text.
- **Captions follow DiDi's extract.** The dashboard's captions and highlights were written for DiDi's data, so a dashboard built from the synthetic sample carries a banner saying its charts use invented numbers while the fixed text comes from the published dashboard.

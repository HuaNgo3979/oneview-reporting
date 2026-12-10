"""Synthetic sample data for OneView: fictional campaigns, invented numbers.

``generate(out_dir, seed)`` writes the eight files of the OneView data layout:

    <out>/exports/pope_communications_export.csv   email sends per canvas, day and step
    <out>/exports/pope_push_export.csv             push sends per canvas, day and step
    <out>/exports/pope_sms_export.csv              SMS sends per canvas, day and step
    <out>/exports/inapp_ads_promozone_export.csv   in-app placement impressions and clicks
    <out>/exports/promocode_redemptions_export.csv promo-code redemptions and usage
    <out>/exports/pope_push_hourly_export.csv      hourly push sample (heat map input)
    <out>/ref/canvas_lookup.csv                    canvas id -> canvas name
    <out>/ref/canvasid_cities.csv                  canvas id -> target city

The files have the same headers, column order, text formats and byte format as
the export the 2026 prototype was built on (UTF-8 without BOM, CRLF line endings,
minimal quoting, dates as ``YYYY-MM-DD 00:00:00``), and the same date window
(1 Jul 2025 to 13 Aug 2026), so every part of the pipeline and the dashboard runs
on them unchanged. Every campaign name, promo code and id is invented, and the
volumes and rates are drawn from simple models, not copied from any real figure.

What the data is built to exercise:

* campaign names in a ``[Family] Body - CITY - yymmdd`` style, so the dashboard's
  auto-tagger, campaign grouping (city and date tokens stripped), name-date
  parsing and ``[Family]`` peer grouping all have something to work on; a few
  recent canvases use the proposed ``[Type][Offer:%][Ctx:..][Aud:..]`` convention;
* multi-step canvases (several step ids per canvas and day, one step can send on
  more than one channel), always-on journeys, late rows one day after the end
  date and a few all-zero email rows (a real zero, not a missing day);
* the four in-app placements with their exact ``resource_name`` values, plus
  ``'null'`` (unlabelled) rows before November 2025, plan-name placement hints
  (``[PU]``, ``[PZ]``, ``[WZ]``, ``In_Trip``), NZ cities, and names with commas or
  non-ASCII characters (so CSV quoting and UTF-8 are exercised);
* promo codes that appear inside canvas and plan names with overlapping dates (so
  code-to-campaign links form), multi-week and always-on codes, codes whose
  trailing digits read as an offer %, and a few codes with usage above
  redemptions (a data-quality flag the dashboard reports).

Determinism: the only source of randomness is ``random.Random(seed)`` (its
``random``, ``randint`` and ``shuffle`` draws are the same on every platform), and
the sampling maths uses only ``+ - * /`` and ``sqrt`` (no ``exp``/``log``/``pow``
from the platform maths library, whose last digit can differ between systems).
Nothing depends on the clock or on set/hash ordering. So one seed gives
byte-identical files on every run, platform and supported Python version.
Standard library only.
"""
from __future__ import annotations

import csv
import datetime as dt
import math
import random
from pathlib import Path

__all__ = [
    "generate",
    "FILES",
    "HEADERS",
    "FIRST_DAY",
    "LAST_COMMS_DAY",
    "LAST_INAPP_DAY",
    "LAST_PROMO_DAY",
    "HOURLY_FIRST_DAY",
    "HOURLY_LAST_DAY",
    "RESOURCES",
]

# --------------------------------------------------------------------------------------------
# Layout and byte format (shared contract: same headers and order as the real export)
# --------------------------------------------------------------------------------------------
FILES = {
    "email": "exports/pope_communications_export.csv",
    "push": "exports/pope_push_export.csv",
    "sms": "exports/pope_sms_export.csv",
    "inapp": "exports/inapp_ads_promozone_export.csv",
    "promo": "exports/promocode_redemptions_export.csv",
    "push_hourly": "exports/pope_push_hourly_export.csv",
    "canvas_lookup": "ref/canvas_lookup.csv",
    "canvasid_cities": "ref/canvasid_cities.csv",
}

_POPE = ["canvas_id", "date(天)", "start date", "end date", "step id", "step name"]
HEADERS = {
    "email": _POPE + ["mail_arriver_cnt", "mail_open_cnt", "mail_click_cnt"],
    "push": _POPE + ["ipush_opush_arrive_cnt", "ipush_opush_show_cnt", "ipush_opush_click_cnt"],
    "sms": _POPE + ["sms_request_cnt", "sms_arriver_cnt", "sms_arrive_contains_link_cnt", "sms_link_click_cnt"],
    "inapp": ["pt", "city_name", "resource_id", "plan_id", "plan_name", "campaign_id", "campaign_name",
              "plan_start_time", "plan_end_time", "campaign_ver", "show_pv", "show_uv", "click_pv",
              "click_uv", "resource_name", "template_id"],
    "promo": ["promocode", "city_name", "date", "redemption_count", "usage_count"],
    "push_hourly": ["campaign_id", "step_id", "request_hour", "is_show", "is_click"],
    "canvas_lookup": ["canvas_id", "canvas_name", "source_files_present"],
    "canvasid_cities": ["canvas_id", "city_name"],
}

# The source workbook names that canvas_lookup.source_files_present lists, in its sort order.
_SRC = {
    "cities": "canvasid_cities.xlsx",
    "email": "daily_email_data.xlsx",
    "inapp": "daily_in_app_ad_perf.xlsx",
    "push": "daily_push_data.xlsx",
    "sms": "daily_sms_data.xlsx",
    "hourly": "sample_hourly_push_data.xlsx",
}

# --------------------------------------------------------------------------------------------
# Date window (the dashboard's extract constants assume exactly this window)
# --------------------------------------------------------------------------------------------
FIRST_DAY = dt.date(2025, 7, 1)
LAST_COMMS_DAY = dt.date(2026, 8, 12)
LAST_INAPP_DAY = dt.date(2026, 8, 12)
LAST_PROMO_DAY = dt.date(2026, 8, 13)
HOURLY_FIRST_DAY = dt.date(2026, 5, 5)
HOURLY_LAST_DAY = dt.date(2026, 8, 12)
_LABELS_FROM = dt.date(2025, 11, 1)   # placements carry a resource_name from here on
_POPUP_FROM = dt.date(2025, 11, 5)    # the pop-up has no rows in the first days of labelling

_D = dt.timedelta(days=1)

# --------------------------------------------------------------------------------------------
# Markets
# --------------------------------------------------------------------------------------------
_AU = ["Sydney", "Melbourne", "Brisbane", "Perth", "Adelaide", "Gold Coast", "Newcastle", "Geelong"]
_TOKEN = {"SYD": "Sydney", "MEL": "Melbourne", "BNE": "Brisbane", "PER": "Perth", "ADL": "Adelaide",
          "GC": "Gold Coast", "NTL": "Newcastle", "GEE": "Geelong"}
_REACH = {"Sydney": 0.29, "Melbourne": 0.28, "Brisbane": 0.15, "Perth": 0.13, "Adelaide": 0.07,
          "Gold Coast": 0.04, "Newcastle": 0.025, "Geelong": 0.015,
          "Wellington": 0.024, "Christchurch City": 0.010}
_PROMO_CITY = {"Sydney": "Sydney", "Melbourne": "Melbourne", "Brisbane": "Brisbane", "Perth": "Perth",
               "Adelaide": "Adelaide", "Gold Coast": "RoANZ", "Newcastle": "RoANZ", "Geelong": "RoANZ"}
_PROMO_CITIES = ["Sydney", "Melbourne", "Brisbane", "Perth", "Adelaide", "RoANZ"]
_PROMO_REACH = {"Sydney": 0.27, "Melbourne": 0.30, "Brisbane": 0.15, "Perth": 0.17, "Adelaide": 0.06,
                "RoANZ": 0.05}

MARKER = "SYNTHETIC.txt"   # read by oneview.cli._is_sample

# In-app placements: (resource_id, resource_name, base CTR). resource_name values are the exact
# strings the dashboard maps to placement labels (they already appear in the published page);
# the resource ids are invented.
RESOURCES = {
    "XP": ("demo_res_xpanel", "Passenger Ride WholeTrip XPanel", 0.0030),
    "WZ": ("demo_res_welfare_zone", "Homepage welfare zone", 0.0042),
    "PZ": ("demo_res_promo_zone", "Homepage Promotion zone", 0.0165),
    "PU": ("demo_res_popup", "Ride App Pop-up", 0.13),
}
_RES_BASE = {"XP": 240000, "WZ": 130000, "PZ": 70000, "PU": 15000}   # daily show_pv, all of AU

# Seasonality and weekday shapes
_MONTH = {(2025, 7): 1.00, (2025, 8): 0.94, (2025, 9): 1.18, (2025, 10): 1.06, (2025, 11): 1.00,
          (2025, 12): 1.22, (2026, 1): 0.86, (2026, 2): 0.92, (2026, 3): 1.02, (2026, 4): 0.97,
          (2026, 5): 1.03, (2026, 6): 1.12, (2026, 7): 1.20, (2026, 8): 1.08}
_PROMO_DOW = [0.82, 0.80, 0.88, 0.98, 1.25, 1.38, 0.95]
_INAPP_DOW = [0.95, 0.93, 0.95, 1.00, 1.10, 1.12, 0.99]
_JOURNEY_DOW = [1.06, 1.02, 1.00, 1.00, 1.04, 0.94, 0.90]
_HOUR_CTR = [0.84, 0.78, 0.95, 1.00, 1.16, 1.27]          # by 4-hour block
_DOW_CTR = [0.92, 0.95, 0.97, 1.00, 1.12, 1.18, 1.05]
_SEND_HOURS = [(7, 3), (8, 5), (9, 6), (10, 7), (11, 9), (12, 9), (13, 5), (14, 4), (15, 5),
               (16, 7), (17, 9), (18, 7), (19, 5), (20, 4), (21, 3)]
_HOUR_PROFILE = [0.48, 0.20, 0.11, 0.08, 0.07, 0.06]      # share of shows in the hours after a send
_ANY_HOUR = [(0, 2.5), (1, 1.8), (2, 1.2), (3, 1.0), (4, 1.0), (5, 1.6), (6, 3.0), (7, 5.0), (8, 6.0), (9, 7.0),
             (10, 8.0), (11, 9.0), (12, 9.0), (13, 7.0), (14, 6.0), (15, 7.0), (16, 8.0), (17, 9.0), (18, 8.0),
             (19, 7.0), (20, 7.0), (21, 6.0), (22, 5.0), (23, 3.5)]   # triggered (journey) sends

_PUSH_BASE = 230000     # push arrivals per send day, whole of AU, size 1.0
_EMAIL_BASE = 380000
_SMS_BASE = 240000
_HOURLY_SAMPLE = 0.15   # share of push shows kept in the hourly sample


def _date(s: str) -> dt.date:
    return dt.date.fromisoformat(s)


def _every(first: str, last: str, days: int) -> list:
    d, end, out = _date(first), _date(last), []
    while d <= end:
        out.append(d)
        d += dt.timedelta(days=days)
    return out


def _season(d: dt.date) -> float:
    return _MONTH[(d.year, d.month)]


def _growth(d: dt.date) -> float:
    return 0.78 + 0.55 * (d - FIRST_DAY).days / 408


def _ts(d: dt.date) -> str:
    return d.isoformat() + " 00:00:00"


# --------------------------------------------------------------------------------------------
# Generator
# --------------------------------------------------------------------------------------------
class _Gen:
    def __init__(self, seed: int):
        self.r = random.Random(seed)
        self.used = set()            # ints only (never iterated)
        self.canvases = []
        self.comms = {"email": [], "push": [], "sms": []}
        self.hourly = []
        self.hourly_only = []        # campaign ids with hourly rows and no comms rows
        self.bursts = {}             # promo code -> [(date, size, promo-city weights)]
        self.inapp = []
        self.inapp_campaign_ids = []
        self.promo = []

    # ---------------- random helpers (platform-stable: no libm transcendental calls) ----------------
    def nid(self, digits: int) -> str:
        lo, hi = 10 ** (digits - 1), 10 ** digits - 1
        while True:
            v = self.r.randint(lo, hi)
            if v not in self.used:
                self.used.add(v)
                return str(v)

    def z(self) -> float:
        """Approximately standard normal (Irwin-Hall sum of 12 uniforms)."""
        r = self.r.random
        return r() + r() + r() + r() + r() + r() + r() + r() + r() + r() + r() + r() - 6.0

    def jit(self, s: float) -> float:
        """Multiplicative noise with mean 1 and spread s."""
        return max(0.05, 1.0 + s * self.z())

    def binom(self, n: int, p: float) -> int:
        if n <= 0 or p <= 0:
            return 0
        if p >= 1:
            return n
        if n < 40:
            r = self.r.random
            return sum(1 for _ in range(n) if r() < p)
        mu = n * p
        return max(0, min(n, int(round(mu + math.sqrt(mu * (1 - p)) * self.z()))))

    def pois(self, lam: float) -> int:
        if lam <= 0:
            return 0
        if lam < 25:   # Poisson as a fine-grained binomial
            n = 100 if lam < 10 else 250
            return self.binom(n, lam / n)
        return max(0, int(round(lam + math.sqrt(lam) * self.z())))

    def wchoice(self, pairs):
        total = sum(w for _, w in pairs)
        x = self.r.random() * total
        for v, w in pairs:
            x -= w
            if x < 0:
                return v
        return pairs[-1][0]

    def split(self, total: int, weights) -> list:
        """Split an integer total by weights (sequential binomial, sums exactly)."""
        out, left, wleft = [], total, float(sum(weights))
        for i, w in enumerate(weights):
            if i == len(weights) - 1 or wleft <= 0:
                take = left
            else:
                take = self.binom(left, w / wleft)
            out.append(take)
            left -= take
            wleft -= w
        return out

    # ---------------- canvases ----------------
    def cities_for(self, toks):
        if toks is None:
            return None
        if toks in ("ALL", "National"):
            cities = list(_AU)
            if self.r.random() < 0.25:
                cities.remove("Geelong")
            if self.r.random() < 0.12:
                cities.remove("Newcastle")
            return cities
        return [_TOKEN[t] for t in toks.split("/")]

    def new_canvas(self, name, start, end, cities, *, hourly=True):
        c = {"id": self.nid(12), "name": name, "start": start, "end": end, "cities": cities,
             "has": {"email": False, "push": False, "sms": False, "hourly": False},
             "hourly_ok": hourly, "hour": self.wchoice(_SEND_HOURS), "ctr": 0.04, "journey": False}
        self.canvases.append(c)
        return c

    def new_steps(self, specs, first_no=1):
        return [{"id": self.nid(12), "name": "STEP-%d" % (first_no + k), "ch": chans}
                for k, chans in enumerate(specs)]

    def emit(self, ch, c, day, step, vol, q):
        if day > LAST_COMMS_DAY or day < FIRST_DAY:
            return
        if ch == "push":
            arr = max(1, vol)
            show = self.binom(arr, min(0.95, q["show"] * self.jit(0.06)))
            click = self.binom(show, min(0.6, q["ctr"] * self.jit(0.12)))
            self.comms["push"].append((c, day, step, (arr, show, click)))
            if c["hourly_ok"] and HOURLY_FIRST_DAY <= day <= HOURLY_LAST_DAY and show > 0:
                self.hourly_rows(c, day, step, show, q["ctr"], q.get("hours", 6))
        elif ch == "email":
            dlv = max(0, vol)
            if dlv > 0 and self.r.random() < 0.015:
                dlv = 0                     # a step that ran and delivered nothing that day
            opn = self.binom(dlv, min(0.9, q["open"] * self.jit(0.06)))
            clk = self.binom(opn, min(0.5, q["cto"] * self.jit(0.2)))
            self.comms["email"].append((c, day, step, (dlv, opn, clk)))
        else:
            req = max(1, vol)
            arr = self.binom(req, q["sms_dlv"])
            link = arr if step.get("link", True) else 0
            clk = self.binom(link, min(0.6, q["sms_ctr"] * self.jit(0.15)))
            self.comms["sms"].append((c, day, step, (req, arr, link, clk)))
        c["has"][ch] = True

    def hourly_rows(self, c, day, step, show, ctr, nhours):
        s = self.binom(show, _HOURLY_SAMPLE)
        if s <= 0:
            return
        if c["journey"]:      # triggered sends land at any hour of the day
            hours = sorted(set(self.wchoice(_ANY_HOUR) for _ in range(nhours)))
            parts = self.split(s, [1.0] * len(hours))
        else:                 # a scheduled send, then a tail of late opens
            h0 = min(23, c["hour"] + (1 if step["name"] == "STEP-2" else 0))
            hours = list(range(h0, min(24, h0 + nhours)))
            parts = self.split(s, _HOUR_PROFILE[:len(hours)])
        dow = day.weekday()
        for h, n in zip(hours, parts):
            if n <= 0:
                continue
            k = self.binom(n, min(0.6, ctr * _HOUR_CTR[h // 4] * _DOW_CTR[dow]))
            self.hourly.append((c["id"], step["id"], "%s %02d" % (day.isoformat(), h), n, k))
        c["has"]["hourly"] = True

    def rates(self, ctr, opn):
        return {"show": min(0.5, max(0.16, 0.29 * self.jit(0.15))),
                "ctr": min(0.12, max(0.008, ctr * self.jit(0.22))),
                "open": min(0.45, max(0.12, opn * self.jit(0.10))),
                "cto": min(0.03, max(0.0008, 0.0055 * self.jit(0.45))),
                "sms_dlv": min(0.99, max(0.80, 0.93 * self.jit(0.03))),
                "sms_ctr": min(0.25, max(0.02, 0.075 * self.jit(0.30)))}

    def broadcast(self, name, start, toks, *, push=True, email=False, sms=False, size=1.0,
                  ctr=0.042, opn=0.285, span=6, days=2, code=None, sms_ctr=None, cities=None,
                  hourly=True):
        cities = self.cities_for(toks) if cities is None else cities
        c = self.new_canvas(name, start, start + dt.timedelta(days=span), cities, hourly=hourly)
        q = self.rates(ctr, opn)
        if sms_ctr is not None:
            q["sms_ctr"] = sms_ctr
        c["ctr"] = q["ctr"]
        w = sum(_REACH[x] for x in cities) if cities else 1.0
        n_push = self.r.randint(1, 4) if push else 0
        n_email = self.r.randint(2, 9) if email else 0
        shared = min(n_push, n_email)
        specs = [("push", "email")] * shared + [("push",)] * (n_push - shared) + [("email",)] * (n_email - shared)
        steps = self.new_steps(specs)
        sms_steps = self.new_steps([("sms",)] * (self.r.randint(1, 3) if sms else 0), first_no=21)
        for st in sms_steps:
            st["link"] = self.r.random() < 0.85
        pw = [self.r.random() + 0.25 for _ in steps]
        sw = [self.r.random() + 0.4 for _ in sms_steps]
        decay = [1.0, 0.30, 0.11, 0.05, 0.03]
        for k in range(days):
            day = start + dt.timedelta(days=k)
            f = size * w * _season(day) * _growth(day) * decay[min(k, len(decay) - 1)]
            for chan, base in (("push", _PUSH_BASE), ("email", _EMAIL_BASE)):
                idx = [i for i, st in enumerate(steps) if chan in st["ch"]]
                if not idx:
                    continue
                total = int(base * f * self.jit(0.12))
                weights = [pw[i] for i in idx]
                seed_steps = 0
                if chan == "email" and len(idx) >= 5:
                    seed_steps = 1 if self.r.random() < 0.6 else 2   # tiny QA / seed-list steps
                vols = self.split(total, weights[:len(idx) - seed_steps]) + \
                    [self.r.randint(1, 9) for _ in range(seed_steps)]
                for i, v in zip(idx, vols):
                    self.emit(chan, c, day, steps[i], v, q)
            if sms_steps:
                total = int(_SMS_BASE * f * self.jit(0.12))
                for st, v in zip(sms_steps, self.split(total, sw)):
                    self.emit("sms", c, day, st, v, q)
        if self.r.random() < 0.05 and steps:          # a straggler row one day after the end date
            st = steps[0]
            self.emit(st["ch"][0], c, c["end"] + _D, st, self.r.randint(1, 60), q)
        if code:
            self.burst(code, start, size * w, cities)
        return c

    def journey(self, name, start, end, toks, specs, daily, weights, *, ctr=0.04, opn=0.24,
                fire=0.85, code=None):
        cities = self.cities_for(toks)
        c = self.new_canvas(name, start, end, cities)
        q = self.rates(ctr, opn)
        q["hours"] = 3
        c["ctr"] = q["ctr"]
        c["journey"] = True
        steps = self.new_steps(specs)
        for st in steps:
            if "sms" in st["ch"]:
                st["link"] = True
        day = start
        while day <= min(end, LAST_COMMS_DAY):
            f = daily * _season(day) * (0.85 + 0.3 * (day - FIRST_DAY).days / 408) * _JOURNEY_DOW[day.weekday()]
            for st, wt in zip(steps, weights):
                if self.r.random() >= fire:
                    continue
                v = int(f * wt * self.jit(0.25))
                for ch in st["ch"]:
                    vol = v if ch == "push" else int(v * (1.25 if ch == "email" else 0.35))
                    if vol > 0 or ch == "email":
                        self.emit(ch, c, day, st, vol, q)
            day += _D
        if code:
            self.burst(code, start, 1.0, cities)
        return c

    def burst(self, code, day, size, cities):
        if cities is None:
            cw = dict(_PROMO_REACH)
        else:
            cw = {}
            for x in cities:
                pc = _PROMO_CITY[x]
                cw[pc] = cw.get(pc, 0.0) + _REACH[x]
        self.bursts.setdefault(code, []).append((day, size, cw))

    # ---------------- the comms calendar ----------------
    def build_comms(self):
        B = self.broadcast

        # Weekend Boost: a fortnightly Friday send, split by city, with a seasonal body and code
        groups = [["SYD", "MEL"], ["BNE", "PER", "ADL"], ["SYD", "MEL", "BNE"], ["PER", "ADL", "GC"]]
        for i, d in enumerate(_every("2025-07-04", "2026-08-07", 14)):
            if d <= _date("2025-10-31"):
                body, code = "Weekend Ride Offer WKND15", "WKND15"
            elif d <= _date("2026-02-27"):
                body, code = "Summer Weekends SUNNY20", "SUNNY20"
            elif d <= _date("2026-05-29"):
                body, code = "Autumn Weekends 10% off", None
            else:
                body, code = "Winter Weekends WARM15", "WARM15"
            for tok in groups[i % len(groups)]:
                style = "[Weekend Boost] %s - %s - %s" if i % 3 else "[Weekend Boost] - %s - %s - %s"
                B(style % (body, tok, d.strftime("%y%m%d")), d, tok, email=self.r.random() < 0.5,
                  sms=self.r.random() < 0.04, size=1.6, ctr=0.046, code=code)

        # Night Owl: monthly late-night push
        toks = ["SYD", "MEL", "SYD/MEL", "BNE/PER", "MEL", "SYD", "ADL/PER"]
        for i, d in enumerate(_every("2025-07-17", "2026-07-30", 28)):
            tok = toks[i % len(toks)]
            B("[Night Owl] Night Ride Home OWL10_push - %s - %s" % (tok, d.strftime("%y%m%d")), d, tok,
              size=1.25, ctr=0.052, code="OWL10")
            if i % 4 == 1:
                B("[Night Owl] Night Ride Home OWL10 - GC - %s" % d.strftime("%y%m%d"), d, "GC", size=1.3, ctr=0.05,
                  code="OWL10")

        for d, tok in (("2025-07-03", "ALL"), ("2025-09-25", "SYD/MEL/BNE"), ("2025-12-18", "ALL"),
                       ("2026-01-22", "SYD/MEL/BNE"), ("2026-04-02", "ALL"), ("2026-07-02", "ALL")):
            B("[Airport Run] Airport Transfer SKY10 - %s - %s" % (tok, _date(d).strftime("%y%m%d")), _date(d), tok,
              email=True, size=1.3, ctr=0.038, code="SKY10")
        B("[Airport Run] Airport Transfer SKY10 - PER - 251226", _date("2025-12-26"), "PER", size=1.2, ctr=0.04,
          code="SKY10")

        for d, tok in (("2025-07-22", "MEL"), ("2025-08-12", "SYD"), ("2026-06-16", "MEL/SYD"),
                       ("2026-07-07", "BNE"), ("2026-07-28", "MEL")):
            B("[Rainy Day] Rain Check Ride Credit RAINCHECK - %s - %s" % (tok, _date(d).strftime("%y%m%d")), _date(d),
              tok, size=1.1, ctr=0.058, days=1, code="RAINCHECK")

        for d, tok, w in (("2025-09-04", "MEL/ADL/PER/BNE", 1), ("2025-09-11", "MEL/SYD/BNE", 2),
                          ("2025-09-18", "MEL/ADL", 3)):
            B("[Footy Finals] Finals Week Ride Home W%d - %s - %s" % (w, tok, _date(d).strftime("%y%m%d")), _date(d),
              tok, email=True, size=1.4, ctr=0.044, days=3)
        B("[Footy Finals] Grand Final Weekend FINALS20 Ride Home - ALL - 250925", _date("2025-09-25"), "ALL",
          email=True, sms=True, size=3.0, ctr=0.034, days=3, code="FINALS20")
        B("[Footy Finals] Grand Final Weekend FINALS20 Ride Home - MEL - 250926", _date("2025-09-26"), "MEL",
          size=1.5, ctr=0.047, days=2, code="FINALS20")
        for i, d in enumerate(_every("2026-03-12", "2026-08-06", 21)):
            tok = ["MEL", "SYD/BNE", "PER/ADL"][i % 3]
            B("[Footy Nights] Friday Night Footy Ride Home FOOTYNIGHT - %s - %s" % (tok, d.strftime("%y%m%d")), d, tok,
              size=1.1, ctr=0.041, code="FOOTYNIGHT")

        B("[Festive Season] Christmas Party Ride Credit JINGLE15 - ALL - 251204", _date("2025-12-04"), "ALL",
          email=True, sms=True, size=2.0, ctr=0.039, code="JINGLE15")
        B("[Festive Season] Christmas Party Ride Credit JINGLE15 - MEL/SYD - 251211", _date("2025-12-11"), "MEL/SYD",
          email=True, size=1.3, ctr=0.042, code="JINGLE15")
        B("[Festive Season] Xmas Eve Ride Home - BNE/PER/ADL - 251218", _date("2025-12-18"), "BNE/PER/ADL",
          size=1.1, ctr=0.036)
        B("[Festive Season] Xmas Eve Ride Home - ALL - 251223", _date("2025-12-23"), "ALL", email=True, size=1.8,
          ctr=0.031)
        B("[New Year] NYE Ride Home NYE25 - ALL - 251229", _date("2025-12-29"), "ALL", email=True, sms=True,
          size=2.4, ctr=0.043, days=3, code="NYE25")
        B("[New Year] NYE Ride Home NYE25 - SYD - 251230", _date("2025-12-30"), "SYD", size=1.2, ctr=0.05,
          code="NYE25")

        for d, tok, s in (("2026-01-08", "SYD/BNE/GC", 1.3), ("2026-01-22", "PER", 1.2), ("2026-02-05", "ALL", 1.7)):
            B("[Summer Nights] Beach Rides SUMMERNIGHTS - %s - %s" % (tok, _date(d).strftime("%y%m%d")), _date(d), tok,
              email=True, size=s, ctr=0.045, code="SUMMERNIGHTS")
        # one SMS send with an unusually high link CTR: something for the anomaly flags to find
        B("[Summer Nights] SMS Beach Rides 20% off - SYD/MEL - 260115", _date("2026-01-15"), "SYD/MEL",
          push=False, sms=True, size=2.2, days=2, sms_ctr=0.30)
        for d, tok, s in (("2026-01-13", "MEL", 1.1), ("2026-01-20", "MEL", 1.0), ("2026-01-27", "ALL", 1.3)):
            B("[Summer Tennis] Ride to the Tennis ACE15 - %s - %s" % (tok, _date(d).strftime("%y%m%d")), _date(d), tok,
              size=s, ctr=0.04, code="ACE15")
        B("[Easter Long Weekend] Easter Rides EGGHUNT20 - ALL - 260330", _date("2026-03-30"), "ALL", email=True,
          sms=True, size=1.7, ctr=0.041, days=3, code="EGGHUNT20")
        B("[Easter Long Weekend] Easter Rides EGGHUNT20 - SYD/MEL - 260402", _date("2026-04-02"), "SYD/MEL",
          size=0.9, ctr=0.046, code="EGGHUNT20")
        for d, tok in (("2025-07-07", "ALL"), ("2025-09-29", "SYD/MEL/BNE"), ("2026-01-05", "ALL"),
                       ("2026-04-06", "PER/ADL"), ("2026-07-06", "ALL")):
            B("[School Holidays] Family Day Out HOLS15 - %s - %s" % (tok, _date(d).strftime("%y%m%d")), _date(d), tok,
              email=True, size=1.1, ctr=0.035, code="HOLS15")
        for d, tok in (("2025-11-06", "SYD/MEL"), ("2025-11-13", "ADL"), ("2026-02-19", "BNE/PER"),
                       ("2026-03-12", "SYD/MEL/BNE")):
            B("[Concert Season] Stadium Concert Ride Home ENCORE10 - %s - %s" % (tok, _date(d).strftime("%y%m%d")),
              _date(d), tok, size=1.2, ctr=0.048, code="ENCORE10")
        for d, tok in (("2025-08-21", "SYD/MEL"), ("2025-10-16", "BNE"), ("2026-03-05", "ALL")):
            B("[Dine Out] Dinner Date Ride Credit DATENIGHT - %s - %s" % (tok, _date(d).strftime("%y%m%d")), _date(d),
              tok, email=True, size=1.0, ctr=0.043, code="DATENIGHT")
        for d, tok in (("2025-11-22", "MEL"), ("2026-02-21", "SYD")):
            B("[Dine Out] Weekend Brunch Rides BRUNCHCLUB - %s - %s" % (tok, _date(d).strftime("%y%m%d")), _date(d),
              tok, size=1.0, ctr=0.047, code="BRUNCHCLUB")
        for d, tok in (("2026-05-11", "MEL"), ("2026-05-12", "SYD")):
            B("[Dine Out] Café Week Rides CAFEWEEK - %s - %s" % (tok, _date(d).strftime("%y%m%d")), _date(d), tok,
              email=True, size=1.0, ctr=0.049, code="CAFEWEEK")
        for i, d in enumerate(_every("2026-02-02", "2026-03-23", 14) + _every("2026-07-13", "2026-08-10", 14)):
            tok = ["SYD/MEL", "BNE/PER"][i % 2]
            B("[Commuter Club] Weekday Commute 10%% off COMMUTE10 - %s - %s" % (tok, d.strftime("%y%m%d")), d, tok,
              email=True, size=0.95, ctr=0.032, code="COMMUTE10")
        for d, tok in (("2025-12-15", "SYD/MEL"), ("2026-01-02", "GC/BNE"), ("2026-07-01", "ALL"), ("2026-07-15", "PER")):
            B("[Travel Smart] Interstate Visitor Rides VISITOR15 - %s - %s" % (tok, _date(d).strftime("%y%m%d")),
              _date(d), tok, email=True, size=1.0, ctr=0.037, code="VISITOR15")
        for d in ("2025-10-02", "2025-10-09", "2026-06-04", "2026-06-11"):
            B("[Ride and Win] Ride to Win Weekly Prize Draw - ALL - %s" % _date(d).strftime("%y%m%d"), _date(d), "ALL",
              email=True, size=1.5, ctr=0.051)
        for d, body in (("2025-08-06", "App Update What's New"), ("2025-10-22", "Upfront Fare Estimates"),
                        ("2026-01-28", "New Payment Options"), ("2026-04-15", "Price Lock Feature Launch"),
                        ("2026-07-22", "App Update What's New")):
            B("[Comms] %s - National - %s" % (body, _date(d).strftime("%y%m%d")), _date(d), "National", email=True,
              size=1.3, ctr=0.026, opn=0.26)
        for d, s in (("2025-08-20", 1.4), ("2025-11-12", 2.6), ("2026-02-11", 1.6), ("2026-05-13", 1.5),
                     ("2026-08-05", 1.7)):
            B("[Mate Referral] Give 10 Get 10 Reminder MATE10 - ALL - %s" % _date(d).strftime("%y%m%d"), _date(d),
              "ALL", email=True, size=s, ctr=0.021, code="MATE10")
        for d, body in (("2025-07-24", "Seatbelt Reminder"), ("2025-12-12", "Share My Trip Toolkit"),
                        ("2026-03-18", "Seatbelt Reminder"), ("2026-06-24", "Share My Trip Toolkit")):
            B("[Safety First] %s - ALL - %s" % (body, _date(d).strftime("%y%m%d")), _date(d), "ALL", size=1.5,
              ctr=0.018)
        for d in ("2025-08-27", "2025-11-26", "2026-02-25", "2026-05-27"):
            B("[Rider Survey] Quarterly Rider Satisfaction Survey - ALL - %s" % _date(d).strftime("%y%m%d"), _date(d),
              "ALL", push=False, email=True, size=1.0, opn=0.22)
        for i, d in enumerate(_every("2025-07-10", "2026-08-06", 30)):
            tok = ["ALL", "SYD/MEL", "BNE/PER/ADL"][i % 3]
            B("[Win-back] We Miss You COMEBACK25 - %s - %s" % (tok, d.strftime("%y%m%d")), d, tok, email=True,
              sms=self.r.random() < 0.3, size=1.3, ctr=0.028, opn=0.21, code="COMEBACK25")
        B("[Spring Racing] Derby Day Ride Home DERBYDAY - MEL - 251028", _date("2025-10-28"), "MEL", size=1.0,
          ctr=0.05, code="DERBYDAY")
        B("[Spring Racing] Derby Day Ride Home DERBYDAY - MEL/SYD/ADL - 251101", _date("2025-11-01"), "MEL/SYD/ADL",
          size=1.0, ctr=0.045, code="DERBYDAY")
        B("[Black Friday] Ride Sale BLACKFRI30 - ALL - 251127", _date("2025-11-27"), "ALL", email=True, sms=True,
          size=2.6, ctr=0.04, days=3, code="BLACKFRI30")
        B("[Black Friday] Ride Sale BLACKFRI30 - SYD/MEL - 251128", _date("2025-11-28"), "SYD/MEL", size=1.2,
          ctr=0.044, code="BLACKFRI30")
        B("[Mother's Day] Treat Mum Ride Credit THANKSMUM - ALL - 260507", _date("2026-05-07"), "ALL", email=True,
          size=1.5, ctr=0.036, code="THANKSMUM")
        B("[Father's Day] Ride Credit for Dad THANKSDAD - ALL - 250904", _date("2025-09-04"), "ALL", email=True,
          size=1.3, ctr=0.033, code="THANKSDAD")
        B("[Valentine's Week] Date Night Rides LOVERIDE14 - ALL - 260212", _date("2026-02-12"), "ALL", size=1.2,
          ctr=0.044, code="LOVERIDE14")
        B("[Lunar New Year] Festival Rides LANTERN18 - SYD/MEL - 260216", _date("2026-02-16"), "SYD/MEL", size=0.9,
          ctr=0.039, code="LANTERN18")

        # naming-convention pilot (the last weeks of the extract)
        B("[Onboarding][Offer:free][Aud:New] Free First Ride Trial - BNE - 260709", _date("2026-07-09"), "BNE",
          email=True, size=1.0, ctr=0.055)
        B("[Partnership][Offer:15][Aud:Active] Coffee Partner Ride Rewards COFFEERUN15 - MEL - 260716",
          _date("2026-07-16"), "MEL", email=True, size=1.1, ctr=0.047, code="COFFEERUN15")
        B("[Promo][Offer:20][Ctx:Weather][Aud:All] Winter Warmer Rides COSY20 - ALL - 260723", _date("2026-07-23"),
          "ALL", email=True, size=1.6, ctr=0.049, code="COSY20")
        B("[Promo][Offer:10][Ctx:Airport][Aud:All] Airport Pickup Saver - PER - 260729", _date("2026-07-29"), "PER",
          size=1.0, ctr=0.04)
        B("[Retention][Offer:25][Aud:Dormant] Winter Come Back Offer - SYD - 260730", _date("2026-07-30"), "SYD",
          email=True, size=1.2, ctr=0.03)
        B("[Partnership][Aud:All] Loyalty Points Earn Week - ALL - 260806", _date("2026-08-06"), "ALL", email=True,
          size=1.4, ctr=0.035)

        # names without a [Family] prefix, some without a date or a city
        B("Weekday Saver Push - MEL - 251014", _date("2025-10-14"), "MEL", size=1.0, ctr=0.034)
        B("Price Drop Alert - SYD - 260318", _date("2026-03-18"), "SYD", size=1.0, ctr=0.043)
        B("Lost Item Help Guide - ALL", _date("2025-09-15"), "ALL", push=False, email=True, size=0.4, span=30, days=4)
        B("Weekly Ride Summary Email", _date("2026-03-02"), "ALL", push=False, email=True, size=0.6, span=20, days=3)
        B("App Rating Prompt", _date("2025-11-03"), None, size=0.7, ctr=0.024, cities=None)
        B("Payment Method Update Email", _date("2026-02-09"), None, push=False, email=True, size=0.5, cities=None)
        B("Account Verify Reminder", _date("2025-08-11"), None, push=False, email=True, size=0.3, cities=None)
        B("Ride Receipt Survey", _date("2026-06-08"), "ALL", push=False, email=True, size=0.5, opn=0.2)

        # always-on journeys: a new canvas each quarter, many steps sending every day
        J = self.journey
        quarters = [("2025-07-01", "2025-09-30"), ("2025-10-01", "2025-12-31"), ("2026-01-01", "2026-03-31"),
                    ("2026-04-01", "2026-06-30"), ("2026-07-01", "2026-09-30")]
        for a, b in quarters:
            J("[Welcome Journey] New Rider Onboarding FIRSTRIDE30 - ALL - %s" % _date(a).strftime("%y%m%d"),
              _date(a), _date(b), "ALL",
              [("push", "email"), ("email",), ("push",), ("email",), ("push", "email"), ("email",)],
              950, [1.0, 0.8, 0.7, 0.55, 0.45, 0.35], ctr=0.062, opn=0.34, code="FIRSTRIDE30")
        for a, b in (("2025-07-14", "2025-10-12"), ("2025-10-13", "2026-01-11"), ("2026-01-12", "2026-04-12"),
                     ("2026-04-13", "2026-07-12"), ("2026-07-13", "2026-10-11")):
            J("[Win-back] Lapsed Rider 30 Day Journey - ALL - %s" % _date(a).strftime("%y%m%d"), _date(a), _date(b),
              "ALL", [("email", "push"), ("email",), ("sms",), ("push",), ("email", "sms")],
              2300, [1.0, 0.7, 0.6, 0.5, 0.4], ctr=0.026, opn=0.21)
        for a, b in (("2025-08-01", "2025-10-31"), ("2025-11-01", "2026-01-31"), ("2026-02-01", "2026-04-30"),
                     ("2026-05-01", "2026-07-31")):
            J("[Mate Referral] Post Ride Referral Journey - ALL - %s" % _date(a).strftime("%y%m%d"), _date(a),
              _date(b), "ALL", [("push",), ("push", "email"), ("email",)], 1800, [1.0, 0.6, 0.4],
              ctr=0.017, opn=0.25)
        for a, b in (("2025-09-01", "2025-11-30"), ("2025-12-01", "2026-02-28"), ("2026-03-01", "2026-05-31"),
                     ("2026-06-01", "2026-08-31")):
            J("[Safety First] Late Night Ride Safety Tips Journey - ALL - %s" % _date(a).strftime("%y%m%d"), _date(a),
              _date(b), "ALL", [("push",), ("push",)], 1100, [1.0, 0.6], ctr=0.021)
        for a, b in (("2025-07-15", "2025-10-14"), ("2025-10-15", "2026-01-14"), ("2026-01-15", "2026-04-14"),
                     ("2026-04-15", "2026-07-14"), ("2026-07-15", "2026-10-14")):
            J("[Rider Survey] Post Trip NPS Journey - ALL - %s" % _date(a).strftime("%y%m%d"), _date(a), _date(b),
              "ALL", [("email",), ("email",)], 2600, [1.0, 0.45], opn=0.24)
        for a, b in (("2026-02-02", "2026-04-30"), ("2026-05-01", "2026-07-31")):
            J("[Commuter Club] Weekday Habit Journey - SYD/MEL - %s" % _date(a).strftime("%y%m%d"), _date(a), _date(b),
              "SYD/MEL", [("push",), ("email",)], 700, [1.0, 0.8], ctr=0.033, opn=0.26)

        # campaigns that only appear in the hourly push sample (no daily rows, no name), as in the real extract
        for _ in range(45):
            cid = self.nid(12)
            self.hourly_only.append(cid)
            steps = [self.nid(12) for _ in range(self.r.randint(1, 3))]
            ctr = min(0.12, max(0.01, 0.04 * self.jit(0.3)))
            first = HOURLY_FIRST_DAY + dt.timedelta(days=self.r.randint(0, 95))
            h0 = self.wchoice(_ANY_HOUR)
            for k in range(self.r.randint(1, 3)):
                day = first + dt.timedelta(days=k)
                if day > HOURLY_LAST_DAY:
                    break
                for sid in steps:
                    s = int(self.r.randint(20, 1600) * self.jit(0.2))
                    hours = list(range(h0, min(24, h0 + 4)))
                    for h, n in zip(hours, self.split(s, _HOUR_PROFILE[:len(hours)])):
                        if n > 0:
                            k2 = self.binom(n, min(0.6, ctr * _HOUR_CTR[h // 4] * _DOW_CTR[day.weekday()]))
                            self.hourly.append((cid, sid, "%s %02d" % (day.isoformat(), h), n, k2))

    # ---------------- in-app placements ----------------
    def build_inapp(self):
        P = _date
        # (campaign_name, [(plan_name, placement, start, end, cities, size, weekdays or None, ver_split)])
        AU5 = ["Sydney", "Melbourne", "Brisbane", "Perth", "Adelaide"]
        AU4 = ["Sydney", "Melbourne", "Brisbane", "Perth"]
        WKND = (4, 5, 6)
        WKDY = (0, 1, 2, 3, 4)
        catalogue = [
            ("In-Trip Ride Tips", [
                ("In_Trip XPanel Ride Safety Tips_Plan 1", "XP", "2025-07-01", "2026-08-31",
                 ["Sydney", "Melbourne", "Brisbane", "Perth", "Adelaide", "Wellington", "Christchurch City"], 1.0,
                 None, False)]),
            ("Everyday Saver", [
                ("[WZ] Everyday Saver RIDEEASY_Plan 1", "WZ", "2025-07-01", "2026-08-31",
                 ["Sydney", "Melbourne", "Brisbane", "Perth"], 0.75, None, True)]),
            ("Weekend Boost Promo Zone", [
                ("[PZ] Weekend Boost WKND15_SYD_Plan 1", "PZ", "2025-07-04", "2025-08-31", ["Sydney"], 1.0, WKND, True),
                ("[PZ] Weekend Boost WKND15_MEL_Plan 1", "PZ", "2025-07-04", "2025-08-31", ["Melbourne"], 1.0, WKND, False),
                ("[PZ] Weekend Boost WKND15_Plan 2", "PZ", "2025-09-01", "2025-10-31", AU4, 0.9, WKND, False),
                ("[PZ] Summer Weekends SUNNY20_Plan 1", "PZ", "2025-11-07", "2026-02-27", _AU, 0.8, WKND, False),
                ("[PZ] Winter Weekends WARM15_Plan 1", "PZ", "2026-06-05", "2026-08-12", AU5, 0.9, WKND, False)]),
            ("Ride more, save more", [
                ("[WZ] Ride More Save More_Plan 1", "WZ", "2025-07-14", "2025-08-24", ["Sydney", "Melbourne", "Brisbane"],
                 0.5, None, False)]),
            ("Winter Warmer", [
                ("Winter Warmer Rides_Plan 1", "PZ", "2025-07-07", "2025-08-17", ["Melbourne", "Adelaide", "Geelong"],
                 0.7, None, False)]),
            ("Rainy Day", [
                ("[PZ] Rain Check Banner RAINCHECK_Plan 1", "PZ", "2025-07-20", "2025-08-10", ["Melbourne", "Sydney"],
                 0.8, None, False),
                ("[PZ] Rain Check Banner RAINCHECK_Plan 2", "PZ", "2026-06-15", "2026-07-12",
                 ["Melbourne", "Sydney", "Brisbane"], 0.8, None, False)]),
            ("Rewards Hub", [
                ("[WZ] Rewards Hub Ride Points_Plan 1", "WZ", "2025-08-04", "2025-10-26", AU4, 0.45, None, True)]),
            ("Mate Referral", [
                ("[WZ] Mate Referral Rewards MATE10_Plan 1", "WZ", "2025-08-18", "2025-09-30", AU4, 0.5, None, False),
                ("[WZ] Mate Referral Rewards MATE10_Plan 2", "WZ", "2026-04-13", "2026-05-24", AU4, 0.5, None, False)]),
            ("Footy Finals Takeover", [
                ("[PZ] Finals Week Banner_Plan 1", "PZ", "2025-09-04", "2025-09-28", AU5, 1.1, None, False),
                ("[PU] Grand Final Pop-up FINALS20_Plan 1", "PU", "2025-09-22", "2025-09-28", _AU, 1.0, None, False)]),
            ("School Holidays", [
                ("[PZ] Family Day Out HOLS15_Plan 1", "PZ", "2025-09-27", "2025-10-12", AU5, 0.7, None, False),
                ("[PZ] Family Day Out HOLS15_Plan 2", "PZ", "2026-04-04", "2026-04-19", AU5, 0.7, None, False),
                ("[PZ] Family Day Out HOLS15_Plan 3", "PZ", "2026-07-04", "2026-07-19", AU5, 0.7, None, False)]),
            ("Wellington Weekend Boost", [
                ("[PZ] Wellington Weekend Boost_Plan 1", "PZ", "2025-10-03", "2025-12-14", ["Wellington"], 1.0, WKND,
                 False)]),
            ("Ride Rating", [
                ("In_Trip Rate Your Ride Survey_Plan 1", "XP", "2025-10-06", "2025-11-16", ["Sydney", "Melbourne"], 0.6,
                 None, False)]),
            ("Spring Racing", [
                ("Spring Racing Ride Home_Plan 1", "WZ", "2025-10-20", "2025-11-09", ["Melbourne", "Sydney", "Adelaide"],
                 0.6, None, False)]),
            ("Night Owl Late Rides", [
                ("[PU] Night Owl Pop-up OWL10_Plan 1", "PU", "2025-11-20", "2025-12-10", ["Sydney", "Melbourne"], 0.9,
                 None, False),
                ("[PU] Night Owl Pop-up OWL10_Plan 2", "PU", "2026-05-14", "2026-06-04",
                 ["Sydney", "Melbourne", "Brisbane"], 0.9, None, False)]),
            ("Black Friday Sale", [
                ("[PZ] Black Friday Ride Sale_Plan 2", "PZ", "2025-11-24", "2025-12-01", _AU[:6], 1.3, None, False),
                ("[PU] Black Friday Ride Sale BLACKFRI30_Plan 1", "PU", "2025-11-27", "2025-11-30", _AU, 1.2, None,
                 False)]),
            ("Festive Season", [
                ("[PZ] Festive Ride Credit JINGLE15_Plan 1", "PZ", "2025-12-01", "2025-12-24", _AU[:6], 1.0, None, False),
                ("[WZ] Xmas Ride Home_Plan 1", "WZ", "2025-12-15", "2025-12-31", ["Sydney", "Melbourne", "Brisbane"],
                 0.6, None, False)]),
            ("Airport Transfers", [
                ("[WZ] Airport 机场 Transfer Offer_SYD_Plan 1", "WZ", "2025-12-18", "2026-01-31", ["Sydney"],
                 0.6, None, False),
                ("[WZ] Airport Transfer Offer_MEL_Plan 1", "WZ", "2025-12-18", "2026-01-31", ["Melbourne"], 0.6, None,
                 False),
                ("[WZ] Airport Transfer Offer_Plan 2", "WZ", "2026-06-29", "2026-07-26", AU4, 0.5, None, False)]),
            ("Summer Nights", [
                ("[PZ] Summer Nights, Beach Rides_Plan 1", "PZ", "2026-01-08", "2026-02-15",
                 ["Sydney", "Brisbane", "Perth", "Gold Coast"], 0.8, None, False)]),
            ("Commuter Club", [
                ("In_Trip Commuter Club Weekday Tips_Plan 1", "XP", "2026-02-02", "2026-03-27", ["Sydney", "Melbourne"],
                 0.5, WKDY, False),
                ("[WZ] Commuter Club COMMUTE10_Plan 2", "WZ", "2026-07-13", "2026-08-12",
                 ["Sydney", "Melbourne", "Brisbane"], 0.5, WKDY, False)]),
            ("Win-back Offers", [
                ("[PU] Come Back Offer COMEBACK25_Plan 1", "PU", "2026-02-09", "2026-02-22", AU5, 0.8, None, False)]),
            ("Lunar New Year", [
                ("[PZ] Lunar New Year Festival Rides_Plan 1", "PZ", "2026-02-13", "2026-02-22", ["Sydney", "Melbourne"],
                 0.8, None, False)]),
            ("Concert Season", [
                ("[PZ] Concert Season Ride Home_Plan 1", "PZ", "2026-02-16", "2026-03-15",
                 ["Sydney", "Melbourne", "Brisbane"], 0.7, None, False)]),
            ("Christchurch City Launch", [
                ("[PU] Christchurch Ride Launch Pop-up_Plan 1", "PU", "2026-03-02", "2026-03-22", ["Christchurch City"],
                 1.0, None, False)]),
            ("Dine Out", [
                ("[WZ] Dinner Date Ride Credit_Plan 1", "WZ", "2026-03-02", "2026-03-29",
                 ["Sydney", "Melbourne", "Brisbane"], 0.5, None, False),
                ("[WZ] Café Week Rides CAFEWEEK_Plan 1", "WZ", "2026-05-11", "2026-05-24", ["Melbourne", "Sydney"],
                 0.5, None, False)]),
            ("Easter Long Weekend", [
                ("[PU] Easter Rides EGGHUNT20_Plan 1", "PU", "2026-04-02", "2026-04-06", _AU, 1.0, None, False)]),
            ("Winter Warmer 2026", [
                ("[PZ] Winter Warmer Rides COSY20_Plan 1", "PZ", "2026-07-23", "2026-08-12", _AU, 0.9, None, False)]),
            ("Partner Rewards", [
                ("[WZ] Coffee Partner Ride Rewards_Plan 1", "WZ", "2026-07-16", "2026-08-12", ["Melbourne", "Sydney"],
                 0.45, None, False)]),
        ]
        # a plan relaunched under a new plan_id with the same names (the build keys plans by name)
        relaunch = ("Weekend Boost Promo Zone", ("[PZ] Weekend Boost WKND15_SYD_Plan 1", "PZ", "2025-09-05",
                                                  "2025-09-28", ["Sydney"], 0.9, WKND, False))
        plans = []
        for camp_name, plist in catalogue:
            cid = self.nid(12)
            self.inapp_campaign_ids.append(cid)
            for p in plist:
                plans.append((camp_name, cid) + p)
            if camp_name == relaunch[0]:
                plans.append((camp_name, cid) + relaunch[1])

        rows = []
        for order, (camp_name, cid, pname, res, a, b, cities, size, weekdays, ver_split) in enumerate(plans):
            pid = self.nid(9)
            start, end = P(a), P(b)
            st_txt = _ts(start) if self.r.random() < 0.93 else start.isoformat() + " 12:00:00"
            en_txt = end.isoformat() + (" 23:59:59" if self.r.random() < 0.92 else " 21:59:59")
            rid, rname, ctr = RESOURCES[res]
            plan_ctr = ctr * self.jit(0.25)
            plan_size = size * self.jit(0.15)
            day = max(start, FIRST_DAY)
            k = 0
            while day <= min(end, LAST_INAPP_DAY):
                if weekdays is not None and day.weekday() not in weekdays:
                    day += _D
                    continue
                if res == "PU" and _LABELS_FROM <= day < _POPUP_FROM:
                    day += _D
                    continue
                labelled = day >= _LABELS_FROM
                ramp = min(1.0, 0.55 + 0.15 * k) * (1.0 - min(0.35, 0.004 * k))
                for city in cities:
                    lam = (_RES_BASE[res] * plan_size * _REACH[city] * _season(day) * _INAPP_DOW[day.weekday()] *
                           ramp * self.jit(0.10))
                    show = int(lam)
                    if show < 1:
                        continue
                    if not labelled and ver_split:
                        parts = self.split(show, [0.6, 0.4])
                        vers = ["1", "2"]
                    else:
                        parts = [show]
                        if labelled:
                            vers = ["All" if self.r.random() < 0.985 else self.wchoice([("1", 3), ("2", 1)])]
                        else:
                            vers = [self.wchoice([("All", 50), ("1", 40), ("2", 5), ("3", 2), ("4", 1.5),
                                                  ("5", 1), ("-999", 0.15)])]
                    for v, n in zip(vers, parts):
                        if n < 1:
                            continue
                        clk = self.binom(n, min(0.5, plan_ctr * self.jit(0.15)))
                        uv = max(1, int(n * min(0.95, max(0.3, 0.62 * self.jit(0.12)))))
                        cuv = self.binom(clk, 0.93) if clk else 0
                        rows.append((day, order, len(rows), (
                            _ts(day), city, rid, pid, pname, cid, camp_name, st_txt, en_txt, v, n, uv, clk, cuv,
                            rname if labelled else "null", "All" if labelled else "null")))
                k += 1
                day += _D
        rows.sort(key=lambda t: (t[0], t[1], t[2]))
        self.inapp = [t[3] for t in rows]

    # ---------------- promo codes ----------------
    def build_promo(self):
        # code -> (usage rate, redemptions per unit burst size at peak, daily decay, tail days)
        burst_codes = {
            "WKND15": (0.55, 210, 0.72, 9), "SUNNY20": (0.48, 190, 0.72, 9), "WARM15": (0.57, 200, 0.72, 9),
            "OWL10": (0.62, 260, 0.62, 6), "SKY10": (0.66, 230, 0.75, 12), "RAINCHECK": (0.71, 300, 0.45, 3),
            "FINALS20": (0.47, 520, 0.70, 10), "FOOTYNIGHT": (0.58, 240, 0.60, 5), "JINGLE15": (0.52, 420, 0.80, 14),
            "NYE25": (0.61, 520, 0.55, 5), "SUMMERNIGHTS": (0.50, 260, 0.75, 12), "ACE15": (0.54, 240, 0.65, 6),
            "EGGHUNT20": (0.45, 380, 0.65, 7), "HOLS15": (0.42, 260, 0.82, 14), "ENCORE10": (0.69, 220, 0.55, 5),
            "DATENIGHT": (0.60, 210, 0.70, 8), "BRUNCHCLUB": (0.57, 200, 0.68, 6), "CAFEWEEK": (0.63, 230, 0.78, 10),
            "COMMUTE10": (0.74, 160, 0.85, 13), "VISITOR15": (0.51, 180, 0.80, 14), "MATE10": (0.39, 240, 0.80, 14),
            "COMEBACK25": (0.33, 260, 0.78, 12), "FIRSTRIDE30": (0.71, 70, 0.985, 90), "DERBYDAY": (0.66, 260, 0.5, 4),
            "BLACKFRI30": (0.38, 620, 0.66, 8), "THANKSMUM": (0.09, 520, 0.72, 10), "THANKSDAD": (0.44, 300, 0.70, 9),
            "LOVERIDE14": (0.58, 300, 0.60, 6), "LANTERN18": (0.55, 260, 0.62, 7), "COFFEERUN15": (0.64, 240, 0.85, 14),
            "COSY20": (0.56, 360, 0.80, 14),
        }
        # always-on and stand-alone codes: (code, first, last, daily redemptions, usage rate, cities or None, weekdays)
        steady = [
            ("RIDEEASY", "2025-07-01", "2026-08-13", 150, 0.63, None, None),
            ("EVERYDAY5", "2025-07-01", "2026-02-28", 26, 0.58, ["Sydney", "Melbourne"], None),
            ("CAMPUS10", "2025-07-14", "2026-08-13", 16, 1.06, ["Melbourne", "Sydney"], (0, 1, 2, 3, 4)),
            ("STAFFRIDE", "2025-08-01", "2025-12-19", 9, 1.12, ["Sydney"], (0, 1, 2, 3, 4)),
            ("HOSPO15", "2025-10-01", "2026-04-30", 12, 1.04, ["Melbourne", "Sydney"], (3, 4, 5, 6)),
            ("CARERS20", "2025-09-01", "2026-02-28", 10, 0.72, ["Sydney", "Melbourne"], None),
            ("PERTHPASS", "2025-08-15", "2026-03-31", 14, 0.61, ["Perth"], None),
            ("ADLRIDES", "2025-10-01", "2026-05-31", 9, 0.55, ["Adelaide"], None),
            ("MELWINTER", "2026-06-01", "2026-08-13", 40, 0.59, ["Melbourne"], None),
            ("SYDHARBOUR", "2025-12-01", "2026-01-31", 45, 0.57, ["Sydney"], None),
            ("BRISNIGHTS", "2026-03-01", "2026-05-31", 18, 0.6, ["Brisbane"], (4, 5)),
            ("PASS2509", "2025-09-01", "2025-11-30", 30, 1.03, ["Sydney", "Melbourne", "Perth"], None),
            ("PASS2512", "2025-12-01", "2026-02-28", 26, 0.68, ["Sydney", "Melbourne", "Perth"], None),
            ("PASS2603", "2026-03-01", "2026-05-31", 28, 0.66, ["Sydney", "Melbourne", "Perth"], None),
            ("PASS2606", "2026-06-01", "2026-08-13", 32, 0.64, ["Sydney", "Melbourne", "Perth"], None),
            ("FRIYAY", "2025-07-04", "2025-12-19", 14, 0.52, ["Sydney", "Melbourne"], (4,)),
            ("FULLTIME", "2026-03-14", "2026-08-08", 12, 0.49, ["Melbourne", "Perth", "Adelaide"], (5, 6)),
            ("CITYLOOP", "2025-11-03", "2025-12-21", 7, 0.47, ["Melbourne"], None),
            ("BEACHDAY", "2026-01-03", "2026-02-22", 9, 0.53, ["Sydney", "RoANZ"], (5, 6)),
            ("SNOWTRIP", "2025-07-05", "2025-08-31", 4, 0.62, ["Melbourne", "RoANZ"], (4, 5)),
            ("UNIBREAK", "2025-11-17", "2025-12-12", 8, 0.45, ["Brisbane", "Sydney"], None),
            ("GIGNIGHT", "2026-02-06", "2026-04-25", 5, 0.51, ["Melbourne", "Brisbane"], (4, 5)),
            ("MARKETDAY", "2025-10-04", "2026-03-28", 3, 0.66, ["Adelaide", "Perth"], (5,)),
            ("HUMPDAY10", "2026-04-01", "2026-06-24", 6, 0.43, ["Sydney", "Melbourne"], (2,)),
            ("LATESHIFT", "2025-07-01", "2025-09-30", 4, 0.69, ["Sydney"], None),
        ]
        rows = []
        order = 0
        names = sorted(burst_codes)        # a fixed order, independent of hashing
        for code in names:
            if code not in self.bursts:
                continue
            rate, peak, q, tail = burst_codes[code]
            daily = {}
            for start, size, cw in self.bursts[code]:
                tot = sum(cw.values())
                lvl = 1.3 * peak * size
                for k in range(tail + 1):
                    d = start + dt.timedelta(days=k)
                    if d > LAST_PROMO_DAY:
                        break
                    for city in _PROMO_CITIES:
                        if city in cw and lvl * cw[city] / tot >= 0.8:   # the tail fades out
                            key = (d, city)
                            daily[key] = daily.get(key, 0.0) + lvl * cw[city] / tot
                    lvl *= q
            for (d, city) in sorted(daily, key=lambda t: (t[0], _PROMO_CITIES.index(t[1]))):
                lam = daily[(d, city)] * _PROMO_DOW[d.weekday()] * self.jit(0.15)
                red = self.pois(lam)
                if red > 0:
                    rows.append((d, order, self.promo_row(code, city, d, red, rate)))
            order += 1
        for code, a, b, base, rate, cities, wd in steady:
            d = _date(a)
            cl = cities or _PROMO_CITIES
            while d <= min(_date(b), LAST_PROMO_DAY):
                if wd is None or d.weekday() in wd:
                    for city in cl:
                        share = _PROMO_REACH[city] / sum(_PROMO_REACH[c] for c in cl)
                        lam = base * share * _season(d) * _PROMO_DOW[d.weekday()] * self.jit(0.2)
                        red = self.pois(lam)
                        if red > 0:
                            rows.append((d, order, self.promo_row(code, city, d, red, rate)))
                d += _D
            order += 1
        rows.sort(key=lambda t: (t[0], t[1]))
        self.promo = [t[2] for t in rows]

    def promo_row(self, code, city, d, red, rate):
        if rate > 1.0:   # data-quality case: more rides than redemptions
            use = red + self.binom(red, rate - 1.0 + 0.02)
        else:
            use = self.binom(red, min(0.98, rate * self.jit(0.10)))
        return (code, city, _ts(d), red, use)

    # ---------------- reference files ----------------
    def ref_rows(self):
        live = [c for c in self.canvases if c["has"]["email"] or c["has"]["push"] or c["has"]["sms"]]
        lookup = {}
        for c in live:
            files = []
            if c["cities"]:
                files.append(_SRC["cities"])
            for k in ("email", "push", "sms"):
                if c["has"][k]:
                    files.append(_SRC[k])
            if c["has"]["hourly"]:
                files.append(_SRC["hourly"])
            lookup[int(c["id"])] = (c["name"], files)
        for cid in self.hourly_only:
            lookup[int(cid)] = ("", [_SRC["hourly"]])
        inapp_ids = set(r[5] for r in self.inapp)
        for cid in self.inapp_campaign_ids:
            if cid in inapp_ids:
                lookup[int(cid)] = ("", [_SRC["inapp"]])
        city_groups = [(c["id"], list(c["cities"])) for c in live if c["cities"]]
        for _ in range(110):    # targeting ids with no send in this extract (the real file has many)
            cid = self.nid(12)
            n = self.wchoice([(8, 50), (1, 18), (7, 12), (6, 6), (2, 6), (5, 3), (3, 3), (4, 2)])
            cities = list(_AU)
            self.r.shuffle(cities)
            city_groups.append((cid, cities[:n]))
            lookup[int(cid)] = ("", [_SRC["cities"]])
        lookup_rows = []
        order = sorted(_SRC.values())
        for k in sorted(lookup):
            name, files = lookup[k]
            files = sorted(files, key=order.index)
            lookup_rows.append((str(k), name, ", ".join(files)))
        self.r.shuffle(city_groups)
        city_rows = []
        for cid, cities in city_groups:
            cs = list(cities)
            self.r.shuffle(cs)
            city_rows.extend((cid, x) for x in cs)
        return lookup_rows, city_rows

    def comms_rows(self, ch):
        rows = sorted(self.comms[ch], key=lambda t: (t[1], int(t[0]["id"]), int(t[2]["name"][5:])))
        return [(c["id"], _ts(day), _ts(c["start"]), _ts(c["end"]), st["id"], st["name"]) + vals
                for c, day, st, vals in rows]


def _write(path: Path, header, rows) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fp:
        w = csv.writer(fp, lineterminator="\r\n")
        w.writerow(header)
        w.writerows(rows)
    return len(rows)


def generate(out_dir: Path, seed: int = 2026) -> dict:
    """Write the synthetic sample into ``out_dir`` (exports/ and ref/).

    Returns ``{relative file path: data-row count}`` in a fixed order. Existing
    files of the same names are overwritten; nothing else in ``out_dir`` is touched.
    Also writes ``SYNTHETIC.txt``, the marker that makes the pipeline add the
    synthetic-data banner to any dashboard built from this folder.
    """
    out_dir = Path(out_dir)
    g = _Gen(seed)
    g.build_comms()
    g.build_inapp()
    g.build_promo()
    lookup_rows, city_rows = g.ref_rows()
    hourly = sorted(g.hourly, key=lambda t: (t[2], int(t[0]), int(t[1])))
    data = {
        "email": g.comms_rows("email"),
        "push": g.comms_rows("push"),
        "sms": g.comms_rows("sms"),
        "inapp": g.inapp,
        "promo": g.promo,
        "push_hourly": hourly,
        "canvas_lookup": lookup_rows,
        "canvasid_cities": city_rows,
    }
    counts = {FILES[k]: _write(out_dir / FILES[k], HEADERS[k], data[k]) for k in FILES}
    (out_dir / MARKER).write_text(
        f"Synthetic OneView sample data (seed {seed}): invented campaigns and numbers.\n"
        "Dashboards built from this folder carry the synthetic-data banner.\n", encoding="utf-8")
    return counts


def main(argv=None) -> int:
    """``python3 -m oneview.sample_data [--out DIR] [--seed N]``"""
    import argparse

    try:
        from .paths import DATA_SAMPLE as default_out
    except ImportError:  # pragma: no cover - run as a loose script
        default_out = Path("data") / "sample"
    ap = argparse.ArgumentParser(description="Write the synthetic OneView sample data set.")
    ap.add_argument("--out", type=Path, default=default_out)
    ap.add_argument("--seed", type=int, default=2026)
    a = ap.parse_args(argv)
    for rel, n in generate(a.out, a.seed).items():
        print(f"{rel:<45} {n:>7} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

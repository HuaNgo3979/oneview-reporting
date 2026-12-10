"""Build OneView's serving data from the export CSVs (stdlib only).

``build(exports_dir, ref_dir)`` returns ``{"CAMPAIGN_DB": ..., "DATA": ...}``: the two
JavaScript objects the dashboard embeds. ``build_dashboard.py`` injects them into
``dashboard/template.html``.

Inputs (the layout of ``data/raw`` and ``data/sample``; see data/README.md):

    exports/pope_communications_export.csv   email, one row per canvas x day x step
    exports/pope_push_export.csv             push, same grain
    exports/pope_sms_export.csv              sms, same grain
    exports/inapp_ads_promozone_export.csv   in-app placements, one row per day x city x plan x resource x version
    exports/promocode_redemptions_export.csv promo codes, one row per code x city x day
    exports/pope_push_hourly_export.csv      optional hourly push sample (heat map only)
    ref/canvas_lookup.csv                    canvas_id -> canvas_name
    ref/canvasid_cities.csv                  canvas_id -> city_name (many rows per canvas)

A missing or header-only export is treated as an empty channel, and a missing
hourly file gives an empty heat map, so the build also runs on partial or
synthetic data with the same columns.

CAMPAIGN_DB (per-entity daily series; the dashboard's tag-scoped views re-add them)
    day0, ndays  first day of the window (ISO) and its length; day index i = day0 + i
    cities       city names; comms masks use bit i for cities[i], p/i/r/ic store indexes
    res          in-app resource (placement) names, by total impressions desc
    c            comms canvases [id, name, startYYYYMMDD, endYYYYMMDD, cityMask, push, email, sms];
                 each channel is 0 (no rows) or [d0, vol[], eng[], aux[]] where the arrays run
                 from day d0 to the canvas's last row day and null means "no source row that day"
    h, hx        hourly push sample per campaign: h[str(index in c)] for canvases in c, hx for
                 the rest; each is a list of [bucket, shown, clicks] with bucket = weekday*6 +
                 hour//4 (0..41) or 100 + hour (100..123)
    p            promo codes [code, d0, redemptions[], usage[], [[cityIdx, redemptions], ...]]
    i            in-app plans [plan_name, campaign_name, [[resIdx, show_pv, show_uv, click_pv], ...],
                 d0, show[], click[], uvShow, uvClick, [[cityIdx, show_pv], ...]]
    r, ic        in-app totals per resource (resIdx -1 = unlabelled 'null') and per city

DATA (whole-extract summary the default dashboard views read)
    range, raw, serving, comms, inapp, promo, pushLeader, hourHeat, trends, dailyFull

Ordering rules matter for byte identity with the published dashboard; each one
is noted where it is applied. Non-data knobs and demo constants live in
build_config.json and are explained in data/README.md.
"""
from __future__ import annotations

import collections
import csv
import datetime as dt
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG_PATH = HERE / "build_config.json"

EXPORT_FILES = {
    "email": "pope_communications_export.csv",
    "push": "pope_push_export.csv",
    "sms": "pope_sms_export.csv",
    "inapp": "inapp_ads_promozone_export.csv",
    "promo": "promocode_redemptions_export.csv",
}
HOURLY_FILE = "pope_push_hourly_export.csv"
LOOKUP_FILE = "canvas_lookup.csv"
CITIES_FILE = "canvasid_cities.csv"

DATE_COL = {"email": "date(天)", "push": "date(天)", "sms": "date(天)", "inapp": "pt", "promo": "date"}
# per comms channel: (delivered/volume, engagement, clicks). sms_request_cnt is not used.
COMMS_COLS = {
    "push": ("ipush_opush_arrive_cnt", "ipush_opush_show_cnt", "ipush_opush_click_cnt"),
    "email": ("mail_arriver_cnt", "mail_open_cnt", "mail_click_cnt"),
    "sms": ("sms_arriver_cnt", "sms_arrive_contains_link_cnt", "sms_link_click_cnt"),
}
INAPP_COLS = ("show_pv", "show_uv", "click_pv", "click_uv")
DOW = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MON = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

# trends / dailyFull per channel: (bar volume column, rate numerator, rate denominator, barLabel, rateLabel)
TREND_SPEC = {
    "email": ("mail_arriver_cnt", "mail_open_cnt", "mail_arriver_cnt", "Delivered", "Open rate"),
    "push": ("ipush_opush_show_cnt", "ipush_opush_click_cnt", "ipush_opush_show_cnt", "Shown", "CTR"),
    "sms": ("sms_arrive_contains_link_cnt", "sms_link_click_cnt", "sms_arrive_contains_link_cnt", "Delivered", "Link CTR"),
    "inapp": ("show_pv", "click_pv", "show_pv", "Impressions", "CTR"),
    "promo": ("redemption_count", "usage_count", "redemption_count", "Redemptions", "Usage rate"),
}


# ----------------------------------------------------------------------------- config and I/O
def load_config(path: Path | None = None) -> dict:
    """Read build_config.json (keys starting with '_' are notes and are dropped)."""
    with open(path or CONFIG_PATH, encoding="utf-8") as fp:
        raw = json.load(fp)
    return {k: v for k, v in raw.items() if not k.startswith("_")}


def _resolve_config(config: dict | None) -> dict:
    cfg = load_config()
    cfg.update({k: v for k, v in (config or {}).items() if not k.startswith("_")})
    aliases = cfg.get("push_aliases")
    if aliases is None:
        name = cfg.get("push_aliases_file")
        p = Path(name) if name else None
        if p is not None and not p.is_absolute():
            p = HERE / p
        aliases = {}
        if p is not None and p.is_file():
            with open(p, encoding="utf-8") as fp:
                aliases = {k: v for k, v in json.load(fp).items() if not k.startswith("_")}
    cfg["push_aliases"] = aliases
    return cfg


def _read_csv(path: Path) -> list[dict]:
    """All rows of a CSV as dicts; [] when the file does not exist."""
    if not path.is_file():
        return []
    with open(path, encoding="utf-8-sig", newline="") as fp:
        return list(csv.DictReader(fp))


def _int(value) -> int:
    """A count cell as int: '' -> 0, thousands separators ('1,200') allowed, '12.0' -> 12."""
    s = str(value if value is not None else "").strip().replace(",", "")
    if not s:
        return 0
    try:
        return int(s)
    except ValueError:
        return int(float(s))


def _day(value) -> str:
    """'YYYY-MM-DD 00:00:00' (or 'YYYY-MM-DD') -> 'YYYY-MM-DD'."""
    return str(value).strip()[:10]


def _pct(num, den, dp: int) -> float:
    """num/den as a percentage rounded to dp places (Python round); 0.0 when den is 0."""
    return round(num / den * 100, dp) if den else 0.0


def _weekday(iso: str) -> str:
    return DOW[dt.date.fromisoformat(iso).weekday()]


def _fmt_day(d: dt.date) -> str:  # "1 Jul"
    return f"{d.day} {MON[d.month - 1]}"


def _series(by_day: dict) -> tuple[int, list]:
    """{dayIdx: value} -> (d0, [value or None for d0..last]); None = no source row that day."""
    lo, hi = min(by_day), max(by_day)
    return lo, [by_day.get(d) for d in range(lo, hi + 1)]


# ----------------------------------------------------------------------------- sources
class _Sources:
    """Everything read from disk, plus the date window and the city index."""

    def __init__(self, exports_dir: Path, ref_dir: Path, cfg: dict):
        self.cfg = cfg
        self.rows = {ch: _read_csv(exports_dir / f) for ch, f in EXPORT_FILES.items()}
        self.hourly = _read_csv(exports_dir / HOURLY_FILE)
        self.lookup = {r["canvas_id"].strip(): r.get("canvas_name") or ""
                       for r in _read_csv(ref_dir / LOOKUP_FILE)}
        # public display names for canvases whose source name identifies a person
        for cid, name in cfg.get("canvas_name_overrides", {}).items():
            if cid in self.lookup:
                self.lookup[cid] = name
        self.canvas_cities = collections.defaultdict(set)  # raw city names per canvas
        for r in _read_csv(ref_dir / CITIES_FILE):
            self.canvas_cities[r["canvas_id"].strip()].add(r["city_name"])

        days = [_day(r[DATE_COL[ch]]) for ch, rows in self.rows.items() for r in rows]
        if not days:
            raise ValueError(f"no dated rows in any export under {exports_dir}")
        self.d0 = dt.date.fromisoformat(min(days))
        self.d1 = dt.date.fromisoformat(max(days))
        self.ndays = (self.d1 - self.d0).days + 1
        self.dates = [(self.d0 + dt.timedelta(i)).isoformat() for i in range(self.ndays)]

        self.alias = cfg["city_aliases"]
        self.nz = set(cfg["nz_cities"])
        self.null_res = cfg["null_resource_name"]
        # cities: canvas-mapped cities A-Z (the comms mask bits), then the fixed tail
        # (promo/in-app markets), then any other in-app/promo city A-Z (none in the extract).
        names = sorted({self.city(c) for s in self.canvas_cities.values() for c in s})
        for extra in cfg["cities_tail"]:
            if extra not in names:
                names.append(extra)
        others = {self.city(r["city_name"]) for ch in ("inapp", "promo") for r in self.rows[ch]}
        names += sorted(others - set(names))
        self.cities = names
        self.city_idx = {c: i for i, c in enumerate(names)}

    def city(self, raw_name: str) -> str:
        return self.alias.get(raw_name, raw_name)

    def day_idx(self, value) -> int:
        return (dt.date.fromisoformat(_day(value)) - self.d0).days

    def is_au_canvas(self, cid: str) -> bool:
        """Mapped to at least one city and to no NZ city (canvasid_cities is AU-only in practice)."""
        s = self.canvas_cities.get(cid)
        return bool(s) and not (s & self.nz)


# ----------------------------------------------------------------------------- CAMPAIGN_DB
def _comms_entities(S: _Sources) -> list:
    daily = {}                                    # channel -> canvas -> dayIdx -> [vol, eng, aux]
    start_end = {}                                # canvas -> [min start, max end] as YYYYMMDD
    first_seen = {}                               # canvas -> first appearance (email, push, sms order)
    for ch in ("email", "push", "sms"):
        cols = COMMS_COLS[ch]
        per = collections.defaultdict(dict)
        for r in S.rows[ch]:
            cid = r["canvas_id"].strip()
            first_seen.setdefault(cid, len(first_seen))
            v = per[cid].setdefault(S.day_idx(r[DATE_COL[ch]]), [0, 0, 0])
            for k, col in enumerate(cols):
                v[k] += _int(r[col])
            s = _day(r.get("start date") or "").replace("-", "")
            e = _day(r.get("end date") or "").replace("-", "")
            x = start_end.setdefault(cid, [None, None])
            if s and (x[0] is None or s < x[0]):
                x[0] = s
            if e and (x[1] is None or e > x[1]):
                x[1] = e
        daily[ch] = per

    def pack(by_day):
        if not by_day:
            return 0
        d0, n = min(by_day), max(by_day) - min(by_day) + 1
        arrs = [[None] * n for _ in range(3)]
        for d, v in by_day.items():
            for k in range(3):
                arrs[k][d - d0] = v[k]
        return [d0] + arrs

    def total(cid):  # delivered across channels: push arrive + email delivered + sms arrive
        return sum(v[0] for ch in daily for v in daily[ch].get(cid, {}).values())

    def all_days(cid):
        return sorted(d for ch in daily for d in daily[ch].get(cid, {}))

    # Order: total delivered desc. Ties: int(canvas_id) % modulus asc, which is the iteration
    # order of the Python int set the 2026 builder sorted (a table of 4096 slots for ~1.3k ids);
    # then the id itself, so the order never depends on hashing.
    mod = S.cfg.get("c_tiebreak_modulus")

    def tie(cid):
        n = int(cid) if cid.isdigit() else None
        return (n % mod if (n is not None and mod) else (n if n is not None else -1), len(cid), cid)

    ids = sorted(first_seen, key=lambda cid: (-total(cid), tie(cid)))
    out = []
    for cid in ids:
        mask = 0
        for raw_city in S.canvas_cities.get(cid, ()):
            mask |= 1 << S.city_idx[S.city(raw_city)]
        start, end = start_end[cid]
        days = all_days(cid)
        start = start or (S.d0 + dt.timedelta(days[0])).strftime("%Y%m%d")
        end = end or (S.d0 + dt.timedelta(days[-1])).strftime("%Y%m%d")
        out.append([cid, S.lookup.get(cid) or "", start, end, mask,
                    pack(daily["push"].get(cid, {})), pack(daily["email"].get(cid, {})),
                    pack(daily["sms"].get(cid, {}))])
    return out


def _hourly_buckets(S: _Sources) -> dict:
    """campaign_id -> {bucket: [shown, clicks]} in order of first appearance in the file."""
    agg = {}
    for r in S.hourly:
        rh = str(r["request_hour"]).strip()      # 'YYYY-MM-DD HH'
        d, hour = dt.date.fromisoformat(rh[:10]), int(rh[11:13])
        b = agg.setdefault(r["campaign_id"].strip(), {})
        for k in (d.weekday() * 6 + hour // 4, 100 + hour):
            v = b.setdefault(k, [0, 0])
            v[0] += _int(r["is_show"])
            v[1] += _int(r["is_click"])
    return agg


def _hourly(S: _Sources, comms: list) -> tuple[dict, list]:
    index = {a[0]: i for i, a in enumerate(comms)}
    h, hx = {}, []
    for camp, b in _hourly_buckets(S).items():
        triples = [[k, v[0], v[1]] for k, v in sorted(b.items())]
        if camp in index:
            h[str(index[camp])] = triples          # key order = first appearance in the file
        else:
            hx.append(triples)
    return h, hx


def _add(d: dict, k, v: int) -> None:
    d[k] = d.get(k, 0) + v


def _inapp_promo(S: _Sources) -> dict:
    inapp, promo = S.rows["inapp"], S.rows["promo"]
    # res: labelled resource names by total show_pv desc (stable: ties keep first appearance)
    tot = {}
    for r in inapp:
        if r["resource_name"] != S.null_res:
            _add(tot, r["resource_name"], _int(r["show_pv"]))
    res = sorted(tot, key=lambda k: -tot[k])
    res_idx = {name: i for i, name in enumerate(res)}

    plans = {}                                     # (plan_name, campaign_name) -> accumulators
    per_res = collections.defaultdict(lambda: {"show": {}, "click": {}, "city": collections.Counter()})
    per_city = collections.defaultdict(lambda: {"show": {}, "click": {}})
    for r in inapp:
        o = plans.setdefault((r["plan_name"], r["campaign_name"]),
                             {"show": {}, "click": {}, "res": {}, "uv": [0, 0], "city": collections.Counter()})
        d = S.day_idx(r["pt"])
        sp, su, cp, cu = (_int(r[c]) for c in INAPP_COLS)
        ri = -1 if r["resource_name"] == S.null_res else res_idx[r["resource_name"]]
        ci = S.city_idx[S.city(r["city_name"])]
        _add(o["show"], d, sp)
        _add(o["click"], d, cp)
        x = o["res"].setdefault(ri, [0, 0, 0])
        x[0] += sp
        x[1] += su
        x[2] += cp
        o["uv"][0] += su
        o["uv"][1] += cu
        o["city"][ci] += sp
        g = per_res[ri]
        _add(g["show"], d, sp)
        _add(g["click"], d, cp)
        g["city"][ci] += sp
        c = per_city[ci]
        _add(c["show"], d, sp)
        _add(c["click"], d, cp)

    i_list = []
    for (plan, camp), o in plans.items():
        d0, show = _series(o["show"])
        _, click = _series(o["click"])
        i_list.append([plan, camp, [[ri] + v for ri, v in o["res"].items()],  # res in first-appearance order
                       d0, show, click, o["uv"][0], o["uv"][1], sorted([k, v] for k, v in o["city"].items())])
    i_list.sort(key=lambda e: -sum(v for v in e[4] if v is not None))     # stable: ties keep file order

    r_list = []
    for ri in sorted(per_res):
        g = per_res[ri]
        d0, show = _series(g["show"])
        _, click = _series(g["click"])
        r_list.append([ri, d0, show, click, sorted([k, v] for k, v in g["city"].items())])
    ic_list = []
    for ci in sorted(per_city):
        c = per_city[ci]
        d0, show = _series(c["show"])
        _, click = _series(c["click"])
        ic_list.append([ci, d0, show, click])

    codes = {}
    for r in promo:
        o = codes.setdefault(r["promocode"], {"red": {}, "use": {}, "city": collections.Counter()})
        d = S.day_idx(r["date"])
        rc, uc = _int(r["redemption_count"]), _int(r["usage_count"])
        _add(o["red"], d, rc)
        _add(o["use"], d, uc)
        o["city"][S.city_idx[S.city(r["city_name"])]] += rc
    p_list = []
    for code, o in codes.items():
        d0, red = _series(o["red"])
        _, use = _series(o["use"])
        p_list.append([code, d0, red, use, sorted([k, v] for k, v in o["city"].items())])
    p_list.sort(key=lambda e: -sum(v for v in e[2] if v is not None))     # stable: ties keep file order
    return {"res": res, "p": p_list, "i": i_list, "r": r_list, "ic": ic_list}


def build_campaign_db(S: _Sources) -> dict:
    comms = _comms_entities(S)
    h, hx = _hourly(S, comms)
    ip = _inapp_promo(S)
    return {"day0": S.d0.isoformat(), "ndays": S.ndays, "cities": S.cities, "res": ip["res"],
            "c": comms, "h": h, "hx": hx, "p": ip["p"], "i": ip["i"], "r": ip["r"], "ic": ip["ic"]}


# ----------------------------------------------------------------------------- DATA
def _reporting_long_rows(S: _Sources) -> int:
    """Row count of the long-form file the pipeline transform writes (same grouping rules).

    Groups are (campaign, market, channel, ISO week). Each comms group gives 3 rows plus one
    per non-zero delivered / opens; each placement group 2 plus one if impressions are
    non-zero; each promo group 2. Then the "(pending source)" placeholder rows.
    """
    def week(value):
        y, w, _ = dt.date.fromisoformat(_day(value)).isocalendar()
        return f"{y}-W{w:02d}"

    def market(cid):
        s = S.canvas_cities.get(cid)
        return "ANZ" if not s else (next(iter(s)) if len(s) == 1 else "ANZ (multi)")

    def placement(resource):
        low = str(resource).lower()
        for key, val in (("homepage promotion zone", "promo_zone"), ("ride app pop-up", "popup"),
                         ("passenger ride wholetrip xpanel", "in_trip"), ("welfare", "welfare")):
            if key in low:
                return val
        return "in_app_other"

    n = 0
    groups = collections.defaultdict(lambda: [0, 0])
    for ch in ("email", "push", "sms"):
        a, b, _ = COMMS_COLS[ch]
        for r in S.rows[ch]:
            cid = r["canvas_id"].strip()
            k = (S.lookup.get(cid) or f"canvas_{cid}", market(cid), ch, week(r[DATE_COL[ch]]))
            groups[k][0] += _int(r[a])
            groups[k][1] += _int(r[b])
    n += sum(3 + (v[0] != 0) + (v[1] != 0) for v in groups.values())
    shows = collections.defaultdict(int)
    for r in S.rows["inapp"]:
        shows[(r["campaign_name"] or "in_app", r["city_name"] or "ANZ",
               placement(r["resource_name"]), week(r["pt"]))] += _int(r["show_pv"])
    n += sum(2 + (v != 0) for v in shows.values())
    n += 2 * len({(r["promocode"] or "promo", r["city_name"] or "ANZ", week(r["date"]))
                  for r in S.rows["promo"]})
    return n + S.cfg["pending_source_rows"]


def _exact_duplicate_rows(S: _Sources) -> int:
    seen = 0
    for rows in S.rows.values():
        c = collections.Counter(tuple(r.values()) for r in rows)
        seen += sum(v - 1 for v in c.values() if v > 1)
    return seen


def _daily(S: _Sources) -> dict:
    """channel -> 'YYYY-MM-DD' -> Counter of the summed numeric columns."""
    day = {ch: collections.defaultdict(collections.Counter) for ch in EXPORT_FILES}
    cols = {"email": COMMS_COLS["email"], "push": COMMS_COLS["push"], "sms": COMMS_COLS["sms"],
            "inapp": INAPP_COLS, "promo": ("redemption_count", "usage_count")}
    for ch, rows in S.rows.items():
        for r in rows:
            c = day[ch][_day(r[DATE_COL[ch]])]
            for col in cols[ch]:
                c[col] += _int(r[col])
    return day


def _comms_summary(S: _Sources) -> dict:
    out = {}
    for ch in ("email", "push", "sms"):
        a, b, k = COMMS_COLS[ch]
        rows = S.rows[ch]
        A = sum(_int(r[a]) for r in rows)
        B = sum(_int(r[b]) for r in rows)
        C = sum(_int(r[k]) for r in rows)
        au_rows = [r for r in rows if S.is_au_canvas(r["canvas_id"].strip())]
        au = {"delivered": sum(_int(r[a]) for r in au_rows), "clicks": sum(_int(r[k]) for r in au_rows)}
        dow = dict.fromkeys(DOW, 0)
        for r in rows:
            dow[_weekday(_day(r[DATE_COL[ch]]))] += _int(r[a])
        if ch == "email":
            out[ch] = {"delivered": A, "opened": B, "openRate": _pct(B, A, 2), "clicks": C,
                       "ctrDel": _pct(C, A, 2), "au": au, "dow": dow}
        elif ch == "push":
            out[ch] = {"delivered": A, "shown": B, "showRate": _pct(B, A, 2), "clicks": C,
                       "ctr": _pct(C, B, 2), "au": au, "dow": dow}
        else:
            out[ch] = {"delivered": A, "containsLink": B, "linkClicks": C, "clicks": C,
                       "linkCtr": _pct(C, B, 2), "au": au, "dow": dow}
    return out


def _inapp_summary(S: _Sources) -> dict:
    rows, cfg = S.rows["inapp"], S.cfg
    tot = {c: sum(_int(r[c]) for r in rows) for c in INAPP_COLS}
    show, click = tot["show_pv"], tot["click_pv"]
    nores = sum(_int(r["show_pv"]) for r in rows if r["resource_name"] == S.null_res)
    nz = sum(_int(r["show_pv"]) for r in rows if r["city_name"] in S.nz)
    dow = dict.fromkeys(DOW, 0)
    res = {}
    city = {}
    for r in rows:
        dow[_weekday(_day(r["pt"]))] += _int(r["show_pv"])
        _add(city, r["city_name"], _int(r["show_pv"]))
        if r["resource_name"] != S.null_res:
            x = res.setdefault(r["resource_name"], [0, 0, 0])
            x[0] += _int(r["show_pv"])
            x[1] += _int(r["show_uv"])
            x[2] += _int(r["click_pv"])
    by_res = sorted(([k, v[0], v[1], v[2], _pct(v[2], v[0], 2)] for k, v in res.items()), key=lambda x: -x[1])
    # byCity: the top-N AU cities plus every NZ city, by impressions desc (a curated view:
    # the smaller AU cities are left out on purpose; the tag-scoped views show all cities).
    au_top = sorted(((c, v) for c, v in city.items() if c not in S.nz), key=lambda x: -x[1])
    au_top = au_top[:cfg["inapp_by_city_top_au"]]
    nz_cities = [(c, v) for c, v in city.items() if c in S.nz]
    rename = {**S.alias, **cfg["city_display_names"]}
    by_city = [[rename.get(c, c), v] for c, v in sorted(au_top + nz_cities, key=lambda x: -x[1])]
    return {"show_pv": show, "show_uv": tot["show_uv"], "click_pv": click, "click_uv": tot["click_uv"],
            "ctr": _pct(click, show, 2), "noResPv": nores, "noResPct": _pct(nores, show, 1),
            "au": {"show_pv": show - nz}, "nz": {"show_pv": nz}, "dow": dow,
            "byResource": by_res, "byCity": by_city}


def _promo_summary(S: _Sources) -> dict:
    rows, cfg = S.rows["promo"], S.cfg
    red = sum(_int(r["redemption_count"]) for r in rows)
    use = sum(_int(r["usage_count"]) for r in rows)
    city, dow, code = {}, dict.fromkeys(DOW, 0), {}
    for r in rows:
        rc, uc = _int(r["redemption_count"]), _int(r["usage_count"])
        _add(city, r["city_name"], rc)
        dow[_weekday(_day(r["date"]))] += rc
        x = code.setdefault(r["promocode"], [0, 0])
        x[0] += rc
        x[1] += uc
    rename = {**S.alias, **cfg["city_display_names"]}
    ranked = sorted(code.items(), key=lambda kv: -kv[1][0])            # stable: ties keep file order
    return {
        "redemptions": red, "usage": use, "usageRate": _pct(use, red, 1), "distinctCodes": len(code),
        "byCity": [[rename.get(c, c), v] for c, v in sorted(city.items(), key=lambda x: -x[1])],
        "byDow": dow,
        "topCodes": [[k, v[0], v[1], _pct(v[1], v[0], 1)] for k, v in ranked[:cfg["promo_top_codes"]]],
        "anomalies": sorted(([k, v[0], v[1], _pct(v[1], v[0], 1)] for k, v in code.items() if v[1] > v[0]),
                            key=lambda x: -x[3]),
    }


def _push_leader(S: _Sources) -> list:
    """Top push canvases by impressions shown, one row per distinct canvas name.

    [displayName, shown, ctr, 'star' | 'under'], with 'star' when ctr >= the threshold.
    Display names go through the alias map (push_aliases.json); names without an alias
    are shown as they are in canvas_lookup.
    """
    cfg = S.cfg
    per = {}
    for r in S.rows["push"]:
        x = per.setdefault(r["canvas_id"].strip(), [0, 0])
        x[0] += _int(r["ipush_opush_show_cnt"])
        x[1] += _int(r["ipush_opush_click_cnt"])
    seen, out = set(), []
    for cid, (shown, clicks) in sorted(per.items(), key=lambda kv: -kv[1][0]):
        name = S.lookup.get(cid) or f"canvas_{cid}"
        if name in seen:            # a second canvas re-using a listed name is skipped
            continue
        seen.add(name)
        ctr = _pct(clicks, shown, 2)
        out.append([cfg["push_aliases"].get(name, name), shown, ctr,
                    "star" if ctr >= cfg["push_ctr_star_threshold"] else "under"])
        if len(out) == cfg["push_leader_size"]:
            break
    return out


def _hour_heat(S: _Sources) -> list:
    """Push CTR % (1 dp, show-weighted) by weekday x 4-hour block from the hourly sample."""
    cell = collections.defaultdict(lambda: [0, 0])
    for r in S.hourly:
        rh = str(r["request_hour"]).strip()
        x = cell[(_weekday(rh[:10]), int(rh[11:13]) // 4)]
        x[0] += _int(r["is_show"])
        x[1] += _int(r["is_click"])
    return [[d, [_pct(cell[(d, b)][1], cell[(d, b)][0], 1) for b in range(6)]] for d in DOW]


def _trends(S: _Sources, day: dict) -> dict:
    cfg = S.cfg
    weeks = cfg["trend_weeks"]
    last_monday = S.d1 - dt.timedelta(S.d1.weekday())
    w0 = last_monday - dt.timedelta(7 * (weeks - 1))
    months = sorted({d[:7] for d in S.dates})

    def week_of(iso):
        i = (dt.date.fromisoformat(iso) - w0).days // 7
        return i if 0 <= i < weeks else None

    def bucket(ch, key_of, keys, vol, num, den):
        acc = collections.defaultdict(collections.Counter)
        for iso, c in day[ch].items():
            k = key_of(iso)
            if k is not None:
                acc[k].update(c)
        return {"bar": [acc[k][vol] for k in keys], "rate": [_pct(acc[k][num], acc[k][den], 2) for k in keys]}

    out = {"wLabels": [_fmt_day(w0 + dt.timedelta(7 * i)) for i in range(weeks)],
           "mLabels": [f"{MON[int(m[5:]) - 1]} '{m[2:4]}" for m in months]}
    for ch, (vol, num, den, bar_label, rate_label) in TREND_SPEC.items():
        # The weekly sms bar uses delivered (sms_arriver_cnt) while the monthly bar and the
        # daily series use the contains-link count, as in the published dashboard.
        wvol = "sms_arriver_cnt" if (ch == "sms" and cfg["sms_week_bar_basis"] == "delivered") else vol
        out[ch] = {"w": bucket(ch, week_of, list(range(weeks)), wvol, num, den),
                   "m": bucket(ch, lambda s: s[:7], months, vol, num, den),
                   "barLabel": bar_label, "rateLabel": rate_label, "color": f"var(--{ch})"}
    out["dLabels"] = [_fmt_day(dt.date.fromisoformat(d)) for d in S.dates]
    out["dDates"] = list(S.dates)
    return out


def _daily_full(S: _Sources, day: dict) -> dict:
    """409-day (whole window) series; null = the channel has no source row that day."""
    null_zero_den = set(S.cfg["daily_ctr_null_when_zero_den"])
    out = {"conversions": [day["promo"][d]["redemption_count"] if d in day["promo"] else 0 for d in S.dates]}
    for ch in ("email", "push", "sms", "inapp"):
        vol, num, den = TREND_SPEC[ch][:3]
        v, c = [], []
        for d in S.dates:
            x = day[ch].get(d)
            if x is None:
                v.append(None)
                c.append(None)
                continue
            v.append(x[vol])
            if x[den]:
                c.append(round(x[num] / x[den] * 100, 4))
            else:
                c.append(None if ch in null_zero_den else 0.0)
        out[ch] = {"vol": v, "ctr": c}
    return out


def build_data_summary(S: _Sources) -> dict:
    cfg = S.cfg
    d0, d1 = S.d0, S.d1
    raw = {ch: len(S.rows[ch]) for ch in ("email", "push", "sms", "inapp", "promo")}
    raw["total"] = sum(raw.values())
    dup = cfg.get("serving_dup_demo_constant")
    day = _daily(S)
    return {
        "range": f"{d0.day} {MON[d0.month - 1]} {d0.year} \u2013 {d1.day} {MON[d1.month - 1]} {d1.year}",
        "raw": raw,
        "serving": {
            "comms_events": raw["email"] + raw["push"] + raw["sms"],
            "placement_events": raw["inapp"],
            "redemption_events": raw["promo"],
            "reporting_long": _reporting_long_rows(S),
            "dup": _exact_duplicate_rows(S) if dup is None else dup,
        },
        "comms": _comms_summary(S),
        "inapp": _inapp_summary(S),
        "promo": _promo_summary(S),
        "pushLeader": _push_leader(S),
        "hourHeat": _hour_heat(S),
        "trends": _trends(S, day),
        "dailyFull": _daily_full(S, day),
    }


# ----------------------------------------------------------------------------- public API
def build(exports_dir: Path, ref_dir: Path, config: dict | None = None) -> dict:
    """Build {"CAMPAIGN_DB": ..., "DATA": ...} from the export and reference CSVs.

    ``config`` overrides keys of build_config.json (pass None for the defaults).
    """
    S = _Sources(Path(exports_dir), Path(ref_dir), _resolve_config(config))
    return {"CAMPAIGN_DB": build_campaign_db(S), "DATA": build_data_summary(S)}


def _dump(value, depth: int, out: list, indent: str = "  ") -> None:
    """Stable, diff-friendly JSON: objects are expanded to depth 2 and lists of records to
    one record per line; everything deeper is compact."""
    compact = lambda v: json.dumps(v, ensure_ascii=False, separators=(",", ":"))
    pad, inner = indent * depth, indent * (depth + 1)
    if isinstance(value, dict) and value and depth < 3:
        out.append("{\n")
        for n, (k, v) in enumerate(value.items()):
            out.append(f"{inner}{json.dumps(k, ensure_ascii=False)}: ")
            _dump(v, depth + 1, out, indent)
            out.append(",\n" if n < len(value) - 1 else "\n")
        out.append(pad + "}")
    elif (isinstance(value, list) and value and depth < 3
          and all(isinstance(x, (list, dict)) for x in value)):
        out.append("[\n")
        for n, v in enumerate(value):
            out.append(inner + compact(v) + (",\n" if n < len(value) - 1 else "\n"))
        out.append(pad + "]")
    else:
        out.append(compact(value))


def dumps(obj: dict) -> str:
    out: list = []
    _dump(obj, 0, out)
    return "".join(out) + "\n"


def write(obj: dict, path: Path) -> None:
    """Write the build result as UTF-8 JSON with stable formatting and a trailing newline."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fp:
        fp.write(dumps(obj))


def load(path: Path) -> dict:
    with open(path, encoding="utf-8") as fp:
        return json.load(fp)


def main(argv=None) -> int:  # ``python3 -m oneview.build_data --exports DIR --ref DIR --out FILE``
    import argparse

    ap = argparse.ArgumentParser(description="Build oneview_data.json from export CSVs.")
    ap.add_argument("--exports", type=Path, required=True)
    ap.add_argument("--ref", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    obj = build(a.exports, a.ref)
    write(obj, a.out)
    db = obj["CAMPAIGN_DB"]
    print(f"wrote {a.out}: {db['ndays']} days, {len(db['c'])} canvases, {len(db['p'])} codes, {len(db['i'])} plans")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

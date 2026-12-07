#!/usr/bin/env python3
"""
candle_probe.py -- DP-V28's read-only probe of Schwab's candles and quotes
under 23/5 trading. Claude Equity Bot - advisory-only - no orders (DP-T1).

WHY THIS EXISTS (2026-12-06, F-27)
----------------------------------
From Sunday 2026-12-06, 21:00 ET (20:00 CT), Nasdaq, NYSE Arca, Cboe EDGX,
MEMX and 24X trade 23/5. The overnight session (21:00-04:00 ET) belongs to the
NEXT trading day, and its trades reach the consolidated feeds; they do not
count toward a session's official high, low or close. What Schwab's own
endpoints do with them is not known [?]. Every price the bot keeps comes from
those endpoints, so four questions are read from Schwab's responses directly:

  Q1 DATING    Are overnight prints in the daily candles, and dated by the
               calendar or by the trade date?
                 * a candle on a weekend or holiday  -> CALENDAR-DATED (FINDING;
                   evening AND next-morning closes are then both suspect)
                 * a candle dated after today's ET date -> TRADE-DATED
                 * neither -> not visible yet (Monday 09:30 CT and Monday after
                   20:00 CT are the two decisive times)
  Q2 FLAG      Does need_extended_hours_data change a COMPLETED session's
               daily close or volume? The bot passes nothing (Schwab's
               default). A default that differs from False on a completed
               session means the bot's closes carry extended-hours prints
               (F-19's suspected mechanism) -- FINDING.
  Q3 OFFICIAL  For --date, does each variant's close equal the official close
               Rob supplies (--official NVDA=150.57,...)? Tolerance 0.0051,
               Check F's. A mismatch is a FINDING: Check F compares Schwab with
               Schwab and cannot see it.
  Q4 VOLUME    What does the quote's totalVolume count? Compared with the sum
               of 1-minute volumes: the regular session (09:30-16:00 ET of the
               trade date) and every minute since 20:00 ET the evening before.
               It decides 4b-7's volume basis (F-26 amendment, DP-V28). Also
               reports whether any minute exists before 04:00 ET (overnight
               minutes in Schwab's history).
  Q5 QUOTE     The session fields of the raw quote, as Schwab sends them.

WHAT IT TOUCHES
---------------
  Reads: Schwab (daily candles x3 variants, 1-minute candles x2, one quote
  call), through schwab_client.get_client() -- the bot's own auth path.
  About 26 calls for the default five names.
  Writes: candle_probe_<date>_<HHMM>.md and .json in the repo root (or
  --out-dir), never the master, never a log. --no-write prints only.
  Exit 0 = no FINDING. 1 = at least one FINDING. 2 = usage, or no data at all.

USAGE
-----
  python candle_probe.py                         # NVDA QQQ SPY AAPL MSFT
  python candle_probe.py --tickers NVDA,SPY
  python candle_probe.py --date 2026-12-07 --official NVDA=151.20,QQQ=612.30,SPY=681.10
  python candle_probe.py --selftest              # offline fixtures; no network, no files

Advisory-only - no orders - not financial advice.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import trading_calendar as TC                                    # noqa: E402

try:
    from zoneinfo import ZoneInfo
    ET = ZoneInfo("America/New_York")
except Exception:                                                # pragma: no cover
    print("ERROR: no zone database - pip install tzdata", file=sys.stderr)
    sys.exit(2)

DEFAULT_TICKERS = ("NVDA", "QQQ", "SPY", "AAPL", "MSFT")
VARIANTS = (("default", None), ("False", False), ("True", True))
CLOSE_TOL = 0.0051          # Check F's tolerance: a 2dp print against a full-precision close
VOL_TOL = 0.02              # a volume basis "matches" within 2%
SHOW_LAST = 5
INSTR = "candle_probe (DP-V28)"


# --------------------------------------------------------------------- time
def trade_date_of(now_et: dt.datetime) -> dt.date:
    """The trade date a print at `now_et` belongs to under 23/5: from 20:00 ET
    a print belongs to the next session; a weekend or holiday rolls forward."""
    d = now_et.date()
    if (now_et.hour, now_et.minute) >= (20, 0):
        return TC.next_session(d)
    return d if TC.is_trading_day(d) else TC.next_session(d)


def at_et(day: dt.date, h: int, m: int) -> dt.datetime:
    return dt.datetime(day.year, day.month, day.day, h, m, tzinfo=ET)


def stamp(now_et: dt.datetime) -> str:
    return "%s ET / %s CT" % (now_et.strftime("%Y-%m-%d %H:%M"),
                              (now_et - dt.timedelta(hours=1)).strftime("%H:%M"))


# ------------------------------------------------------------------ parsing
def daily_from_json(js) -> dict:
    """{date: {"close", "volume"}} -- dated in UTC, the project's one rule."""
    out = {}
    for c in (js or {}).get("candles", []) or []:
        ts, close = c.get("datetime"), c.get("close")
        if ts is None or close is None:
            continue
        d = dt.datetime.fromtimestamp(ts / 1000, tz=dt.timezone.utc).date()
        out[d] = {"close": float(close), "volume": c.get("volume")}
    return out


def minutes_from_json(js) -> list:
    """[(aware ET datetime, volume)] from 1-minute candles."""
    out = []
    for c in (js or {}).get("candles", []) or []:
        ts = c.get("datetime")
        if ts is None:
            continue
        out.append((dt.datetime.fromtimestamp(ts / 1000, tz=dt.timezone.utc).astimezone(ET),
                    c.get("volume") or 0))
    return out


# ---------------------------------------------------------------- questions
def q1_dating(daily: dict, today_et: dt.date) -> dict:
    off = sorted(d for d in daily if not TC.is_trading_day(d))
    ahead = sorted(d for d in daily if d > today_et)
    if off:
        verdict = "CALENDAR-DATED"
    elif ahead:
        verdict = "TRADE-DATED"
    else:
        verdict = "NOT VISIBLE"
    return {"verdict": verdict, "non_session": [str(d) for d in off],
            "ahead_of_today": [str(d) for d in ahead]}


def q2_flag(variants: dict, completed_through: dt.date) -> dict:
    """Compare the three variants on every date any of them has, through the
    last completed session. Rows for the last SHOW_LAST dates are kept."""
    dates = sorted({d for v in variants.values() for d in v if d <= completed_through})
    rows, differs = [], []
    for d in dates:
        r = {"date": str(d)}
        for name, _ in VARIANTS:
            c = (variants.get(name) or {}).get(d) or {}
            r["close_" + name], r["vol_" + name] = c.get("close"), c.get("volume")
        a, b = r["close_default"], r["close_False"]
        if a is not None and b is not None and abs(a - b) > CLOSE_TOL:
            differs.append(str(d))
        rows.append(r)
    return {"rows": rows[-SHOW_LAST:], "default_vs_False_close_differs_on": differs,
            "verdict": ("DEFAULT CARRIES EXTENDED PRINTS" if differs else "IDENTICAL ON COMPLETED SESSIONS")}


def q3_official(variants: dict, on: dt.date, official: float) -> dict:
    out = {"date": str(on), "official": official}
    bad = []
    for name, _ in VARIANTS:
        c = (variants.get(name) or {}).get(on)
        got = c["close"] if c else None
        out["close_" + name] = got
        if got is None:
            out["status_" + name] = "NO CANDLE"
        elif abs(got - official) <= CLOSE_TOL:
            out["status_" + name] = "MATCH"
        else:
            out["status_" + name] = "MISMATCH %+.4f" % (got - official)
            bad.append(name)
    out["mismatch"] = bad
    return out


def q4_volume(total_volume, minutes_all: list, minutes_reg: list, trade_date: dt.date,
              now_et: dt.datetime) -> dict:
    reg_open, reg_close = at_et(trade_date, 9, 30), at_et(trade_date, 16, 0)
    reg_sum = sum(v for t, v in minutes_reg if reg_open <= t < reg_close)
    win_start = at_et(trade_date - dt.timedelta(days=1), 20, 0)
    all_in = [(t, v) for t, v in minutes_all if t >= win_start]
    all_sum = sum(v for _, v in all_in)
    overnight = [t for t, _ in all_in if t < at_et(trade_date, 4, 0)]
    out = {"trade_date": str(trade_date), "totalVolume": total_volume,
           "minute_sum_regular": reg_sum, "minute_sum_all_since_prior_20ET": all_sum,
           "overnight_minutes": len(overnight),
           "earliest_minute": str(min(t for t, _ in all_in)) if all_in else None}
    if now_et < reg_open:
        out["basis"] = "PRE-OPEN (no regular-session volume yet)"
    elif not total_volume:
        out["basis"] = "NO totalVolume"
    else:
        def near(a, b):
            return b > 0 and abs(a - b) / b <= VOL_TOL
        if near(total_volume, reg_sum) and not near(total_volume, all_sum):
            out["basis"] = "REGULAR SESSION ONLY"
        elif near(total_volume, all_sum) and not near(total_volume, reg_sum):
            out["basis"] = "ALL MINUTES (incl. extended/overnight)"
        elif near(total_volume, reg_sum) and near(total_volume, all_sum):
            out["basis"] = "INDISTINGUISHABLE (extended volume under 2%)"
        else:
            out["basis"] = "NEITHER (%s vs regular %s / all %s)" % (total_volume, reg_sum, all_sum)
    return out


QUOTE_FIELDS = (("quote", "lastPrice"), ("quote", "closePrice"), ("quote", "mark"),
                ("quote", "totalVolume"), ("quote", "tradeTime"), ("quote", "quoteTime"),
                ("quote", "securityStatus"), ("regular", "regularMarketLastPrice"),
                ("regular", "regularMarketTradeTime"), ("extended", "lastPrice"),
                ("extended", "totalVolume"), ("extended", "tradeTime"))


def q5_quote(block: dict) -> dict:
    out = {}
    for sub, key in QUOTE_FIELDS:
        v = ((block or {}).get(sub) or {}).get(key)
        if v is not None and key.endswith("Time") and isinstance(v, (int, float)) and v > 1e11:
            v = "%s (%s)" % (v, dt.datetime.fromtimestamp(v / 1000, tz=dt.timezone.utc)
                             .astimezone(ET).strftime("%Y-%m-%d %H:%M:%S ET"))
        out["%s.%s" % (sub, key)] = v
    out["_subblocks"] = sorted(k for k, v in (block or {}).items() if isinstance(v, dict))
    return out


# -------------------------------------------------------------------- fetch
def fetch(client, tickers, now_et, sym_fn):
    """Every Schwab call in one place. Returns (data, errors)."""
    trade_date = trade_date_of(now_et)
    win_start = at_et(trade_date - dt.timedelta(days=1), 20, 0)
    data, errors = {}, {}
    try:
        qjs = client.get_quotes([sym_fn(t) for t in tickers]).json()
    except Exception as e:                                       # noqa: BLE001
        qjs, errors["_quotes"] = {}, str(e)
    for t in tickers:
        sym = sym_fn(t)
        d = {"variants": {}, "minutes_all": [], "minutes_reg": [], "quote": qjs.get(sym) or {}}
        try:
            for name, flag in VARIANTS:
                kw = {} if flag is None else {"need_extended_hours_data": flag}
                d["variants"][name] = daily_from_json(client.get_price_history_every_day(sym, **kw).json())
            d["minutes_all"] = minutes_from_json(client.get_price_history_every_minute(
                sym, start_datetime=win_start, end_datetime=now_et, need_extended_hours_data=True).json())
            d["minutes_reg"] = minutes_from_json(client.get_price_history_every_minute(
                sym, start_datetime=win_start, end_datetime=now_et, need_extended_hours_data=False).json())
        except Exception as e:                                   # noqa: BLE001
            errors[t] = str(e)
        data[t] = d
    return data, errors


# ------------------------------------------------------------------ analyse
def analyse(data, errors, now_et, on=None, official=None):
    today_et = now_et.date()
    completed = today_et if (TC.is_trading_day(today_et) and (now_et.hour, now_et.minute) >= (16, 15)) \
        else TC.prior_session(today_et)
    trade_date = trade_date_of(now_et)
    res = {"instrument": INSTR, "run": stamp(now_et), "trade_date": str(trade_date),
           "completed_through": str(completed), "tickers": {}, "errors": errors, "findings": []}
    for t, d in data.items():
        if not any(d["variants"].values()):
            continue
        r = {"q1": {name: q1_dating(v, today_et) for name, v in d["variants"].items()},
             "q2": q2_flag(d["variants"], completed),
             "q4": q4_volume(((d["quote"] or {}).get("quote") or {}).get("totalVolume"),
                             d["minutes_all"], d["minutes_reg"], trade_date, now_et),
             "q5": q5_quote(d["quote"])}
        if official and t in official and on:
            r["q3"] = q3_official(d["variants"], on, official[t])
        for name, q in r["q1"].items():
            if q["verdict"] == "CALENDAR-DATED":
                res["findings"].append("Q1 %s [%s]: daily candle(s) on non-session day(s) %s -- Schwab "
                                       "dates overnight prints by CALENDAR day" % (t, name, ", ".join(q["non_session"][-3:])))
        if r["q2"]["default_vs_False_close_differs_on"]:
            res["findings"].append("Q2 %s: the bot's default daily close differs from "
                                   "need_extended_hours_data=False on completed session(s) %s"
                                   % (t, ", ".join(r["q2"]["default_vs_False_close_differs_on"][-3:])))
        if r.get("q3") and r["q3"]["mismatch"]:
            res["findings"].append("Q3 %s %s: close differs from the official %.4f in variant(s) %s"
                                   % (t, on, official[t], ", ".join(r["q3"]["mismatch"])))
        res["tickers"][t] = r
    if official:
        for t in sorted(set(official) - set(res["tickers"])):
            res["findings"].append("Q3 %s: an official close was supplied but no candles were read" % t)
    dating = {q["verdict"] for r in res["tickers"].values() for q in r["q1"].values()}
    res["dating_verdict"] = ("CALENDAR-DATED" if "CALENDAR-DATED" in dating else
                             "TRADE-DATED" if "TRADE-DATED" in dating else "NOT VISIBLE")
    res["verdict"] = "FINDINGS" if res["findings"] else "CLEAN"
    return res


# ------------------------------------------------------------------- render
def render_md(res) -> str:
    L = ["# candle_probe -- %s" % res["run"], "",
         "*%s. Read-only: Schwab responses only; the master is never read or written. "
         "Advisory-only - no orders - not financial advice.*" % res["instrument"], "",
         "## 0 - Verdict: %s" % res["verdict"], "",
         "- **Q1 dating:** %s" % res["dating_verdict"],
         "- Trade date of this run: %s. Completed sessions through: %s." % (res["trade_date"], res["completed_through"])]
    for f in res["findings"]:
        L.append("- **FINDING** %s" % f)
    for k, e in sorted(res["errors"].items()):
        L.append("- fetch error %s: %s" % (k, e))
    for t, r in res["tickers"].items():
        L += ["", "## %s" % t, "", "**Q1 dating:** " + "; ".join(
            "%s %s%s%s" % (n, q["verdict"],
                           (" non-session " + ",".join(q["non_session"][-3:])) if q["non_session"] else "",
                           (" ahead " + ",".join(q["ahead_of_today"])) if q["ahead_of_today"] else "")
            for n, q in r["q1"].items()), "",
              "**Q2 need_extended_hours_data:** %s" % r["q2"]["verdict"], "",
              "| date | close default | close False | close True | vol default | vol False | vol True |",
              "|---|---:|---:|---:|---:|---:|---:|"]
        for x in r["q2"]["rows"]:
            L.append("| %s | %s | %s | %s | %s | %s | %s |" % (
                x["date"], x["close_default"], x["close_False"], x["close_True"],
                x["vol_default"], x["vol_False"], x["vol_True"]))
        if r.get("q3"):
            q = r["q3"]
            L += ["", "**Q3 official close %s = %.4f:** default %s (%s); False %s (%s); True %s (%s)" % (
                q["date"], q["official"], q["close_default"], q["status_default"],
                q["close_False"], q["status_False"], q["close_True"], q["status_True"])]
        v = r["q4"]
        L += ["", "**Q4 volume basis:** %s. totalVolume %s; regular-session minutes %s; all minutes since "
              "the prior 20:00 ET %s; minutes before 04:00 ET %d (earliest %s)." % (
                  v["basis"], v["totalVolume"], v["minute_sum_regular"], v["minute_sum_all_since_prior_20ET"],
                  v["overnight_minutes"], v["earliest_minute"]),
              "", "**Q5 quote fields:** " + "; ".join("%s=%s" % (k, val) for k, val in r["q5"].items()
                                                     if not k.startswith("_")),
              "", "Sub-blocks Schwab sent: %s" % ", ".join(r["q5"]["_subblocks"])]
    L += ["", "*Advisory-only - no orders - not financial advice.*", ""]
    return "\n".join(L)


def _jsonable(o):
    if isinstance(o, (dt.date, dt.datetime)):
        return str(o)
    raise TypeError(type(o))


# --------------------------------------------------------------------- main
def parse_official(s):
    out = {}
    for part in (s or "").split(","):
        if not part.strip():
            continue
        k, _, v = part.partition("=")
        out[k.strip().upper()] = float(v)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="DP-V28 read-only probe of Schwab candles under 23/5.")
    ap.add_argument("--tickers", default=",".join(DEFAULT_TICKERS))
    ap.add_argument("--date", help="session for --official, YYYY-MM-DD")
    ap.add_argument("--official", help="official closes, e.g. NVDA=150.57,QQQ=608.45")
    ap.add_argument("--out-dir", default=HERE)
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    try:
        official = parse_official(a.official)
        on = dt.date.fromisoformat(a.date) if a.date else None
    except ValueError as e:
        print("ERROR: %s" % e, file=sys.stderr)
        return 2
    if official and not on:
        print("ERROR: --official needs --date", file=sys.stderr)
        return 2
    tickers = [t.strip().upper() for t in a.tickers.split(",") if t.strip()]
    import schwab_client as SC
    now_et = dt.datetime.now(ET)
    data, errors = fetch(SC.get_client(), tickers, now_et, SC.schwab_symbol)
    res = analyse(data, errors, now_et, on, official)
    md = render_md(res)
    print(md)
    if not res["tickers"]:
        print("ERROR: no candles were read for any ticker.", file=sys.stderr)
        return 2
    if not a.no_write:
        base = os.path.join(a.out_dir, "candle_probe_%s_%s" % (now_et.date(), (now_et - dt.timedelta(hours=1)).strftime("%H%M")))
        with open(base + ".md", "w", encoding="utf-8") as fh:
            fh.write(md)
        with open(base + ".json", "w", encoding="utf-8") as fh:
            json.dump(res, fh, indent=1, default=_jsonable)
        print("wrote %s.md / .json (CT time in the name)" % base)
    return 1 if res["findings"] else 0


# ----------------------------------------------------------------- selftest
def selftest() -> int:
    """Offline: a stub client serves fixture JSON per call variant. No network,
    no files. Negative cases included."""
    checks = []

    def ok(name, cond, detail=""):
        checks.append((name, bool(cond), detail))

    D = dt.date
    ms = lambda d: int(dt.datetime(d.year, d.month, d.day, 6, 0, tzinfo=dt.timezone.utc).timestamp() * 1000)  # noqa: E731

    def mms(t):
        return int(t.timestamp() * 1000)

    # trade dates under 23/5
    ok("trade date: Sun 21:30 ET -> Mon", trade_date_of(at_et(D(2026, 12, 6), 21, 30)) == D(2026, 12, 7))
    ok("trade date: Mon 10:00 ET -> Mon", trade_date_of(at_et(D(2026, 12, 7), 10, 0)) == D(2026, 12, 7))
    ok("trade date: Mon 20:30 ET -> Tue", trade_date_of(at_et(D(2026, 12, 7), 20, 30)) == D(2026, 12, 8))
    ok("trade date: Fri 20:30 ET -> Mon", trade_date_of(at_et(D(2026, 12, 4), 20, 30)) == D(2026, 12, 7))
    ok("trade date: Wed before Thanksgiving 20:30 ET -> Fri", trade_date_of(at_et(D(2026, 11, 25), 20, 30)) == D(2026, 11, 27))

    week = [D(2026, 11, 30), D(2026, 12, 1), D(2026, 12, 2), D(2026, 12, 3), D(2026, 12, 4)]
    mon = D(2026, 12, 7)

    def day_js(extra=None, bump=0.0, vol=1000):
        cs = [{"datetime": ms(d), "close": 100.0 + i + (bump if d == week[-1] else 0.0), "volume": vol}
              for i, d in enumerate(week)]
        for d, c in (extra or []):
            cs.append({"datetime": ms(d), "close": c, "volume": 5})
        return {"candles": cs}

    # minute fixtures for trade date Mon 12-07: one overnight minute (Sun 21:30
    # ET), one pre-market, two regular, one after-hours.
    mins = [(at_et(D(2026, 12, 6), 21, 30), 300), (at_et(mon, 8, 0), 200),
            (at_et(mon, 9, 30), 1000), (at_et(mon, 15, 59), 1500), (at_et(mon, 16, 30), 50)]
    js_all = {"candles": [{"datetime": mms(t), "volume": v} for t, v in mins]}
    js_reg = {"candles": [{"datetime": mms(t), "volume": v} for t, v in mins if at_et(mon, 9, 30) <= t < at_et(mon, 16, 0)]}

    class _R:
        def __init__(self, js):
            self._js = js

        def json(self):
            return self._js

    class Stub:
        def __init__(self, daily, quote_tv):
            self.daily, self.tv, self.calls = daily, quote_tv, []

        def get_quotes(self, syms):
            self.calls.append(("quotes", tuple(syms)))
            return _R({s: {"quote": {"totalVolume": self.tv, "lastPrice": 1.0, "tradeTime": mms(at_et(mon, 11, 0))},
                           "regular": {"regularMarketLastPrice": 1.0}} for s in syms})

        def get_price_history_every_day(self, sym, **kw):
            self.calls.append(("day", sym, kw.get("need_extended_hours_data")))
            return _R(self.daily[kw.get("need_extended_hours_data")])

        def get_price_history_every_minute(self, sym, **kw):
            self.calls.append(("min", sym, kw.get("need_extended_hours_data")))
            return _R(js_all if kw.get("need_extended_hours_data") else js_reg)

    now = at_et(mon, 11, 0)

    # A: clean -- variants identical, no off-day candle, volume = regular
    stub = Stub({None: day_js(), False: day_js(), True: day_js()}, 2500)
    data, errs = fetch(stub, ["TST"], now, lambda t: t)
    res = analyse(data, errs, now)
    ok("clean: verdict CLEAN", res["verdict"] == "CLEAN", str(res["findings"]))
    ok("clean: the bot's default call passes no flag", ("day", "TST", None) in stub.calls)
    ok("clean: Q2 identical", res["tickers"]["TST"]["q2"]["verdict"].startswith("IDENTICAL"))
    ok("clean: Q1 not visible", res["dating_verdict"] == "NOT VISIBLE")
    q4 = res["tickers"]["TST"]["q4"]
    ok("Q4: totalVolume 2500 = regular minutes -> REGULAR", q4["basis"] == "REGULAR SESSION ONLY", q4["basis"])
    ok("Q4: the Sunday 21:30 ET minute counts as overnight", q4["overnight_minutes"] == 1)
    ok("Q5: regularMarketLastPrice read", res["tickers"]["TST"]["q5"]["regular.regularMarketLastPrice"] == 1.0)

    # B: a Sunday candle in the default feed -> CALENDAR-DATED FINDING
    stub = Stub({None: day_js([(D(2026, 12, 6), 99.0)]), False: day_js(), True: day_js()}, 2800)
    data, errs = fetch(stub, ["TST"], now, lambda t: t)
    res = analyse(data, errs, now)
    ok("Sunday candle -> CALENDAR-DATED", res["dating_verdict"] == "CALENDAR-DATED")
    ok("Sunday candle -> a Q1 FINDING", any(f.startswith("Q1 TST [default]") for f in res["findings"]))
    ok("Q4: totalVolume 2800 matches neither 2500 nor 3050 -> NEITHER",
       res["tickers"]["TST"]["q4"]["basis"].startswith("NEITHER"), res["tickers"]["TST"]["q4"]["basis"])

    # C: a Tuesday candle seen Monday 20:30 ET -> TRADE-DATED, not a finding
    late = at_et(mon, 20, 30)
    stub = Stub({None: day_js([(mon, 105.0), (D(2026, 12, 8), 105.5)]), False: day_js([(mon, 105.0)]),
                 True: day_js([(mon, 105.0)])}, 3050)
    data, errs = fetch(stub, ["TST"], late, lambda t: t)
    res = analyse(data, errs, late)
    ok("next-trade-date candle -> TRADE-DATED", res["dating_verdict"] == "TRADE-DATED")
    ok("TRADE-DATED alone is not a finding", res["verdict"] == "CLEAN", str(res["findings"]))

    # D: default differs from False on a completed session -> Q2 FINDING
    stub = Stub({None: day_js(bump=0.25), False: day_js(), True: day_js(bump=0.25)}, 2500)
    data, errs = fetch(stub, ["TST"], now, lambda t: t)
    res = analyse(data, errs, now)
    ok("default != False on 12-04 -> Q2 FINDING",
       any(f.startswith("Q2 TST") and "2026-12-04" in f for f in res["findings"]), str(res["findings"]))
    ok("NEGATIVE CONTROL: a difference inside 0.0051 is not a finding",
       not q2_flag({"default": {week[0]: {"close": 1.004}}, "False": {week[0]: {"close": 1.0}}}, week[-1])[
           "default_vs_False_close_differs_on"])

    # E: official closes
    stub = Stub({None: day_js(), False: day_js(), True: day_js()}, 2500)
    data, errs = fetch(stub, ["TST"], now, lambda t: t)
    res = analyse(data, errs, now, week[-1], {"TST": 104.003})
    ok("official within 0.0051 -> MATCH, no finding", res["tickers"]["TST"]["q3"]["status_default"] == "MATCH"
       and res["verdict"] == "CLEAN")
    res = analyse(data, errs, now, week[-1], {"TST": 104.08})
    ok("official 0.08 away -> Q3 FINDING", any(f.startswith("Q3 TST") for f in res["findings"]))
    res = analyse(data, errs, now, week[-1], {"TST": 104.0, "ZZZ": 5.0})
    ok("official for an unread ticker -> FINDING", any("Q3 ZZZ" in f for f in res["findings"]))

    # F: pre-open volume, all-minutes basis
    q = q4_volume(500, minutes_from_json(js_all), minutes_from_json(js_reg), mon, at_et(mon, 8, 30))
    ok("Q4 pre-open is labelled, not classified", q["basis"].startswith("PRE-OPEN"))
    q = q4_volume(3000, minutes_from_json(js_all), minutes_from_json(js_reg), mon, at_et(mon, 16, 10))
    ok("Q4 totalVolume = every minute incl. overnight -> ALL MINUTES", q["basis"].startswith("ALL MINUTES"), q["basis"])

    # G: render and JSON; a fetch error is reported, not fatal
    class Broken(Stub):
        def get_price_history_every_minute(self, sym, **kw):
            raise RuntimeError("HTTP 400")
    stub = Broken({None: day_js(), False: day_js(), True: day_js()}, 2500)
    data, errs = fetch(stub, ["TST"], now, lambda t: t)
    res = analyse(data, errs, now)
    md = render_md(res)
    ok("fetch error kept and printed", "TST" in errs and "fetch error TST: HTTP 400" in md)
    ok("render has the verdict and every question", all(s in md for s in ("## 0 - Verdict", "Q1 dating", "Q2 need_extended",
                                                                          "Q4 volume basis", "Q5 quote")))
    json.dumps(res, default=_jsonable)
    ok("result is JSON-serialisable", True)
    ok("usage: --official without --date -> exit 2", main(["--official", "NVDA=1"]) == 2)

    width = max(len(n) for n, _, _ in checks)
    for n, passed, d in checks:
        print("  %s  %-*s  %s" % ("PASS" if passed else "FAIL", width, n, d))
    failed = [n for n, p, _ in checks if not p]
    print("candle_probe selftest: %d checks, %d PASS, %d FAIL" % (len(checks), len(checks) - len(failed), len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

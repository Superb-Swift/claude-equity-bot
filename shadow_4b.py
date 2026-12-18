#!/usr/bin/env python3
"""
shadow_4b.py -- the Phase 4b dress rehearsal (DP-V29). Log-only.
Claude Equity Bot - advisory-only - no orders (DP-T1).

WHAT IT DOES
------------
After the morning run, it replays that morning's CAPTURED inputs
(logs/inputs_<D>.jsonl, input_capture v2) through the batch-1 generator,
claude-opus-5-5, in two arms:

  RA  the LIVE prompt, byte for byte (its fingerprint must match the record)
      -> the generator change alone
  RB  the P4B1 prompt (claude_signal.SYSTEM_PROMPT_P4B1 and its user-prompt
      sections: 4b-1, 4b-2, 4b-3, 4b-7 on the R-2 basis, 4b-8)
      -> the whole of batch 1

Identical inputs by construction: the same quote, positions, headlines,
filings, prior signals and price history the live model saw at ~09:32 CT.
Only 4b-7's completed-session volumes are fetched here (completed sessions do
not change), and 4b-2's calendar is the newest earnings_calendar file dated
BEFORE the session (point in time).

WHY IT IS NOT A TREATMENT CHANGE (DP-3C-bh)
-------------------------------------------
Its output reaches none of: the risk engine, the paste, any registry gate,
Rob's daily view. It writes logs/shadow_4b_<D>.jsonl only. rehearsal_report.py
prints AGGREGATES (rates, correlations, shares), never a per-name call, unless
--names is given for an analyst review. It reads no outcome, ever.

USAGE
-----
  python shadow_4b.py                     # today's capture, both arms
  python shadow_4b.py --date 2026-12-07   # a past capture (replay)
  python shadow_4b.py --dry-run           # build every prompt, call nothing
  python shadow_4b.py --arms RB --limit 3
  python shadow_4b.py --selftest          # offline, stubbed client, no files

It is idempotent: names already in the day's shadow file for an arm are
skipped. Cost is printed (Opus 5.5: $4 in / $20 out per million tokens).

Exit 0 = done (or nothing to do). 1 = at least one call failed or one RA
prompt did not reproduce its fingerprint. 2 = usage / no capture.
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import glob
import hashlib
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import trading_calendar as TC                                        # noqa: E402

ARMS = ("RA", "RB")
PRICE_IN, PRICE_OUT = 4.0, 20.0          # claude-opus-5-5, $ per million tokens
SHADOW_GLOB = os.path.join(HERE, "logs", "shadow_4b_{d}.jsonl")


def _sha(t):
    return hashlib.sha256(t.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------ inputs
def load_capture(d, logs_dir=None):
    p = os.path.join(logs_dir or os.path.join(HERE, "logs"), "inputs_%s.jsonl" % d)
    if not os.path.exists(p):
        return None, p
    recs = []
    with open(p, encoding="utf-8") as fh:
        for ln in fh:
            if ln.strip():
                recs.append(json.loads(ln))
    return recs, p


def calendar_event(ticker, d, roots=None):
    """4b-2, point in time: the newest earnings_calendar_<D'>.json with D' < d."""
    roots = roots or [HERE, os.path.join(HERE, "exhibits", "archive")]
    best = None
    for r in roots:
        for p in glob.glob(os.path.join(r, "earnings_calendar_*.json")):
            ds = os.path.basename(p)[len("earnings_calendar_"):-len(".json")]
            try:
                fd = dt.date.fromisoformat(ds)
            except ValueError:
                continue
            if fd < d and (best is None or fd > best[0]):
                best = (fd, p)
    if not best:
        return None, None
    with open(best[1], encoding="utf-8") as fh:
        rows = json.load(fh)
    row = next((x for x in rows if str(x.get("ticker", "")).upper() == ticker.upper()), None)
    if row is None:
        return None, best[0]
    date_s = row.get("date")
    if not date_s:
        return {"date": None, "note": row.get("note") or "none scheduled"}, best[0]
    rd = dt.date.fromisoformat(date_s)
    if rd < d:
        return {"date": None, "note": "the last known report date has passed; the next is not yet "
                                      "in the calendar"}, best[0]
    k = len(TC.sessions_between(d, rd)) - 1 if TC.is_trading_day(d) else None
    return {"date": date_s, "hour": row.get("hour"), "sessions_ahead": k}, best[0]


def volume_history(ticker, d, client=None, n=11):
    """Completed NYSE sessions before d, oldest first, [{date, volume}] (4b-7)."""
    import schwab_client as SC
    client = client or SC.get_client()
    js = client.get_price_history_every_day(SC.schwab_symbol(ticker)).json()
    out = []
    for c in js.get("candles", []) or []:
        ts, vol = c.get("datetime"), c.get("volume")
        if ts is None or vol is None:
            continue
        cd = dt.datetime.fromtimestamp(ts / 1000, tz=dt.timezone.utc).date()
        if cd < d and SC.is_session_candle(cd, ticker, "shadow_4b"):
            out.append({"date": cd.isoformat(), "volume": int(vol)})
    return out[-n:]


def as_of_et(rec):
    t = rec.get("time") or ""
    try:
        h, m = int(t[0:2]), int(t[3:5])
    except ValueError:
        return None
    return "%02d:%02d" % ((h + 1) % 24, m)          # the run clock is CT; ET = CT + 1h


# ------------------------------------------------------------------ prompts
def build_prompts(rec, d, cs, ic, vol_hist, event):
    """{arm: (system, user, info)} for one captured record."""
    out = {}
    user_ra, ok = ic.rebuild_from_record(rec, cs=cs)
    out["RA"] = (cs.SYSTEM_PROMPT, user_ra, {"fingerprint_ok": ok})
    user_rb, info = cs.build_user_prompt(
        rec.get("quote") or {}, headlines=rec.get("headlines"),
        price_history=rec.get("price_history"), prior_signals=rec.get("prior_signals"),
        extra_context=rec.get("extra_context") or "", variant=cs.P4B1,
        position_lines=rec.get("position_lines") or [], volume_history=vol_hist,
        event=event, as_of_et=as_of_et(rec))
    out["RB"] = (cs.SYSTEM_PROMPT_P4B1, user_rb, dict(info, fingerprint_ok=None))
    return out


def call(cs, system, user, ticker):
    gen = cs.GENERATORS[cs.P4B1]
    t0 = time.time()
    try:
        r = cs.client.messages.create(model=gen["model"], max_tokens=gen["max_tokens"],
                                      system=system, messages=[{"role": "user", "content": user}])
    except Exception as e:                                        # noqa: BLE001
        return {"error": "call failed: %s" % e, "wall_ms": int((time.time() - t0) * 1000)}
    res = {"model": gen["model"], "stop_reason": getattr(r, "stop_reason", None),
           "input_tokens": getattr(r.usage, "input_tokens", None),
           "output_tokens": getattr(r.usage, "output_tokens", None),
           "wall_ms": int((time.time() - t0) * 1000)}
    if res["stop_reason"] == "max_tokens":
        res["error"] = "truncated at max_tokens"
        return res
    raw = cs._response_text(r)
    try:
        sig, note = cs.parse_reply_p4b1(raw)                    # F-31 (DP-V41)
    except json.JSONDecodeError as e:
        res["error"] = "JSON parse error: %s" % e.msg
        res["raw_reply"] = raw[:4000]
        return res
    if note:
        res["parse_note"] = note
    for k in ("signal", "confidence", "time_horizon", "data_quality", "reasoning",
              "position_note", "risk_flags"):
        res[k] = sig.get(k)
    bad = []
    if res.get("signal") not in ("BUY", "SELL", "HOLD"):
        bad.append("signal")
    if not isinstance(res.get("confidence"), int) or not 0 <= res["confidence"] <= 100:
        bad.append("confidence")
    if res.get("data_quality") not in ("HIGH", "MEDIUM", "LOW"):
        bad.append("data_quality")
    if bad:
        res["error"] = "schema: " + ", ".join(bad)
        res["raw_reply"] = raw[:4000]
    return res


# ------------------------------------------------------------------ run
def done_keys(path):
    keys = set()
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            for ln in fh:
                if ln.strip():
                    j = json.loads(ln)
                    if not j.get("error"):
                        keys.add((j["arm"], j["ticker"]))
    return keys


def run(d, arms, dry, limit, workers=4, cs=None, ic=None, schwab=None, logs_dir=None, out_path=None):
    import claude_signal as _cs
    import input_capture as _ic
    cs, ic = cs or _cs, ic or _ic
    recs, src = load_capture(d, logs_dir)
    if recs is None:
        print("NO CAPTURE: %s does not exist (has the morning run finished?)" % src)
        return 2
    recs = [r for r in recs if r.get("capture_version", 1) >= 2]
    if limit:
        recs = recs[:limit]
    out_path = out_path or SHADOW_GLOB.format(d=d)
    done = done_keys(out_path)
    jobs, faults = [], 0
    for rec in recs:
        tk = rec["ticker"]
        todo = [a for a in arms if (a, tk) not in done]
        if not todo:
            continue
        vh = []
        if "RB" in todo:
            try:
                vh = volume_history(tk, d, client=schwab)
            except Exception as e:                                # noqa: BLE001
                print("  %-6s volume history unavailable (%s); 4b-7 prints 'unavailable'" % (tk, e))
        ev, cal_date = calendar_event(tk, d)
        prompts = build_prompts(rec, d, cs, ic, vh, ev)
        for a in todo:
            system, user, info = prompts[a]
            if a == "RA" and not info["fingerprint_ok"]:
                faults += 1
                print("  %-6s RA prompt does NOT reproduce the recorded fingerprint - not sent" % tk)
                continue
            jobs.append((rec, a, system, user, info, cal_date))
    print("shadow_4b %s: %d record(s), %d call(s) to make (%s)%s"
          % (d, len(recs), len(jobs), ",".join(arms), " [DRY RUN]" if dry else ""))
    if dry:
        for rec, a, system, user, info, cal_date in jobs:
            print("  %-6s %s  system %s  user %s  %d chars%s" % (
                rec["ticker"], a, _sha(system)[:10], _sha(user)[:10], len(user),
                ("  yoy_guarded=%d" % info.get("yoy_guarded", 0)) if a == "RB" else ""))
        return 1 if faults else 0

    def work(job):
        rec, a, system, user, info, cal_date = job
        res = call(cs, system, user, rec["ticker"])
        res.update({"date": d.isoformat(), "ticker": rec["ticker"], "arm": a, "held": rec.get("held"),
                    "system_sha": _sha(system), "user_sha": _sha(user),
                    "yoy_guarded": info.get("yoy_guarded"), "calendar_file_date":
                    cal_date.isoformat() if cal_date else None,
                    "written": dt.datetime.now().isoformat(timespec="seconds")})
        return res
    n_in = n_out = n_err = 0
    with cf.ThreadPoolExecutor(max_workers=workers) as ex, open(out_path, "a", encoding="utf-8") as fh:
        for res in ex.map(work, jobs):
            fh.write(json.dumps(res) + "\n")
            fh.flush()
            n_in += res.get("input_tokens") or 0
            n_out += res.get("output_tokens") or 0
            if res.get("error"):
                n_err += 1
                print("  %-6s %s ERROR %s" % (res["ticker"], res["arm"], res["error"]))
    cost = n_in / 1e6 * PRICE_IN + n_out / 1e6 * PRICE_OUT
    print("wrote %s: %d call(s), %d error(s); tokens %d in / %d out; about $%.2f"
          % (out_path, len(jobs), n_err, n_in, n_out, cost))
    return 1 if (n_err or faults) else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Phase 4b dress rehearsal (log-only).")
    ap.add_argument("--date")
    ap.add_argument("--arms", default="RA,RB")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    arms = tuple(x.strip().upper() for x in a.arms.split(",") if x.strip())
    if any(x not in ARMS for x in arms):
        print("ERROR: --arms takes RA, RB", file=sys.stderr)
        return 2
    d = dt.date.fromisoformat(a.date) if a.date else dt.date.today()
    return run(d, arms, a.dry_run, a.limit, a.workers)


# ------------------------------------------------------------------ selftest
def selftest():
    """Offline: a stubbed Anthropic client and Schwab client, a synthetic
    capture in a temp folder. Failing cases included. No file outside temp."""
    import tempfile
    import claude_signal as cs
    import input_capture as ic
    checks = []

    def ok(name, cond, detail=""):
        checks.append((name, bool(cond), detail))

    d = dt.date(2026, 12, 7)
    q = dict(ic._FIX_QUOTE, ticker="TST")
    pos_lines = cs._build_position_section(ic._FIX_POS_ONE)
    prompt = ic.rebuild_user_prompt(q, ic._FIX_POS_ONE, ic._FIX_HEADS, ic._FIX_HIST, ic._FIX_PRIOR, ic._FIX_CTX)
    rec = {"date": d.isoformat(), "time": "09:37:10", "ticker": "TST", "headlines": ic._FIX_HEADS,
           "price_history": ic._FIX_HIST, "prior_signals": ic._FIX_PRIOR, "extra_context": ic._FIX_CTX,
           "capture_version": 2, "quote": q, "position_lines": pos_lines, "position_lines_masked": False,
           "held": True, "user_prompt_sha256": _sha(prompt)}
    bad = dict(rec, ticker="BAD", user_prompt_sha256="0" * 64)

    class _T:
        type = "text"

        def __init__(self, t):
            self.text = t

    class _K:
        type = "thinking"

    class _U:
        input_tokens, output_tokens = 1000, 2000

    class _R:
        def __init__(self, txt, stop="end_turn"):
            self.content, self.usage, self.stop_reason = [_K(), _T(txt)], _U(), stop

    class _A:
        def __init__(self):
            self.calls = []
            outer = self

            class _M:
                def create(self, **kw):
                    outer.calls.append(kw)
                    sysp = kw["system"]
                    if "JUDGE A HELD NAME" in sysp:
                        return _R('{"signal": "SELL", "confidence": 64, "data_quality": "HIGH"}')
                    return _R('{"signal": "HOLD", "confidence": 55, "data_quality": "HIGH"}')
            self.messages = _M()

    class _S:
        def get_price_history_every_day(self, sym, **kw):
            base = dt.date(2026, 11, 20)
            cs_ = []
            x = base
            while len(cs_) < 12:
                if TC.is_trading_day(x):
                    cs_.append({"datetime": int(dt.datetime(x.year, x.month, x.day, 6,
                                                            tzinfo=dt.timezone.utc).timestamp() * 1000),
                                "close": 10.0, "volume": 1000 * (len(cs_) + 1)})
                x += dt.timedelta(1)

            class J:
                def json(self_inner):
                    return {"candles": cs_}
            return J()

    real = cs.client
    with tempfile.TemporaryDirectory() as tmp:
        logs = os.path.join(tmp, "logs")
        os.makedirs(logs)
        with open(os.path.join(logs, "inputs_%s.jsonl" % d), "w", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n" + json.dumps(bad) + "\n")
        outp = os.path.join(logs, "shadow_4b_%s.jsonl" % d)
        stub = _A()
        cs.client = stub
        try:
            rc_dry = run(d, ARMS, True, None, cs=cs, ic=ic, schwab=_S(), logs_dir=logs, out_path=outp)
            ok("dry run: calls nothing, writes nothing", not stub.calls and not os.path.exists(outp))
            ok("dry run: the tampered record is caught (exit 1)", rc_dry == 1)
            rc = run(d, ARMS, False, None, workers=1, cs=cs, ic=ic, schwab=_S(), logs_dir=logs, out_path=outp)
            rows = [json.loads(x) for x in open(outp, encoding="utf-8")]
            ok("live run: RA and RB for TST; BAD's RA never sent", sorted((r["ticker"], r["arm"]) for r in rows)
               == [("BAD", "RB"), ("TST", "RA"), ("TST", "RB")], [(r["ticker"], r["arm"]) for r in rows])
            ok("exit 1 because one RA fingerprint failed", rc == 1)
            ra = next(r for r in rows if r["arm"] == "RA" and r["ticker"] == "TST")
            rb = next(r for r in rows if r["arm"] == "RB" and r["ticker"] == "TST")
            sent_ra = next(c for c in stub.calls if c["system"] == cs.SYSTEM_PROMPT)
            ok("RA sends the live prompt byte for byte, on Opus 5.5",
               sent_ra["messages"][0]["content"] == prompt and sent_ra["model"] == "claude-opus-5-5")
            sent_rb = next(c for c in stub.calls if c["system"] == cs.SYSTEM_PROMPT_P4B1)
            u = sent_rb["messages"][0]["content"]
            ok("RB sends the P4B1 prompt with 4b-7 volumes from completed sessions",
               "Volume, last completed session (2026-12-04)" in u and "as of 10:37 ET" in u, u[:0])
            ok("thinking-first replies parsed; RB's SELL recorded", ra["signal"] == "HOLD" and rb["signal"] == "SELL")
            n_before = len(stub.calls)
            run(d, ARMS, False, None, workers=1, cs=cs, ic=ic, schwab=_S(), logs_dir=logs, out_path=outp)
            ok("idempotent: a second run re-sends only what failed (nothing here)",
               len(stub.calls) == n_before, len(stub.calls) - n_before)
            stub2 = _A()
            stub2.messages.create = lambda **kw: _R('{"signal": "HO', stop="max_tokens")
            cs.client = stub2
            res = call(cs, cs.SYSTEM_PROMPT_P4B1, "x", "TST")
            ok("a truncated reply is an error, never a signal", res.get("error") == "truncated at max_tokens"
               and "signal" not in res)
            stub3 = _A()
            stub3.messages.create = lambda **kw: _R('{"signal": "STRONG BUY", "confidence": 140, "data_quality": "HIGH"}')
            cs.client = stub3
            res = call(cs, cs.SYSTEM_PROMPT_P4B1, "x", "TST")
            ok("an out-of-schema reply is an error", (res.get("error") or "").startswith("schema"))
            ok("F-31: the out-of-schema reply is kept for diagnosis", "STRONG BUY" in res.get("raw_reply", ""))
            good = '{"signal": "HOLD", "confidence": 55, "data_quality": "HIGH", "reasoning": "r"}'
            stub4 = _A()
            stub4.messages.create = lambda **kw: _R(good + "\n\nI kept confidence flat.")
            cs.client = stub4
            res = call(cs, cs.SYSTEM_PROMPT_P4B1, "x", "TST")
            ok("F-31: one object + trailing text -> a signal, with a parse note",
               not res.get("error") and res.get("signal") == "HOLD" and res.get("parse_note", "").startswith("recovered"))
            stub5 = _A()
            stub5.messages.create = lambda **kw: _R(good + "\n" + good.replace("55", "60"))
            cs.client = stub5
            res = call(cs, cs.SYSTEM_PROMPT_P4B1, "x", "TST")
            ok("F-31: two objects -> an error, never a guess, raw reply kept",
               (res.get("error") or "").startswith("JSON parse error: ambiguous") and "signal" not in res
               and res.get("raw_reply", "").count('"signal"') == 2)
        finally:
            cs.client = real
        # calendar, point in time
        cal_dir = os.path.join(tmp, "root")
        os.makedirs(cal_dir)
        json.dump([{"ticker": "TST", "date": "2026-12-17", "hour": "amc"}],
                  open(os.path.join(cal_dir, "earnings_calendar_2026-12-04.json"), "w"))
        json.dump([{"ticker": "TST", "date": "2026-12-18", "hour": "bmo"}],
                  open(os.path.join(cal_dir, "earnings_calendar_2026-12-07.json"), "w"))
        ev, used = calendar_event("TST", d, roots=[cal_dir])
        ok("calendar is point in time: 12-07's run reads the 12-04 file", used == dt.date(2026, 12, 4)
           and ev["date"] == "2026-12-17")
        ok("sessions ahead counted on the NYSE calendar (12-07 -> 12-17 is 8)", ev["sessions_ahead"] == 8,
           ev["sessions_ahead"])
        ev2, _ = calendar_event("ZZZ", d, roots=[cal_dir])
        ok("a name not in the calendar -> None (not tracked)", ev2 is None)
    ok("as_of_et: 09:37 CT -> 10:37 ET", as_of_et({"time": "09:37:10"}) == "10:37")

    w = max(len(n) for n, _, _ in checks)
    for n, p, dtl in checks:
        print("  %s  %-*s  %s" % ("PASS" if p else "FAIL", w, n, dtl))
    failed = [n for n, p, _ in checks if not p]
    print("shadow_4b selftest: %d checks, %d PASS, %d FAIL" % (len(checks), len(checks) - len(failed), len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

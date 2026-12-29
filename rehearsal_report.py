#!/usr/bin/env python3
"""
rehearsal_report.py -- outcome-free readout of the Phase 4b dress rehearsal
(shadow_4b.py), against the live run on the same inputs. DP-V29.
Claude Equity Bot - advisory-only - no orders (DP-T1).

It reads, per session D that has a shadow file:
  logs/signals_<D>.log     the live run (RAW confidence, the model's own number)
  logs/inputs_<D>.jsonl    the captured inputs (trailing move, held flag)
  logs/shadow_4b_<D>.jsonl RA (Opus 5.5 on the live prompt) and RB (Opus 5.5 on P4B1)

It reads NO outcome: no price after the signal, no tracker, no master.

THE READINESS CHECKS (pre-registered in claude/Phase4b_PreRegistration_v1_1_RULED_2026-12-08.md, s.5)
  RR-1  FORMAT (the only gate): over >= 10 sessions in which both arms ran for
        every captured name, zero RB replies that are truncated, unparseable or
        out of schema. Any failure: fix the defect, restart the count.
  RR-2  MOMENTUM (descriptive): Spearman(BUY confidence, trailing 5-day move)
        and BUY% in the top vs bottom trailing-move tercile, LIVE / RA / RB.
  RR-3  DIRECTION BALANCE (descriptive): held SELL per 100 held rows; held
        and scout BUY%.
  RR-4  CONCENTRATION (descriptive): the largest single name's share of BUY
        rows, HHI, and the number of names with a BUY.
  RR-5  COST: tokens and dollars per session.
Only RR-1 can hold the go-live. RR-2..RR-5 are reported at the go-live ruling,
and they are NOT a tuning loop: the P4B1 text is frozen (claude_signal
--selftest checks its hash).

Names are NOT printed (the output must stay out of Rob's daily view of
advice, DP-3C-bh); --names adds them for an analyst review.

  python rehearsal_report.py                    # every session with a shadow file
  python rehearsal_report.py --since 2026-12-29  # RR-1 as ruled (DP-V44; was 12-18 under DP-V41)

F-32 (2026-12-19): a --since readout is written to its own file,
rehearsal_report_<last>_since<date>.md, so an all-sessions readout can never
sit where the gate's readout belongs; the all-sessions readout names the
DP-V41 count and says that its own RR-1 line is not the gate.
  python rehearsal_report.py --selftest
"""

from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

ARM_ORDER = ("LIVE", "RA", "RB")
RR1_SESSIONS = 10
# RR-1 counts sessions from here. DP-V41 (F-31's fix) set 2026-12-18; DP-V44
# (F-33's fix, ruled 2026-12-28) restarts it at the first session rehearsed
# under the repaired parser, 2026-12-29. Sessions before it stay as recorded.
RR1_RESTART = dt.date(2026, 12, 29)
PRICE_IN, PRICE_OUT = 4.0, 20.0


def _spearman(x, y):
    n = len(x)
    if n < 5:
        return None

    def ranks(v):
        order = sorted(range(n), key=lambda i: v[i])
        r = [0.0] * n
        i = 0
        while i < n:
            j = i
            while j + 1 < n and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2.0 + 1
            i = j + 1
        return r
    rx, ry = ranks(x), ranks(y)
    mx, my = sum(rx) / n, sum(ry) / n
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = (sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry)) ** 0.5
    return num / den if den else None


def trailing(rec):
    ph = [p.get("close") for p in (rec.get("price_history") or []) if p.get("close")]
    return (ph[-1] / ph[0] - 1.0) if len(ph) >= 2 and ph[0] else None


def find_log(d, logs_dir):
    p = os.path.join(logs_dir, "signals_%s.log" % d)
    if os.path.exists(p):
        return p
    hits = glob.glob(os.path.join(logs_dir, "**", "signals_%s.log" % d), recursive=True)
    return hits[0] if hits else None


def load_session(d, logs_dir):
    """{arm: {ticker: row}}, the inputs by ticker, and notes."""
    notes = []
    inputs = {}
    p = os.path.join(logs_dir, "inputs_%s.jsonl" % d)
    if os.path.exists(p):
        for ln in open(p, encoding="utf-8"):
            if ln.strip():
                r = json.loads(ln)
                inputs[r["ticker"]] = r
    arms = {a: {} for a in ARM_ORDER}
    lp = find_log(d, logs_dir)
    if lp:
        import signal_scan as SS
        recs, _ = SS.parse_log(lp)
        for r in recs:
            conf = r.get("j_raw") if r.get("j_raw") is not None else r.get("raw")
            if conf is None:
                conf = r.get("conf")
            arms["LIVE"][r["ticker"]] = {"signal": r.get("signal"), "confidence": conf, "error": r.get("error")}
    else:
        notes.append("no live log")
    sp = os.path.join(logs_dir, "shadow_4b_%s.jsonl" % d)
    fmt_err = {}                                 # F-31 (DP-V41): (arm, ticker) -> first FORMAT error
    for ln in open(sp, encoding="utf-8"):
        if ln.strip():
            r = json.loads(ln)
            e = r.get("error") or ""
            if e and not e.startswith("call failed") and (r["arm"], r["ticker"]) not in fmt_err:
                fmt_err[(r["arm"], r["ticker"])] = e
            arms[r["arm"]][r["ticker"]] = r          # the last attempt per name wins (for the metrics)
    # A format error (truncated, unparseable, out of schema) in ANY attempt stands for RR-1:
    # a re-run that re-sends a failed name cannot turn it into a clean row. A call failure
    # (network, API) that a re-run fixes is not a format error.
    for (a, tk), e in fmt_err.items():
        if not arms[a][tk].get("error"):
            arms[a][tk] = dict(arms[a][tk], error=e, retried_after_format_error=True)
            notes.append("%s %s: format error kept after a later clean attempt (%s)" % (a, tk, e))
    return arms, inputs, notes


def summarise(rows, inputs):
    """Metrics for one arm over pooled (date, ticker) rows."""
    n = len(rows)
    ok = [r for r in rows if not r["row"].get("error") and r["row"].get("signal") in ("BUY", "SELL", "HOLD")]
    errs = n - len(ok)
    held = [r for r in ok if r["held"]]
    scout = [r for r in ok if not r["held"]]

    def pct(sub, sig):
        return 100.0 * sum(1 for r in sub if r["row"]["signal"] == sig) / len(sub) if sub else None
    buys = [r for r in ok if r["row"]["signal"] == "BUY"]
    pairs = [(r["row"]["confidence"], r["trail"]) for r in buys if r["trail"] is not None
             and isinstance(r["row"].get("confidence"), (int, float))]
    rho = _spearman([a for a, _ in pairs], [b for _, b in pairs]) if pairs else None
    tr = sorted(r["trail"] for r in ok if r["trail"] is not None)
    terc = None
    if len(tr) >= 9:
        lo, hi = tr[len(tr) // 3], tr[2 * len(tr) // 3]
        down = [r for r in ok if r["trail"] is not None and r["trail"] < lo]
        up = [r for r in ok if r["trail"] is not None and r["trail"] >= hi]
        terc = (pct(down, "BUY"), pct(up, "BUY"))
    counts = {}
    for r in buys:
        counts[r["ticker"]] = counts.get(r["ticker"], 0) + 1
    top = max(counts.items(), key=lambda kv: kv[1]) if counts else (None, 0)
    hhi = sum((c / len(buys)) ** 2 for c in counts.values()) if buys else None
    tok_in = sum(r["row"].get("input_tokens") or 0 for r in rows)
    tok_out = sum(r["row"].get("output_tokens") or 0 for r in rows)
    return {"rows": n, "errors": errs, "BUY%": pct(ok, "BUY"), "SELL%": pct(ok, "SELL"),
            "HOLD%": pct(ok, "HOLD"),
            "held SELL/100": (100.0 * sum(1 for r in held if r["row"]["signal"] == "SELL") / len(held)) if held else None,
            "held BUY%": pct(held, "BUY"), "scout BUY%": pct(scout, "BUY"), "scout SELL%": pct(scout, "SELL"),
            "rho(BUY conf, trail)": rho, "BUY% down/up tercile": terc,
            "top name share of BUYs": (100.0 * top[1] / len(buys)) if buys else None, "top name": top[0],
            "HHI": hhi, "names with a BUY": len(counts), "tokens": (tok_in, tok_out),
            "cost $": tok_in / 1e6 * PRICE_IN + tok_out / 1e6 * PRICE_OUT}


def build(logs_dir, since=None, names=False):
    dates = []
    for p in glob.glob(os.path.join(logs_dir, "shadow_4b_*.jsonl")):
        d = dt.date.fromisoformat(os.path.basename(p)[10:20])
        if since is None or d >= since:
            dates.append(d)
    dates.sort()
    pooled = {a: [] for a in ARM_ORDER}
    complete, notes = [], []
    for d in dates:
        arms, inputs, nt = load_session(d, logs_dir)
        notes += ["%s: %s" % (d, x) for x in nt]
        cap = set(inputs)
        if cap and all(cap <= set(arms[a]) for a in ("RA", "RB")):
            complete.append(d)
        for a in ARM_ORDER:
            for tk, row in arms[a].items():
                rec = inputs.get(tk, {})
                pooled[a].append({"date": d, "ticker": tk, "row": row, "held": bool(rec.get("held")),
                                  "trail": trailing(rec)})
    summ = {a: summarise(pooled[a], None) for a in ARM_ORDER}
    rb_complete_errs = sum(1 for r in pooled["RB"] if r["date"] in complete and r["row"].get("error"))
    rr1 = ("PASS" if len(complete) >= RR1_SESSIONS and rb_complete_errs == 0 else
           "FAIL" if rb_complete_errs else "NOT YET (%d of %d complete sessions)" % (len(complete), RR1_SESSIONS))
    return dates, complete, summ, rr1, rb_complete_errs, notes


def report_path(last, since=None, out_dir=HERE):
    """F-32: the readout's file. A --since readout gets its own name."""
    tail = "_since%s" % since.isoformat() if since else ""
    return os.path.join(out_dir, "rehearsal_report_%s%s.md" % (last, tail))


def render(dates, complete, summ, rr1, errs, notes, names=False, since=None):
    def f(v, spec="{:.1f}"):
        if v is None:
            return "-"
        if isinstance(v, tuple):
            return "/".join(f(x, spec) for x in v)
        return spec.format(v)
    L = ["# Phase 4b rehearsal - outcome-free readout",
         "",
         "*rehearsal_report.py (DP-V29). Sessions with a shadow file: %s (%s). Complete (both arms, every "
         "captured name): %d. No outcome is read. Advisory-only - no orders - not financial advice.*"
         % (len(dates), (", ".join(str(d) for d in dates[-6:]) + (" ..." if len(dates) > 6 else "")) or "none",
            len(complete)),
         "",
         "## RR-1 FORMAT (the only gate): **%s** - RB errors in complete sessions: %d" % (rr1, errs),
         ""]
    if since is None or since < RR1_RESTART:
        # F-32: an all-sessions (or pre-restart) readout is not the gate (DP-V41, DP-V44).
        L += ["**Not the gate (DP-V44):** this readout counts sessions before %s. RR-1 counts from %s: "
              "read it with `python rehearsal_report.py --since %s` (written to its own file)."
              % (RR1_RESTART, RR1_RESTART, RR1_RESTART), ""]
    L += [
         "| Metric | LIVE (Sonnet 4.6, live prompt) | RA (Opus 5.5, live prompt) | RB (Opus 5.5, P4B1) |",
         "|---|---:|---:|---:|"]
    rows = [("rows", "{:.0f}"), ("errors", "{:.0f}"), ("BUY%", "{:.1f}"), ("SELL%", "{:.1f}"), ("HOLD%", "{:.1f}"),
            ("held SELL/100", "{:.2f}"), ("held BUY%", "{:.1f}"), ("scout BUY%", "{:.1f}"), ("scout SELL%", "{:.1f}"),
            ("rho(BUY conf, trail)", "{:+.3f}"), ("BUY% down/up tercile", "{:.1f}"),
            ("top name share of BUYs", "{:.0f}"), ("HHI", "{:.2f}"), ("names with a BUY", "{:.0f}"),
            ("cost $", "{:.2f}")]
    for k, spec in rows:
        L.append("| %s | %s |" % (k, " | ".join(f(summ[a][k], spec) for a in ARM_ORDER)))
    if names:
        L.append("| top name (analyst view) | %s |" % " | ".join(str(summ[a]["top name"]) for a in ARM_ORDER))
    L += ["", "*RR-2..RR-5 are descriptive and are reported at the go-live ruling. They are not a tuning loop: "
          "the P4B1 text is frozen.*"]
    for n in notes:
        L.append("- note: %s" % n)
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--since")
    ap.add_argument("--names", action="store_true")
    ap.add_argument("--logs", default=os.path.join(HERE, "logs"))
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    since = dt.date.fromisoformat(a.since) if a.since else None
    dates, complete, summ, rr1, errs, notes = build(a.logs, since, a.names)
    if not dates:
        print("No shadow_4b_*.jsonl yet. Run shadow_4b.py after the morning run.")
        return 0
    md = render(dates, complete, summ, rr1, errs, notes, a.names, since=since)
    print(md)
    out = report_path(dates[-1], since)                      # F-32
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(md)
    print("wrote %s" % out)
    return 1 if rr1 == "FAIL" else 0


def selftest():
    import tempfile
    checks = []

    def ok(name, cond, detail=""):
        checks.append((name, bool(cond), detail))
    ok("spearman: perfect", abs(_spearman([1, 2, 3, 4, 5], [2, 4, 6, 8, 10]) - 1) < 1e-9)
    ok("spearman: reversed", abs(_spearman([1, 2, 3, 4, 5], [5, 4, 3, 2, 1]) + 1) < 1e-9)
    ok("spearman: too few -> None", _spearman([1, 2], [1, 2]) is None)
    with tempfile.TemporaryDirectory() as tmp:
        d = dt.date(2026, 12, 7)
        tks = ["T" + chr(65 + i) for i in range(12)]   # letters: the log regex takes [A-Z.-]
        with open(os.path.join(tmp, "inputs_%s.jsonl" % d), "w") as fh:
            for i, tk in enumerate(tks):
                fh.write(json.dumps({"ticker": tk, "held": i < 4,
                                     "price_history": [{"close": 100.0}, {"close": 100.0 + i}]}) + "\n")
        live = []
        for i, tk in enumerate(tks):
            sig = "BUY" if i >= 6 else "HOLD"            # LIVE buys the six biggest risers
            payload = {"ticker": tk, "signal": sig, "confidence": 60 + i, "confidence_raw": 60 + i,
                       "prompt_variant": "A-S1D2-B1-E1"}
            live.append("2026-12-07 09:40:%02d,000 | INFO | Signal JSON: %s | [PHASE 3-C DRY RUN] [Roth IRA] [%s] %s | "
                        "Signal: %s" % (i, json.dumps(payload), "HELD" if i < 4 else "SCOUT", tk, sig))
        open(os.path.join(tmp, "signals_%s.log" % d), "w").write("\n".join(live) + "\n")
        with open(os.path.join(tmp, "shadow_4b_%s.jsonl" % d), "w") as fh:
            for i, tk in enumerate(tks):
                fh.write(json.dumps({"arm": "RA", "ticker": tk, "signal": "BUY" if i >= 6 else "HOLD",
                                     "confidence": 60 + i, "input_tokens": 1000, "output_tokens": 2000}) + "\n")
                rb_sig = "SELL" if i == 0 else ("BUY" if i in (3, 6, 9) else "HOLD")
                fh.write(json.dumps({"arm": "RB", "ticker": tk, "signal": rb_sig, "confidence": 62,
                                     "input_tokens": 1000, "output_tokens": 2000}) + "\n")
        dates, complete, summ, rr1, errs, notes = build(tmp)
        live_ok = summ["LIVE"]["rows"] == 12
        ok("the live log is parsed through signal_scan (12 rows)", live_ok, summ["LIVE"]["rows"])
        ok("one complete session -> RR-1 NOT YET", rr1.startswith("NOT YET") and complete == [d], rr1)
        ok("RB: one held SELL in 4 held rows -> 25.0 per 100", abs(summ["RB"]["held SELL/100"] - 25.0) < 1e-9)
        ok("RA: BUY conf rises with the trailing move (rho +1.0)", abs(summ["RA"]["rho(BUY conf, trail)"] - 1.0) < 1e-9
           if summ["RA"]["rho(BUY conf, trail)"] is not None else False, summ["RA"]["rho(BUY conf, trail)"])
        ok("RB: BUYs spread across terciles", summ["RB"]["BUY% down/up tercile"] is not None)
        ok("concentration: 3 names, top share 33%", summ["RB"]["names with a BUY"] == 3
           and round(summ["RB"]["top name share of BUYs"]) == 33)
        md = render(dates, complete, summ, rr1, errs, notes)
        ok("names hidden by default", "TJ" not in md and "TD" not in md)
        ok("names shown with --names", "T" in render(dates, complete, summ, rr1, errs, notes, names=True).split("analyst view")[1])
        # an RB error inside a complete session makes RR-1 FAIL
        with open(os.path.join(tmp, "shadow_4b_%s.jsonl" % d), "a") as fh:
            fh.write(json.dumps({"arm": "RB", "ticker": "TF", "error": "truncated at max_tokens"}) + "\n")
        _, _, _, rr1b, errsb, _ = build(tmp)
        ok("an RB error in a complete session -> RR-1 FAIL", rr1b == "FAIL" and errsb == 1, rr1b)
        # F-31: a later clean attempt does not erase a format error; a fixed call failure does not count
        with open(os.path.join(tmp, "shadow_4b_%s.jsonl" % d), "a") as fh:
            fh.write(json.dumps({"arm": "RB", "ticker": "TF", "signal": "HOLD", "confidence": 50}) + "\n")
            fh.write(json.dumps({"arm": "RB", "ticker": "TG", "error": "call failed: connection reset"}) + "\n")
            fh.write(json.dumps({"arm": "RB", "ticker": "TG", "signal": "HOLD", "confidence": 50}) + "\n")
        _, _, _, rr1c, errsc, notesc = build(tmp)
        ok("F-31: a re-sent name keeps its format error (RR-1 still FAIL, 1 error)",
           rr1c == "FAIL" and errsc == 1 and any("format error kept" in n for n in notesc), (rr1c, errsc))
        _, _, _, rr1d, errsd, _ = build(tmp, since=d + dt.timedelta(days=1))
        ok("F-31: --since after the failed session leaves it out of the count", errsd == 0, (rr1d, errsd))
        # F-32 (2026-12-19): the gate's readout and the all-sessions readout never share a file
        day = dt.date(2026, 12, 29)
        ok("F-32: a --since readout gets its own file name",
           report_path(day, RR1_RESTART, "x") == os.path.join("x", "rehearsal_report_2026-12-29_since2026-12-29.md")
           and report_path(day, None, "x") == os.path.join("x", "rehearsal_report_2026-12-29.md"))
        ok("DP-V44: RR-1 restarts at 2026-12-29 (F-33's fix); 12-18 is now pre-restart",
           RR1_RESTART == dt.date(2026, 12, 29)
           and "Not the gate" in render(dates, complete, summ, rr1, errs, notes, since=dt.date(2026, 12, 18)))
        ok("F-32: the all-sessions readout says it is not the gate; the --since readout does not",
           "Not the gate (DP-V44)" in render(dates, complete, summ, rr1, errs, notes)
           and "Not the gate" not in render(dates, complete, summ, rr1, errs, notes, since=RR1_RESTART)
           and "Not the gate" in render(dates, complete, summ, rr1, errs, notes,
                                        since=RR1_RESTART - dt.timedelta(days=1)))
    w = max(len(n) for n, _, _ in checks)
    for n, p, dtl in checks:
        print("  %s  %-*s  %s" % ("PASS" if p else "FAIL", w, n, dtl))
    failed = [n for n, p, _ in checks if not p]
    print("rehearsal_report selftest: %d checks, %d PASS, %d FAIL" % (len(checks), len(checks) - len(failed), len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

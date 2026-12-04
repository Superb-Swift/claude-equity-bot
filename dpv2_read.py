#!/usr/bin/env python3
"""
dpv2_read.py - DP-V2's ONE read, taken the way DP-V26 rules it.

THE RULING (DP-V26, delegated by Rob 2026-12-02 07:14 CT; claude/DP-V2_ReadDesign_
DP-V26_2026-12-02.md, unamended 07:42 CT)
    (a) The arm closed at signal date 2026-11-27, the first session its n
        condition held. Rows after it are never in this read.
    (b) Population: signal dates 2026-08-24 .. 2026-11-27. One row source
        (value_card.load_buy_rows) and one class source (value_card.
        dpv2_session_classes, each session's own exhibit on the DP-V8 basis)
        for both endpoints.
          PRIMARY    BUY, confidence >= 70 (CHECK 5), on a session with an
                     exhibit: DEMANDING vs NOT-DEMANDING (UNDEMANDING + NEUTRAL).
          SECONDARY  the flip ledger (value_card.dpv2_ledger): ADMIT->REJECT vs
                     REJECT->ADMIT. Must reproduce DP-V26's 15 rows exactly.
          Reported, never pooled: NO READ rows; UNSCORED rows (no exhibit).
    (c) A hit is the record's own +5d result. Closes as they stand on read
        night, after the chain and Checks F/H; earliest read 12-07 evening.
    (d) Estimate on rows (exact 90% Clopper-Pearson per arm; the difference).
        Test on non-overlapping windows: one-sided Fisher exact, DEMANDING
        lower, alpha 0.05.
    (e) Disposition, primary only:
          SUPPORTED     (1) DEMANDING's row hit rate is below NOT-DEMANDING's,
                        (2) Fisher p <= 0.05 on the de-overlapped primary,
                        (3) the sign of (1) holds without the regen rows,
                        (4) the sign holds with each arm's largest ticker
                            removed, one at a time.
          NOT SHOWN     (1) holds and any of (2)-(4) fails.
          NOT SUPPORTED DEMANDING's rate equals or exceeds NOT-DEMANDING's.
          (none)        the population checks of (b) fail: the tool refuses.
    (f) Fixed panels, closed list: 1 flip ledger by direction, rows and
        windows, with the net; 2 both endpoints without regen; 3 per ticker;
        4 era split at 2026-11-23; 5 market-relative (+5d minus SPY's +5d,
        context only); 6 NO READ and UNSCORED denominators.
    (g) --counts opens no outcome column; --read once, recorded; --reprint.

IMPLEMENTATION READINGS (fixed 2026-12-04, before any outcome; Rob can reverse
any of them before --read, never after)
    I-1  De-overlap is per ticker over the endpoint's rows, both arms together:
         a ticker's earliest row, then its next row dated on or after
         trading_calendar.shift_sessions(kept, 5), and so on. Each window keeps
         its own row's class. It reproduces DP-V26's 6 / 5 flip windows.
    I-2  Check (4)'s "largest ticker" is the ticker with the most rows in that
         arm, removed from that arm only. On a tie, each tied ticker is removed
         in turn and the sign must hold every time.
    I-3  If either primary arm is empty, (1) cannot be evaluated: NOT SHOWN.
         --counts says so before the read.
    I-4  The +5d result is read from the PRICE columns (Price +5d against Price
         at Signal; a BUY hits when it is higher), the DP-3C-l precedent for a
         protected read. Column K is the same number by formula: wherever its
         value is cached it must agree within 1e-9, or the read stops unshown.
    I-5  --counts writes logs\\dpv2_counts.json. --read refuses unless that
         record carries this spec, this code and the same population.
    I-6  Fisher's p is computed exactly (fractions), so p = 0.05 exactly passes
         (p <= alpha); the interval is 90% two-sided, 5% in each tail.

THE GATES OF --read (all must pass; nothing is computed or shown otherwise)
    0 run from the repo folder        4 integrity (DP-3C-bm: calendar, cross-
    1 counted as recorded (I-5)         check, outcome_sanity, trail audit)
    2 population as ruled (b)         5 committed code (exit_read_guard)
    3 read protection (DP-3C-bb)      6 not already read
    then: every population row resolved, column K in agreement (I-4), logs
    unchanged. The read is recorded (exit_read_guard.record_exit) BEFORE it is
    shown; a later run prints the record and never recomputes.

USAGE (from the repo folder)
    python dpv2_read.py --counts     counts only; Rob runs this first
    python dpv2_read.py --read       the one read, on Rob's go
    python dpv2_read.py --reprint    the recorded read, never recomputed
    python dpv2_read.py --selftest   SYNTHETIC outcomes only

Advisory-only - no orders - not financial advice.
"""

import argparse
import datetime as dt
import glob
import hashlib
import json
import math
import os
import shutil
import sys
import tempfile
from fractions import Fraction as Fr

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

D = dt.date
INSTR = "DP-V2@read"
COUNTS_RECORD = os.path.join(HERE, "logs", "dpv2_counts.json")
REQUIRED_FILES = ("dpv2_read.py", "value_card.py", "build_actionable_registry.py",
                  "exit_read_guard.py", "rulings.py", "trading_calendar.py")
ALPHA = Fr(5, 100)
CONF_TAIL = 0.05                     # 90% two-sided interval
K_TOL = 1e-9
DEMANDING = "DEMANDING"
NOT_DEMANDING = ("UNDEMANDING", "NEUTRAL")
A2R, R2A = "ADMIT->REJECT", "REJECT->ADMIT"

# --------------------------------------------------------------------------- #
# THE SPEC. Hard-coded; its SHA-256 prints in every mode and binds the read.
# --------------------------------------------------------------------------- #
SPEC = {
    "ruling": "DP-V26 (delegated, Rob 2026-12-02 07:14 CT; unamended 07:42 CT)",
    "doc": "claude/DP-V2_ReadDesign_DP-V26_2026-12-02.md",
    "window": ["2026-08-24", "2026-11-27"],
    "gate_base": 70,
    "dpv2_gate": {"DEMANDING": 75, "NEUTRAL": 70, "UNDEMANDING": 65, "NO READ": 70},
    "class_basis": "12-month ROE at r = rRF + RPM (DP-V8), each session's own exhibit",
    "primary": "BUY, conf >= 70 (CHECK 5, 6dp), session with an exhibit; DEMANDING vs UNDEMANDING+NEUTRAL",
    "secondary": "the flip ledger (value_card.dpv2_ledger), ADMIT->REJECT vs REJECT->ADMIT",
    "excluded": "NO READ (third denominator); UNSCORED (no exhibit that session)",
    "hit": "+5d: Price +5d > Price at Signal for a BUY (I-4); column K must agree where cached",
    "estimate": "row hit rate per arm, exact Clopper-Pearson 90% two-sided; difference D - ND",
    "deoverlap": "I-1: per ticker, both arms together; next row on/after shift_sessions(kept, 5)",
    "test": "one-sided Fisher exact on the de-overlapped 2x2, D lower, alpha 0.05, p <= alpha (I-6)",
    "disposition": ["SUPPORTED: (1) D < ND on rows, (2) p <= 0.05, (3) sign holds without regen, "
                    "(4) sign holds with each arm's largest ticker removed (I-2)",
                    "NOT SHOWN: (1) holds and any of (2)-(4) fails; an empty arm (I-3)",
                    "NOT SUPPORTED: D >= ND on rows",
                    "none: the population checks fail; the tool refuses"],
    "panels": ["1 flip ledger by direction, rows and windows, net", "2 both endpoints without regen",
               "3 per ticker", "4 era split at 2026-11-23 (DP-V25)",
               "5 market-relative: +5d minus SPY +5d, same session, context only",
               "6 NO READ and UNSCORED denominators"],
    "era_split": "2026-11-23",
    "expected_flips": [
        ["2026-09-25", "MSFT", 73.0, "DEMANDING", A2R, "rebuilt"],
        ["2026-09-28", "MSFT", 72.0, "DEMANDING", A2R, "rebuilt"],
        ["2026-09-29", "MSFT", 73.0, "DEMANDING", A2R, "rebuilt"],
        ["2026-09-30", "MSFT", 74.0, "DEMANDING", A2R, "rebuilt"],
        ["2026-10-20", "MSFT", 74.0, "DEMANDING", A2R, "regen"],
        ["2026-10-21", "MSFT", 73.0, "DEMANDING", A2R, "regen"],
        ["2026-10-22", "MSFT", 72.0, "DEMANDING", A2R, "regen"],
        ["2026-10-23", "MSFT", 72.0, "DEMANDING", A2R, "regen"],
        ["2026-10-26", "MSFT", 72.0, "DEMANDING", A2R, "regen"],
        ["2026-10-27", "MSFT", 72.0, "DEMANDING", A2R, "regen"],
        ["2026-10-28", "MSFT", 73.0, "DEMANDING", A2R, "rebuilt"],
        ["2026-11-04", "FTI", 68.0, "UNDEMANDING", R2A, "rebuilt"],
        ["2026-11-09", "FTI", 68.0, "UNDEMANDING", R2A, "rebuilt"],
        ["2026-11-27", "FTI", 68.0, "UNDEMANDING", R2A, "live"],
        ["2026-11-27", "SND", 66.0, "UNDEMANDING", R2A, "live"],
    ],
    "expected_flip_windows": {
        "all": [["2026-09-25", "MSFT"], ["2026-10-20", "MSFT"], ["2026-10-27", "MSFT"],
                ["2026-11-04", "FTI"], ["2026-11-27", "FTI"], ["2026-11-27", "SND"]],
        "no_regen": [["2026-09-25", "MSFT"], ["2026-10-28", "MSFT"],
                     ["2026-11-04", "FTI"], ["2026-11-27", "FTI"], ["2026-11-27", "SND"]],
    },
}
SINCE, CLOSE = (D.fromisoformat(x) for x in SPEC["window"])
ERA_SPLIT = D.fromisoformat(SPEC["era_split"])


def _canon(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), default=str)


def spec_sha(spec=None):
    return hashlib.sha256(_canon(spec or SPEC).encode("utf-8")).hexdigest()


def file_sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# --------------------------------------------------------------------------- #
# Exact statistics (no scipy)
# --------------------------------------------------------------------------- #
def fisher_less(a, b, c, d):
    """One-sided Fisher exact p, EXACT (a Fraction): P(X <= a), X the first
    row's hits under the hypergeometric with the table's margins. Rows: arm 1
    (hits a, misses b), arm 2 (hits c, misses d). Alternative: arm 1 lower."""
    n1, n2, k = a + b, c + d, a + c
    if n1 == 0 or n2 == 0:
        return Fr(1)
    tot = math.comb(n1 + n2, k)
    lo = max(0, k - n2)
    return Fr(sum(math.comb(n1, x) * math.comb(n2, k - x) for x in range(lo, a + 1)), tot)


def min_attainable_p(n1, n2):
    """The smallest one-sided p any outcome could give with these window
    counts (arm 1 lower). Counts only: tells before the read whether (2) can pass."""
    if n1 == 0 or n2 == 0:
        return Fr(1)
    best = Fr(1)
    for k in range(n1 + n2 + 1):
        a = max(0, k - n2)
        if a > n1:
            continue
        best = min(best, fisher_less(a, n1 - a, k - a, n2 - (k - a)))
    return best


def _binom_cdf(k, n, p):
    """P(X <= k), X ~ Bin(n, p), in log space."""
    if p <= 0:
        return 1.0
    if p >= 1:
        return 1.0 if k >= n else 0.0
    lp, lq = math.log(p), math.log1p(-p)
    terms = [math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * lp + (n - i) * lq
             for i in range(0, k + 1)]
    m = max(terms)
    return min(1.0, math.exp(m) * sum(math.exp(t - m) for t in terms))


def clopper_pearson(k, n, tail=CONF_TAIL):
    """Exact two-sided interval for k of n, `tail` in each tail (0.05 -> 90%)."""
    if n == 0:
        return None, None

    def solve(f):                                    # f increasing in p; root by bisection
        lo, hi = 0.0, 1.0
        for _ in range(200):
            mid = (lo + hi) / 2
            if f(mid) < 0:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2
    lower = 0.0 if k == 0 else solve(lambda p: (1 - _binom_cdf(k - 1, n, p)) - tail)
    upper = 1.0 if k == n else solve(lambda p: tail - _binom_cdf(k, n, p))
    return lower, upper


# --------------------------------------------------------------------------- #
# The population (counts only: no outcome column is opened here)
# --------------------------------------------------------------------------- #
def deoverlap(rows):
    """I-1. rows: dicts with date and ticker. Returns the kept rows, ordered."""
    import trading_calendar as cal
    kept, last = [], {}
    for r in sorted(rows, key=lambda x: (x["ticker"], x["date"])):
        prev = last.get(r["ticker"])
        if prev is None or r["date"] >= cal.shift_sessions(prev, 5):
            kept.append(r)
            last[r["ticker"]] = r["date"]
    return sorted(kept, key=lambda x: (x["date"], x["ticker"]))


def spec_constants_ok():
    """The card's constants must equal the spec's: one definition, two readers."""
    import value_card as vc
    bad = []
    if vc.DPV2_SINCE != SINCE:
        bad.append("DPV2_SINCE %s != %s" % (vc.DPV2_SINCE, SINCE))
    if getattr(vc, "DPV2_CLOSE", None) != CLOSE:
        bad.append("DPV2_CLOSE %s != %s" % (getattr(vc, "DPV2_CLOSE", None), CLOSE))
    if vc.DPV2_GATE != SPEC["dpv2_gate"] or vc.DPV2_BASE_GATE != SPEC["gate_base"]:
        bad.append("DPV2_GATE / DPV2_BASE_GATE differ from the spec")
    return (not bad), ("value_card's DP-V2 constants equal the spec" if not bad else "; ".join(bad))


def real_classes(root):
    """(cls_ttm, regen) from the card's own class source, for the window."""
    import value_card as vc
    exhibits = vc.find_exhibits(root)
    basis = vc.TTMBasis(root)
    series = vc.load_rrf_series(root)
    cls_ttm, _c9, _co, _rate, regen = vc.dpv2_session_classes(exhibits, basis, series, SINCE, CLOSE)
    return cls_ttm, regen


def build_population(buy_rows, cls_ttm, regen):
    """Both endpoints from ONE row list and ONE class map. buy_rows: (date,
    ticker, conf) BUY rows as value_card.load_buy_rows returns them."""
    import value_card as vc
    from build_actionable_registry import clears_check5
    rows = sorted(r for r in buy_rows if SINCE <= r[0] <= CLOSE)
    label = vc._regen_label(vc._label_v8, set(regen))
    fl, un_fl = vc.dpv2_ledger(rows, cls_ttm, label=label)
    flips = [dict(date=d, ticker=tk, conf=c, cls=cl, flip=f, src=s) for d, tk, c, cl, f, s in fl]
    primary, noread, unscored = [], [], []
    for d, tk, c in rows:
        if not clears_check5("BUY", c):
            continue
        if d not in cls_ttm:
            unscored.append(dict(date=d, ticker=tk, conf=c, cls="UNSCORED", src="unscored"))
            continue
        cls = cls_ttm[d].get(tk, "NO READ")
        rec = dict(date=d, ticker=tk, conf=c, cls=cls, src=label(d))
        (noread if cls == "NO READ" else primary).append(rec)
    digest_rows = sorted([str(d), tk, round(float(c), 6),
                          ("UNSCORED" if d not in cls_ttm else cls_ttm[d].get(tk, "NO READ")),
                          ("unscored" if d not in cls_ttm else label(d))] for d, tk, c in rows)
    return dict(rows=rows, primary=primary, noread=noread, unscored=unscored, flips=flips,
                unscored_flips=[dict(date=u[0], ticker=u[1], conf=u[2], hint=u[3]) for u in un_fl],
                digest=hashlib.sha256(_canon(digest_rows).encode("utf-8")).hexdigest())


def check_population(pop, spec=None):
    """DP-V26 (b): the flip ledger must reproduce the ruled rows and windows
    EXACTLY, before any outcome column is opened. Returns (ok, detail)."""
    spec = spec or SPEC
    got = [[str(f["date"]), f["ticker"], float(f["conf"]), f["cls"], f["flip"], f["src"]] for f in pop["flips"]]
    want = [list(x) for x in spec["expected_flips"]]
    if got != want:
        extra = [g for g in got if g not in want]
        miss = [w for w in want if w not in got]
        return False, ("flip ledger differs from DP-V26 (b): %d found vs %d ruled; not ruled %s; missing %s"
                       % (len(got), len(want), extra[:3], miss[:3]))
    w_all = [[str(r["date"]), r["ticker"]] for r in deoverlap(pop["flips"])]
    w_nr = [[str(r["date"]), r["ticker"]] for r in deoverlap([f for f in pop["flips"] if f["src"] != "regen"])]
    if w_all != spec["expected_flip_windows"]["all"] or w_nr != spec["expected_flip_windows"]["no_regen"]:
        return False, "flip windows differ from DP-V26 (d): all %s, no regen %s" % (w_all, w_nr)
    tk = sorted({f["ticker"] for f in pop["flips"]})
    n_regen = sum(1 for f in pop["flips"] if f["src"] == "regen")
    return True, ("flip ledger reproduces DP-V26 exactly: %d rows, %d tickers (%s), %d regen, windows %d / %d "
                  "without regen" % (len(got), len(tk), ", ".join(tk), n_regen, len(w_all), len(w_nr)))


def arms(rows):
    return ([r for r in rows if r["cls"] == DEMANDING], [r for r in rows if r["cls"] in NOT_DEMANDING])


def _tcount(rows):
    out = {}
    for r in rows:
        out[r["ticker"]] = out.get(r["ticker"], 0) + 1
    return out


def largest(rows):
    """I-2: the ticker(s) with the most rows, ties all returned, sorted."""
    tc = _tcount(rows)
    if not tc:
        return []
    m = max(tc.values())
    return sorted(t for t, n in tc.items() if n == m)


def feasibility(pop):
    """Counts only: can each of (1)-(4) pass at all, whatever the outcomes?"""
    d_rows, nd_rows = arms(pop["primary"])
    win = deoverlap(pop["primary"])
    dw, ndw = arms(win)
    out, notes = {}, []
    out["arms_nonempty"] = bool(d_rows) and bool(nd_rows)
    if not out["arms_nonempty"]:
        notes.append("an arm is empty: (1) cannot be evaluated (I-3)")
    mp = min_attainable_p(len(dw), len(ndw))
    out["min_p"] = mp
    out["c2_possible"] = mp <= ALPHA
    if not out["c2_possible"]:
        notes.append("(2) cannot pass: the smallest attainable p on %d / %d windows is %.4f" % (
            len(dw), len(ndw), float(mp)))
    dn, ndn = arms([r for r in pop["primary"] if r["src"] != "regen"])
    out["c3_possible"] = bool(dn) and bool(ndn)
    if not out["c3_possible"]:
        notes.append("(3) cannot pass: removing the regen rows empties an arm")
    c4 = True
    for nm, rows in (("DEMANDING", d_rows), ("NOT-DEMANDING", nd_rows)):
        for t in largest(rows):
            if not [r for r in rows if r["ticker"] != t]:
                c4 = False
                notes.append("(4) cannot pass: removing %s empties the %s arm" % (t, nm))
    out["c4_possible"] = c4
    out["max_disposition"] = ("SUPPORTED is possible" if all(
        out[k] for k in ("arms_nonempty", "c2_possible", "c3_possible", "c4_possible"))
        else "at most NOT SHOWN")
    out["notes"] = notes
    return out


# --------------------------------------------------------------------------- #
# Master readers. load_identity and value_card.load_buy_rows open no outcome
# column; load_outcomes is called by --read only, after every gate passes.
# --------------------------------------------------------------------------- #
def load_identity(master):
    """{(date, ticker)} for every master row, and the newest cohort. Reads the
    date and ticker columns only."""
    import openpyxl
    from build_actionable_registry import SIGNALS_SHEET, FIRST_DATA_ROW, LAST_DATA_ROW_CAP, as_date
    wb = openpyxl.load_workbook(master, data_only=True, read_only=True)
    ws = wb[SIGNALS_SHEET]
    out, blank = set(), 0
    for vals in ws.iter_rows(min_row=FIRST_DATA_ROW, max_row=LAST_DATA_ROW_CAP, min_col=1, max_col=2,
                             values_only=True):
        d = as_date(vals[0])
        if d is None:
            blank += 1
            if blank >= 25:
                break
            continue
        blank = 0
        out.add((d, str(vals[1] or "").strip().upper()))
    wb.close()
    return out, (max(d for d, _ in out) if out else None)


def load_outcomes(master, keys):
    """{(date, ticker): dict(p0, p5, k)} for the requested rows only. --read only."""
    import openpyxl
    from build_actionable_registry import (SIGNALS_SHEET, FIRST_DATA_ROW, LAST_DATA_ROW_CAP, COL, as_date)
    keys = set(keys)
    wb = openpyxl.load_workbook(master, data_only=True, read_only=True)
    ws = wb[SIGNALS_SHEET]
    out, blank = {}, 0
    for vals in ws.iter_rows(min_row=FIRST_DATA_ROW, max_row=LAST_DATA_ROW_CAP, min_col=1, max_col=COL["r5"],
                             values_only=True):
        d = as_date(vals[COL["date"] - 1])
        if d is None:
            blank += 1
            if blank >= 25:
                break
            continue
        blank = 0
        key = (d, str(vals[COL["ticker"] - 1] or "").strip().upper())
        if key in keys:
            out[key] = dict(p0=vals[COL["p0"] - 1], p5=vals[COL["p5"] - 1], k=vals[COL["r5"] - 1])
    wb.close()
    return out


def _ret(o):
    if not o:
        return None
    p0, p5 = o.get("p0"), o.get("p5")
    if isinstance(p0, (int, float)) and p0 and isinstance(p5, (int, float)):
        return (p5 - p0) / p0
    return None


def attach_outcomes(pop, outc):
    """Adds ret5, hit and SPY's ret5 to every population row. Returns
    (ok, detail, notes): not ok when a row is unresolved or column K disagrees."""
    every = pop["primary"] + pop["flips"] + pop["noread"] + pop["unscored"]
    unresolved, disagree, k_missing = [], [], 0
    for r in every:
        o = outc.get((r["date"], r["ticker"]))
        r["ret5"] = _ret(o)
        if r["ret5"] is None:
            unresolved.append("%s %s" % (r["ticker"], r["date"]))
            continue
        r["hit"] = r["ret5"] > 0
        k = (o or {}).get("k")
        if isinstance(k, (int, float)) and not isinstance(k, bool):
            if abs(k - r["ret5"]) > K_TOL:
                disagree.append("%s %s (K %.6f, prices %.6f)" % (r["ticker"], r["date"], k, r["ret5"]))
        else:
            k_missing += 1
        r["spy"] = _ret(outc.get((r["date"], "SPY")))
        r["excess"] = None if r["spy"] is None else r["ret5"] - r["spy"]
    if unresolved:
        return False, "unresolved population row(s): %s; the read waits" % ", ".join(unresolved[:6]), k_missing
    if disagree:
        return False, "column K disagrees with the prices on %s; run Check H, repair, re-run" % (
            ", ".join(disagree[:4])), k_missing
    return True, "every population row resolved; column K agrees wherever cached", k_missing


# --------------------------------------------------------------------------- #
# The read (outcomes attached)
# --------------------------------------------------------------------------- #
def tally(rows):
    n = len(rows)
    h = sum(1 for r in rows if r.get("hit"))
    return n, h, (Fr(h, n) if n else None)


def disposition(primary):
    """DP-V26 (e) with I-2 and I-3. primary: rows with cls, src, ticker, hit.
    Returns (disposition, checks, detail)."""
    d_rows, nd_rows = arms(primary)
    checks, detail = {}, {}
    if not d_rows or not nd_rows:
        checks["1"] = None
        return "NOT SHOWN", checks, dict(why="an arm is empty: (1) cannot be evaluated (I-3)")
    _, _, rd = tally(d_rows)
    _, _, rn = tally(nd_rows)
    checks["1"] = rd < rn
    detail["1"] = "DEMANDING %s vs NOT-DEMANDING %s" % (_pct(rd), _pct(rn))
    if not checks["1"]:
        return "NOT SUPPORTED", checks, dict(detail, why="DEMANDING's hit rate equals or exceeds NOT-DEMANDING's")
    dw, ndw = arms(deoverlap(primary))
    nd1, hd1, _ = tally(dw)
    nd2, hd2, _ = tally(ndw)
    p = fisher_less(hd1, nd1 - hd1, hd2, nd2 - hd2)
    checks["2"] = p <= ALPHA
    detail["2"] = "Fisher one-sided p = %.4f on windows %d/%d vs %d/%d" % (float(p), hd1, nd1, hd2, nd2)
    dn, ndn = arms([r for r in primary if r["src"] != "regen"])
    if dn and ndn:
        checks["3"] = tally(dn)[2] < tally(ndn)[2]
        detail["3"] = "without regen: %s vs %s" % (_pct(tally(dn)[2]), _pct(tally(ndn)[2]))
    else:
        checks["3"] = False
        detail["3"] = "without regen an arm is empty"
    c4, parts = True, []
    for nm, rows, other, first in (("DEMANDING", d_rows, nd_rows, True), ("NOT-DEMANDING", nd_rows, d_rows, False)):
        for t in largest(rows):
            left = [r for r in rows if r["ticker"] != t]
            if not left:
                c4 = False
                parts.append("%s out of %s: the arm empties" % (t, nm))
                continue
            a, b = (tally(left)[2], tally(other)[2]) if first else (tally(other)[2], tally(left)[2])
            ok = a < b
            c4 = c4 and ok
            parts.append("%s out of %s: %s vs %s %s" % (t, nm, _pct(a), _pct(b), "holds" if ok else "FAILS"))
    checks["4"] = c4
    detail["4"] = "; ".join(parts)
    disp = "SUPPORTED" if all(checks[k] for k in ("2", "3", "4")) else "NOT SHOWN"
    return disp, checks, dict(detail, p=str(p))


def _pct(x, nd=1):
    return "—" if x is None else ("%." + str(nd) + "f%%") % (100 * float(x))


def _rate_s(rows):
    n, h, r = tally(rows)
    return "%d/%d = %s" % (h, n, _pct(r)) if n else "0 rows"


def _ci_s(rows):
    n, h, _ = tally(rows)
    lo, hi = clopper_pearson(h, n)
    return "—" if lo is None else "[%s, %s]" % (_pct(lo), _pct(hi))


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return (sum(xs) / len(xs)) if xs else None


def _flip_net(rows):
    a2r = [r for r in rows if r["flip"] == A2R]
    r2a = [r for r in rows if r["flip"] == R2A]
    right = sum(1 for r in a2r if not r["hit"]) + sum(1 for r in r2a if r["hit"])
    wrong = sum(1 for r in a2r if r["hit"]) + sum(1 for r in r2a if not r["hit"])
    return a2r, r2a, right, wrong


DISP_MEANS = {
    "SUPPORTED": ("DP-V2 is ELIGIBLE for an activation ruling, which is Rob's. Nothing activates. "
                  "Memo 7's costs stand: the era stamp changes, the series split, the cohort clock resets."),
    "NOT SHOWN": ("DP-V2 is not activated. The instrument keeps printing as context. The arm is closed: "
                  "not re-read, not extended."),
    "NOT SUPPORTED": ("DP-V2 is not activated. The instrument keeps printing as context. The arm is closed: "
                      "not re-read, not extended."),
}


def render_counts(pop, feas, gates, hdr):
    L = []
    L.append("=" * 100)
    L.append("DP-V2 READ -- COUNTS ONLY (DP-V26). No outcome column is opened in this mode.")
    L.append("=" * 100)
    L.extend(hdr)
    L.append("")
    L.extend(gates)
    L.append("")
    d_rows, nd_rows = arms(pop["primary"])
    win = deoverlap(pop["primary"])
    dw, ndw = arms(win)
    dn, ndn = arms([r for r in pop["primary"] if r["src"] != "regen"])
    dnw, ndnw = arms(deoverlap([r for r in pop["primary"] if r["src"] != "regen"]))
    L.append("PRIMARY -- BUY >= 70 with a class, %s .. %s" % (SINCE, CLOSE))
    L.append("  %-15s %6s %8s %6s %8s   %s" % ("arm", "rows", "windows", "rows*", "windows*", "tickers (rows)"))
    for nm, rows, w, rn, wn in (("DEMANDING", d_rows, dw, dn, dnw), ("NOT-DEMANDING", nd_rows, ndw, ndn, ndnw)):
        tc = _tcount(rows)
        L.append("  %-15s %6d %8d %6d %8d   %s" % (nm, len(rows), len(w), len(rn), len(wn),
                                                ", ".join("%s %d" % (t, tc[t]) for t in sorted(tc)) or "none"))
    L.append("  (* without regen rows)   NOT-DEMANDING = UNDEMANDING %d + NEUTRAL %d" % (
        sum(1 for r in nd_rows if r["cls"] == "UNDEMANDING"), sum(1 for r in nd_rows if r["cls"] == "NEUTRAL")))
    L.append("  largest ticker by arm (I-2): DEMANDING %s; NOT-DEMANDING %s" % (
        ", ".join(largest(d_rows)) or "none", ", ".join(largest(nd_rows)) or "none"))
    L.append("  NO READ rows %d (%s)   UNSCORED rows %d (%s)" % (
        len(pop["noread"]), ", ".join(sorted(_tcount(pop["noread"]))) or "none",
        len(pop["unscored"]), ", ".join("%s %s" % (r["ticker"], r["date"]) for r in pop["unscored"]) or "none"))
    L.append("  era split (DP-V25, context): rows before %s D %d / ND %d; from it D %d / ND %d" % (
        ERA_SPLIT, sum(1 for r in d_rows if r["date"] < ERA_SPLIT), sum(1 for r in nd_rows if r["date"] < ERA_SPLIT),
        sum(1 for r in d_rows if r["date"] >= ERA_SPLIT), sum(1 for r in nd_rows if r["date"] >= ERA_SPLIT)))
    L.append("")
    L.append("WHAT THE READ CAN REACH (counts only, before any outcome)")
    L.append("  smallest attainable Fisher p on %d / %d windows: %.4f -> check (2) %s" % (
        len(dw), len(ndw), float(feas["min_p"]), "CAN pass" if feas["c2_possible"] else "CANNOT pass"))
    L.append("  check (3) without regen: %s   check (4) largest ticker out: %s" % (
        "can pass" if feas["c3_possible"] else "CANNOT pass", "can pass" if feas["c4_possible"] else "CANNOT pass"))
    for n in feas["notes"]:
        L.append("  - " + n)
    L.append("  MAXIMUM DISPOSITION: %s" % feas["max_disposition"])
    L.append("")
    L.append("SECONDARY -- the flip ledger (descriptive by construction)")
    for f in pop["flips"]:
        L.append("  %s  %-5s BUY %3.0f  %-11s %-14s %s" % (f["date"], f["ticker"], f["conf"], f["cls"], f["flip"], f["src"]))
    for u in pop["unscored_flips"]:
        L.append("  %s  %-5s BUY %3.0f  UNSCORED (hint %s), not counted" % (u["date"], u["ticker"], u["conf"], u["hint"]))
    fw = deoverlap(pop["flips"])
    fa, fr = [f for f in fw if f["flip"] == A2R], [f for f in fw if f["flip"] == R2A]
    L.append("  windows: %s %d, %s %d; smallest attainable p %.4f (no test is taken on it)" % (
        A2R, len(fa), R2A, len(fr), float(min_attainable_p(len(fa), len(fr)))))
    return L


def render_read(pop, R, gates, hdr):
    L = []
    L.append("=" * 100)
    L.append("DP-V2 READ -- THE ONE READ (DP-V26). Recorded before it was shown.")
    L.append("=" * 100)
    L.extend(hdr)
    L.append("")
    L.extend(gates)
    L.append("  %s; column K cached on %d of %d rows (I-4)" % (R["resolve_note"], R["n_rows"] - R["k_missing"],
                                                              R["n_rows"]))
    L.append("")
    prim = pop["primary"]
    d_rows, nd_rows = arms(prim)
    win = deoverlap(prim)
    dw, ndw = arms(win)
    L.append("PRIMARY -- gate-cleared BUY (>= 70) with a class, %s .. %s, +5d" % (SINCE, CLOSE))
    L.append("  %-15s %-22s %-18s %-18s" % ("arm", "rows: hits", "90% interval", "windows: hits"))
    for nm, rows, w in (("DEMANDING", d_rows, dw), ("NOT-DEMANDING", nd_rows, ndw)):
        L.append("  %-15s %-22s %-18s %-18s" % (nm, _rate_s(rows), _ci_s(rows), _rate_s(w)))
    rd, rn = tally(d_rows)[2], tally(nd_rows)[2]
    L.append("  difference DEMANDING - NOT-DEMANDING (rows): %s" % (
        "—" if rd is None or rn is None else "%+.1f pt" % (100 * float(rd - rn))))
    L.append("")
    L.append("  (1) DEMANDING below NOT-DEMANDING on rows: %s  %s" % (
        {True: "YES", False: "NO", None: "n/a"}[R["checks"].get("1")], R["detail"].get("1", R["detail"].get("why", ""))))
    for k, txt in (("2", "Fisher p <= 0.05 on windows"), ("3", "sign holds without regen"),
                   ("4", "sign holds, largest ticker out")):
        if k in R["checks"]:
            L.append("  (%s) %s: %s  %s" % (k, txt, "PASS" if R["checks"][k] else "FAIL", R["detail"].get(k, "")))
    L.append("")
    L.append("  DISPOSITION: %s" % R["disp"])
    L.append("  " + DISP_MEANS[R["disp"]])
    L.append("")
    L.append("PANEL 1 -- the flip ledger by direction (descriptive; no test). A reject is right on a miss,")
    L.append("  an admit on a hit; NET = right - wrong.")
    for basis, rows in (("rows", pop["flips"]), ("windows", deoverlap(pop["flips"]))):
        a2r, r2a, right, wrong = _flip_net(rows)
        L.append("  %-8s %s %d: hit %d, miss %d | %s %d: hit %d, miss %d | "
                 "right %d, wrong %d, NET %+d" % (
                     basis, A2R, len(a2r), sum(r["hit"] for r in a2r), sum(not r["hit"] for r in a2r),
                     R2A, len(r2a), sum(r["hit"] for r in r2a), sum(not r["hit"] for r in r2a), right, wrong,
                     right - wrong))
    L.append("")
    L.append("PANEL 2 -- both endpoints without regen rows")
    pn = [r for r in prim if r["src"] != "regen"]
    dn, ndn = arms(pn)
    dnw, ndnw = arms(deoverlap(pn))
    L.append("  primary  DEMANDING %s (windows %s) | NOT-DEMANDING %s (windows %s)" % (
        _rate_s(dn), _rate_s(dnw), _rate_s(ndn), _rate_s(ndnw)))
    fn = [f for f in pop["flips"] if f["src"] != "regen"]
    a2r, r2a, right, wrong = _flip_net(fn)
    L.append("  flips    %s %s | %s %s | NET %+d" % (A2R, _rate_s(a2r), R2A, _rate_s(r2a), right - wrong))
    L.append("")
    L.append("PANEL 3 -- per ticker (rows / windows / class / hits)")
    wkeys = {(r["date"], r["ticker"]) for r in win}
    for t in sorted({r["ticker"] for r in prim}):
        tr = [r for r in prim if r["ticker"] == t]
        cl = {}
        for r in tr:
            cl[r["cls"]] = cl.get(r["cls"], 0) + 1
        tw = [r for r in tr if (r["date"], r["ticker"]) in wkeys]
        L.append("  primary %-5s rows %3d  windows %2d  %-34s hits rows %s, windows %s" % (
            t, len(tr), len(tw), ", ".join("%s %d" % (k, cl[k]) for k in sorted(cl)), _rate_s(tr), _rate_s(tw)))
    fwk = {(r["date"], r["ticker"]) for r in deoverlap(pop["flips"])}
    for t in sorted({f["ticker"] for f in pop["flips"]}):
        tr = [f for f in pop["flips"] if f["ticker"] == t]
        tw = [f for f in tr if (f["date"], f["ticker"]) in fwk]
        L.append("  flips   %-5s rows %3d  windows %2d  %-34s hits rows %s, windows %s" % (
            t, len(tr), len(tw), "%s %s" % (tr[0]["cls"], tr[0]["flip"]), _rate_s(tr), _rate_s(tw)))
    L.append("")
    L.append("PANEL 4 -- era split at %s (DP-V25), context" % ERA_SPLIT)
    for nm, sel in (("before", lambda r: r["date"] < ERA_SPLIT), ("from", lambda r: r["date"] >= ERA_SPLIT)):
        a, b = arms([r for r in prim if sel(r)])
        L.append("  %-6s DEMANDING %s | NOT-DEMANDING %s | flips %s" % (
            nm, _rate_s(a), _rate_s(b), _rate_s([f for f in pop["flips"] if sel(f)])))
    L.append("")
    L.append("PANEL 5 -- market-relative: +5d minus SPY's +5d, same session (context; changes no disposition)")
    for nm, rows in (("DEMANDING", d_rows), ("NOT-DEMANDING", nd_rows),
                     (A2R, [f for f in pop["flips"] if f["flip"] == A2R]),
                     (R2A, [f for f in pop["flips"] if f["flip"] == R2A])):
        ex = [r["excess"] for r in rows if r.get("excess") is not None]
        L.append("  %-15s mean excess %s over %d of %d rows (mean raw %s, mean SPY %s)" % (
            nm, _pct(_mean(ex), 2), len(ex), len(rows), _pct(_mean([r["ret5"] for r in rows]), 2),
            _pct(_mean([r["spy"] for r in rows if r.get("spy") is not None]), 2)))
    L.append("")
    L.append("PANEL 6 -- NO READ and UNSCORED (third denominators; never pooled)")
    L.append("  NO READ  %s   UNSCORED %s" % (_rate_s(pop["noread"]), _rate_s(pop["unscored"])))
    L.append("")
    L.append("APPENDIX -- every population row (W: P = a primary window, F = a flip-ledger window)")
    L.append("  %-10s %-5s %4s %-11s %-14s %-8s %-2s %8s %4s %8s %8s" % (
        "date", "tk", "conf", "class", "flip", "source", "W", "+5d", "hit", "SPY", "excess"))
    fkeys = {(f["date"], f["ticker"]): f["flip"] for f in pop["flips"]}
    allr = sorted({(r["date"], r["ticker"]): r for r in prim + pop["flips"] + pop["noread"] + pop["unscored"]}.values(),
                  key=lambda r: (r["date"], r["ticker"]))
    for r in allr:
        k = (r["date"], r["ticker"])
        L.append("  %-10s %-5s %4.0f %-11s %-14s %-8s %-2s %8s %4s %8s %8s" % (
            r["date"], r["ticker"], r["conf"], r["cls"], fkeys.get(k, ""), r["src"],
            ("P" if k in wkeys else "") + ("F" if k in fwk else ""), _pct(r["ret5"], 2), "YES" if r["hit"] else "NO",
            _pct(r.get("spy"), 2), _pct(r.get("excess"), 2)))
    L.append("")
    L.append("Advisory-only - no orders - not financial advice.")
    return L


# --------------------------------------------------------------------------- #
# Driver. `env` makes every outside dependency injectable for the selftest.
# --------------------------------------------------------------------------- #
def default_env(tracker, logs_glob):
    import exit_read_guard as guard
    import rulings
    return dict(
        root=HERE, tracker=tracker, logs_glob=logs_glob, counts_path=COUNTS_RECORD,
        exit_path=rulings.EXIT_READINGS_PATH, readings_path=rulings.READINGS_PATH,
        md_dir=HERE, today=dt.date.today(), now=lambda: dt.datetime.now().isoformat(timespec="seconds"),
        classes=real_classes, buy_rows=None, outcomes=load_outcomes, identity=load_identity,
        gate_cwd=guard.gate_cwd, gate_integrity=guard.gate_integrity,
        gate_git=lambda: guard.gate_git_strict(list(REQUIRED_FILES)), git_head=guard.git_head,
        code_files=dict(tool=os.path.join(HERE, "dpv2_read.py"), value_card=os.path.join(HERE, "value_card.py")))


def code_shas(env):
    return {k: file_sha(p) for k, p in sorted(env["code_files"].items())}


def _header(env, snap, newest, shas):
    return ["spec sha256 %s" % spec_sha(),
            "code sha256 " + "  ".join("%s %s" % (k, v[:16]) for k, v in shas.items()),
            "master %s (sha256 %s)   newest cohort %s" % (snap["master_src"], snap["master_sha"][:16], newest)]


def _load_records(env):
    import exit_read_guard as guard
    return guard.load_exit_records([INSTR], [env["exit_path"], env["readings_path"]])


def reprint(env):
    try:
        prior = _load_records(env)
    except (OSError, ValueError) as exc:
        print("STOP: a readings file is unreadable (%s)." % exc)
        return 2
    if not prior.get(INSTR):
        print("DP-V2's read is NOT on the record. Nothing to reprint.")
        return 1
    det = prior[INSTR][0]["detail"]
    print("DP-V2 READ IS ON THE RECORD (taken %s); printed, never recomputed." % det.get("recorded_at"))
    print(det.get("text", ""))
    md = det.get("md")
    if md and not os.path.exists(md) and det.get("text"):
        with open(md, "w", encoding="utf-8") as fh:
            fh.write(det["text"] + "\n")
        print("write-up %s was missing: restored from the record" % md)
    return 0


def run(mode, env):
    import exit_read_guard as guard
    if mode == "reprint":
        return reprint(env)
    try:
        prior = _load_records(env)
    except (OSError, ValueError) as exc:
        print("STOP: a readings file is unreadable (%s). Nothing read." % exc)
        return 2
    if prior.get(INSTR):
        print("DP-V2's read is already on the record; --reprint shows it. Nothing recomputed.")
        return 0 if mode == "counts" else 1
    work = tempfile.mkdtemp(prefix="dpv2_read_")
    try:
        return _run(mode, env, guard, work)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _run(mode, env, guard, work):
    try:
        paths = sorted(glob.glob(env["logs_glob"]))
        snap = guard.snapshot(env["tracker"], paths, work)
        ok_c, det_c = spec_constants_ok()
        buy = env["buy_rows"](snap["master"]) if env["buy_rows"] else None
        if buy is None:
            import value_card as vc
            buy = vc.load_buy_rows(snap["master"], SINCE)
        cls_ttm, regen = env["classes"](env["root"])
        pop = build_population(buy, cls_ttm, regen)
        ident, newest = env["identity"](snap["master"])
        shas = code_shas(env)
    except Exception as exc:                                       # noqa: BLE001
        print("DP-V2 READ COULD NOT RUN: %s: %s" % (exc.__class__.__name__, exc))
        return 2
    ok_p, det_p = check_population(pop)
    if not ok_c:
        ok_p, det_p = False, det_c + "; " + det_p
    import trading_calendar as cal
    every = pop["primary"] + pop["flips"] + pop["noread"] + pop["unscored"]
    res = [cal.shift_sessions(r["date"], 5) for r in every]
    import rulings
    ok_r, last = rulings.read_protection(res, newest)
    det_r = ("every resolving close (last %s) predates the newest cohort %s" % (last, newest) if ok_r else
             "the %s close is not yet log-verified (newest cohort %s): the read must wait" % (last, newest))
    hdr = _header(env, snap, newest, shas)
    feas = feasibility(pop)
    if mode == "counts":
        gates = [("0 run from the repo folder", *env["gate_cwd"]()),
                 ("2 population as ruled (b)", ok_p, det_p),
                 ("3 read protection (DP-3C-bb), status only", ok_r, det_r)]
        print("\n".join(render_counts(pop, feas, guard.gate_lines(gates), hdr)))
        if not ok_p:
            print("\nREFUSED: the population is not the one DP-V26 ruled. No read can be taken; nothing recorded.")
            return 2
        rec = dict(spec_sha=spec_sha(), code=shas, digest=pop["digest"], master_sha=snap["master_sha"],
                   taken_at=env["now"](), newest_cohort=str(newest), max_disposition=feas["max_disposition"],
                   primary=dict(zip(("demanding", "not_demanding"), [len(a) for a in arms(pop["primary"])])),
                   windows=dict(zip(("demanding", "not_demanding"),
                                    [len(a) for a in arms(deoverlap(pop["primary"]))])),
                   noread=len(pop["noread"]), unscored=len(pop["unscored"]), flips=len(pop["flips"]))
        try:
            os.makedirs(os.path.dirname(env["counts_path"]), exist_ok=True)
            with open(env["counts_path"], "w", encoding="utf-8") as fh:
                json.dump(rec, fh, indent=2, sort_keys=True)
        except OSError as exc:
            print("\nCounts NOT recorded (%s): --read will refuse until --counts writes its record." % exc)
            return 2
        print("\nCounts recorded in %s (%s). Next: Rob checks the 15 / 3 / 6 and the primary's counts, "
              "then says go; then --read, once." % (env["counts_path"], rec["taken_at"]))
        return 0
    # ---- --read ----------------------------------------------------------
    try:
        with open(env["counts_path"], encoding="utf-8") as fh:
            crec = json.load(fh)
        bad = [k for k, a, b in (("spec", crec.get("spec_sha"), spec_sha()), ("code", crec.get("code"), shas),
                                 ("population", crec.get("digest"), pop["digest"])) if a != b]
        ok_1 = not bad
        det_1 = ("as counted %s: same spec, code and population" % crec.get("taken_at") if ok_1 else
                 "changed since --counts (%s): run --counts again and re-check" % ", ".join(bad))
    except (OSError, ValueError) as exc:
        ok_1, det_1 = False, "no counts record (%s): run --counts first" % exc.__class__.__name__
    gates = [("0 run from the repo folder", *env["gate_cwd"]()),
             ("1 counted as recorded (I-5)", ok_1, det_1),
             ("2 population as ruled (b)", ok_p, det_p),
             ("3 read protection (DP-3C-bb)", ok_r, det_r)]
    if guard.all_ok(gates):
        newest_log = max(paths) if paths else None
        gates.append(("4 integrity (DP-3C-bm)", *env["gate_integrity"](snap["master"], env["logs_glob"], newest_log)))
        ok5, det5, blobs = env["gate_git"]()
        gates.append(("5 committed code", ok5, det5))
        gates.append(("6 not already read", *guard.gate_not_recorded([INSTR], [env["exit_path"], env["readings_path"]])))
    else:
        blobs = {}
    if not guard.all_ok(gates) or len(gates) < 7:
        print("\n".join(guard.gate_lines(gates)))
        print("\nREAD NOT TAKEN: a gate stopped it. Nothing computed, nothing recorded.")
        return 1
    keys = {(r["date"], r["ticker"]) for r in every} | {(r["date"], "SPY") for r in every}
    outc = env["outcomes"](snap["master"], keys)
    ok_o, det_o, k_missing = attach_outcomes(pop, outc)
    if not ok_o:
        print("\n".join(guard.gate_lines(gates)))
        print("\nREAD NOT TAKEN: %s. Nothing shown, nothing recorded." % det_o)
        return 1
    okl, detl = guard.logs_unchanged(snap)
    if not okl:
        print("\nREAD NOT TAKEN: %s. Nothing shown, nothing recorded." % detl)
        return 1
    disp, checks, detail = disposition(pop["primary"])
    R = dict(disp=disp, checks=checks, detail=detail, resolve_note=det_o, k_missing=k_missing, n_rows=len(every))
    text = "\n".join(render_read(pop, R, guard.gate_lines(gates), hdr))
    md = os.path.join(env["md_dir"], "dpv2_read_%s.md" % env["today"])
    d_rows, nd_rows = arms(pop["primary"])
    entry = {INSTR: (env["today"], disp == "SUPPORTED", dict(
        disposition=disp, checks={k: v for k, v in checks.items()}, detail=detail,
        demanding=list(tally(d_rows)[:2]), not_demanding=list(tally(nd_rows)[:2]),
        spec_sha=spec_sha(), code=shas, digest=pop["digest"], master_sha=snap["master_sha"],
        master_src=snap["master_src"], log_hashes={os.path.basename(p): h for p, h in snap["logs"].items()},
        blobs=blobs, git_head=env["git_head"](), md=md, text=text))}
    ok, msg = guard.record_exit(entry, env["exit_path"], env["readings_path"])
    if not ok:
        print("\n*** RECORDING FAILED: %s. The read is NOT shown and NOT recorded. Fix the cause and run again; "
              "nothing was seen. ***" % msg)
        return 2
    print(text)
    try:
        with open(md, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        print("\n%s. Write-up %s. Later runs print the record (--reprint) and never recompute." % (msg, md))
    except OSError as exc:
        print("\n%s. Write-up NOT written (%s): --reprint restores it from the record." % (msg, exc))
    return 0


# --------------------------------------------------------------------------- #
# Selftest -- SYNTHETIC OUTCOMES ONLY. Real inputs used: the spec's own flip
# rows (dates, tickers, classes; no outcome) and the trading calendar.
# --------------------------------------------------------------------------- #
def selftest():
    import contextlib
    import io
    import openpyxl
    import exit_read_guard as guard
    import trading_calendar as cal
    fails = []

    def check(name, cond):
        print("  [%s] %s" % ("PASS" if cond else "FAIL", name))
        if not cond:
            fails.append(name)

    # 1 exact statistics
    check("Fisher: 0/3 vs 3/3 gives exactly 1/20 (so p <= 0.05 passes, I-6)", fisher_less(0, 3, 3, 0) == Fr(1, 20))
    check("Fisher: 1/3 vs 2/3 gives 1/2", fisher_less(1, 2, 2, 1) == Fr(1, 2))
    check("Fisher: 2/11 vs 30/50 gives 0.013497 (reference)", abs(float(fisher_less(2, 9, 30, 20)) - 0.013496960077814316) < 1e-12)
    check("Fisher: 0/4 vs 4/4 gives 1/70", fisher_less(0, 4, 4, 0) == Fr(1, 70))
    check("Fisher: an empty arm gives 1", fisher_less(0, 0, 3, 1) == 1)
    check("smallest attainable p: 3 vs 3 windows is 1/20; 2 vs 3 is 1/10", min_attainable_p(3, 3) == Fr(1, 20)
          and min_attainable_p(2, 3) == Fr(1, 10))
    ref = {(0, 10): (0.0, 0.258866), (10, 10): (0.741134, 1.0), (5, 10): (0.222441, 0.777559),
           (3, 11): (0.078820, 0.564374), (45, 100): (0.365162, 0.537110), (1, 1): (0.05, 1.0)}
    check("Clopper-Pearson 90%: six reference intervals to 1e-6",
          all(abs(clopper_pearson(k, n)[0] - lo) < 1e-6 and abs(clopper_pearson(k, n)[1] - hi) < 1e-6
              for (k, n), (lo, hi) in ref.items()))

    # 2 de-overlap on the spec's own flip rows (counts only)
    fr = [dict(date=D.fromisoformat(x[0]), ticker=x[1], conf=x[2], cls=x[3], flip=x[4], src=x[5])
          for x in SPEC["expected_flips"]]
    w = [[str(r["date"]), r["ticker"]] for r in deoverlap(fr)]
    wn = [[str(r["date"]), r["ticker"]] for r in deoverlap([r for r in fr if r["src"] != "regen"])]
    check("I-1 reproduces DP-V26's flip windows: 6 (MSFT 09-25, 10-20, 10-27; FTI 11-04, 11-27; SND 11-27)",
          w == SPEC["expected_flip_windows"]["all"])
    check("I-1 without regen: 5 (MSFT 09-25, 10-28; FTI 11-04, 11-27; SND 11-27)",
          wn == SPEC["expected_flip_windows"]["no_regen"])
    s0 = D(2026, 9, 1)
    xs = [dict(date=d, ticker="AAA", cls="DEMANDING") for d in cal.sessions_between(s0, D(2026, 9, 30))]
    kept = deoverlap(xs)
    check("I-1: windows on one name are >= 5 sessions apart, and a gap row is kept",
          all(kept[i + 1]["date"] >= cal.shift_sessions(kept[i]["date"], 5) for i in range(len(kept) - 1))
          and kept[1]["date"] == cal.shift_sessions(kept[0]["date"], 5))

    # 3 the spec binds the card
    ok_c, det_c = spec_constants_ok()
    check("the card's DP-V2 constants equal the spec (SINCE, CLOSE, gates): " + det_c, ok_c)
    check("the spec hash is stable and changes with the spec",
          spec_sha() == spec_sha(json.loads(_canon(SPEC))) and spec_sha() != spec_sha(dict(SPEC, window=["x", "y"])))

    # 4 the population, from injected rows and classes
    def classes_for(rows_cls, regen=()):
        cm = {}
        for d, t, cl in rows_cls:
            cm.setdefault(d, {})[t] = cl
        return cm, set(regen)
    spec_cls = [(r["date"], r["ticker"], r["cls"]) for r in fr]
    regen_d = {r["date"] for r in fr if r["src"] == "regen"}
    spec_buy = [(r["date"], r["ticker"], r["conf"]) for r in fr]
    cm, rg = classes_for(spec_cls, regen_d)
    pop = build_population(spec_buy, cm, rg)
    ok_p, det_p = check_population(pop)
    check("the spec's own rows pass the population check: " + det_p[:60], ok_p)
    pop_bad = build_population(spec_buy[:-1], cm, rg)
    check("NEGATIVE: one flip row missing -> REFUSED", not check_population(pop_bad)[0])
    cm2 = {d: dict(v) for d, v in cm.items()}
    cm2[D(2026, 11, 9)]["FTI"] = "NEUTRAL"
    check("NEGATIVE: one class changed -> REFUSED", not check_population(build_population(spec_buy, cm2, rg))[0])
    check("NEGATIVE: a row after the close is never in the population",
          not [r for r in build_population(spec_buy + [(D(2026, 12, 1), "PWR", 72.0)],
                                           {**cm, D(2026, 12, 1): {"PWR": "DEMANDING"}}, rg)["primary"]
               if r["date"] > CLOSE])
    check("primary: MSFT's eleven BUY 72-74 rows are DEMANDING rows; 65-69 rows never enter",
          len(arms(pop["primary"])[0]) == 11 and not arms(pop["primary"])[1])
    pu = build_population(spec_buy + [(D(2026, 11, 23), "PWR", 72.0), (D(2026, 11, 27), "ZZZ", 71.0)], cm, rg)
    check("UNSCORED (no exhibit that session) and NO READ (no class) are reported, never pooled",
          [r["ticker"] for r in pu["unscored"]] == ["PWR"] and [r["ticker"] for r in pu["noread"]] == ["ZZZ"]
          and not [r for r in pu["primary"] if r["ticker"] in ("PWR", "ZZZ")])
    check("a BUY at exactly 70 (0.7 x 100) enters the primary (CHECK 5, 6dp)",
          len(build_population([(D(2026, 11, 27), "FTI", 0.7 * 100)], cm, rg)["primary"]) == 1)
    check("the digest is order-free and changes with a row",
          build_population(list(reversed(spec_buy)), cm, rg)["digest"] == pop["digest"]
          and pop_bad["digest"] != pop["digest"])

    # 5 disposition on synthetic outcomes
    days = [d for d in cal.sessions_between(D(2026, 9, 1), D(2026, 11, 20))]

    def mk(spec_rows):
        """spec_rows: (ticker, cls, hit, src, day_index)."""
        return [dict(date=days[i], ticker=t, conf=72.0, cls=c, src=s, hit=h, ret5=0.01 if h else -0.01)
                for t, c, h, s, i in spec_rows]
    sup = mk([("AAA", "DEMANDING", False, "rebuilt", 0), ("AAA", "DEMANDING", False, "rebuilt", 10),
              ("BBB", "DEMANDING", False, "rebuilt", 0), ("BBB", "DEMANDING", False, "rebuilt", 10),
              ("CCC", "NEUTRAL", True, "rebuilt", 0), ("CCC", "NEUTRAL", True, "rebuilt", 10),
              ("DDD", "UNDEMANDING", True, "rebuilt", 0), ("DDD", "UNDEMANDING", True, "rebuilt", 10)])
    d1, c1, _ = disposition(sup)
    check("SUPPORTED: 0/4 vs 4/4 on 4 / 4 windows (p 1/70), no regen, ties out in turn", d1 == "SUPPORTED"
          and all(c1.values()))
    d2, c2, _ = disposition(mk([("AAA", "DEMANDING", False, "rebuilt", 0), ("CCC", "NEUTRAL", True, "rebuilt", 0),
                                ("BBB", "DEMANDING", True, "rebuilt", 0), ("DDD", "NEUTRAL", True, "rebuilt", 0)]))
    check("NOT SHOWN: (1) holds, (2) fails (p 1/2)", d2 == "NOT SHOWN" and c2["1"] and not c2["2"])
    d3, _, _ = disposition(mk([("AAA", "DEMANDING", True, "rebuilt", 0), ("BBB", "DEMANDING", True, "rebuilt", 0),
                               ("CCC", "NEUTRAL", True, "rebuilt", 0), ("DDD", "NEUTRAL", True, "rebuilt", 0)]))
    check("NOT SUPPORTED: equal rates", d3 == "NOT SUPPORTED")
    d3b, _, _ = disposition(mk([("AAA", "DEMANDING", True, "rebuilt", 0), ("CCC", "NEUTRAL", False, "rebuilt", 0)]))
    check("NOT SUPPORTED: DEMANDING higher", d3b == "NOT SUPPORTED")
    rg_case = sup + mk([("EEE", "DEMANDING", True, "regen", 20), ("EEE", "DEMANDING", True, "regen", 30)])
    rg_case = [dict(r, src=("regen" if r["ticker"] in ("AAA", "BBB") else r["src"])) for r in rg_case]
    rg_case += mk([("FFF", "DEMANDING", True, "rebuilt", 40)])
    d4, c4, _ = disposition(rg_case)
    check("NOT SHOWN: without the regen rows DEMANDING is 1/1 against 4/4: sign not below -> (3) fails",
          d4 == "NOT SHOWN" and c4["1"] and not c4["3"])
    one = mk([("AAA", "DEMANDING", False, "rebuilt", i) for i in (0, 10, 20, 30)] +
             [("CCC", "NEUTRAL", True, "rebuilt", i) for i in (0, 10)] +
             [("DDD", "NEUTRAL", True, "rebuilt", i) for i in (0, 10)])
    d5, c5, det5 = disposition(one)
    check("NOT SHOWN: one DEMANDING ticker -> removing it empties the arm -> (4) fails (I-2)",
          d5 == "NOT SHOWN" and c5["2"] and c5["3"] and not c5["4"] and "empties" in det5["4"])
    fe = feasibility(dict(primary=one, flips=[], noread=[], unscored=[]))
    check("--counts says (4) cannot pass for that population, before any outcome",
          not fe["c4_possible"] and fe["max_disposition"] == "at most NOT SHOWN")
    d6, _, det6 = disposition(mk([("CCC", "NEUTRAL", True, "rebuilt", 0)]))
    check("NOT SHOWN: an empty DEMANDING arm (I-3)", d6 == "NOT SHOWN" and "empty" in det6["why"])
    tie = mk([("AAA", "DEMANDING", False, "rebuilt", i) for i in (0, 10)] +
             [("BBB", "DEMANDING", False, "rebuilt", i) for i in (0, 10)] +
             [("BBB", "DEMANDING", True, "rebuilt", 20)] +
             [("CCC", "NEUTRAL", True, "rebuilt", i) for i in (0, 10, 20)] +
             [("DDD", "NEUTRAL", True, "rebuilt", i) for i in (0, 10)] +
             [("DDD", "NEUTRAL", False, "rebuilt", 20)])
    check("I-2: ties are each removed in turn (CCC and DDD tied in NOT-DEMANDING)",
          largest(arms(tie)[1]) == ["CCC", "DDD"] and largest(arms(tie)[0]) == ["BBB"])
    fe2 = feasibility(dict(primary=sup, flips=[], noread=[], unscored=[]))
    check("--counts: SUPPORTED is possible for a 4 / 4-window two-name-per-arm population",
          fe2["max_disposition"] == "SUPPORTED is possible" and fe2["min_p"] == Fr(1, 70))

    # 6 the master readers and the outcome attach, on a synthetic workbook
    tmp = tempfile.mkdtemp(prefix="dpv2_self_")
    try:
        from build_actionable_registry import SIGNALS_SHEET, FIRST_DATA_ROW
        wbp = os.path.join(tmp, "master.xlsx")

        def write_master(rows):
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = SIGNALS_SHEET
            ws.cell(row=FIRST_DATA_ROW - 1, column=1, value="Date")
            for i, (d, t, sig, conf, p0, p5, k) in enumerate(rows):
                rr = FIRST_DATA_ROW + i
                for c, v in ((1, dt.datetime(d.year, d.month, d.day)), (2, t), (3, "Scout"), (4, sig), (5, conf),
                             (7, p0), (8, p5), (11, k)):
                    ws.cell(row=rr, column=c, value=v)
            wb.save(wbp)
        syn = [(D(2026, 9, 25), "MSFT", "BUY", 0.73, 100.0, 103.0, 0.03),
               (D(2026, 9, 25), "SPY", "HOLD", 0.55, 500.0, 495.0, -0.01),
               (D(2026, 11, 27), "FTI", "BUY", 0.68, 40.0, 39.0, None),
               (D(2026, 11, 27), "SPY", "HOLD", 0.50, 510.0, None, None),
               (D(2026, 12, 7), "SPY", "HOLD", 0.50, 520.0, None, None)]
        write_master(syn)
        import value_card as vc
        br = vc.load_buy_rows(wbp, SINCE)
        check("value_card.load_buy_rows reads the synthetic master (BUY rows, conf in %)",
              br == [(D(2026, 9, 25), "MSFT", 73.0), (D(2026, 11, 27), "FTI", 68.0)])
        ident, newest = load_identity(wbp)
        check("load_identity: date and ticker only; newest cohort 2026-12-07",
              newest == D(2026, 12, 7) and (D(2026, 9, 25), "SPY") in ident)
        oc = load_outcomes(wbp, {(D(2026, 9, 25), "MSFT"), (D(2026, 9, 25), "SPY"), (D(2026, 11, 27), "FTI"),
                                 (D(2026, 11, 27), "SPY")})
        pp = dict(primary=[dict(date=D(2026, 9, 25), ticker="MSFT", conf=73.0, cls="DEMANDING", src="rebuilt")],
                  flips=[dict(date=D(2026, 11, 27), ticker="FTI", conf=68.0, cls="UNDEMANDING", flip=R2A, src="live")],
                  noread=[], unscored=[])
        ok_a, det_a, km = attach_outcomes(pp, oc)
        check("attach: hits from prices, K agrees where cached, SPY's +5d or None",
              ok_a and pp["primary"][0]["hit"] and not pp["flips"][0]["hit"] and km == 1
              and abs(pp["primary"][0]["excess"] - 0.04) < 1e-12 and pp["flips"][0]["spy"] is None)
        syn2 = list(syn)
        syn2[0] = (D(2026, 9, 25), "MSFT", "BUY", 0.73, 100.0, 103.0, 0.0301)
        write_master(syn2)
        ok_b, det_b, _ = attach_outcomes(dict(pp, primary=[dict(pp["primary"][0])], flips=[]),
                                         load_outcomes(wbp, {(D(2026, 9, 25), "MSFT")}))
        check("NEGATIVE: column K disagreeing with the prices STOPS the read (I-4)", not ok_b and "column K" in det_b)
        syn3 = list(syn)
        syn3[0] = (D(2026, 9, 25), "MSFT", "BUY", 0.73, 100.0, None, None)
        write_master(syn3)
        ok_c3, det_c3, _ = attach_outcomes(dict(pp, primary=[dict(pp["primary"][0])], flips=[]),
                                           load_outcomes(wbp, {(D(2026, 9, 25), "MSFT")}))
        check("NEGATIVE: an unresolved population row STOPS the read", not ok_c3 and "unresolved" in det_c3)

        # 7 the driver end to end: counts, refusals, one read, reprint
        write_master(syn)
        logs = os.path.join(tmp, "logs")
        os.makedirs(logs)
        with open(os.path.join(logs, "signals_2026-12-07.log"), "w") as fh:
            fh.write("synthetic\n")
        tool_copy = os.path.join(tmp, "tool.py")
        with open(tool_copy, "w") as fh:
            fh.write("v1\n")
        syn_pop_rows = [(r["date"], r["ticker"], r["conf"]) for r in fr]
        out_rows = {}
        for i, r in enumerate(fr):
            out_rows[(r["date"], r["ticker"])] = dict(p0=100.0, p5=101.0 if i % 3 else 99.0, k=None)
            out_rows[(r["date"], "SPY")] = dict(p0=500.0, p5=500.5, k=None)
        state = dict(outcome_calls=0)

        def outcomes_fn(master, keys):
            state["outcome_calls"] += 1
            return {k: v for k, v in out_rows.items() if k in keys}
        env = dict(root=tmp, tracker=wbp, logs_glob=os.path.join(logs, "signals_*.log"),
                   counts_path=os.path.join(logs, "dpv2_counts.json"),
                   exit_path=os.path.join(logs, "exit_readings.json"),
                   readings_path=os.path.join(logs, "instrument_readings.json"), md_dir=tmp,
                   today=D(2026, 12, 7), now=lambda: "2026-12-07T18:00:00",
                   classes=lambda root: (cm, rg), buy_rows=lambda master: list(syn_pop_rows),
                   outcomes=outcomes_fn, identity=lambda m: (set(), D(2026, 12, 7)),
                   gate_cwd=lambda: (True, "selftest folder"),
                   gate_integrity=lambda m, g, n: (True, "selftest integrity"),
                   gate_git=lambda: (True, "selftest git", {"dpv2_read.py": "f" * 40}),
                   git_head=lambda: "selftest", code_files=dict(tool=tool_copy))
        quiet = io.StringIO()
        with contextlib.redirect_stdout(quiet):
            rc_r0 = run("read", env)
        check("--read without a counts record is REFUSED; no outcome opened",
              rc_r0 == 1 and "no counts record" in quiet.getvalue() and state["outcome_calls"] == 0)
        quiet = io.StringIO()
        with contextlib.redirect_stdout(quiet):
            rc_c = run("counts", env)
        cout = quiet.getvalue()
        check("--counts prints the population, writes its record, and opens NO outcome",
              rc_c == 0 and os.path.exists(env["counts_path"]) and state["outcome_calls"] == 0
              and "flip ledger reproduces DP-V26 exactly: 15 rows, 3 tickers (FTI, MSFT, SND), 6 regen, windows 6 / 5"
              in cout and "MAXIMUM DISPOSITION" in cout and spec_sha() in cout)
        with open(tool_copy, "w") as fh:
            fh.write("v2\n")
        quiet = io.StringIO()
        with contextlib.redirect_stdout(quiet):
            rc_r1 = run("read", env)
        check("--read after the code changed since --counts is REFUSED; no outcome opened",
              rc_r1 == 1 and "changed since --counts (code)" in quiet.getvalue() and state["outcome_calls"] == 0)
        with open(tool_copy, "w") as fh:
            fh.write("v1\n")
        env_late = dict(env, identity=lambda m: (set(), D(2026, 12, 4)))
        quiet = io.StringIO()
        with contextlib.redirect_stdout(quiet):
            rc_r2 = run("read", env_late)
        check("--read before the 12-04 closes are log-verified is REFUSED (DP-3C-bb)",
              rc_r2 == 1 and "not yet log-verified" in quiet.getvalue() and state["outcome_calls"] == 0)
        env_int = dict(env, gate_integrity=lambda m, g, n: (False, "outcome_sanity exit 1: [F] MATERIAL"))
        quiet = io.StringIO()
        with contextlib.redirect_stdout(quiet):
            rc_r3 = run("read", env_int)
        check("--read with a Check F MATERIAL open is REFUSED (DP-3C-bm)", rc_r3 == 1 and state["outcome_calls"] == 0)
        quiet = io.StringIO()
        with contextlib.redirect_stdout(quiet):
            rc_r4 = run("read", env)
        rtxt = quiet.getvalue()
        stored = guard.load_readings_strict(env["exit_path"])
        check("--read: every gate passes, the read is recorded (exit file + mirror), then shown",
              rc_r4 == 0 and INSTR in stored and INSTR in guard.load_readings_strict(env["readings_path"])
              and "DISPOSITION: NOT SHOWN" in rtxt and os.path.exists(os.path.join(tmp, "dpv2_read_2026-12-07.md")))
        check("the recorded disposition and text are the shown ones",
              stored[INSTR][0]["detail"]["disposition"] == "NOT SHOWN"
              and stored[INSTR][0]["detail"]["text"].strip() in rtxt)
        check("the read prints all six panels and the appendix, in order",
              all(rtxt.index("PANEL %d" % i) < rtxt.index("PANEL %d" % (i + 1)) for i in range(1, 6))
              and rtxt.index("PANEL 6") < rtxt.index("APPENDIX"))
        n_calls = state["outcome_calls"]
        quiet = io.StringIO()
        with contextlib.redirect_stdout(quiet):
            rc_r5 = run("read", env)
        check("a second --read is REFUSED and recomputes nothing", rc_r5 == 1 and state["outcome_calls"] == n_calls
              and "already on the record" in quiet.getvalue())
        os.remove(os.path.join(tmp, "dpv2_read_2026-12-07.md"))
        quiet = io.StringIO()
        with contextlib.redirect_stdout(quiet):
            rc_p = run("reprint", env)
        check("--reprint prints the record and restores a missing write-up, never recomputing",
              rc_p == 0 and os.path.exists(os.path.join(tmp, "dpv2_read_2026-12-07.md"))
              and state["outcome_calls"] == n_calls and "DISPOSITION: NOT SHOWN" in quiet.getvalue())
        with open(env["exit_path"], "w") as fh:
            fh.write("not json")
        quiet = io.StringIO()
        with contextlib.redirect_stdout(quiet):
            rc_x = run("read", env)
        check("a corrupt exit readings file STOPS everything", rc_x == 2 and state["outcome_calls"] == n_calls)
        env2 = dict(env, exit_path=os.path.join(tmp, "x2", "exit.json"),
                    readings_path=os.path.join(tmp, "x2", "readings.json"),
                    buy_rows=lambda master: list(syn_pop_rows[:-1]))
        with open(env["counts_path"], encoding="utf-8") as fh:
            before = fh.read()
        quiet = io.StringIO()
        with contextlib.redirect_stdout(quiet):
            rc_c2 = run("counts", env2)
        with open(env["counts_path"], encoding="utf-8") as fh:
            after = fh.read()
        check("--counts on a population that is not DP-V26's REFUSES and leaves the counts record untouched",
              rc_c2 == 2 and "REFUSED" in quiet.getvalue() and before == after)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("SELFTEST %s (%d failed)" % ("PASSED" if not fails else "FAILED", len(fails)))
    return 0 if not fails else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="DP-V2's one read (DP-V26).")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--counts", action="store_true", help="counts only; no outcome column is opened")
    g.add_argument("--read", action="store_true", help="the one read, gated and recorded")
    g.add_argument("--reprint", action="store_true", help="print the recorded read")
    g.add_argument("--selftest", action="store_true", help="synthetic outcomes only")
    ap.add_argument("--tracker", default=os.path.join(HERE, "logs", "claude_equity_bot_tracker.xlsx"))
    ap.add_argument("--logs", default=os.path.join(HERE, "logs", "signals_*.log"))
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    import value_card as vc
    if os.path.basename(a.tracker).lower() == vc.REFUSED:
        print("REFUSED: read THE MASTER (logs\\claude_equity_bot_tracker.xlsx), not the generated report copy.")
        return 2
    if not os.path.exists(a.tracker):
        print("COULD NOT RUN: master not found at %s" % a.tracker)
        return 2
    env = default_env(os.path.abspath(a.tracker), os.path.abspath(a.logs))
    return run("counts" if a.counts else "read" if a.read else "reprint", env)


if __name__ == "__main__":
    sys.exit(main())

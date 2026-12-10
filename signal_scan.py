#!/usr/bin/env python3
"""
signal_scan.py - per-ticker read of ONE day's signals log.

Claude Equity Bot - Phase 3-B - advisory-only - no orders - not financial advice.

WHAT THIS IS
    A reproducible replacement for the ad-hoc per-ticker table produced during a
    monitoring session. Reads exactly one logs\\signals_YYYY-MM-DD.log and reports:
      1. provenance + run integrity (Daily Workflow v8.1 section 4; first
         written as the Daily_Workflow_v6_0 section 4 checks - reference
         refreshed 2026-10-22)
      2. the per-ticker channel table (trail5d / raw / op / damp / base / blend)
      3. channel reconciliation assertions
      4. today's tracer episode CANDIDACY (single-session only - see below)
      5. cohort profile

WHAT THIS IS NOT
    It does NOT count WS2/G1 episodes. Episode counting requires coalescing across
    the full post-deploy series, which h1_lag_trace.py already implements and which
    has already been debugged once (the 7/27 correction, post-deploy 2 -> 1).
    Two tools emitting an episode count is how you get two figures that are both
    correct and get quoted as each other. This tool reports whether TODAY'S session
    qualifies as a material adverse move and defers the count, deliberately.

AMENDED 2026-11-21 (F-11, DP-V19; delegated by Rob 2026-11-21 07:59 CT, "apply the
    best-practice rulings"). Under the adverse-move roster, an OPEN GAP line for
    HELD names: price at signal against the prior close. trail5d ends at that
    close, so a gap at the open is not in it (UNH -5.7% on 11-18). Report only:
    the damper and every count read trail5d, never this line.

FORMULA CACHE
    Immune. Reads the log only; touches no workbook.

CONSOLE ENCODING
    Output is ASCII-only on purpose. cmd/PowerShell under cp1252 raises
    UnicodeEncodeError on em-dashes and arrows, which would look like a crash.

USAGE
    python signal_scan.py --log logs\\signals_2026-07-30.log
    python signal_scan.py --log logs\\signals_2026-07-30.log --md signal_scan_2026-07-30.md
    python signal_scan.py --log logs\\signals_2026-07-30.log --quiet   (exit 1 on findings)
    python signal_scan.py --log logs\\signals_2026-07-30.log --counterfactual
"""

import argparse
import json
import re
import statistics as st
import sys
from datetime import datetime
from pathlib import Path

TRACERS = ("WMT", "GM")          # pre-registered: WMT primary / GM secondary
# EXPECTED_N RETIRED 2026-08-21. It was 24, and it had been wrong against six
# successive true values (25 on 8/13-8/14, 26 on 8/17, 25 on 8/18, 26 on
# 8/19-8/21). The cohort-membership set-difference in run_integrity() replaces
# it: the count is printed, never asserted. Left as a named grave marker so a
# reader looking for the constant finds why it went rather than concluding it
# was lost. Do NOT reintroduce a hardcoded cohort size.
# ANALYST NOTE (2026-08-03): the era is no longer a single hardcoded string.
#   Two are live across the 3-B/3-C boundary and the scan must read whichever
#   the log actually carries rather than assert one. The check is: exactly one
#   era across all rows, AND that era is a known one. An unknown era FAILS
#   loudly instead of a mismatch reading as a data problem.
KNOWN_ERAS = {
    "A-S1D1-B1":    "pre-EDGAR (3-B)",
    "A-S1D1-B1-E1": "EDGAR live (3-C)",
    # ADDED 2026-08-26 with the H1 window ruling. D2 = trailing move over
    # five COMPLETED sessions; D1 = the shifted window ending on a live
    # intraday print. Same treatment, different measurement.
    "A-S1D2-B1":    "pre-EDGAR (3-B), H1 window corrected",
    "A-S1D2-B1-E1": "EDGAR live (3-C), H1 window corrected",
}
# Treatment rank, for the era-change alarm's DIRECTION rule (added 2026-08-20).
#   higher = more treatment. A move DOWN is a regression; a move UP is a recovery.
# ANALYST NOTE (2026-08-20): the alarm shipped 2026-08-19 without this, because it
#   was written on the session the flag was LOST and a loss was the only case in
#   view. On its FIRST live run it fired on the RECOVERY -- A-S1D1-B1 ->
#   A-S1D1-B1-E1 -- as a FAIL reading "THE RUN EXECUTED ON A DIFFERENT ARM. Check
#   EQUITY_EDGAR." The detection was right and the advice was exactly backwards:
#   today's flag was correct and yesterday's was not. A FAIL whose advice is wrong
#   teaches the reader to skim it, which is the failure mode this alarm exists to
#   prevent. Five test cases passed on 8/19 and none of them was a recovery,
#   because on 8/19 a recovery had not happened yet.
ERA_RANK = {
    "A-S1D1-B1":    0,
    "A-S1D1-B1-E1": 1,
    # RANK IS TREATMENT, and the H1 window ruling changes none of it: the
    # EDGAR arm is untouched. Equal rank across the D1->D2 line is the
    # correct statement and is what routes it to the third branch below.
    "A-S1D2-B1":    0,
    "A-S1D2-B1-E1": 1,
}
BUY_GATE = 70                    # KEEP 70% - unchanged
SELL_GATE = 65                   # risk_engine.RiskConfig.MIN_CONFIDENCE_SELL
                                 # ADDED 2026-08-13: CHECK 5 has TWO thresholds.
FALLBACK_THETA = 5.0
D1_FLOOR = 35                    # risk_engine.DampingConfig FLOOR - clamps, never raises

# ---------------------------------------------------------------------------
# DP-3C-at (RULED 2026-09-25) -- a run fault is not a watchlist edit.
#   On 2026-09-23 the run analysed 27 names and wrote 26: MSFT's quote fetch
#   returned nothing after 21.6 s and main.py logged "No quote data for MSFT
#   -- skipping." This scan printed "cohort membership CHANGED ... REMOVED:
#   MSFT" plus a ONE-ARMED arm-effect WARN, i.e. it filed a transport fault as
#   a population change, and the next session filed MSFT's return as an
#   ADDITION. Both the analysed-universe header and the skip line are in the
#   log; the scan now reads them and keeps the two classes apart:
#     ROW DROPPED (run fault)  FAIL  -- the cohort is incomplete today
#     RETURNED after dropout   WARN  -- annotates, never counted as an addition
#     membership CHANGED       FAIL  -- genuine watchlist/held-set changes only
# ---------------------------------------------------------------------------
ANALYZING_RE = re.compile(r"# ANALYZING (\d+) UNIQUE TICKERS")
SKIP_RE = re.compile(r"(?:WARNING \| No quote data for (?P<tk>[A-Z][A-Z.\-]*) \u2014 skipping\."
                     r"|ERROR \| Error processing (?P<tk2>[A-Z][A-Z.\-]*):)")

# DP-3C-ao (RULED 2026-09-25) -- the T-C dark control's own denominator.
#   Pre-registered T-C arm: 8 names [R: 2026-09-02 closing review, per-name DQ
#   change counts AIQ 8, NTR 8, AG 7, VTI 6, XLU 6, QQQ 5, SPY 2, SCHD 0].
#   Departures are PROSPECTIVE (rows already collected stand). Every read that
#   uses the dark arm reports "achieved N of 8". Below TC_FLOOR the owed
#   DQ-channel stability read is declared UNREADABLE, not weakened.
TC_PREREGISTERED = frozenset({"AIQ", "NTR", "AG", "VTI", "XLU", "QQQ", "SPY", "SCHD"})
TC_FLOOR = 4


def log_faults(path):
    """(analysed_n or None, skipped_without_row: frozenset) for the AM section
    of one signals log. A PM diagnostic append starts a second ANALYZING header;
    everything from it on is ignored, the same AM-canonical rule parse_log uses."""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None, frozenset()
    heads = list(ANALYZING_RE.finditer(text))
    if len(heads) > 1:
        text = text[:heads[1].start()]
    n = int(heads[0].group(1)) if heads else None
    skipped = {m.group("tk") or m.group("tk2") for m in SKIP_RE.finditer(text)}
    written = set(re.findall(r'Signal JSON: \{"ticker": "([A-Z][A-Z.\-]*)"', text))
    return n, frozenset(skipped - written)

# Signal JSON ... | [PHASE 3-C DRY RUN] [accounts] [HELD|SCOUT] TICKER | Signal: ...
#
# ANALYST NOTE (2026-08-03, 3-C cutover): the phase token was hardcoded as
#   "3-B". At the 3-C cutover this regex would have matched ZERO lines and the
#   scan would have reported an empty run with no error — the SAME failure as
#   analyze_log.py at the 3-A cutover (2026-06-15, single-digit phase match)
#   and parse_log_to_tracker.py at the 3-B cutover (2026-07-07, hardcoded
#   ACCOUNT_RE). Third occurrence, third file. [\w.-]+ matches any phase label;
#   the optional trailing group tolerates an A/B arm suffix if one ever returns.
LINE_RE = re.compile(
    r"Signal JSON: (?P<json>\{.*?\})\s*\|\s*\[PHASE [\w.-]+ DRY RUN(?:\s+[\w.-]+)?\]"
    r"\s*\[(?P<accounts>[^\]]*)\]\s*\[(?P<hold>[^\]]*)\]\s*(?P<ticker>[A-Z.\-]+)\s*\|"
)
H1_RE = re.compile(r"H1\[trail5d=(?P<trail>[-+0-9.]+)%(?:;\s*closes=(?P<closes>[^\]]*))?\]")
S1_RE = re.compile(r"S1\[(?:prior=(?P<prior>[^;\]]*);\s*dconf=(?P<dconf>[-+0-9]+)|(?P<cold>no prior state))\]")
D_RE = re.compile(r"D\[raw=(?P<raw>\d+);\s*op=(?P<op>\d+);\s*trail=(?P<trail>[-+0-9.]+)%;\s*damp=(?P<damp>\d+)\]")
B_RE = re.compile(
    r"B\[sec=(?P<sec>[-+0-9.]+);\s*reg=(?P<reg>[-+0-9.]+);\s*w=(?P<w>[^;]*);"
    r"\s*base=(?P<base>\d+);\s*blend=(?P<blend>\d+);\s*blend_op=(?P<blend_op>\d+)\]"
)
# Phase 3-C EDGAR tag, appended after B[...]:
#   E[8k=1; form4=+0/-5; periodic=10-Q@2026-07-23; fin=9@2026-06-30]  or  E[no filings]
E_RE = re.compile(r"E\[(?P<edgar>[^\]]*)\]")

TS_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2})")

# ---------------------------------------------------------------------------
# ERA-CHANGE ALARM  (added 2026-08-19)
# ---------------------------------------------------------------------------
# ANALYST NOTE (2026-08-19): on 2026-08-19 the canonical run executed with
#   EQUITY_EDGAR unset. main.py L104-106 derives BOTH the flag and the era from
#   that one variable, so the log was CORRECTLY stamped A-S1D1-B1 and this tool
#   printed, verbatim:
#
#       [OK  ] era stamp A-S1D1-B1 - pre-EDGAR (3-B)
#
#   The existing check asks only whether the stamp is UNIFORM and KNOWN. It was
#   both. Nothing anywhere in the stack compared it against the arm that was
#   INTENDED, so an E4 measurement cohort was spent on a control run and the
#   only symptom in the whole pipeline was a missing value_anchor exhibit --
#   which value.bat in turn reported as a routine findings run.
#
#   The comparison that catches it needs no new configuration and no expected
#   value to maintain, because THE PRIOR SESSION'S LOG ALREADY STATES WHICH ARM
#   WAS RUNNING. An era change mid-phase is a finding by construction: during
#   E4 an ARM change is a larger finding than a watchlist edit.
#
#   THREE STATES, KEPT DISTINCT ON PURPOSE. A tool that prints a pass when it
#   could not run the check is the exact class DP-3C-j ruled on, and it is the
#   class that produced the [OK] above:
#       OK    - compared against a prior session, era unchanged
#       FAIL  - compared, era CHANGED
#       NOCHK - NOT COMPARED (no prior canonical log, or it is unusable)
#   NOCHK is a distinct level rather than a WARN because it SETS THE FINDINGS
#   FLAG. WARN does not, and "I could not check" must never cost less attention
#   than "I checked and it is fine".
#
# ANCHORED ON PURPOSE. logs\ contains signals_2026-07-07_run1_coldstart.log --
#   a real archived cold-start run that was never pasted and is not a cohort. A
#   loose signals_*.log glob selects it and the alarm would then compare today
#   against a run that never entered the record.
LOG_NAME_RE = re.compile(r"^signals_(\d{4}-\d{2}-\d{2})\.log$")


def resolve_theta():
    """Import THETA from risk_engine so the definition of 'material adverse move'
    is the same constant D1 uses. One definition system-wide."""
    try:
        from risk_engine import DampingConfig  # type: ignore
    except Exception as exc:
        return FALLBACK_THETA, f"local default (risk_engine unavailable: {exc.__class__.__name__}) - NOT PROVENANCE-CLEAN"
    for attr in ("THETA", "theta", "theta_pct", "trail_theta", "TRAIL_THETA"):
        if hasattr(DampingConfig, attr):
            try:
                return float(getattr(DampingConfig, attr)), f"risk_engine.DampingConfig.{attr}"
            except (TypeError, ValueError):
                pass
    return FALLBACK_THETA, "local default (DampingConfig found, THETA attribute not - NOT PROVENANCE-CLEAN)"


def parse_log(path):
    """Return (records, warnings). AM-canonical: first occurrence per ticker wins,
    so a PM diagnostic append can never shadow the AM value (Workflow section 9)."""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    records, seen, warnings, pm_shadowed = [], set(), [], []

    for raw_line in text.splitlines():
        m = LINE_RE.search(raw_line)
        if not m:
            continue
        ticker = m.group("ticker")
        try:
            payload = json.loads(m.group("json"))
        except json.JSONDecodeError as exc:
            warnings.append(f"{ticker}: unparseable Signal JSON ({exc.msg}) - row skipped")
            continue

        if ticker in seen:
            pm_shadowed.append(ticker)
            continue
        seen.add(ticker)

        ts = TS_RE.match(raw_line)
        rec = {
            "ticker": ticker,
            "time": ts.group(2) if ts else None,
            "date": ts.group(1) if ts else None,
            "accounts": m.group("accounts"),
            "held": m.group("hold"),
            "signal": payload.get("signal"),
            "conf": payload.get("confidence"),
            "dq": payload.get("data_quality"),
            "era": payload.get("prompt_variant"),
            "px": payload.get("lastPrice"),
            "j_raw": payload.get("confidence_raw"),
            "j_blend": payload.get("confidence_blend"),
            "sector_score": payload.get("sector_score"),
            "regime_score": payload.get("regime_score"),
            "error": payload.get("error"),
        }
        for rex, keys in ((H1_RE, ("trail", "closes")),
                          (S1_RE, ("prior", "dconf", "cold")),
                          (D_RE, ("raw", "op", "damp")),
                          (B_RE, ("sec", "reg", "base", "blend", "blend_op")),
                          (E_RE, ("edgar",))):
            hit = rex.search(raw_line)
            for k in keys:
                rec[k] = hit.group(k) if hit else None

        for k in ("raw", "op", "damp", "base", "blend", "blend_op", "dconf"):
            if rec.get(k) is not None:
                rec[k] = int(rec[k])
        if rec.get("trail") is not None:
            rec["trail"] = float(rec["trail"])
        records.append(rec)

    if pm_shadowed:
        warnings.append(
            "PM append detected - {} repeat ticker row(s) ignored, AM value kept: {}"
            .format(len(pm_shadowed), ", ".join(sorted(set(pm_shadowed))))
        )
    return records, warnings


REGIME_STEP_WARN = 0.50   # DP-3C-ae (iv): reporting trigger, not a bar


def prior_session_log(this_log):
    """(Path, 'YYYY-MM-DD') of the newest canonical cohort log strictly BEFORE
    this one, or (None, None). See the anchoring note above LOG_NAME_RE."""
    this_log = Path(this_log)
    m = LOG_NAME_RE.match(this_log.name)
    if not m:
        return None, None
    this_date = m.group(1)
    cands = []
    for p in this_log.parent.glob("signals_*.log"):
        mm = LOG_NAME_RE.match(p.name)
        if mm and mm.group(1) < this_date:      # ISO dates sort lexically
            cands.append((mm.group(1), p))
    if not cands:
        return None, None
    d, p = max(cands, key=lambda c: c[0])
    return p, d


def prior_era(this_log, explicit=None):
    """('ok', (era, date, name, nrows, tickers)) or ('not-compared', reason).

    `tickers` added 2026-08-21 so the membership check runs off the SAME parse
    as the era alarm. Deliberately not a second read of the file: the 8/03
    lesson (analyze_log's thresholds desyncing from risk_engine) is that one
    field must have one source, and "which names ran yesterday" is one field.

    The prior era is read with parse_log -- the SAME extraction path today's era
    uses. Deliberately not a second regex: two sources of truth for one field is
    how analyze_log's gate thresholds desynced from risk_engine (2026-08-04)."""
    if explicit is not None:
        path = Path(explicit)
        m = LOG_NAME_RE.match(path.name)
        date = m.group(1) if m else path.name
        if not path.is_file():
            return "not-compared", "--prior-log {} does not exist".format(path)
    else:
        path, date = prior_session_log(this_log)
        if path is None:
            return "not-compared", ("no prior canonical signals_<date>.log beside {}"
                                    .format(Path(this_log).name))
    try:
        recs, _ = parse_log(path)
    except OSError as exc:
        return "not-compared", "prior log {} unreadable ({})".format(
            path.name, exc.__class__.__name__)
    if not recs:
        return "not-compared", "prior log {} parsed 0 signal rows".format(path.name)
    eras = sorted({r["era"] for r in recs if r["era"]})
    if len(eras) != 1:
        return "not-compared", ("prior log {} is not era-uniform ({}) - nothing to "
                                "compare against".format(path.name, eras or "no era stamp"))
    # 6th element ADDED 2026-09-16 (DP-3C-ae (iv)): the prior session's
    # regime_score, so the step check reads it off the SAME parse. None when
    # the prior log is not regime-uniform. Consumers guard on len() >= 6.
    p_reg = sorted({r["regime_score"] for r in recs if r.get("regime_score") is not None})
    # 7th element ADDED 2026-09-17: the prior session's DARK set (names that
    # carried an E tag reading "no filings"). WHY IT IS NEEDED HERE AND NOWHERE
    # ELSE: when a name LEAVES the cohort it is, by definition, absent from
    # today's records, so today's dark/covered split cannot classify it. Without
    # the prior split the membership check can say WHICH names left but not
    # WHICH ARM they left -- and a departure concentrated in the dark control is
    # a different finding from one concentrated in the treated names. None when
    # the prior log carries no E tags at all (a pre-EDGAR run), which is
    # reported as unclassifiable rather than silently as "covered".
    _tagged = [r for r in recs if r.get("edgar") is not None]
    p_dark = (frozenset(r["ticker"] for r in _tagged if r["edgar"] == "no filings")
              if _tagged else None)
    # 8th and 9th elements ADDED 2026-09-25: the prior session's run-fault
    # dropouts (DP-3C-at: a name that returns after one is not an ADDITION)
    # and its per-ticker operative confidence (DP-3C-ap: the composition
    # decomposition needs the prior values on the common names).
    _pn_an, p_skipped = log_faults(path)
    p_conf = {r["ticker"]: r["conf"] for r in recs
              if r.get("ticker") and isinstance(r.get("conf"), (int, float))}
    return "ok", (eras[0], date, path.name, len(recs),
                  frozenset(r["ticker"] for r in recs if r.get("ticker")),
                  p_reg[0] if len(p_reg) == 1 else None,
                  p_dark, p_skipped, p_conf)


def fmt(v, spec="", dash="--"):
    """Format that survives None. The h1_lag_trace crash of 7/28 was a bare
    {:+.3f} meeting a blank value after the console trace already looked correct."""
    if v is None:
        return dash
    try:
        return format(v, spec)
    except (TypeError, ValueError):
        return str(v)


def run_integrity(records, theta_src, warnings, prior=None, faults=None):
    """Daily Workflow v8.1 section 4 checks (first written against v6.0
    section 4), as assertions. Returns list of
    (level, message) where level is OK / WARN / FAIL / NOCHK.

    `prior` is the (state, detail) pair from prior_era(), or None if the caller
    did not ask for the era-change comparison at all.
    `faults` (ADDED 2026-09-25, DP-3C-at) is log_faults() for THIS log:
    (analysed_n, skipped_without_row). None = not read (old callers)."""
    out = []
    n = len(records)
    _an, _dropped = faults if faults is not None else (None, frozenset())
    if faults is not None:
        if _dropped:
            out.append(("FAIL", "ROW DROPPED (run fault, DP-3C-at) - {} analysed but "
                                "not written (quote skip or processing error): the cohort is "
                                "INCOMPLETE for {} today. NOT a watchlist change; episode "
                                "counts bridge it (DP-3C-ar)".format(
                                    ", ".join(sorted(_dropped)),
                                    "this name" if len(_dropped) == 1 else "these names")))
        if _an is not None and _an != n + len(_dropped):
            out.append(("FAIL", "run wrote {} row(s) of {} analysed, and only {} skip "
                                "line(s) account for the gap - cause NOT LOGGED".format(
                                    n, _an, len(_dropped))))
        elif _an is not None and not _dropped:
            out.append(("OK", "run wrote every analysed name ({} of {})".format(n, _an)))
    # ---- COHORT MEMBERSHIP ------------------------------------------------
    # LANDED 2026-08-21; built and tested 2026-08-18, then held on an ordering
    # prerequisite that had ALREADY BEEN SATISFIED on 2026-08-10 (signal_scan
    # entered edgar_parser_audit as parser [7]; log_tracker_crosscheck followed
    # on 8/12). The blocker was quoted as live on 8/18, 8/19 and 8/20 -- a
    # RETIRED BLOCKER STATED IN LIVE-BLOCKER GRAMMAR, which retired_criteria_audit
    # cannot see because it scans for retired criteria, not for satisfied
    # prerequisites.
    #
    # WHAT IT REPLACES. `EXPECTED_N = 24` was a hardcoded constant that had been
    # wrong against SIX successive true values. A check that cannot pass is
    # noise, and noise is how a real finding gets skipped -- the exact failure
    # mode the era alarm was built against and then reproduced on 8/20.
    #
    # MEMBERSHIP SUBSUMES THE COUNT: an unchanged set has an unchanged size, and
    # the set says WHICH name moved, which the count never could. GM left the
    # cohort for exactly one session on 2026-08-18 and nothing in the stack saw
    # it; this check is the thing that would have. An equal-size SWAP is the
    # case the count could never catch and case 6d pins it.
    #
    # THREE STATES KEPT DISTINCT, because a tool that prints a pass when it
    # could not run the check is the class DP-3C-j ruled on:
    #   OK    - compared against the prior session, unchanged
    #   FAIL  - compared, and the set CHANGED (during E4 a watchlist edit IS a
    #           finding on a measurement cohort)
    #   NOCHK - not compared; no usable prior log
    if prior is None:
        out.append(("NOCHK", "cohort membership NOT COMPARED - caller did not "
                             "request the prior-session comparison (count {})".format(n)))
    else:
        _p_state, _p_detail = prior
        if _p_state != "ok":
            out.append(("NOCHK", "cohort membership NOT COMPARED - {} (count {})"
                        .format(_p_detail, n)))
        elif len(_p_detail) < 5 or _p_detail[4] is None:
            out.append(("NOCHK", "cohort membership NOT COMPARED - prior log carries "
                                 "no ticker set (count {})".format(n)))
        else:
            _pe, _pdate, _pname, _pn, _ptk = _p_detail[:5]
            here = frozenset(r["ticker"] for r in records if r.get("ticker"))
            added, removed = sorted(here - _ptk), sorted(_ptk - here)
            # DP-3C-at: split run faults out of the membership comparison.
            _p_skipped = _p_detail[7] if len(_p_detail) >= 8 and _p_detail[7] else frozenset()
            returned = sorted(t for t in added if t in _p_skipped)
            added = [t for t in added if t not in _p_skipped]
            removed = [t for t in removed if t not in _dropped]
            if returned:
                out.append(("WARN", "RETURNED after a run-fault dropout on {} (DP-3C-at): {} "
                                    "- NOT an addition; membership is compared as if the "
                                    "name had been written".format(_pdate, ", ".join(returned))))
            if not added and not removed:
                out.append(("OK", "cohort membership UNCHANGED since {} ({} names; "
                                  "count {} vs {} in {})"
                            .format(_pdate, len(here), n, _pn, _pname)))
            else:
                bits = []
                if added:
                    bits.append("ADDED: " + ", ".join(added))
                if removed:
                    bits.append("REMOVED: " + ", ".join(removed))
                out.append(("FAIL",
                            "cohort membership CHANGED since {} ({} -> {} names) - {}"
                            "  ** during E4 a watchlist edit is a COHORT-LEVEL finding, "
                            "not a formatting one".format(_pdate, _pn, n, "; ".join(bits))))
                # ---- WHICH ARM MOVED (added 2026-09-17) ---------------------
                # THE COUNT AND THE NAMES ARE NOT THE FINDING. E4's arms are
                # covered (treated) vs dark (the T-C internal control), and a
                # change that lands entirely on one arm is a different event
                # from one spread across both: three dark names leaving does
                # not shrink the treatment, it shrinks the CONTROL, and the
                # control is what the endpoint's invalidation condition is
                # read on. This line classifies the movers so the arm effect
                # is on the face of the scan instead of being reconstructed by
                # hand from two sessions' dark lists.
                # REPORTING ONLY: no arm, endpoint, n or disposition moves.
                _pdark = _p_detail[6] if len(_p_detail) >= 7 else None
                _here_tagged = [r for r in records if r.get("edgar") is not None]
                _here_dark = frozenset(r["ticker"] for r in _here_tagged
                                       if r["edgar"] == "no filings")
                arm_bits = []
                if removed:
                    if _pdark is None:
                        arm_bits.append("REMOVED arm UNCLASSIFIABLE - prior log "
                                        "carries no E tags")
                    else:
                        # AMENDED 2026-10-22: "dark" and "T-C control" are
                        # not the same set. T-C is the 8 PRE-REGISTERED names
                        # (DP-3C-ao); a dark name outside it is said so.
                        rd = sorted(t for t in removed if t in _pdark and t in TC_PREREGISTERED)
                        rx = sorted(t for t in removed if t in _pdark and t not in TC_PREREGISTERED)
                        rc = sorted(t for t in removed if t not in _pdark)
                        arm_bits.append("REMOVED {} dark/T-C control ({}), {}{} covered ({})"
                                        .format(len(rd), ", ".join(rd) or "-",
                                                ("{} dark outside T-C ({}), ".format(
                                                    len(rx), ", ".join(rx)) if rx else ""),
                                                len(rc), ", ".join(rc) or "-"))
                if added:
                    if not _here_tagged:
                        arm_bits.append("ADDED arm UNCLASSIFIABLE - this run carries "
                                        "no E tags")
                    else:
                        # AMENDED 2026-10-22 (carried since 09-30): an ADDED
                        # dark name was labelled "dark/T-C control". It is
                        # dark, but it never joins the pre-registered control
                        # (DP-3C-ao: departures prospective, denominator N of 8).
                        ad = sorted(t for t in added if t in _here_dark)
                        ac = sorted(t for t in added if t not in _here_dark)
                        arm_bits.append("ADDED {} dark, outside T-C ({}) - an added name "
                                        "never joins the pre-registered control (DP-3C-ao), "
                                        "{} covered ({})"
                                        .format(len(ad), ", ".join(ad) or "-",
                                                len(ac), ", ".join(ac) or "-"))
                if arm_bits:
                    _one_armed = (removed and _pdark is not None
                                  and (not [t for t in removed if t in _pdark]
                                       or not [t for t in removed if t not in _pdark]))
                    # WARN, NOT FAIL, AND THE LEVEL IS THE POINT. `fails` counts
                    # FAIL and NOCHK, so a second FAIL here would print
                    # "2 integrity findings" for ONE event and inflate every
                    # findings count that cites this scan. This line ANNOTATES
                    # the FAIL above; it can never appear without it, so nothing
                    # can pass silently by being demoted to WARN.
                    out.append(("WARN", "  ^ arm effect (annotates the FAIL above): "
                                + "; ".join(arm_bits)
                                + ("  ** the change is ONE-ARMED - it moves that arm's "
                                   "n without touching the other" if _one_armed else "")))

    eras = sorted({r["era"] for r in records if r["era"]})
    if len(eras) == 1 and eras[0] in KNOWN_ERAS:
        out.append(("OK", "era stamp {} - {}".format(eras[0], KNOWN_ERAS[eras[0]])))
    elif len(eras) > 1:
        out.append(("FAIL", "era stamp NOT UNIFORM across rows: {}".format(eras)))
    elif not eras:
        out.append(("FAIL", "era stamp MISSING from every row"))
    else:
        out.append(("FAIL", "era stamp {} is UNKNOWN (known: {})"
                    .format(eras[0], sorted(KNOWN_ERAS))))

    # ---- ERA-CHANGE ALARM ------------------------------------------------
    # The check above asks "is this stamp uniform and known?". This one asks
    # "is it the SAME ARM AS YESTERDAY?" -- the question 2026-08-19 needed and
    # nothing asked. See the note above LOG_NAME_RE.
    if prior is not None:
        p_state, p_detail = prior
        this_era = eras[0] if len(eras) == 1 else None
        if p_state != "ok":
            out.append(("NOCHK", "era-change alarm NOT RUN - " + p_detail))
        elif this_era is None:
            out.append(("NOCHK", "era-change alarm NOT RUN - this log has no single era "
                                 "to compare"))
        else:
            p_era, p_date, p_name, p_n = p_detail[:4]
            if this_era == p_era:
                out.append(("OK", "era unchanged since {} ({}, {} rows in {})"
                            .format(p_date, p_era, p_n, p_name)))
            else:
                # DIRECTION MATTERS. Losing the treatment and restoring it are not
                # the same event and must not carry the same advice.
                was, now = ERA_RANK.get(p_era), ERA_RANK.get(this_era)
                if was is None or now is None:
                    out.append(("FAIL",
                                "era stamp CHANGED since {}: {} -> {}  ** one of these arms is "
                                "not in ERA_RANK, so the direction cannot be read. Treat as a "
                                "regression until it is classified"
                                .format(p_date, p_era, this_era)))
                elif now < was:
                    out.append(("FAIL",
                                "era stamp REGRESSED since {}: {} -> {}  ** TREATMENT LOST. "
                                "Check EQUITY_EDGAR. This cohort is a CONTROL run: it is ABSENT "
                                "from E4 rather than excluded from it, and the E4 clock does "
                                "not advance".format(p_date, p_era, this_era)))
                elif now == was:
                    # ADDED 2026-08-26. A deliberate generation bump at the SAME
                    # treatment rank is neither a loss nor a recovery, and the
                    # RESTORED advice below would be actively wrong for it.
                    out.append(("WARN",
                                "era stamp CHANGED since {}: {} -> {}  ** SAME treatment "
                                "rank, so nothing was lost or restored. This is a ruled "
                                "generation bump. Cohorts either side are DIFFERENT "
                                "MEASUREMENTS on the changed channel - do not pool across "
                                "the line. Confirm the ruling is recorded."
                                .format(p_date, p_era, this_era)))
                else:
                    out.append(("WARN",
                                "era stamp RESTORED since {}: {} -> {}  ** treatment is back and "
                                "THIS run is correct. The finding belongs to {}, not to today: "
                                "confirm that control cohort is recorded as ABSENT from E4"
                                .format(p_date, p_era, this_era, p_date)))

    # EDGAR coverage (3-C). Absent entirely on a pre-EDGAR run, which is not a
    # finding. On an EDGAR run, EVERY row carries an E tag; a row with none
    # means the tag was not emitted, which is a different problem from a
    # covered name legitimately having nothing to report.
    tagged = [r for r in records if r.get("edgar") is not None]
    if tagged:
        no_filings = [r["ticker"] for r in tagged if r["edgar"] == "no filings"]
        covered = len(tagged) - len(no_filings)
        untagged = [r["ticker"] for r in records if r.get("edgar") is None]
        if untagged:
            out.append(("FAIL", "E tag MISSING on: " + ", ".join(sorted(untagged))))
        elif covered == 0:
            out.append(("FAIL", "E tag present but EVERY row reads 'no filings' - "
                                "EDGAR fetched nothing (SEC_USER_AGENT / egress)"))
        else:
            _tc_here = sorted(TC_PREREGISTERED & frozenset(
                r["ticker"] for r in records if r.get("ticker")))
            _tc_gone = sorted(TC_PREREGISTERED - frozenset(_tc_here) - _dropped)
            _tc_ok = len(_tc_here) >= TC_FLOOR
            out.append(("OK" if _tc_ok else "WARN",
                        "T-C control arm (DP-3C-ao): {} of 8 pre-registered present ({}); "
                        "departed: {}; floor {} - DQ-stability read {}".format(
                            len(_tc_here), ", ".join(_tc_here) or "-",
                            ", ".join(_tc_gone) or "none", TC_FLOOR,
                            "READABLE (report both denominators)" if _tc_ok
                            else "UNREADABLE - below the ruled floor")))
            out.append(("OK", "EDGAR sections on {}/{} row(s); {} dark: {}"
                        .format(covered, len(records), len(no_filings),
                                ", ".join(sorted(no_filings)) or "none")))

        # DEGRADED-NAME ALARM, added 2026-08-20.
        # ANALYST NOTE: `fin=degraded` is DP-3C-j's per-ticker degradation
        #   signal and it has always been correct. The problem was that nothing
        #   read it. CORN degraded on 2026-08-18 and again on 2026-08-20 and
        #   both were discovered by hand-reading tags during the review, days
        #   after the rows entered the master. A per-ticker signal nobody
        #   surfaces is a per-ticker signal nobody has.
        #   Every degraded name is a COVERED name that did not receive the
        #   treatment, on a measurement cohort. That is a FAIL, not a WARN.
        degraded = sorted(r["ticker"] for r in tagged
                          if "fin=degraded" in (r.get("edgar") or ""))
        if degraded:
            out.append(("FAIL",
                        "EDGAR DEGRADED on {}: {}  ** {} covered name(s) did NOT "
                        "receive the statements block. These rows are in the cohort "
                        "but not in the treatment. Warm the cache before the next "
                        "run: python edgar_client.py --ticker {}"
                        .format(len(degraded), ", ".join(degraded),
                                len(degraded), degraded[0])))
        else:
            out.append(("OK", "no covered name degraded (fin=degraded absent)"))

    miss_raw = [r["ticker"] for r in records if r["j_raw"] is None]
    out.append(("OK" if not miss_raw else "FAIL",
                "confidence_raw present on all rows" if not miss_raw
                else "confidence_raw MISSING on: " + ", ".join(miss_raw)))

    miss_blend = [r["ticker"] for r in records
                  if r["j_blend"] is None or r["base"] is None or r["blend"] is None]
    out.append(("OK" if not miss_blend else "FAIL",
                "blend channel present on all rows" if not miss_blend
                else "blend channel INCOMPLETE on: " + ", ".join(miss_blend)))

    regimes = sorted({r["regime_score"] for r in records if r["regime_score"] is not None})
    out.append(("OK" if len(regimes) == 1 else "FAIL",
                "regime_score uniform at {}".format(regimes[0]) if len(regimes) == 1
                else "regime_score NOT uniform: {}".format(regimes)))
    # DP-3C-ae (iv), applied 2026-09-16. Uniformity never detected anything in
    # 21 sessions; RANGE and STEP are the properties at risk.
    #   range: -1.0 <= regime_score <= +1.0, else FAIL
    #   step : |change from the prior session| > REGIME_STEP_WARN -> WARN.
    # The 0.50 step is a REPORTING TRIGGER calibrated on 21 observations, not a
    # bar; re-derive it at 60+ observations.
    bad_range = [v for v in regimes if not (-1.0 <= float(v) <= 1.0)]
    out.append(("FAIL" if bad_range else "OK",
                "regime_score OUT OF RANGE [-1, +1]: {}".format(bad_range) if bad_range
                else "regime_score within [-1, +1]"))
    p_reg = None
    if prior is not None and prior[0] == "ok" and len(prior[1]) >= 6:
        p_reg = prior[1][5]
    if len(regimes) == 1 and p_reg is not None:
        step = float(regimes[0]) - float(p_reg)
        out.append(("WARN" if abs(step) > REGIME_STEP_WARN else "OK",
                    "regime_score step {:+.3f} ({} -> {}) vs prior session {}{}".format(
                        step, p_reg, regimes[0], prior[1][1],
                        " exceeds the {:.2f} reporting trigger".format(REGIME_STEP_WARN)
                        if abs(step) > REGIME_STEP_WARN else "")))
    else:
        out.append(("NOCHK", "regime_score step NOT COMPARED - no regime-uniform prior log"))

    cold = [r["ticker"] for r in records if r.get("cold")]
    if cold:
        out.append(("WARN", "S1 cold start (no prior state) on: " + ", ".join(cold)))
    else:
        out.append(("OK", "S1 prior state present on all rows"))

    errs = [r["ticker"] for r in records if r.get("error") or r.get("conf") in (0, None)]
    if errs:
        out.append(("WARN", "parse-error / zero-confidence rows: " + ", ".join(errs)))

    out.append(("WARN" if "NOT PROVENANCE-CLEAN" in theta_src else "OK",
                "THETA source: " + theta_src))
    for w in warnings:
        out.append(("WARN", w))
    return out


def reconcile(records):
    """Channel reconciliation. Every identity is COMPUTED and counted, not asserted
    from recollection - the three confidence channels have collided before."""
    checks = []

    def tally(label, pred, detail, rows=None):
        rows = records if rows is None else rows
        bad = [(r["ticker"], detail(r)) for r in rows if not pred(r)]
        checks.append((label, len(rows) - len(bad), len(rows), bad))

    # AMENDED 2026-12-10: a row whose H1 trajectory was unavailable carries
    # "D[trail n/a]" -- no raw/op/damp, because the damper never ran. On 12-10
    # SPCX's price-history fetch died on a connection reset, and this function
    # then compared None with an int: signal_scan crashed, wrote no
    # signal_scan_<date>.md, and outcome_sanity (which only appends to that
    # file) left no Checks F-I summary either. Such a row is now a FINDING of
    # its own ("D computed on every row"), the D identities are checked on the
    # rows that have a D block, and a row without one must carry its raw
    # confidence as the operative one (nothing damped it).
    with_d = [r for r in records if r.get("raw") is not None]
    no_d = [r for r in records if r.get("raw") is None]
    tally("D computed on every row (H1 trajectory present)",
          lambda r: r.get("raw") is not None,
          lambda r: "D[trail n/a]: no H1 trajectory, the damper did not run "
                    "(price history unavailable at the run)")
    if no_d:
        tally("row without D: json.confidence == confidence_raw (undamped)",
              lambda r: r["conf"] == r["j_raw"],
              lambda r: "conf {} vs confidence_raw {}".format(r["conf"], r["j_raw"]),
              rows=no_d)
    tally("json.confidence == D.op",
          lambda r: r["conf"] == r["op"],
          lambda r: "conf {} vs op {}".format(r["conf"], r["op"]), rows=with_d)
    tally("json.confidence_raw == D.raw",
          lambda r: r["j_raw"] == r["raw"],
          lambda r: "confidence_raw {} vs raw {}".format(r["j_raw"], r["raw"]), rows=with_d)
    tally("D.raw == B.base",
          lambda r: r["raw"] == r["base"],
          lambda r: "raw {} vs base {}".format(r["raw"], r["base"]), rows=with_d)
    # ANALYST NOTE (2026-09-08): this check is SPLIT IN TWO, closing an item
    #   owed since 2026-08-19 -- but not in the way it was owed.
    #
    #   THE ORIGINAL REQUEST (8/19, restated 8/25): "rephrase the D.op ==
    #   B.blend_op check as informational rather than FAIL, so the run's
    #   findings count means what it says." WS1/G2 is DESCOPED; a disagreement
    #   between the operative channel and a channel nothing reads is not a
    #   defect, and for fourteen sessions it was the ONLY thing standing
    #   between signal_scan and a zero-findings run.
    #
    #   WHY A PLAIN DOWNGRADE IS NOW WRONG: on 2026-09-08 the disagreement
    #   acquired a consequence. The three disagreeing rows were exactly the
    #   three BUYs, and MSFT read op 70 against blend_op 69 with a CHECK 5 gate
    #   of 70 -- admitted at ZERO MARGIN on the channel giving the higher
    #   number, rejected on the other. It was the second occurrence: the
    #   2026-08-27 review records "the blend would have knocked MSFT to 69,
    #   below the gate; NVDA to 71, still clearing." Downgrading everything to
    #   informational would have retired the check in the same session it first
    #   mattered.
    #
    #   So: the bare disagreement is INFO, and a disagreement that would ERASE
    #   AN ADMITTED ROW'S MARGIN is a FINDING. Nothing here reads the blend, no
    #   admission changes, and WS1 stays descoped -- the finding is about the
    #   ledger recording a resolved two-channel disagreement silently, in the
    #   admitting direction, on a zero-margin row.
    checks.append(("D.op == B.blend_op  [INFO: WS1 descoped, no disposition]",
                   sum(1 for r in with_d if r["op"] == r["blend_op"]),
                   len(with_d), []))
    _info_gap = [(r["ticker"], "op {} vs blend_op {}".format(r["op"], r["blend_op"]))
                 for r in with_d if r["op"] != r["blend_op"]]

    def _would_lose_gate(r):
        """True when the row CLEARS its CHECK 5 gate on D.op and would NOT on
        B.blend_op. Gates mirrored from risk_engine; SELL has its own."""
        gate = {"BUY": 70, "SELL": 65}.get(r.get("signal"))
        if gate is None or r.get("op") is None or r.get("blend_op") is None:
            return False
        return r["op"] >= gate > r["blend_op"]

    tally("no ADMITTED row loses its gate on the other channel",
          lambda r: not _would_lose_gate(r),
          lambda r: "op {} clears {} gate {} but blend_op {} does NOT "
                    "— admitted at margin {:+d} on the higher channel".format(
                        r["op"], r["signal"], {"BUY": 70, "SELL": 65}[r["signal"]],
                        r["blend_op"], r["op"] - {"BUY": 70, "SELL": 65}[r["signal"]]))
    # D1 applies FLOOR=35, which clamps the reduction and never raises confidence.
    # The D tag reports the COMPUTED damp, not the APPLIED reduction, so raw-op is
    # smaller than damp whenever the floor binds. Verified on 7/7 damped rows across
    # 2026-07-30 and 07-31. Assert the floor-aware identity, not the naive one.
    tally("D.op == floor-aware(raw, damp)  [FLOOR=35]",
          lambda r: r["op"] == (r["raw"] if r["raw"] < D1_FLOOR
                                else max(D1_FLOOR, r["raw"] - r["damp"])),
          lambda r: "op {} but floor-aware prediction {}".format(
              r["op"], r["raw"] if r["raw"] < D1_FLOOR
              else max(D1_FLOOR, r["raw"] - r["damp"])), rows=with_d)
    tally("HOLD never blend-adjusted (B.blend == B.base)",
          lambda r: r["signal"] != "HOLD" or r["blend"] == r["base"],
          lambda r: "HOLD blend {} vs base {}".format(r["blend"], r["base"]))

    # json.confidence_blend is ambiguous by name. Decide which it tracks from the
    # rows that can actually distinguish the two (blend != blend_op, i.e. damped).
    disc = [r for r in records if r["blend"] != r["blend_op"]]
    tracks_pre = sum(1 for r in disc if r["j_blend"] == r["blend"])
    tracks_post = sum(1 for r in disc if r["j_blend"] == r["blend_op"])
    return checks, (len(disc), tracks_pre, tracks_post), _info_gap


def held_open_gaps(records, theta):
    """F-11 (DP-V19, 2026-11-21; delegated by Rob 2026-11-21 07:59 CT). REPORT ONLY.
    trail5d ends at the PRIOR close (the H1 window holds completed sessions only,
    since 2026-08-26), so a gap at the open on a held name is not in it: on 11-18
    UNH opened -5.7% below its prior close and the adverse-move roster missed it.
    For each HELD row: gap = price at signal / the prior close - 1. Returns
    [(ticker, gap %, prior close, price at signal, trail5d)], worst first; a row
    without a price or a close series is skipped. Reads no outcome; nothing
    here reaches a gate, the damper or a count."""
    out = []
    for r in records:
        if (r.get("held") or "").upper() != "HELD":
            continue
        px = r.get("px")
        try:
            prev = float(str(r.get("closes") or "").split(">")[-1])
        except ValueError:
            continue
        if not isinstance(px, (int, float)) or isinstance(px, bool) or not px or prev <= 0:
            continue
        out.append((r["ticker"], 100.0 * (px / prev - 1.0), prev, float(px), r.get("trail")))
    return sorted(out, key=lambda x: x[1])


def gap_lines(records, theta):
    """The F-11 block's lines (DP-V19), printed under the adverse-move roster."""
    gaps = held_open_gaps(records, theta)
    out = ["  OPEN GAP ON HELD NAMES (price at signal vs the prior close; F-11, report only)"]
    big = [g for g in gaps if g[1] <= -theta]
    for tk, gp, prev, px, tr in big:
        out.append("  {:<5} gap {:>+7.2f}%  (prior close {:.2f} -> {:.2f} at signal)  trail5d {}{}".format(
            tk, gp, prev, px, (fmt(tr, "+.2f") + "%") if tr is not None else "--",
            "   NOT in the roster above (trail5d above -{:.1f}%)".format(theta)
            if tr is None or tr > -theta else ""))
    if not big:
        out.append("  none at or below -{:.1f}% ({} held{})".format(
            theta, len(gaps), "; largest gap {} {:+.2f}%".format(gaps[0][0], gaps[0][1]) if gaps else ""))
    out.append("  Context only: the damper reads trail5d, not this line; no count reads it.")
    return out


def render(records, theta, theta_src, warnings, counterfactual, prior=None, faults=None):
    L = []
    add = L.append
    date = next((r["date"] for r in records if r["date"]), "unknown")
    times = sorted(r["time"] for r in records if r["time"])

    integrity = run_integrity(records, theta_src, warnings, prior, faults)
    checks, (n_disc, pre, post), info_gap = reconcile(records)
    # NOCHK counts as a finding. "I could not check" must not cost less
    # attention than "I checked and it is fine" -- 2026-08-19.
    fails = [c for c in integrity if c[0] in ("FAIL", "NOCHK")] + [c for c in checks if c[3]]

    add("=" * 78)
    # ANALYST NOTE: print the era the LOG carries, never a constant. A header
    #   stating a value the tool did not read from the data is the defect class
    #   this project has paid for most often.
    obs_eras = sorted({r["era"] for r in records if r["era"]})
    era_str = obs_eras[0] if len(obs_eras) == 1 else (
        "MIXED:" + "/".join(obs_eras) if obs_eras else "MISSING")
    add("SIGNAL SCAN - {}  (era {}, {} rows)".format(date, era_str, len(records)))
    add("=" * 78)

    # ---- headline -------------------------------------------------------
    tr = {r["ticker"]: r for r in records if r["ticker"] in TRACERS}
    add("")
    add("HEADLINE")
    for t in TRACERS:
        r = tr.get(t)
        if not r:
            add("  {:<4} ABSENT from this log".format(t))
            continue
        q = r["trail"] is not None and r["trail"] <= -theta
        add("  {:<4} trail5d {:>+7.2f}%  raw {:>3} op {:>3} damp {:>2}   material adverse move: {}"
            .format(t, r["trail"], r["raw"], r["op"], r["damp"], "YES" if q else "no"))
    add("  Episode COUNT is not computed here - see h1_lag_trace.py (coalescing).")
    add("  {} integrity/reconciliation finding(s).".format(len(fails)) if fails
        else "  No integrity or reconciliation findings.")

    # ---- integrity ------------------------------------------------------
    add("")
    add("-" * 78)
    add("RUN INTEGRITY (Daily Workflow v8.1 section 4)")
    add("-" * 78)
    for level, msg in integrity:
        add("  [{:<4}] {}".format(level, msg))

    # ---- per-ticker table ----------------------------------------------
    add("")
    add("-" * 78)
    add("PER-TICKER CHANNELS (sorted by trailing 5-session move)")
    add("-" * 78)
    add("  {:<5} {:>8} {:>4} {:>4} {:>5} {:>5} {:>6} {:>7} {:<6} {:<22} {:>5}".format(
        "TKR", "trail5d", "raw", "op", "damp", "base", "blend", "blend_op", "DQ", "S1 prior chain", "dconf"))
    for r in sorted(records, key=lambda x: (x["trail"] is None, x["trail"])):
        add("  {:<5} {:>8} {:>4} {:>4} {:>5} {:>5} {:>6} {:>7} {:<6} {:<22} {:>5}".format(
            r["ticker"], fmt(r["trail"], "+.2f"), fmt(r["raw"]), fmt(r["op"]),
            fmt(r["damp"]), fmt(r["base"]), fmt(r["blend"]), fmt(r["blend_op"]),
            (r["dq"] or "--")[:6], (r["prior"] or ("COLD" if r.get("cold") else "--"))[:22],
            fmt(r["dconf"], "+d")))

    # ---- reconciliation -------------------------------------------------
    add("")
    add("-" * 78)
    add("CHANNEL RECONCILIATION")
    add("-" * 78)
    for label, ok, total, bad in checks:
        kind = "INFO" if label.startswith("D.op == B.blend_op") else \
               ("OK" if not bad else "FAIL")
        add("  [{:<4}] {:<52} {}/{}".format(kind, label, ok, total))
        for tkr, detail in bad:
            add("           {:<6} {}".format(tkr, detail))
        # The informational row lists its disagreements too -- they are still
        # worth seeing, they are simply not findings on a descoped channel.
        if label.startswith("D.op == B.blend_op") and info_gap:
            for tkr, detail in info_gap:
                add("           {:<6} {}".format(tkr, detail))
            add("           (WS1/G2 is DESCOPED -- context only, no disposition "
                "is read from the blend.")
            add("            A disagreement that would ERASE AN ADMITTED ROW'S "
                "MARGIN is checked")
            add("            separately below and IS a finding.)")
    add("")
    add("  json.confidence_blend semantics (rows where blend != blend_op: n={}):".format(n_disc))
    if n_disc == 0:
        add("    UNDETERMINED - no damped rows today, the two values coincide.")
    else:
        add("    tracks B.blend (pre-damping)  : {}/{}".format(pre, n_disc))
        add("    tracks B.blend_op (post-damp) : {}/{}".format(post, n_disc))
        if post == n_disc and pre != n_disc:
            add("    NOTE: the field named 'confidence_blend' carries the POST-damping value.")
            add("          Reading it as the blend channel before damping is a channel error.")

    # ---- today's adverse-move roster ------------------------------------
    add("")
    add("-" * 78)
    add("MATERIAL ADVERSE MOVES TODAY (trail5d <= -{:.1f}%)".format(theta))
    add("-" * 78)
    adverse = [r for r in records if r["trail"] is not None and r["trail"] <= -theta]
    if not adverse:
        add("  none")
    for r in sorted(adverse, key=lambda x: x["trail"]):
        add("  {:<5} {:>+7.2f}%   raw {:>3} -> op {:>3} (damp {})   tracer: {}".format(
            r["ticker"], r["trail"], r["raw"], r["op"], r["damp"],
            "YES" if r["ticker"] in TRACERS else "no"))
    add("  Non-tracer rows are context only. The WS2 episode universe is WMT/GM")
    add("  by pre-registration; widening it is an amendment, not a reading.")
    # F-11 (DP-V19): the gap at the open on HELD names, which trail5d cannot see
    add("")
    for line in gap_lines(records, theta):
        add(line)

    # ---- optional counterfactual ----------------------------------------
    if counterfactual:
        add("")
        add("-" * 78)
        add("*** NOT IN EVIDENCE - COUNTERFACTUAL ONLY - DO NOT CITE FOR G1 ***")
        add("-" * 78)
        add("  DP-8 (direction) and DP-9 (universe) are ruled. This block exists to")
        add("  show what the ruled-out definitions would have produced today, so the")
        add("  cost of the ruling is visible in the record. It is not gate evidence.")
        fav = [r for r in records if r["trail"] is not None and r["trail"] >= theta]
        add("    bidirectional would add (favourable, |trail| >= THETA):")
        for r in sorted(fav, key=lambda x: -x["trail"]):
            add("      {:<5} {:>+7.2f}%  tracer: {}".format(
                r["ticker"], r["trail"], "YES" if r["ticker"] in TRACERS else "no"))
        if not fav:
            add("      none")
        add("    full-universe would add (adverse, non-tracer): {}".format(
            ", ".join(r["ticker"] for r in sorted(adverse, key=lambda x: x["trail"])
                      if r["ticker"] not in TRACERS) or "none"))

    # ---- cohort profile --------------------------------------------------
    add("")
    add("-" * 78)
    add("COHORT PROFILE")
    add("-" * 78)
    sig_mix = {}
    dq_mix = {}
    for r in records:
        sig_mix[r["signal"]] = sig_mix.get(r["signal"], 0) + 1
        dq_mix[r["dq"]] = dq_mix.get(r["dq"], 0) + 1
    add("  signals : " + ", ".join("{} {}".format(k, v) for k, v in sorted(sig_mix.items())))
    add("  DQ      : " + ", ".join("{} {}".format(k, v) for k, v in sorted(dq_mix.items())))
    confs = [r["conf"] for r in records if isinstance(r["conf"], (int, float))]
    if confs:
        add("  conf    : mean {:.1f}  median {:.1f}  sd(pop) {:.2f}  min {}  max {}".format(
            st.mean(confs), st.median(confs), st.pstdev(confs), min(confs), max(confs)))
        # DP-3C-ap (RULED 2026-09-25): a cohort statistic quoted against a
        # prior session whose MEMBERSHIP differs travels with its composition
        # decomposition. 2026-09-17: 105% of the mean's "improvement" was three
        # names leaving. Printed only when the two sessions' name sets differ.
        _pd = prior[1] if prior and prior[0] == "ok" else None
        _pconf = _pd[8] if _pd and len(_pd) >= 9 else None
        if _pconf:
            _here = {r["ticker"]: r["conf"] for r in records
                     if isinstance(r["conf"], (int, float))}
            if set(_here) != set(_pconf):
                _common = sorted(set(_here) & set(_pconf))
                if _common:
                    _tot = st.mean(_here.values()) - st.mean(_pconf.values())
                    _gen = (st.mean(_here[t] for t in _common)
                            - st.mean(_pconf[t] for t in _common))
                    add("  vs {} ({} -> {} names): mean {:+.2f} pt = genuine {:+.2f} pt on the "
                        "{} common names + composition {:+.2f} pt (DP-3C-ap)".format(
                            _pd[1], len(_pconf), len(_here), _tot, _gen, len(_common),
                            _tot - _gen))
    # FIXED 2026-08-13. TWO defects lived in this block, both of them the
    # pooling error the block's own closing line warns about:
    #   (a) `at_gate` filtered on CONFIDENCE ALONE and listed HOLD rows under a
    #       heading that says "BUY gate". Measured across the 8 scans 7/30-8/13:
    #       12 names listed, 8 of them HOLDs. On 2026-08-03 and 2026-08-12 the
    #       line named 1 and 2 tickers while the true actionable count was ZERO.
    #       Same defect class as analyze_log.py's CONFIDENCE STATS (fixed
    #       2026-08-11) and the Dashboard's "# Signals >= 70% (actionable)".
    #   (b) `near_miss` admitted SELLs into a set labelled "near-miss BUYs".
    #       There is no single 70% gate: risk_engine CHECK 5 is BUY >= 70 and
    #       SELL >= 65, so a SELL at 66 CLEARS its gate and is not a near-miss
    #       at all. CBRS SELL @68 on 2026-06-26 would have printed here as a
    #       "true KEEP-70 near-miss" while build_near_miss_registry.py (BUY-only)
    #       correctly excluded it -- two instruments disagreeing on one row.
    # Gates mirrored from risk_engine.RiskConfig; a row clears ITS OWN gate.
    def _clears(r):
        if not isinstance(r["conf"], int):
            return False
        if r["signal"] == "BUY":
            return r["conf"] >= BUY_GATE
        if r["signal"] == "SELL":
            return r["conf"] >= SELL_GATE
        return False          # HOLD never clears anything - it is not a trade

    gate_cleared = [r for r in records if _clears(r)]
    hold_high = [r for r in records
                 if r["signal"] == "HOLD" and isinstance(r["conf"], int)
                 and r["conf"] >= BUY_GATE]
    band = [r for r in records if isinstance(r["conf"], int) and 60 <= r["conf"] < BUY_GATE]
    near_miss = [r for r in band if r["signal"] == "BUY"]
    add("  GATE-CLEARING DIRECTIONAL (BUY >= {}%, SELL >= {}%): {}".format(
        BUY_GATE, SELL_GATE,
        ", ".join("{} {} {}".format(r["ticker"], r["signal"], r["conf"])
                  for r in gate_cleared) or "none"))
    add("            (this is the actionable set - see build_actionable_registry.py)")
    add("  HOLD rows at/above {}% (CONTEXT ONLY, not actionable): {}".format(
        BUY_GATE, ", ".join(r["ticker"] for r in hold_high) or "none"))
    add("  conf 60-69: {} row(s), of which near-miss BUYs (KEEP-70 population): {}".format(
        len(band), ", ".join(r["ticker"] for r in near_miss) or "none"))
    add("            (a HOLD in that band is not a near-miss BUY - do not pool them;")
    add("             nor is a SELL, which clears its own {}% gate)".format(SELL_GATE))
    add("  run window: {} to {}".format(times[0] if times else "--", times[-1] if times else "--"))
    add("")
    add("Advisory-only - no orders - not financial advice.")
    return "\n".join(L), fails


# ---------------------------------------------------------------------------
# SELFTEST -- era-change alarm only. Negatives included on purpose: the failure
# mode this alarm exists to prevent is a check that quietly reads as a pass.
# ---------------------------------------------------------------------------

_SELFTEST_LINE = (
    '2026-08-19 09:30:40,742 | INFO | Signal JSON: {{"ticker": "AAPL", "signal": "HOLD", '
    '"confidence": 65, "data_quality": "HIGH", "prompt_variant": "{era}", "lastPrice": 316.38, '
    '"confidence_raw": 65, "confidence_blend": 65, "sector_score": 0.27, "regime_score": -0.65}} '
    '| [PHASE 3-C DRY RUN] [Roth IRA] [HELD] AAPL | Signal: HOLD | Confidence: 65% | '
    'Risk: APPROVED | H1[trail5d=+3.65%] | S1[prior=47,52; dconf=+5] | '
    'D[raw=65; op=65; trail=+3.65%; damp=0] | '
    'B[sec=0.27; reg=-0.65; w=0.15/0.15; base=65; blend=65; blend_op=65]\n'
)


def _st_write(d, name, era, tickers=("AAPL",), dark=None, edgar=False):
    """`tickers` added 2026-08-21 for the cohort-membership cases. The template
    line is AAPL's, so each extra name is that line with the ticker swapped in
    both the JSON and the human half -- the same substitution case 5 already
    used for its non-uniform-era fixture.

    `edgar` / `dark` added 2026-09-17 for the ARM-EFFECT cases. The template
    carries no E tag at all, so without these the fixture can only exercise the
    UNCLASSIFIABLE branch. With edgar=True every name gets an E tag; names in
    `dark` get `E[no filings]`, the rest get a covered tag."""
    p = Path(d) / name
    dark = set(dark or ())
    body = ""
    for tk in tickers:
        line = _SELFTEST_LINE.format(era=era)
        if tk != "AAPL":
            line = (line.replace('"AAPL"', '"{}"'.format(tk))
                        .replace("] AAPL |", "] {} |".format(tk)))
        if edgar:
            tag = ("E[no filings]" if tk in dark
                   else "E[8k=0; periodic=10-Q@2026-07-23; fin=9@2026-06-30]")
            line = line.rstrip("\n") + " | " + tag + "\n"
        body += line
    p.write_text(body, encoding="utf-8")
    return p


def _st_check(label, got, want):
    ok = got == want
    print("  [{}] {}".format("PASS" if ok else "FAIL", label))
    if not ok:
        print("        got  {!r}\n        want {!r}".format(got, want))
    return ok


def selftest():
    import shutil
    import tempfile
    ok = True
    d = Path(tempfile.mkdtemp(prefix="signal_scan_selftest_"))
    try:
        print("\nera-change alarm -- selftest")

        # 1. POSITIVE: same era on consecutive sessions -> 'ok', and the tuple
        #    names the prior session rather than asserting a constant.
        _st_write(d, "signals_2026-08-18.log", "A-S1D1-B1-E1")
        today = _st_write(d, "signals_2026-08-19.log", "A-S1D1-B1-E1")
        state, detail = prior_era(today)
        ok &= _st_check("unchanged era -> state 'ok'", state, "ok")
        ok &= _st_check("...and it reports the prior era and date",
                        (detail[0], detail[1]), ("A-S1D1-B1-E1", "2026-08-18"))
        recs, _w = parse_log(today)
        levels = {m: lv for lv, m in run_integrity(recs, "test", [], (state, detail))}
        ok &= _st_check("...and renders OK",
                        any(lv == "OK" and m.startswith("era unchanged")
                            for m, lv in levels.items()), True)

        # 2. THE 2026-08-19 CASE: treatment LOST -> FAIL, because a lost arm
        #    costs a measurement cohort.
        today = _st_write(d, "signals_2026-08-19.log", "A-S1D1-B1")
        state, detail = prior_era(today)
        recs, _w = parse_log(today)
        integ = run_integrity(recs, "test", [], (state, detail))
        lost = [m for lv, m in integ if lv == "FAIL" and "era stamp REGRESSED" in m]
        ok &= _st_check("treatment LOST -> exactly one FAIL", len(lost), 1)
        ok &= _st_check("...naming both arms in order",
                        "A-S1D1-B1-E1 -> A-S1D1-B1" in lost[0], True)
        ok &= _st_check("...and saying the cohort is ABSENT from E4",
                        "ABSENT" in lost[0], True)

        # 2b. THE 2026-08-20 CASE, and the reason this rule exists: treatment
        #     RESTORED must NOT be a FAIL, and must NOT tell the operator to
        #     check a flag that is now correct.
        _st_write(d, "signals_2026-08-19.log", "A-S1D1-B1")
        today = _st_write(d, "signals_2026-08-20.log", "A-S1D1-B1-E1")
        state, detail = prior_era(today)
        recs, _w = parse_log(today)
        integ = run_integrity(recs, "test", [], (state, detail))
        back = [m for lv, m in integ if lv == "WARN" and "era stamp RESTORED" in m]
        ok &= _st_check("treatment RESTORED -> WARN, not FAIL", len(back), 1)
        ok &= _st_check("...and NO era FAIL is emitted",
                        any(lv == "FAIL" and "era stamp" in m for lv, m in integ), False)
        ok &= _st_check("...and it does NOT say 'Check EQUITY_EDGAR'",
                        "Check EQUITY_EDGAR" in back[0], False)
        ok &= _st_check("...and it points the finding at the PRIOR session",
                        "belongs to 2026-08-19" in back[0], True)
        _rep, fails = render(recs, 5.0, "test", [], False, (state, detail))
        ok &= _st_check("...and a correct run is not flagged as a finding",
                        any("era stamp" in c[1] for c in fails), False)

        # 3. NEGATIVE: no prior log at all must render NOCHK, never OK, and must
        #    set the findings flag. This is the whole point of the level.
        d2 = Path(tempfile.mkdtemp(prefix="signal_scan_selftest_lone_"))
        try:
            lone = _st_write(d2, "signals_2026-08-19.log", "A-S1D1-B1")
            state, detail = prior_era(lone)
            ok &= _st_check("no prior log -> 'not-compared'", state, "not-compared")
            recs, _w = parse_log(lone)
            integ = run_integrity(recs, "test", [], (state, detail))
            ok &= _st_check("...renders NOCHK and never OK",
                            any(lv == "NOCHK" for lv, m in integ)
                            and not any(lv == "OK" and "era unchanged" in m for lv, m in integ),
                            True)
            _rep, fails = render(recs, 5.0, "test", [], False, (state, detail))
            ok &= _st_check("...and NOCHK sets the findings flag",
                            any(c[0] == "NOCHK" for c in fails), True)
        finally:
            shutil.rmtree(d2, ignore_errors=True)

        # 4. NEGATIVE: an archived non-cohort run must never be selected as the
        #    comparison. signals_2026-07-07_run1_coldstart.log is real, was never
        #    pasted, and a loose glob picks it.
        d3 = Path(tempfile.mkdtemp(prefix="signal_scan_selftest_anchor_"))
        try:
            _st_write(d3, "signals_2026-08-18_run1_coldstart.log", "A-S1D1-B1")
            _st_write(d3, "signals_2026-08-17.log", "A-S1D1-B1-E1")
            t = _st_write(d3, "signals_2026-08-19.log", "A-S1D1-B1-E1")
            path, pdate = prior_session_log(t)
            ok &= _st_check("archived cold-start run is NOT selected as prior",
                            (path.name, pdate), ("signals_2026-08-17.log", "2026-08-17"))
        finally:
            shutil.rmtree(d3, ignore_errors=True)

        # 6. COHORT MEMBERSHIP (landed 2026-08-21). Five cases, three of them
        #    negatives, because the state that must never be reachable is "the
        #    check could not run and printed OK anyway".
        d5 = Path(tempfile.mkdtemp(prefix="signal_scan_selftest_member_"))
        try:
            E = "A-S1D1-B1-E1"
            # 6a. POSITIVE: identical sets -> OK, and no FAIL mentioning membership.
            _st_write(d5, "signals_2026-08-18.log", E, ("AAPL", "MSFT", "GM"))
            t = _st_write(d5, "signals_2026-08-19.log", E, ("AAPL", "MSFT", "GM"))
            state, detail = prior_era(t)
            recs, _w = parse_log(t)
            integ = run_integrity(recs, "test", [], (state, detail))
            ok &= _st_check("membership unchanged -> OK",
                            any(lv == "OK" and "membership UNCHANGED" in m
                                for lv, m in integ), True)
            ok &= _st_check("...and no membership FAIL is emitted",
                            any(lv == "FAIL" and "membership" in m for lv, m in integ), False)
            ok &= _st_check("...and the prior ticker set rides on the era tuple",
                            detail[4], frozenset({"AAPL", "MSFT", "GM"}))

            # 6b. THE 2026-08-18 CASE: a name LEAVES the cohort. This is the
            #     event that actually happened, to GM, and that nothing saw.
            t = _st_write(d5, "signals_2026-08-19.log", E, ("AAPL", "MSFT"))
            state, detail = prior_era(t)
            recs, _w = parse_log(t)
            integ = run_integrity(recs, "test", [], (state, detail))
            gone = [m for lv, m in integ if lv == "FAIL" and "membership CHANGED" in m]
            ok &= _st_check("a name LEAVING -> exactly one FAIL", len(gone), 1)
            ok &= _st_check("...naming the departed name", "REMOVED: GM" in gone[0], True)
            ok &= _st_check("...and not inventing an addition", "ADDED" in gone[0], False)

            # 6c. A name JOINS -> also a FAIL, and named.
            _st_write(d5, "signals_2026-08-18.log", E, ("AAPL", "MSFT"))
            t = _st_write(d5, "signals_2026-08-19.log", E, ("AAPL", "MSFT", "USO"))
            state, detail = prior_era(t)
            recs, _w = parse_log(t)
            integ = run_integrity(recs, "test", [], (state, detail))
            join = [m for lv, m in integ if lv == "FAIL" and "membership CHANGED" in m]
            ok &= _st_check("a name JOINING -> exactly one FAIL", len(join), 1)
            ok &= _st_check("...naming the arrival", "ADDED: USO" in join[0], True)

            # 6d. THE CASE THE RETIRED COUNT COULD NEVER CATCH: an equal-size
            #     SWAP holds n constant. EXPECTED_N would have passed it silently.
            _st_write(d5, "signals_2026-08-18.log", E, ("AAPL", "MSFT", "GM"))
            t = _st_write(d5, "signals_2026-08-19.log", E, ("AAPL", "MSFT", "USO"))
            state, detail = prior_era(t)
            recs, _w = parse_log(t)
            integ = run_integrity(recs, "test", [], (state, detail))
            swap = [m for lv, m in integ if lv == "FAIL" and "membership CHANGED" in m]
            ok &= _st_check("an EQUAL-SIZE SWAP is still caught", len(swap), 1)
            ok &= _st_check("...naming both sides",
                            "ADDED: USO" in swap[0] and "REMOVED: GM" in swap[0], True)
            _rep, fails = render(recs, 5.0, "test", [], False, (state, detail))
            ok &= _st_check("...and a membership FAIL sets the findings flag",
                            any("membership" in c[1] for c in fails), True)

            # 6f. ARM EFFECT (added 2026-09-17). Four cases, two of them
            #     negatives. The state that must never be reachable is an
            #     arm-effect line asserted from today's dark set alone -- a
            #     departed name is ABSENT from today's records, so classifying
            #     it needs the prior session's split or it needs to say it
            #     cannot.
            #     POSITIVE: a purely DARK departure is named as one-armed.
            _st_write(d5, "signals_2026-08-18.log", E, ("AAPL", "MSFT", "XLU", "AIQ"),
                      dark=("XLU", "AIQ"), edgar=True)
            t = _st_write(d5, "signals_2026-08-19.log", E, ("AAPL", "MSFT"),
                          dark=(), edgar=True)
            state, detail = prior_era(t)
            recs, _w = parse_log(t)
            integ = run_integrity(recs, "test", [], (state, detail))
            arm = [m for lv, m in integ if lv == "WARN" and "arm effect" in m]
            ok &= _st_check("a DARK-ONLY departure -> exactly one arm-effect line",
                            len(arm), 1)
            ok &= _st_check("...counting both departures to the control arm",
                            "REMOVED 2 dark/T-C control (AIQ, XLU), 0 covered" in arm[0],
                            True)
            ok &= _st_check("...and flagging it ONE-ARMED",
                            "ONE-ARMED" in arm[0], True)
            #     NEGATIVE: ONE EVENT, ONE FINDING. The arm line must not
            #     inflate the count the closing reviews quote.
            _rep, _f = render(recs, 5.0, "test", [], False, (state, detail))
            ok &= _st_check("...without inflating the findings count",
                            len([c for c in _f if "membership" in c[1]
                                 or "arm effect" in c[1]]), 1)

            #     NEGATIVE: a MIXED departure is not one-armed.
            _st_write(d5, "signals_2026-08-18.log", E, ("AAPL", "MSFT", "XLU"),
                      dark=("XLU",), edgar=True)
            t = _st_write(d5, "signals_2026-08-19.log", E, ("AAPL",),
                          dark=(), edgar=True)
            state, detail = prior_era(t)
            recs, _w = parse_log(t)
            integ = run_integrity(recs, "test", [], (state, detail))
            arm = [m for lv, m in integ if lv == "WARN" and "arm effect" in m]
            ok &= _st_check("a MIXED departure -> 1 dark, 1 covered",
                            "REMOVED 1 dark/T-C control (XLU), 1 covered (MSFT)" in arm[0],
                            True)
            ok &= _st_check("...and NOT flagged one-armed",
                            "ONE-ARMED" in arm[0], False)

            #     2026-10-22: an ADDED dark name is dark but NOT T-C control.
            _st_write(d5, "signals_2026-08-18.log", E, ("AAPL", "MSFT"),
                      dark=(), edgar=True)
            t = _st_write(d5, "signals_2026-08-19.log", E, ("AAPL", "MSFT", "EFA"),
                          dark=("EFA",), edgar=True)
            state, detail = prior_era(t)
            recs, _w = parse_log(t)
            integ = run_integrity(recs, "test", [], (state, detail))
            arm = [m for lv, m in integ if lv == "WARN" and "arm effect" in m]
            ok &= _st_check("an ADDED dark name is labelled outside T-C",
                            bool(arm) and "ADDED 1 dark, outside T-C (EFA)" in arm[0]
                            and "dark/T-C control (EFA)" not in arm[0], True)

            #     NEGATIVE: no E tags anywhere -> UNCLASSIFIABLE, never a
            #     silent "0 dark".
            _st_write(d5, "signals_2026-08-18.log", E, ("AAPL", "MSFT", "XLU"))
            t = _st_write(d5, "signals_2026-08-19.log", E, ("AAPL", "MSFT"))
            state, detail = prior_era(t)
            recs, _w = parse_log(t)
            integ = run_integrity(recs, "test", [], (state, detail))
            arm = [m for lv, m in integ if lv == "WARN" and "arm effect" in m]
            ok &= _st_check("a pre-EDGAR prior log -> arm UNCLASSIFIABLE, not '0 dark'",
                            len(arm) == 1 and "UNCLASSIFIABLE" in arm[0]
                            and "0 dark" not in arm[0], True)

            #     NEGATIVE: an unchanged cohort emits NO arm-effect line at all.
            _st_write(d5, "signals_2026-08-18.log", E, ("AAPL", "MSFT"),
                      dark=("MSFT",), edgar=True)
            t = _st_write(d5, "signals_2026-08-19.log", E, ("AAPL", "MSFT"),
                          dark=("MSFT",), edgar=True)
            state, detail = prior_era(t)
            recs, _w = parse_log(t)
            integ = run_integrity(recs, "test", [], (state, detail))
            ok &= _st_check("an UNCHANGED cohort emits no arm-effect line",
                            any("arm effect" in m for _lv, m in integ), False)
        finally:
            shutil.rmtree(d5, ignore_errors=True)

        # 6e. NEGATIVE: no prior log -> NOCHK, never OK, and the count is still
        #     PRINTED. "I could not check" must not read as "I checked".
        d6 = Path(tempfile.mkdtemp(prefix="signal_scan_selftest_member_lone_"))
        try:
            lone = _st_write(d6, "signals_2026-08-19.log", "A-S1D1-B1-E1", ("AAPL", "MSFT"))
            state, detail = prior_era(lone)
            recs, _w = parse_log(lone)
            integ = run_integrity(recs, "test", [], (state, detail))
            ok &= _st_check("no prior log -> membership NOCHK, never OK",
                            any(lv == "NOCHK" and "membership NOT COMPARED" in m
                                for lv, m in integ)
                            and not any(lv == "OK" and "membership" in m for lv, m in integ),
                            True)
            ok &= _st_check("...and the count is still PRINTED, not asserted",
                            any("count 2" in m for lv, m in integ), True)
        finally:
            shutil.rmtree(d6, ignore_errors=True)

        # 5. NEGATIVE: a prior log that is not era-uniform cannot anchor the
        #    comparison, and must say so rather than compare against eras[0].
        d4 = Path(tempfile.mkdtemp(prefix="signal_scan_selftest_mixed_"))
        try:
            mixed = Path(d4) / "signals_2026-08-18.log"
            mixed.write_text(
                _SELFTEST_LINE.format(era="A-S1D1-B1")
                + _SELFTEST_LINE.format(era="A-S1D1-B1-E1").replace('"AAPL"', '"MSFT"')
                                                           .replace("] AAPL |", "] MSFT |"),
                encoding="utf-8")
            t = _st_write(d4, "signals_2026-08-19.log", "A-S1D1-B1-E1")
            state, detail = prior_era(t)
            ok &= _st_check("non-uniform prior log -> 'not-compared'", state, "not-compared")
            ok &= _st_check("...and says why", "not era-uniform" in detail, True)
        finally:
            shutil.rmtree(d4, ignore_errors=True)
    finally:
        shutil.rmtree(d, ignore_errors=True)

    # 7. DP-3C-ae (iv), 2026-09-16: regime RANGE and STEP, both directions.
    print("  -- regime_score range/step (DP-3C-ae iv)")
    base = dict(ticker="AAPL", era="A-S1D2-B1-E1", j_raw=60, j_blend=60, base=60,
                blend=60, cold=False, conf=60, error=None)

    def _lv(recs, prior, needle):
        return [lv for lv, m in run_integrity(recs, "test", [], prior) if needle in m]

    in_range = [dict(base, regime_score=-0.2)]
    ok &= _st_check("in-range value -> range OK", _lv(in_range, None, "within [-1, +1]"), ["OK"])
    out_range = [dict(base, regime_score=1.4)]
    ok &= _st_check("out-of-range value -> FAIL", _lv(out_range, None, "OUT OF RANGE"), ["FAIL"])
    p6 = ("ok", ("A-S1D2-B1-E1", "2026-09-01", "x.log", 1, frozenset({"AAPL"}), -0.9))
    ok &= _st_check("step +0.70 -> WARN", _lv(in_range, p6, "regime_score step"), ["WARN"])
    p6b = ("ok", ("A-S1D2-B1-E1", "2026-09-01", "x.log", 1, frozenset({"AAPL"}), -0.1))
    ok &= _st_check("step -0.10 -> OK", _lv(in_range, p6b, "regime_score step"), ["OK"])
    p5 = ("ok", ("A-S1D2-B1-E1", "2026-09-01", "x.log", 1, frozenset({"AAPL"})))
    ok &= _st_check("old 5-tuple prior -> NOCHK, no crash",
                    _lv(in_range, p5, "regime_score step"), ["NOCHK"])

    # 8. DP-3C-at (2026-09-25): a run fault is not a watchlist edit.
    print("  -- run-fault classification (DP-3C-at)")
    d8 = Path(tempfile.mkdtemp(prefix="signal_scan_selftest_at_"))
    try:
        E = "A-S1D2-B1-E1"
        hdr = "2026-09-23 09:32:58,102 | INFO | # ANALYZING {} UNIQUE TICKERS\n"
        skip = "2026-09-23 09:34:54,659 | WARNING | No quote data for {} \u2014 skipping.\n"
        _st_write(d8, "signals_2026-09-22.log", E, ("AAPL", "MSFT"), edgar=True)
        t = _st_write(d8, "signals_2026-09-23.log", E, ("AAPL",), edgar=True)
        t.write_text(hdr.format(2) + skip.format("MSFT") + t.read_text(encoding="utf-8"),
                     encoding="utf-8")
        recs, _w = parse_log(t)
        integ = run_integrity(recs, "test", [], prior_era(t), log_faults(t))
        ok &= _st_check("a skipped, unwritten name -> ROW DROPPED FAIL",
                        [lv for lv, m in integ if "ROW DROPPED" in m], ["FAIL"])
        ok &= _st_check("...and NO membership-CHANGED FAIL for it",
                        [m for lv, m in integ if "membership CHANGED" in m], [])
        ok &= _st_check("...and NO arm-effect line",
                        [m for lv, m in integ if "arm effect" in m], [])
        t2 = _st_write(d8, "signals_2026-09-24.log", E, ("AAPL", "MSFT"), edgar=True)
        integ = run_integrity(parse_log(t2)[0], "test", [], prior_era(t2), log_faults(t2))
        ok &= _st_check("the next session's return -> RETURNED WARN, not an ADDITION",
                        ([lv for lv, m in integ if "RETURNED" in m],
                         [m for lv, m in integ if "membership CHANGED" in m]), (["WARN"], []))
        # NEGATIVE: a genuine removal is still a membership FAIL.
        t3 = _st_write(d8, "signals_2026-09-25.log", E, ("AAPL",), edgar=True)
        t3.write_text(hdr.format(1) + t3.read_text(encoding="utf-8"), encoding="utf-8")
        integ = run_integrity(parse_log(t3)[0], "test", [], prior_era(t3), log_faults(t3))
        ok &= _st_check("NEGATIVE: a genuine departure (no skip line) -> membership FAIL",
                        len([m for lv, m in integ if lv == "FAIL" and "REMOVED: MSFT" in m]), 1)
        # NEGATIVE: a count gap with no skip line is a FAIL, not silence.
        t4 = _st_write(d8, "signals_2026-09-28.log", E, ("AAPL",), edgar=True)
        t4.write_text(hdr.format(3) + t4.read_text(encoding="utf-8"), encoding="utf-8")
        integ = run_integrity(parse_log(t4)[0], "test", [], None, log_faults(t4))
        ok &= _st_check("NEGATIVE: analysed 3, wrote 1, no skip line -> cause NOT LOGGED FAIL",
                        [lv for lv, m in integ if "cause NOT LOGGED" in m], ["FAIL"])
        # T-C floor (DP-3C-ao): 3 of 8 present -> UNREADABLE WARN.
        t5 = _st_write(d8, "signals_2026-09-29.log", E, ("AAPL", "NTR", "SPY", "QQQ"),
                       dark=("NTR", "SPY", "QQQ"), edgar=True)
        integ = run_integrity(parse_log(t5)[0], "test", [], None, None)
        ok &= _st_check("T-C arm at 3 of 8 (below floor 4) -> UNREADABLE WARN",
                        [lv for lv, m in integ if "T-C control arm" in m and "UNREADABLE" in m],
                        ["WARN"])
    finally:
        shutil.rmtree(d8, ignore_errors=True)

    # F-11 (DP-V19): the open-gap line on held names
    print("\nF-11 open gap on held names -- selftest")
    _recs = [dict(ticker="UNH", held="HELD", px=331.0, closes="355.0>352.1>351.0", trail=-2.1),
             dict(ticker="SCHD", held="HELD", px=27.9, closes="28.1>28.0", trail=-0.4),
             dict(ticker="NVDA", held="SCOUT", px=150.0, closes="170.0>165.0", trail=-9.0),
             dict(ticker="AAPL", held="HELD", px=None, closes="200.0", trail=1.0),
             dict(ticker="XLU", held="HELD", px=70.0, closes=None, trail=None)]
    g = held_open_gaps(_recs, 5.0)
    ok &= _st_check("held names only, worst first; no price or no closes -> skipped",
                    [x[0] for x in g], ["UNH", "SCHD"])
    ok &= _st_check("UNH: 331 / 351 - 1 = -5.70% against the PRIOR close (the last in the series)",
                    round(g[0][1], 2), -5.70)
    txt = "\n".join(gap_lines(_recs, 5.0))
    ok &= _st_check("the line prints and says the roster above did not catch it",
                    ("UNH   gap   -5.70%" in txt and "NOT in the roster above" in txt), True)
    ok &= _st_check("NEGATIVE: no gap at or below -5% -> 'none', with the largest gap named",
                    "none at or below -5.0% (1 held; largest gap SCHD -0.36%)" in "\n".join(
                        gap_lines([_recs[1]], 5.0)), True)

    # ADDED 2026-12-10: a row with no D block (H1 trajectory unavailable; the
    # damper did not run). On 12-10 SPCX's such row crashed reconcile() and no
    # signal_scan_<date>.md was written. The fixture is SPCX's 12-10 shape.
    print("\nrow without a D block (D[trail n/a]) -- selftest")
    d9 = Path(tempfile.mkdtemp(prefix="signal_scan_selftest_nod_"))
    try:
        p = _st_write(d9, "signals_2026-12-10.log", "A-S1D2-B1-E1", tickers=("AAPL", "SPCX"))
        txt = p.read_text(encoding="utf-8").splitlines(keepends=True)
        txt[1] = (txt[1].replace("H1[trail5d=+3.65%]", "H1[trajectory unavailable]")
                        .replace("D[raw=65; op=65; trail=+3.65%; damp=0]", "D[trail n/a]"))
        p.write_text("".join(txt), encoding="utf-8")
        recs, _w = parse_log(p)
        try:
            checks, _disc, _gap = reconcile(recs)
            ran = True
        except TypeError:
            checks, ran = [], False
        ok &= _st_check("reconcile() runs on a log with a D[trail n/a] row (crashed on 12-10)",
                        ran, True)
        byl = {c[0]: c for c in checks}
        dc = byl.get("D computed on every row (H1 trajectory present)")
        ok &= _st_check("...and it is a FINDING naming SPCX, 1 of 2 rows short",
                        (dc[1], dc[2], [t for t, _ in dc[3]]) if dc else None, (1, 2, ["SPCX"]))
        ok &= _st_check("...the D identities are checked on the row that has a D block",
                        byl.get("json.confidence == D.op", (0, 0, 0))[1:3], (1, 1))
        ok &= _st_check("...and the undamped row carries raw as operative (65 = 65)",
                        byl.get("row without D: json.confidence == confidence_raw (undamped)",
                                (0, 0, 0))[1:3], (1, 1))
    finally:
        shutil.rmtree(d9, ignore_errors=True)

    print("\n{}\n".format("ALL PASS" if ok else "FAILURES PRESENT"))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description="Per-ticker read of one day's signals log.")
    # NOT required=True: --selftest must be runnable without a log. Absence is
    # validated below so the error message stays specific.
    ap.add_argument("--log",
                    help=r"explicit path, e.g. logs\signals_2026-07-30.log")
    ap.add_argument("--md", help="write a markdown exhibit to this path")
    ap.add_argument("--theta", type=float, help="override THETA (non-canonical; warns)")
    ap.add_argument("--counterfactual", action="store_true",
                    help="print the NOT-IN-EVIDENCE DP-8/DP-9 block")
    ap.add_argument("--quiet", action="store_true", help="suppress stdout; exit 1 on findings")
    ap.add_argument("--prior-log", help="explicit prior-session log for the era-change alarm "
                                        "(default: newest canonical signals_<date>.log before "
                                        "this one, in the same directory)")
    ap.add_argument("--selftest", action="store_true",
                    help="run the era-change alarm's own tests and exit")
    args = ap.parse_args()

    if args.selftest:
        return selftest()

    if not args.log:
        print("ERROR: --log is required (or use --selftest)", file=sys.stderr)
        return 2
    log_path = Path(args.log)
    if not log_path.is_file():
        print("ERROR: no such log file: {}".format(log_path), file=sys.stderr)
        return 2

    theta, theta_src = resolve_theta()
    if args.theta is not None:
        theta, theta_src = args.theta, "--theta override ({}) - NOT PROVENANCE-CLEAN".format(args.theta)

    records, warnings = parse_log(log_path)
    if not records:
        print("ERROR: no signal rows parsed from {}".format(log_path), file=sys.stderr)
        return 2

    prior = prior_era(log_path, args.prior_log)
    report, fails = render(records, theta, theta_src, warnings, args.counterfactual, prior,
                           faults=log_faults(log_path))
    if not args.quiet:
        print(report)

    if args.md:
        md_path = Path(args.md)
        body = "# signal_scan - {}\n\n*Generated {} from `{}`. Advisory-only.*\n\n```\n{}\n```\n".format(
            next((r["date"] for r in records if r["date"]), "unknown"),
            datetime.now().strftime("%Y-%m-%d %H:%M"), log_path, report)
        md_path.write_text(body, encoding="utf-8")
        # Print AFTER the write succeeds. A clean console is not a completed run.
        print("Wrote: {}".format(md_path.resolve()))

    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

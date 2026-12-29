#!/usr/bin/env python3
"""
outcome_sanity.py — magnitude guard for the MANUAL-ENTRY outcome columns.

WHY THIS EXISTS
---------------
2026-08-07: WMT's closing price was entered as 11.85 instead of 111.85 (dropped
leading digit). It corrupted THREE cohorts at once, because every trading day is
simultaneously the +5d, +10d and +20d resolution date for three different cohorts.

Both existing gates ran and BOTH PASSED with the bad value in place:
  * recalc.py            -> 0 errors. 11.85 is a valid number; recalc catches
                            FORMULA errors, not MAGNITUDE errors.
  * log_tracker_crosscheck.py -> 24/24 CLEAN. It reconciles columns A-G, the
                            PASTED block. Columns H/I/J are manual entry and it
                            is structurally incapable of seeing them.

The outcome columns are the only manual surface in the project with no gate,
and they carry a 3x blast radius per cell. This closes that hole.

SCOPE / DISCIPLINE
------------------
  * Reads logs\\claude_equity_bot_tracker.xlsx (THE MASTER). Writes nothing.
  * HARD-REFUSES tracker_with_registry.xlsx as an input (exit 2), same guard as
    log_tracker_crosscheck.py.
  * Formula-cache immune: reads only Price columns G/H/I/J, never K/L/M/N.
  * Uses `trading_calendar.py` for the trading-day index -- NOT the master's
    own cohort dates. AMENDED 2026-08-26: deriving the index from cohort dates
    is exact only while the bot runs every session, and it relabels itself in
    silence when one is missed (2026-08-28 and 2026-08-31 are pre-registered
    no-run sessions). The old note called the absence of a second source a
    virtue; the honest answer is to have one and RECONCILE it, which
    trading_calendar.reconcile_against_cohorts() does on every run. Still no
    network and no data file.
  * Exit 0 = clean. Exit 1 = findings. Exit 2 = wrong input / usage error.

CHECKS
------
  A  QUOTE-vs-CLOSE (primary).  A +Nd price for resolution date D is a CLOSE for
     date D. The master already holds that ticker's Px@signal for date D in the D
     cohort. Same instrument, same day: they cannot differ much. This is the check
     that catches 11.85 against 112.01.
  B  CROSS-HORIZON AGREEMENT.  Several cohorts resolve on the same date for the
     same ticker (+5d of C, +10d of C-5, +20d of C-15). Those cells must hold the
     SAME price. Catches single-cell typos. Free.
  C  MAGNITUDE BACKSTOP.  |return| >= MAG_PCT at any horizon. Needs no calendar,
     so it still fires if A and B are unavailable. A cell corroborated outside
     this check may be retired via VERIFIED_REAL_MOVES; see that block. The
     retirement is Check-C-only and is pinned to the verified price.
  D  COHORT DISPERSION.  sd(pop) of a resolved cohort > SD_PCT. A corrupted row
     blows up dispersion before it changes the mean.
  F  LOG-CLOSE RECONCILIATION (added 2026-08-26). Every session log carries
     `H1[...; closes=a>b>c>d>e]` per ticker -- a machine-sourced close series
     from Schwab. Check F compares the manual outcome cells against it. It is
     the ONLY check here with an independent price source, so it is the only
     one that can see a value propagated CONSISTENTLY into all three horizon
     cells -- the shape that produced the AG defect, where B is unanimous and
     wrong and A is inside tolerance. Reports; does not gate (see
     CHECK_F_GATES_EXIT).
     AMENDED 2026-09-16 (DP-3C-ag): F now compares EVERY filled cell against
     the log close, including dates where the cells disagree with each other
     (previously skipped as "Check B's problem"), and its tolerance is the
     log's print precision (2dp -> 0.0051), not 0.05%. The 0.05% tolerance let
     a known-wrong MSFT cell (497.12 vs 496.914, 0.04%) pass both B and F.
  G  UNSETTLED / FUTURE CELLS (added 2026-09-16, DP-3C-ag). A filled cell whose
     resolution session has not settled yet cannot hold a close. GATES. Before
     this check such cells were skipped without a word: on 2026-09-16 the
     master held 80 closes for 2026-09-17/18 and the run reported CLEAN.
  H  DUE BUT BLANK (added 2026-10-22, DP-3C-ba; proposed 2026-10-20 as G-a).
     A cell whose resolution session HAS settled and is still blank. GATES.
     The mirror image of G: on 2026-10-20 the master was missing all 54 closes
     for 2026-10-19 (enter_closes never ran that evening) and every check
     here read CLEAN, because each of them reads only cells that hold a value.
     Rows with no Px@signal are counted, not gated: enter_closes cannot fill
     them (it has no return to compute), so gating them would be permanent.
  I  FORMULA AND CACHE INTEGRITY (added 2026-10-22, DP-3C-ba; G-b). Every
     K..N formula on the Signals sheet is the canonical from-signal one
     (repair_return_formulas.CANON), and every cached K/L/M/N value equals what
     that formula gives on the row's own prices. GATES. From 2026-09-16 to
     2026-10-21, L and M carried the chained (I-H)/H, (J-I)/I pattern on 575
     data rows; every data_only reader of +10d and +20d read the leg, not the
     return, and nothing here could see it because this module never read
     K..N. It still never TRUSTS K..N: it reads them only to compare them
     with the prices.
  VERDICT SENSITIVITY (added 2026-10-22). Each Check F line says whether
     taking the log's close would flip a verdict: the +5d N column
     ("VERDICT-SENSITIVE: N flips") or a +10d/+20d band or sign crossing.
     A PRECISION item that flips a verdict is not a rounding matter.

  AMENDED 2026-10-22 (DP-3C-bj): CHECK_F_GATES_EXIT is True. It was held False
  while GM 2026-08-20 was unadjudicated; that cell was settled against an
  external close on 2026-10-22 [R: outcome_close_repairs.log]. MATERIAL Check
  F items now gate; PRECISION items never do. The two remaining MATERIAL
  items (SND 2026-07-24, 07-27) were adjudicated the same day by D9: the
  master is right and the LOG is back-adjusted. They are retired through
  VERIFIED_LOG_ADJUSTED, pinned to both prices.

  AMENDED 2026-11-17 (F-9 guard (a) and F-5 guard (c); approved by Rob
  2026-11-17). Both report; neither touches a workbook.
  * Check I (3) COVERAGE GATES: a data row with a usable Px@signal must carry
    all four K..N formulas. The master's block ended at row 3000; cohorts
    11-10..11-17 (rows 3001-3181) had none, every existing check passed, and
    the 11-17 close entry wrote nothing. An info line now reports the formula
    rows left below the data, with a non-gating LOW HEADROOM note under five
    sessions.
  * Each Check F line is followed by the command that clears it: the
    repair_outcome_close.py dry run with ticker and date filled in, or a note
    that tonight's enter_closes --catch-up settles it (PRECISION tier, logs
    agreeing, no verdict flip).
  * --md PATH appends a Checks F/G/H/I summary to the scan exhibit
    (scan.bat passes signal_scan_<date>.md), replacing its own earlier
    section. It never creates the file and never changes the exit code. On
    11-10, 11-11 and 11-17 a gating finding was printed only in the console.

Advisory-only - no orders - not financial advice.
"""

import argparse
import datetime
import os
import statistics as st
import sys

try:
    import openpyxl
except ImportError:
    print("ERROR: openpyxl not available. Activate the venv.", file=sys.stderr)
    sys.exit(2)

# The trading-day index. Degrades to the old cohort-derived index rather than
# failing closed -- a gate that refuses to run is a gate nobody runs -- but it
# says so loudly, because the degraded mode is the one that mis-maps horizons
# across a missed session.
try:
    import trail_basis_audit as _tba
except ImportError:                                    # pragma: no cover
    _tba = None
try:
    import trading_calendar as _cal
except ImportError:                                    # pragma: no cover
    _cal = None

# Check F reports but does not gate while GM 2026-08-20 is unadjudicated
# (manual-entry error vs corporate-action-adjusted close). Flip to True once
# that is settled; a known-open item should not turn the gate red daily.
# AMENDED 2026-10-22 (DP-3C-bj): adjudicated 2026-10-22, so the gate is on.
CHECK_F_GATES_EXIT = True
CHECK_F_TOL_PCT = 0.05      # retained for the %-gap column only (see CHECK_F_TOL_ABS)
# AMENDED 2026-09-16 (DP-3C-ag). The log prints closes to 2dp, so a cell that
# holds the same close can differ from it by at most half a cent. Anything
# beyond that is a different number. The old 0.05% tolerance was 25 cents on a
# $500 stock and passed MSFT 497.12 against 496.914.
CHECK_F_TOL_ABS = 0.0051

# ---------------------------------------------------------------- thresholds
QUOTE_CLOSE_PCT = 10.0   # Check A: quote-to-close gap that warrants a look
AGREE_PCT       = 0.05   # Check B: tolerance for rounding on the same close
# Check C is horizon-scaled. Calibrated 2026-08-10 against the full record:
# the largest LEGITIMATE moves are CBRS -34.8% and MSFT +31.7% at +20d, so a
# flat 25% buried the real defect in true positives. These sit clear of both.
MAG_PCT = {"+5d": 30.0, "+10d": 40.0, "+20d": 50.0}
# The HOLD band, for the Check E breach split ONLY. This module does not and
# must not re-baseline it (Q4-2 parked); it is read here, never written.
BAND_PCT = 3.0
SD_PCT          = 12.0   # Check D: cohort dispersion ceiling

# ------------------------------------------------------- Check C allowlist
# VERIFIED REAL MOVES. Added 2026-08-26.
#
# WHY THIS EXISTS. Check C is the calendar-free backstop: it fires on magnitude
# alone so it still works when A and B cannot run. That makes it the only check
# here with no second opinion, and therefore the only one that produces standing
# true positives - a genuinely violent name reprints the same finding every day
# until the cell ages out of the +20d window. A standing finding trains the
# reader to skim the block, which defeats every other check in the file.
#
# The alternative was raising MAG_PCT. REJECTED: the thresholds were calibrated
# 2026-08-10 to sit just clear of the largest LEGITIMATE moves on record, so
# raising them re-buries the defect class the module was built to catch. An
# allowlist retires one verified cell and leaves the threshold where it is.
#
# DISCIPLINE - all four hold, or the entry does not suppress:
#   1. Scope is Check C ONLY. [A], [B] and [D] are never suppressed. If a cell
#      is allowlisted here and later disagrees across horizons or against its
#      same-day quote, it still fires - loudly, and by another name.
#   2. The entry PINS THE PRICE it was verified at. Change the cell and the
#      entry stops matching, so the finding comes back. An allowlist entry can
#      never become a permanent blind spot on a cell whose value has moved.
#   3. Ticker, row, date, horizon and price must ALL match. Row numbers shift
#      when cohort size changes (24 -> 25 -> 26 over Aug 2026); a shifted row
#      fails the match and the finding reappears. Fail-safe by construction.
#   4. Nothing is silently dropped. Suppressed findings print in their own
#      block with their reason, and the entry count prints in the header.
#
# An entry means "a human looked at this cell and corroborated it against
# something outside Check C." NOT "this number is large and I am tired of it."
#
# key   : (TICKER, master row)
# value : (cohort date, horizon, verified price, reason)
VERIFIED_REAL_MOVES = {
    ("CBRS", 1179): (
        "2026-07-29", "+10d", 262.06,
        "2026-08-26 triage. Corroborated twice outside Check C: all three "
        "cohorts resolving 2026-08-12 hold 262.06 (Check B clean), and CBRS "
        "Px@signal 2026-08-12 = 251.93, a +4.0% quote-to-close gap (Check A "
        "clean). Real move in a MEDIUM-DQ high-vol name; same ticker printed "
        "-14.60% trail5d on 2026-08-26. MAG_PCT was calibrated for CBRS "
        "-34.8% at +20d, never for +46.6% at +10d.",
    ),
    ("CBRS", 2357): (
        "2026-10-08", "+20d", 81.71,
        "2026-11-06 closing review (Claude); approved under Rob's delegation, DP-3C-bm. "
        "Corroborated three times outside Check C: all three cohorts "
        "resolving 2026-11-05 hold 81.71 (Check B clean); CBRS Px@signal "
        "2026-11-05 = 80.05, a +2.1% quote-to-close gap (Check A clean); the "
        "2026-11-06 log's H1 trace carries 81.71 (Check F agrees). Real move "
        "in a MEDIUM-DQ high-vol name; the 2026-11-06 scan printed -25.16% "
        "trail5d.",
    ),
    ("CBRS", 2777): (
        "2026-10-29", "+5d", 81.71,
        "2026-11-06 closing review (Claude); approved under Rob's delegation, DP-3C-bm. "
        "Corroborated three times outside Check C: all three cohorts "
        "resolving 2026-11-05 hold 81.71 (Check B clean); CBRS Px@signal "
        "2026-11-05 = 80.05, a +2.1% quote-to-close gap (Check A clean); the "
        "2026-11-06 log's H1 trace carries 81.71 (Check F agrees). Real move "
        "in a MEDIUM-DQ high-vol name; the 2026-11-06 scan printed -25.16% "
        "trail5d.",
    ),
    ("TWST", 2801): (
        "2026-10-29", "+5d", 120.61,
        "2026-11-06 closing review (Claude); approved under Rob's delegation, DP-3C-bm. "
        "Corroborated three times outside Check C: all three cohorts "
        "resolving 2026-11-05 hold 120.61 (Check B clean); TWST Px@signal "
        "2026-11-05 = 118.72, a +1.6% quote-to-close gap (Check A clean); the "
        "2026-11-06 log's H1 trace carries 120.61 (Check F agrees). The "
        "2026-11-06 scan printed -21.06% trail5d.",
    ),
    ("CBRS", 3214): (
        "2026-11-19", "+20d", 142.52,
        "2026-12-18 catch-up review (Claude); verified by Rob 2026-12-18 16:31 CT "
        "in his words: \"CBRS made that move it's valid\". Corroborated outside "
        "Check C: the same row's +10d cell (105.36) equals the 2026-12-04 close "
        "found on the web that evening; 142.52 is +35.3% on that close over 10 "
        "sessions. The +20d close was entered "
        "2026-12-18 by the departing-names line. Real move in a MEDIUM-DQ "
        "high-vol name.",
    ),
    ("CBRS", 3244): (
        "2026-11-20", "+20d", 141.38,
        "2026-12-27 (Claude); confirmed by Rob 2026-12-27 20:00 CT, \"Sounds good\", "
        "in reply to Claude's \"If you confirm 141.38 is right, I'll add row 3244\". "
        "The same rally Rob verified on 2026-12-18 for row 3214 (11-19 -> 12-18), "
        "one cohort later: 89.775 -> 141.38 (+57.5%). Corroborated outside Check C: "
        "an outside quote page shows CBRS closing 142.52 on 2026-12-18, equal to "
        "row 3214's +20d cell; 141.38 on 12-21 is -0.8% from it. Entered 2026-12-22 "
        "by the departing-names line. MEDIUM-DQ high-vol name.",
    ),
    ("SND", 3753): (
        "2026-12-16", "+5d", 5.54,
        "2026-12-28 (Claude); confirmed by Rob 2026-12-28 19:34 CT, \"I confirm SND's "
        "move\", in reply to Claude's \"Do you confirm SND's moves to 5.54 on 12-23 and "
        "5.635 on 12-24 are real\". 4.20 -> 5.54 (+31.9%). Corroborated outside Check C: "
        "the 12-23 close agreed with the 12-28 log's H1 (enter_closes, guarded); outside "
        "sources show SND 4.47 on 12-18 and 5.13 on 12-21 (+14.77% that day), equal to "
        "the master's 12-21 cell; the 12-28 scan printed +26.06% trail5d. One quote page "
        "showed 3.86 'Dec 24' with no year, taken as a 2025 snapshot [?]. MEDIUM-DQ held name.",
    ),
    ("SND", 3787): (
        "2026-12-17", "+5d", 5.635,
        "2026-12-28 (Claude); confirmed by Rob 2026-12-28 19:34 CT, as row 3753, one "
        "cohort later: 4.29 -> 5.635 (+31.4%). The 12-24 close agreed with the 12-28 "
        "log's H1 (log 5.63, its 2dp print). Same corroboration as row 3753.",
    ),
}

# ------------------------------------------------------- Check F allowlist
# VERIFIED LOG ADJUSTMENTS. Added 2026-10-22 (DP-3C-bj, D9).
#
# WHY THIS EXISTS. Check F treats the log's H1 close series as the
# independent source. D9 (2026-10-22) found that it is not always the raw
# close: Schwab's daily candles are BACK-ADJUSTED after some distributions.
# SND's logs fetched after its ~2026-07-28 ex-date carry closes x0.9786
# (4.66 -> 4.56, 4.72 -> 4.62, 4.81 -> 4.71 ...), exactly the external
# "Adjusted Close" column, while the master holds the official close (65 of
# 65 SND sessions agree with the external Close column). Regular dividends
# (JPM, SCHD) were NOT adjusted, so the class is per-distribution, not
# per-name.
#
# The same discipline as VERIFIED_REAL_MOVES: the entry pins the ticker, the
# session, the master price AND the log price. If either value moves, the
# entry stops matching and the finding returns. A suppressed item prints in
# its own block with its reason; nothing is dropped silently.
#
# key   : (TICKER, session ISO date)
# value : (master price, log price, reason)
VERIFIED_LOG_ADJUSTED = {
    ("SND", "2026-07-24"): (
        4.66, 4.56,
        "D9 2026-10-22: official close 4.66 (financialcontent.com Close); "
        "4.56 is the external Adjusted Close. 1 log fetched before the ~07-28 "
        "ex-date carries 4.66, 3 fetched after carry 4.56. Master correct."),
    ("SND", "2026-07-27"): (
        4.72, 4.62,
        "D9 2026-10-22: official close 4.72 (financialcontent.com Close); "
        "4.62 is the external Adjusted Close. All 4 carrying logs post-date "
        "the ~07-28 ex-date. Master correct."),
    # Added 2026-11-20 (Phase 4a review). Same class: a SPECIAL dividend of
    # $0.05, record date 2026-11-18 (8-K dated 2026-11-05; paid 11-30), so the
    # ex-date is 11-18 under T+1. Factor 1 - 0.05/4.72 = 0.98941 reproduces
    # every adjusted log value to the cent (4.58->4.53, 4.77->4.72,
    # 4.72->4.67). The 11-18 log, fetched on the ex-date morning before the
    # adjustment, carries the raw 4.72. 11-18 onward are not adjusted.
    ("SND", "2026-11-17"): (
        4.72, 4.67,
        "2026-11-20: raw close 4.72 (the 11-18 log, pre-adjustment); 4.67 = "
        "4.72 x (1 - 0.05/4.72), the $0.05 special dividend (record 11-18). "
        "Logs of 11-19 and 11-20 carry 4.67. Master correct."),
    # Pinned the same night for the session that tips on 2026-11-23, when a
    # third adjusted log (11-19, 11-20, 11-23) outvotes the two raw ones.
    # Reported as unmatched (allowlist hygiene, not a finding) until then.
    ("SND", "2026-11-16"): (
        4.77, 4.72,
        "2026-11-20: raw close 4.77 (logs of 11-17 and 11-18); 4.72 = "
        "4.77 x (1 - 0.05/4.72), the same $0.05 special dividend. Master correct."),
}

# Price equality for the pin. Tight enough that a real re-entry breaks the
# match; loose enough to survive float round-trip through openpyxl.
PIN_TOL = 1e-6

DATE_COL, TICKER_COL, SIGNAL_COL, PXSIG_COL = 1, 2, 4, 7
HORIZONS = [("+5d", 8, 5), ("+10d", 9, 10), ("+20d", 10, 20)]
FIRST_DATA_ROW = 5

REFUSED = "tracker_with_registry.xlsx"


def load(path):
    if os.path.basename(path).lower() == REFUSED.lower():
        print("=" * 78)
        print("REFUSED: %s is the GENERATED REPORT COPY, never an input." % REFUSED)
        print("Run against logs\\claude_equity_bot_tracker.xlsx (THE MASTER).")
        print("=" * 78)
        sys.exit(2)
    wb = openpyxl.load_workbook(path, data_only=True)
    if "Signals" not in wb.sheetnames:
        print("ERROR: no 'Signals' tab in %s" % path, file=sys.stderr)
        sys.exit(2)
    ws = wb["Signals"]
    rows = []
    for r in range(FIRST_DATA_ROW, ws.max_row + 1):
        d = ws.cell(r, DATE_COL).value
        if not isinstance(d, datetime.datetime):
            continue
        rows.append({
            "row": r,
            "date": d.date(),
            "tkr": ws.cell(r, TICKER_COL).value,
            "sig": ws.cell(r, SIGNAL_COL).value,
            "g": ws.cell(r, PXSIG_COL).value,
            "h": ws.cell(r, 8).value,
            "i": ws.cell(r, 9).value,
            "j": ws.cell(r, 10).value,
            # cached K..N, read ONLY by Check I to compare against the prices
            "k": ws.cell(r, 11).value,
            "l": ws.cell(r, 12).value,
            "m": ws.cell(r, 13).value,
            "n": ws.cell(r, 14).value,
        })
    return rows


# ---------------------------------------------------------------- Check I
# ADDED 2026-10-22 (DP-3C-ba). One definition of the canonical formulas, shared
# with the tool that repairs them, so the check and the repair cannot drift.
CACHE_TOL = 1e-9          # a return is a fraction; Excel and Python agree far
                          # inside this, and a chained leg misses it by ~1e-3
COVERAGE_WARN_SESSIONS = 5   # (3): warn, never gate, below this many sessions


def _row_ranges(nums, limit=8):
    """[3001, 3002, 3003, 3010] -> '3001-3003, 3010'."""
    spans, start, prev = [], None, None
    for n in sorted(nums):
        if start is None:
            start = prev = n
        elif n == prev + 1:
            prev = n
        else:
            spans.append((start, prev))
            start = prev = n
    if start is not None:
        spans.append((start, prev))
    txt = ", ".join(("%d" % a) if a == b else ("%d-%d" % (a, b)) for a, b in spans[:limit])
    return txt + (", ..." if len(spans) > limit else "")


def _rows_per_session(rows, last_n=10):
    """Rows the paste adds per session: the largest of the last `last_n`
    cohorts (the conservative figure for a headroom estimate). 0 if unknown."""
    counts = {}
    for r in rows:
        counts[r["date"]] = counts.get(r["date"], 0) + 1
    recent = [counts[d] for d in sorted(counts)[-last_n:]]
    return max(recent) if recent else 0


def _fill_to(last_data):
    """A round row to copy K:N down to: at least ~500 rows past the data."""
    return ((last_data + 500) // 1000 + 1) * 1000


def _band(sig, k, band=BAND_PCT / 100.0):
    sig = str(sig or "").strip().upper()
    if sig == "HOLD":
        return "YES" if abs(k) < band else "NO"
    if sig == "BUY":
        return "YES" if k > 0 else "NO"
    if sig == "SELL":
        return "YES" if k < 0 else "NO"
    return ""


def _blankish(v):
    return v is None or (isinstance(v, str) and v.strip() == "")


def check_integrity(path, rows, first_row=FIRST_DATA_ROW, detail=False):
    """Check I. Returns (findings, info) as lists of strings; with detail=True,
    (findings, info, coverage) where coverage is a dict for the fix line.

    (1) Formulas: every K..N cell carrying a formula, from first_row to the
        sheet's last row, resolves (shared formulas included) to the canonical
        text. Template rows below the data are checked too: the 10-27 paste
        would have dragged a broken N into use.
    (2) Cache: on every data row with a usable Px@signal, cached K/L/M equal
        (price - G)/G within CACHE_TOL, or are blank where the price is blank;
        cached N equals the band verdict on that K.
    A row whose Px@signal is blank or zero is skipped for (2) and counted.
    (3) Coverage (ADDED 2026-11-17, F-9, guard (a); approved by Rob
        2026-11-17): every data row with a usable Px@signal carries all four
        K..N formulas. (1) checks only the formula cells that EXIST, and (2)
        reads an absent cell as blank, which is what a blank price expects, so
        rows 3001-3181 (cohorts 11-10..11-17) passed both for a week with no
        formulas at all. The first close due on them (11-10's +5d, entered
        11-17) could not be written. This GATES: it fires the night the first
        uncovered cohort is pasted, five sessions before any close is due.
        An info line reports how many formula rows remain below the data."""
    findings, info = [], []
    try:
        import zipfile
        import repair_outcome_close as _roc
        import repair_return_formulas as _rrf
    except Exception as e:                                   # pragma: no cover
        return (["[I] formula/cache check unavailable: %s" % e], info) + (({},) if detail else ())
    try:
        zin = zipfile.ZipFile(path)
        xml = zin.read(_roc.signals_part(zin)).decode("utf-8")
        zin.close()
    except Exception as e:                                   # pragma: no cover
        return (["[I] could not read the Signals sheet XML: %s" % e], info) + (({},) if detail else ())
    cells, _groups, masters = _rrf.scan(xml, first_row)
    bad = {}
    for ref, c in cells.items():
        eff = _rrf.effective(ref, c, masters)
        if eff != _rrf.CANON[c["col"]].format(r=c["row"]):
            bad[ref] = eff
    by_col = {}
    for ref in bad:
        by_col.setdefault(ref[0], []).append(int(ref[1:]))
    for col in sorted(by_col):
        rs = sorted(by_col[col])
        ex = "%s%d" % (col, rs[0])
        findings.append("[I] %d %s formula cell(s) NOT canonical, rows %d..%d; e.g. "
                        "%s = %s (canonical %s)"
                        % (len(rs), col, rs[0], rs[-1], ex, bad[ex],
                           _rrf.CANON[col].format(r=rs[0])))
    info.append("[I] formulas: %d K..N formula cell(s) scanned from row %d, "
                "%d non-canonical" % (len(cells), first_row, len(bad)))

    # (3) coverage: a data row with a usable Px@signal must carry K, L, M and N.
    uncovered = {}
    for r in rows:
        if not num(r["g"]) or r["g"] == 0:
            continue
        lack = [c for c in "KLMN" if "%s%d" % (c, r["row"]) not in cells]
        if lack:
            uncovered[r["row"]] = (r, lack)
    full_rows = {}
    for c in cells.values():
        full_rows.setdefault(c["row"], set()).add(c["col"])
    full = sorted(n for n, cs in full_rows.items() if len(cs) == 4)
    last_formula = full[-1] if full else 0
    last_data = max((r["row"] for r in rows), default=0)
    if uncovered:
        rs = sorted(uncovered)
        d0, d1 = uncovered[rs[0]][0]["date"], uncovered[rs[-1]][0]["date"]
        n_cells = sum(len(v[1]) for v in uncovered.values())
        ex = "%s%d" % (uncovered[rs[0]][1][0], rs[0])
        findings.append("[I] %d data row(s) with a Px@signal carry NO K..N formula "
                        "(%d cell(s) absent), rows %s, cohort(s) %s; e.g. %s. "
                        "enter_closes cannot write a return into an absent cell, so "
                        "every close due on these rows would stay blank"
                        % (len(rs), n_cells, _row_ranges(rs),
                           d0 if d0 == d1 else "%s..%s" % (d0, d1), ex))
    headroom = last_formula - last_data
    per = _rows_per_session(rows)
    est = (" - about %d session(s) at %d row(s) a session" % (headroom // per, per)
           if per and headroom > 0 else "")
    info.append("[I] coverage: complete K..N formula rows end at row %d; data ends at "
                "row %d; %d formula row(s) below the data%s"
                % (last_formula, last_data, max(headroom, 0), est))
    if not uncovered and per and headroom < COVERAGE_WARN_SESSIONS * per:
        info.append("[i] LOW FORMULA HEADROOM (not gating): fewer than %d sessions of "
                    "K..N rows remain. In Excel, copy K:N from row %d down through row "
                    "%d, save, close." % (COVERAGE_WARN_SESSIONS, last_formula,
                                           _fill_to(last_data)))
    coverage = dict(uncovered=len(uncovered), last_formula=last_formula,
                    last_data=last_data, fill_to=_fill_to(last_data))

    mism, skipped, compared = [], 0, 0
    for r in rows:
        g = r["g"]
        if not num(g) or g == 0:
            skipped += 1
            continue
        for pk, ck, label in (("h", "k", "K"), ("i", "l", "L"), ("j", "m", "M")):
            px, cv = r[pk], r[ck]
            compared += 1
            if num(px):
                want = (px - g) / g
                if not num(cv):
                    mism.append((label, r, "cached %r, expected %.6f" % (cv, want)))
                elif abs(cv - want) > CACHE_TOL:
                    mism.append((label, r, "cached %.6f, expected %.6f (from Px@signal)"
                                 % (cv, want)))
            elif not _blankish(cv):
                mism.append((label, r, "cached %r with a blank price" % (cv,)))
        compared += 1
        if num(r["h"]):
            want = _band(r["sig"], (r["h"] - g) / g)
            if str(r["n"] or "").strip().upper() != want:
                mism.append(("N", r, "cached %r, expected %r" % (r["n"], want)))
        elif not _blankish(r["n"]):
            mism.append(("N", r, "cached %r with a blank +5d price" % (r["n"],)))
    by = {}
    for label, r, why in mism:
        by.setdefault(label, []).append((r, why))
    for label in sorted(by):
        lst = by[label]
        r0, why0 = lst[0]
        findings.append("[I] %d cached %s value(s) disagree with the prices, rows %d..%d; "
                        "e.g. %s row %d %s %s"
                        % (len(lst), label, min(x[0]["row"] for x in lst),
                           max(x[0]["row"] for x in lst), r0["tkr"], r0["row"],
                           r0["date"], why0))
    info.append("[I] cache: %d K..N value(s) compared with the prices, %d mismatched; "
                "%d row(s) skipped (no usable Px@signal)" % (compared, len(mism), skipped))
    if detail:
        return findings, info, coverage
    return findings, info


def _digit_signature(master, log_val):
    """Is the disagreement a SINGLE MIS-KEYED DIGIT?

    ADDED 2026-08-26, after Check F's first full-archive run returned 19
    candidates and the raw list was unreadable as a queue.

    THIS IS THE TRIAGE AXIS, AND MAGNITUDE IS NOT. The two live explanations
    for a Check F hit are a manual-entry error and a corporate-action-adjusted
    close from Schwab's price history. An ADJUSTMENT is proportional and
    non-round; it cannot produce "one digit off by one". So a single-digit
    signature is strong evidence for the typo class regardless of size --
    on the first full run these ranged from 0.061% (CORN) to 2.351% (NKE),
    which is why sorting by percentage buried the clearest cases.

    AMENDED 2026-10-22 (D9). "An adjustment cannot produce one digit off by
    one" is FALSE on a low-priced name. SND 2026-07-24/27 carried exactly
    this signature (4.66 vs 4.56, 4.72 vs 4.62), and it was a proportional
    back-adjustment in the LOG channel (x0.9786 after a distribution), with
    the master holding the official close. At $4.66 a 2.1% factor moves the
    tenths digit by one. The signature is still the best triage axis for a
    typo, but on a name under about $10 it is not evidence on its own: check
    the external Close and Adjusted Close columns before repairing.

    Returns (True, description) or (False, "").
    """
    for dp in (2, 3, 4):
        a = ("%%.%df" % dp % master).replace(".", "")
        b = ("%%.%df" % dp % log_val).replace(".", "")
        if len(a) != len(b):
            continue
        diff = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
        if len(diff) == 1:
            i = diff[0]
            return True, "SINGLE-DIGIT %s->%s at place %d of %s" % (a[i], b[i], i + 1, a)
        # TRANSPOSITION, added 2026-09-08. Two positions differ and each holds
        # the other's digit -- the second most common keying error after a
        # single mis-key, and previously invisible to this classifier.
        #
        # THE CASE THAT FOUND IT: WMT row 1337 held 180.4200 for 2026-09-03
        # while rows 1583 and 1711 held 108.4200 for the same date. 1-0-8 keyed
        # as 1-8-0. It surfaced through Check A (a +67.5% quote-to-close gap)
        # and Check B (cross-cohort disagreement) -- both MAGNITUDE channels --
        # and through nothing that looks at the SHAPE of the error.
        #
        # That ordering is luck, not design. A transposition of adjacent
        # low-order digits produces a SMALL percentage gap: it would clear
        # Check A's 10% tolerance, and would then need the other two cohorts to
        # hold a different value to surface at all. Keyed consistently across
        # all three cells, it would be invisible to every check in this module.
        # The same argument that justifies the single-digit axis justifies this
        # one -- a corporate-action adjustment is proportional and cannot
        # transpose two digits either.
        #
        # Adjacent swaps are labelled as such because they are the common form;
        # a non-adjacent swap is still a swap and is still reported.
        if len(diff) == 2:
            i, j = diff
            if a[i] == b[j] and a[j] == b[i]:
                kind = "ADJACENT " if j == i + 1 else ""
                return True, ("%sTRANSPOSITION %s%s->%s%s at places %d-%d of %s"
                              % (kind, a[i], a[j], b[i], b[j], i + 1, j + 1, a))
    return False, ""


def num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _wrap(text, width):
    """Minimal greedy wrap. stdlib textwrap would do, but this module has held
    to a no-surprises import set and the reasons are short."""
    out, line = [], ""
    for word in text.split():
        if line and len(line) + 1 + len(word) > width:
            out.append(line)
            line = word
        else:
            line = word if not line else line + " " + word
    if line:
        out.append(line)
    return out


def due_but_blank(rows, resolve, settled_through):
    """Check H's rule (DP-3C-ba). Returns ({session: [(tkr, row, label)]},
    n_blank_without_pxsig). A cell is DUE when its +n session is on or before
    `settled_through`; it is a finding when it is still blank and the row has
    a usable Px@signal (without one, enter_closes has nothing to compute)."""
    due, no_px = {}, 0
    for r in rows:
        for label, col, n in HORIZONS:
            v = r[{8: "h", 9: "i", 10: "j"}[col]]
            if num(v):
                continue
            rdate = resolve(r["date"], n)
            if rdate is None or rdate > settled_through:
                continue
            if not num(r["g"]) or r["g"] == 0:
                no_px += 1
                continue
            due.setdefault(rdate, []).append((r["tkr"], r["row"], label))
    return due, no_px


def _verdict_sensitivity(row_by_num, where_l, price):
    """ADDED 2026-10-22. Would replacing these cells with the log's close
    change a verdict? where_l is [(row, '+5d'|'+10d'|'+20d'), ...]. Returns
    a suffix for the Check F line ('' when nothing would change)."""
    notes = []
    for row, label in where_l:
        r = row_by_num.get(row)
        if r is None or not num(r["g"]) or r["g"] == 0:
            continue
        key = {"+5d": "h", "+10d": "i", "+20d": "j"}[label]
        old = r[key]
        if not num(old):
            continue
        o, n_ = (old - r["g"]) / r["g"], (price - r["g"]) / r["g"]
        if label == "+5d":
            if _band(r["sig"], o) != _band(r["sig"], n_):
                notes.append("row %d N flips %s->%s" % (row, _band(r["sig"], o), _band(r["sig"], n_)))
        else:
            hold = str(r["sig"] or "").strip().upper() == "HOLD"
            if hold and (abs(o) < BAND_PCT / 100.0) != (abs(n_) < BAND_PCT / 100.0):
                notes.append("row %d %s band crossing" % (row, label))
            elif (o > 0) != (n_ > 0):
                notes.append("row %d %s sign flip" % (row, label))
    return ("  VERDICT-SENSITIVE: " + "; ".join(notes)) if notes else ""


def log_close_consensus(rows, logs_glob, resolve):
    """{(ticker, session): (price, n_runs, {price: [run dates]})} - the close
    each session log's H1 trace carries, with the most-corroborated price as
    the challenger. Shared with enter_closes.py --settle-precision (DP-3C-bd)
    so the cell that Check F flags and the cell that is settled are found by
    one piece of code. Returns {} if trail_basis_audit is unavailable."""
    if _tba is None:                                       # pragma: no cover
        return {}
    import glob as _glob
    closes_ref = {}
    for r in rows:
        for label, col, n in HORIZONS:
            v = r[{8: "h", 9: "i", 10: "j"}[col]]
            if num(v):
                rd = resolve(r["date"], n)
                if rd is not None:
                    closes_ref.setdefault((r["tkr"], rd), []).append((v, r["row"], label))
    logs = sorted(set(_glob.glob(logs_glob) +
                      _glob.glob(os.path.join(os.path.dirname(logs_glob) or ".",
                                              "**", os.path.basename(logs_glob)),
                                 recursive=True)))
    seen = {}
    for lp in logs:
        m = _tba.LOG_DATE_RE.search(os.path.basename(lp))
        if not m:
            continue
        run_date = datetime.date.fromisoformat(m.group(1))
        per = _tba.parse_log(lp)
        if not per:
            continue
        ref_for_align = {k: v[0][0] for k, v in closes_ref.items()}
        a_in = _tba.score_alignment(per, run_date, ref_for_align, True)
        a_do = _tba.score_alignment(per, run_date, ref_for_align, False)
        last_is_run = a_in[0] >= a_do[0]
        for tkr, (_lbl, _tr, cl) in per.items():
            k = len(cl)
            for pos, price in enumerate(cl):
                back = (k - 1 - pos) if last_is_run else (k - pos)
                if back <= 0:
                    continue
                sess = resolve(run_date, -back)
                if sess is None:
                    continue
                seen.setdefault((tkr, sess), {}).setdefault(price, []).append(run_date)
    out = {}
    for key, byprice in seen.items():
        price, runs = max(byprice.items(), key=lambda kv: len(kv[1]))
        out[key] = (price, len(runs), byprice)
    return out


MD_BEGIN = "<!-- outcome_sanity:begin -->"
MD_END = "<!-- outcome_sanity:end -->"


def _md_summary(tracker, findings, checked_f, findings_f, findings_f_prec, fix_f,
                findings_g, findings_h, due_blank, no_pxsig, findings_i, info_i, cov_i):
    """F-5 (c), ADDED 2026-11-17 (approved by Rob 2026-11-17). The part of this
    run a reviewer must not miss, as markdown for the scan exhibit. On 11-10,
    11-11 and 11-17 a gating Check F or Check H finding was printed only in
    the console, above a "SCAN FINDINGS" banner that prints most nights, and
    the review read the scan exhibit, which did not carry it."""
    letters = sorted({f[1:f.index("]")] for f in findings if f.startswith("[") and "]" in f})
    out = []
    if findings:
        out.append("RESULT: FINDINGS - %d gating finding(s) in Check(s) %s"
                   % (len(findings), ", ".join(letters)))
    else:
        out.append("RESULT: CLEAN - no gating finding in Checks A-I")
    out.append("[F] %d log-close comparison(s); MATERIAL %d; PRECISION %d"
               % (checked_f, len(findings_f), len(findings_f_prec)))
    for f in findings_f + findings_f_prec[:20]:
        out.append("    " + f)
        if f in fix_f:
            out.append("      " + fix_f[f])
    if len(findings_f_prec) > 20:
        out.append("    ... and %d more PRECISION item(s) (console)" % (len(findings_f_prec) - 20))
    out.append("[G] %d close(s) entered for an unsettled session" % len(findings_g))
    out.append("[H] due-but-blank: %d cell(s) on %d settled session(s); %d on rows with no "
               "Px@signal (not gated)" % (sum(len(v) for v in due_blank.values()),
                                          len(due_blank), no_pxsig))
    for f in findings_h:
        out.append("    " + f)
    if findings_h:
        out.append("      FIX: python enter_closes.py --catch-up (dry run), then --apply. If it")
        out.append("      reports TARGET CELLS ABSENT, the K..N formulas ran out (Check I).")
    for line in info_i:
        out.append(line)
    for f in findings_i:
        out.append("    " + f)
    if cov_i.get("uncovered"):
        out.append("      FIX: in Excel, copy K:N from row %d down through row %d, save, close,"
                   % (cov_i["last_formula"], cov_i["fill_to"]))
        out.append("      then re-run scan.bat.")
    other = [f for f in findings if f[:3] not in ("[F]", "[G]", "[H]", "[I]")]
    out.append("Other gating findings (A, B, C, CAL): %d%s"
               % (len(other), " - listed in the console block" if other else ""))
    for f in other[:10]:
        out.append("    " + f)
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    return ("%s\n## outcome_sanity - Checks F, G, H, I\n\n"
            "*Appended by `outcome_sanity.py --md` at %s from `%s`. A re-run replaces "
            "this section. The full block is in the scan console.*\n\n```\n%s\n```\n%s\n"
            % (MD_BEGIN, stamp, os.path.basename(tracker), "\n".join(out), MD_END))


def _append_md(path, text):
    """Append `text` to the exhibit at `path`, replacing an earlier section
    between MD_BEGIN and MD_END. Never creates the file: a missing exhibit
    means the scan step did not write one, and a file created here would make
    chain_check [1] believe it had. Never changes the exit code."""
    if not os.path.isfile(path):
        print("  NOTE: --md %s not found - summary NOT appended (this tool never "
              "creates the scan exhibit)." % path)
        return False
    try:
        with open(path, encoding="utf-8") as fh:
            body = fh.read()
        i, j = body.find(MD_BEGIN), body.find(MD_END)
        if i != -1 and j > i:
            body = body[:i].rstrip("\n") + "\n\n" + text + body[j + len(MD_END):].lstrip("\n")
        else:
            body = body.rstrip("\n") + "\n\n" + text
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(body)
    except OSError as e:
        print("  [WARN] could not append the summary to %s (%s). The checks above "
              "are unaffected." % (path, e))
        return False
    print("  summary (Checks F, G, H, I) appended to %s" % path)
    return True


def default_resolve():
    """The calendar resolver outcome_sanity uses, for callers."""
    if _cal is None:                                       # pragma: no cover
        raise RuntimeError("trading_calendar.py is required")
    return _cal.shift_sessions


def main():
    ap = argparse.ArgumentParser(description="Magnitude guard for manual outcome columns.")
    ap.add_argument("--tracker", default=os.path.join("logs", "claude_equity_bot_tracker.xlsx"))
    ap.add_argument("--quiet", action="store_true", help="findings only")
    ap.add_argument("--logs", default=os.path.join("logs", "signals_*.log"),
                    help="session logs for Check F's close reconciliation")
    ap.add_argument("--quote-close-pct", type=float, default=QUOTE_CLOSE_PCT)
    ap.add_argument("--mag-scale", type=float, default=1.0,
                    help="multiplier on the horizon-scaled magnitude thresholds")
    ap.add_argument("--sd-pct", type=float, default=SD_PCT)
    ap.add_argument("--shape-n", type=int, default=10,
                    help="how many recent cohorts to show in the Check E shape table")
    ap.add_argument("--selftest", action="store_true",
                    help="offline self-test of Checks H and I on a synthetic master")
    ap.add_argument("--no-allowlist", action="store_true",
                    help="ignore VERIFIED_REAL_MOVES and show the raw ungated "
                         "[C] set (audit view - run this before trusting a clean result)")
    ap.add_argument("--md", default=None,
                    help="append this run's Checks F/G/H/I summary to an EXISTING scan "
                         "exhibit (scan.bat passes signal_scan_<date>.md). Replaces its "
                         "own earlier section; never creates the file (F-5, 2026-11-17)")
    args = ap.parse_args()
    if args.selftest:
        return selftest()

    if not os.path.exists(args.tracker):
        print("ERROR: not found: %s" % args.tracker, file=sys.stderr)
        sys.exit(2)

    findings_cal = []
    rows = load(args.tracker)
    dates = sorted({r["date"] for r in rows})
    idx = {d: i for i, d in enumerate(dates)}          # legacy fallback only

    # AMENDED 2026-08-26. `resolve(d, n)` is the +n-trading-day resolution date
    # and is correct whether or not the bot ran on any session in between.
    cal_notes = []
    if _cal is not None:
        def resolve(d, n):
            return _cal.shift_sessions(d, n)
        rec = _cal.reconcile_against_cohorts(dates)
        for d in rec["missing"]:
            findings_cal.append("[CAL] %s is an NYSE session with no cohort row "
                                "and no BOT_ABSENT entry. Either the bot missed a "
                                "run or the calendar is wrong; horizons around it "
                                "cannot be trusted until it is explained." % d)
        for d in rec["extra"]:
            findings_cal.append("[CAL] cohort rows exist for %s, which the calendar "
                                "says is not an NYSE session." % d)
        for d in rec["absent_expected"]:
            why, doc = _cal.BOT_ABSENT[d]
            cal_notes.append("%s - %s (%s)" % (d, why, doc))
    else:                                              # pragma: no cover
        def resolve(d, n):
            i = idx[d]
            return dates[i + n] if i + n < len(dates) else None
        cal_notes.append("trading_calendar.py NOT IMPORTABLE - horizons are "
                         "derived from cohort dates and WILL mis-map across any "
                         "missed session.")
    last_cohort = dates[-1]
    # (date, ticker) -> Px@signal, our same-day reference price
    pxsig = {(r["date"], r["tkr"]): r["g"] for r in rows if num(r["g"])}

    findings = []
    checked_a = skipped_a = 0
    after_cohort = 0          # filled cells resolving after the newest cohort

    # ---- Check G: a filled cell must resolve on a SETTLED session -----------
    # ADDED 2026-09-16 (DP-3C-ag). See the header. `settled_through` is the
    # last session whose regular close is final on this machine's clock; the
    # 16:15 ET rule is repair_outcome_close.market_settled(), one rule for the
    # project. If that module is unavailable the newest cohort date is used,
    # which is stricter (it refuses an evening entry for a session the bot did
    # not run) and never looser.
    findings_g = []
    settled_through = last_cohort
    settled_src = "newest cohort date (settlement clock unavailable)"
    try:
        from repair_outcome_close import market_settled as _ms
        if _cal is not None:
            t = datetime.date.today()
            if _cal.is_trading_day(t) and _ms(t)[0]:
                settled_through = t
            else:
                settled_through = _cal.prior_session(t)
            settled_src = "16:15 ET settlement clock"
    except Exception:                                   # pragma: no cover
        pass
    for r in rows:
        for label, col, n in HORIZONS:
            v = r[{8: "h", 9: "i", 10: "j"}[col]]
            if not num(v):
                continue
            rdate = resolve(r["date"], n)
            if rdate is None:
                findings_g.append("[G] %-5s row %-5d %s %s holds %.4f but its "
                                  "resolution date cannot be computed"
                                  % (r["tkr"], r["row"], r["date"], label, v))
            elif rdate > settled_through:
                findings_g.append("[G] %-5s row %-5d %s %s holds %.4f for %s, "
                                  "which has NOT SETTLED (settled through %s)"
                                  % (r["tkr"], r["row"], r["date"], label, v,
                                     rdate, settled_through))

    # ---- Check H: a SETTLED resolution must be filled (DP-3C-ba) -----------
    # ADDED 2026-10-22. See the header. Grouped by resolution session so the
    # line names the command that fixes it.
    due_blank, no_pxsig = due_but_blank(rows, resolve, settled_through)
    findings_h = []
    for rdate in sorted(due_blank):
        lst = due_blank[rdate]
        tks = sorted({t for t, _, _ in lst})
        findings_h.append("[H] %s has SETTLED and %d cell(s) resolving on it are blank "
                          "(%d ticker(s): %s)"
                          % (rdate, len(lst), len(tks),
                             ", ".join(tks[:12]) + (" ..." if len(tks) > 12 else "")))

    # ---- Check A: quote-vs-close, and Check B: cross-horizon agreement ------
    resolved_at = {}   # (resolution_date, ticker) -> list of (label, row, price)
    for r in rows:
        for label, col, n in HORIZONS:
            v = r[{8: "h", 9: "i", 10: "j"}[col]]
            if not num(v):
                continue
            rdate = resolve(r["date"], n)
            if rdate is None or rdate > last_cohort:
                # No same-day Px@signal exists yet, so A cannot run. This used
                # to be a SILENT skip; the count is now printed, and a cell
                # whose session has not settled is a Check G finding above.
                after_cohort += 1
                continue
            resolved_at.setdefault((rdate, r["tkr"]), []).append((label, r["row"], v, r["date"]))

            ref = pxsig.get((rdate, r["tkr"]))
            if not num(ref) or ref == 0:
                skipped_a += 1
                continue
            checked_a += 1
            gap = (v - ref) / ref * 100.0
            if abs(gap) > args.quote_close_pct:
                findings.append(
                    "[A] %-5s row %-5d %s %s price %.4f vs Px@signal %.4f on %s "
                    "-> %+.1f%% quote-to-close gap"
                    % (r["tkr"], r["row"], r["date"], label, v, ref, rdate, gap))

    info_b = []      # sub-tolerance disagreements: reported, never gating
    for (rdate, tkr), entries in sorted(resolved_at.items()):
        vals = [e[2] for e in entries]
        if not vals:
            continue
        detail = "; ".join("%s from %s (row %d) = %.4f" % (e[0], e[3], e[1], e[2]) for e in entries)
        spread_pct = (max(vals) - min(vals)) / max(abs(min(vals)), 1e-9) * 100.0
        if spread_pct > AGREE_PCT:
            findings.append("[B] %-5s disagreeing closes for %s -> %s" % (tkr, rdate, detail))
        elif max(vals) - min(vals) > 1e-6:
            # ADDED 2026-09-16 (DP-3C-ag). Two cells for the same close that
            # differ at all are not both right. Below AGREE_PCT this is not a
            # finding (the tolerance is unchanged) but it is no longer silent:
            # MSFT 2026-09-15 (497.12 vs 496.914, 0.04%) sat here unreported.
            info_b.append("[b] %-5s %s differs by %.3f%% -> %s"
                          % (tkr, rdate, spread_pct, detail))

    # ---- Check C: magnitude backstop ---------------------------------------
    suppressed = []          # allowlisted [C] hits, reported but not gating
    matched_keys = set()     # allowlist entries that actually fired
    for r in rows:
        if not num(r["g"]) or r["g"] == 0:
            continue
        for label, col, _ in HORIZONS:
            v = r[{8: "h", 9: "i", 10: "j"}[col]]
            if not num(v):
                continue
            ret = (v - r["g"]) / r["g"] * 100.0
            if abs(ret) < MAG_PCT[label] * args.mag_scale:
                continue
            line = ("[C] %-5s row %-5d %s %s return %+.1f%% (%.4f -> %.4f)"
                    % (r["tkr"], r["row"], r["date"], label, ret, r["g"], v))

            # Retire only on a FULL match: ticker, row, date, horizon, price.
            # Any drift in any field and the finding stands. See the
            # VERIFIED_REAL_MOVES block for why each field is in the key.
            entry = None if args.no_allowlist else VERIFIED_REAL_MOVES.get((r["tkr"], r["row"]))
            if (entry
                    and entry[0] == str(r["date"])
                    and entry[1] == label
                    and abs(entry[2] - v) <= PIN_TOL):
                matched_keys.add((r["tkr"], r["row"]))
                suppressed.append((line, entry[3]))
            else:
                findings.append(line)

    # ---- Check F: reconcile outcome cells against the log's close channel ---
    # WHY THIS IS THE ONLY CHECK THAT CAN SEE THE AG DEFECT CLASS. A, B and D
    # are all internal to the master: B compares the master against itself, so a
    # value propagated consistently into all three horizon cells is unanimous
    # and passes; A compares a close against a same-day 09:3x quote, a window
    # wide enough to swallow a plausible-looking wrong number. F brings in a
    # price the operator did not type.
    #
    # CORROBORATION IS THE POINT. The same session's close appears in up to
    # four different logs, because each run carries a multi-day close series.
    # A disagreement confirmed by four independent Schwab fetches is a different
    # claim from one seen once, and the two are NOT reported as if they were.
    findings_f = []
    findings_f_prec = []     # below 0.05% but beyond the log's print precision
    fix_f = {}               # finding line -> its fix line (F-5 (c), 2026-11-17)
    checked_f = 0
    row_by_num = {r["row"]: r for r in rows}
    suppressed_f, matched_adj = [], set()     # VERIFIED_LOG_ADJUSTED hits
    if _tba is not None:
        try:
            closes_ref = {}
            for r in rows:
                for label, col, n in HORIZONS:
                    v = r[{8: "h", 9: "i", 10: "j"}[col]]
                    if num(v):
                        rd = resolve(r["date"], n)
                        if rd is not None:
                            closes_ref.setdefault((r["tkr"], rd), []).append((v, r["row"], label))
            import glob as _glob
            logs = sorted(set(_glob.glob(args.logs) +
                              _glob.glob(os.path.join(os.path.dirname(args.logs) or ".",
                                                      "**", os.path.basename(args.logs)),
                                         recursive=True)))
            seen = {}       # (tkr, session) -> {log price -> [run dates]}
            for lp in logs:
                m = _tba.LOG_DATE_RE.search(os.path.basename(lp))
                if not m:
                    continue
                run_date = datetime.date.fromisoformat(m.group(1))
                per = _tba.parse_log(lp)
                if not per:
                    continue
                # Alignment is MEASURED per log, never assumed: if the H1 window
                # off-by-one is ever fixed, this follows it rather than breaking.
                ref_for_align = {k: v[0][0] for k, v in closes_ref.items()}
                a_in = _tba.score_alignment(per, run_date, ref_for_align, True)
                a_do = _tba.score_alignment(per, run_date, ref_for_align, False)
                last_is_run = a_in[0] >= a_do[0]
                for tkr, (_lbl, _tr, cl) in per.items():
                    k = len(cl)
                    for pos, price in enumerate(cl):
                        back = (k - 1 - pos) if last_is_run else (k - pos)
                        if back <= 0:
                            continue        # the live intraday element: no settled ref
                        sess = resolve(run_date, -back)
                        if sess is None:
                            continue
                        seen.setdefault((tkr, sess), {}).setdefault(price, []).append(run_date)

            for (tkr, sess), byprice in sorted(seen.items()):
                cells = closes_ref.get((tkr, sess))
                if not cells:
                    continue
                # The log price corroborated by the most runs is the challenger.
                price, runs = max(byprice.items(), key=lambda kv: len(kv[1]))
                spread = ("" if len(byprice) == 1 else
                          "  [logs disagree: also %s]"
                          % ", ".join("%.4f x%d" % (p, len(d))
                                      for p, d in sorted(byprice.items()) if p != price))
                # AMENDED 2026-09-16 (DP-3C-ag): EVERY cell is compared. Dates
                # whose cells disagree with each other used to be skipped as
                # "Check B's problem", so a wrong cell with a slightly different
                # sibling passed both checks. Now each cell is judged against
                # the log, and when the cells disagree the line says which one
                # the log sides with -- the adjudication hint.
                bad, good = [], []
                for v, row, label in cells:
                    checked_f += 1
                    (bad if abs(v - price) > CHECK_F_TOL_ABS else good).append((v, row, label))
                if not bad:
                    continue
                # One line per (ticker, session). Cells holding the same wrong
                # value are listed together; cells holding different wrong
                # values each get a line.
                by_val = {}
                for v, row, label in bad:
                    by_val.setdefault(round(v, 6), []).append((row, label))
                for v, where_l in sorted(by_val.items()):
                    sens = _verdict_sensitivity(row_by_num, where_l, price)
                    gap = (price - v) / v * 100.0 if v else float("nan")
                    material = abs(gap) >= CHECK_F_TOL_PCT
                    is_digit, sig = _digit_signature(v, price)
                    if not material:
                        # A last-place difference always "looks" like a
                        # single mis-keyed digit; the signature carries no
                        # information at this size and is not printed.
                        is_digit, sig = False, "precision tier"
                    hint = ""
                    if good:
                        hint = "  ADJUDICATION: log agrees with %s" % "/".join(
                            "row %d %s (%.4f)" % (g[1], g[2], g[0]) for g in good)
                    where = "/".join("row %d %s" % w for w in where_l)
                    adj = VERIFIED_LOG_ADJUSTED.get((tkr, str(sess)))
                    if (adj and not args.no_allowlist
                            and abs(adj[0] - v) <= PIN_TOL and abs(adj[1] - price) <= PIN_TOL):
                        suppressed_f.append(("[F] %-5s %s  master %.4f vs log %.4f  cells %s"
                                             % (tkr, sess, v, price, where), adj[2]))
                        matched_adj.add((tkr, str(sess)))
                        continue
                    line_f = ("[F] %-5s %s  master %.4f vs log %.4f  %+.3f%%  %d log(s)  "
                              "cells %s  %s%s%s%s"
                              % (tkr, sess, v, price, gap, len(runs), where,
                                 sig if is_digit else ("no digit signature" if material else sig),
                                 spread, hint, sens))
                    # F-5 (c): name the command that clears the line. A MATERIAL
                    # item, a verdict-sensitive one and one whose logs disagree
                    # all need an outside official close (DP-3C-bd); the rest of
                    # the PRECISION tier is settled by enter_closes --catch-up.
                    if material or sens or spread:
                        fix_f[line_f] = (
                            "FIX (dry run): python repair_outcome_close.py --ticker %s "
                            "--date %s --price <official close> --source-note "
                            "\"<source, read date>\"   then add --apply" % (tkr, sess))
                    else:
                        fix_f[line_f] = ("settled to the log close by tonight's "
                                         "enter_closes --catch-up (DP-3C-bd)")
                    findings_f.append((
                        0 if material else 1, 0 if is_digit else 1, -len(runs), -abs(gap),
                        line_f))
            findings_f.sort()
            findings_f_prec = [f[-1] for f in findings_f if f[0] == 1]
            findings_f = [f[-1] for f in findings_f if f[0] == 0]
        except Exception as e:                                 # pragma: no cover
            findings_f.append("[F] reconciliation unavailable: %s" % e)
    else:                                                      # pragma: no cover
        findings_f.append("[F] trail_basis_audit.py not importable - the log close "
                          "channel was not read this run.")

    # ---- Check D: cohort dispersion ----------------------------------------
    for d in dates:
        rr = []
        for r in rows:
            if r["date"] != d or not num(r["g"]) or r["g"] == 0 or not num(r["h"]):
                continue
            rr.append((r["h"] - r["g"]) / r["g"])
        if len(rr) >= 5:
            sd = st.pstdev(rr) * 100.0
            if sd > args.sd_pct:
                findings.append("[D] cohort %s +5d dispersion sd(pop) %.2f%% exceeds %.1f%%"
                                % (d, sd, args.sd_pct))

    # ---- Check E: COHORT SHAPE — off-centering and breach asymmetry ---------
    # ADDED 2026-08-13. NOT A FINDING and deliberately not appended to
    # `findings`: this reports, it does not gate.
    #
    # WHY IT BELONGS HERE. +5d "accuracy" on a ~92% HOLD population is one minus
    # the band-breach rate, and the band is pinned at 0 +/- 3% while the return
    # distribution sits at its own mean. Two numbers therefore explain almost all
    # of it, and neither is printed anywhere today:
    #   OFF-CENTERING = cohort mean / cohort sd. Measured over 56 resolved
    #     cohorts, %UP-breach against off-centering gives pearson r = +0.926.
    #     That correlation is MECHANICAL, not a discovery -- it is the band-breach
    #     identity restated -- which is exactly why it is a useful diagnostic and
    #     must never be quoted as a finding. All-56 median is 0.03; 2026-08-03
    #     through 08-06 ran 0.53-0.65, roughly twenty times the central value.
    #   UP/DOWN SPLIT of the breaches. Pooled across 56 cohorts it is 311/279 =
    #     52.7% up, near a coin flip. Over 2026-08-03..08-06 it was 30 UP / 1 DOWN.
    #     "It rose while we held" and "it fell while we held" score identically
    #     under a symmetric band; for a system whose terminal intent is execution
    #     they are not the same error.
    #
    # The E4 clock started 2026-08-13 into an unusually calm, strongly up-drifting
    # tape. If drift mean-reverts inside the E4 window, +5d accuracy falls for
    # reasons that have nothing to do with EDGAR. This block is what makes that
    # separable at the read.
    #
    # HONEST SCOPE NOTE (2026-08-13): an earlier draft of this rationale claimed
    # the figures were "unreconstructable for cohorts already past." THAT WAS
    # WRONG. Both derive from the Price columns, which are retained, so any past
    # cohort can be recomputed at any time. Printing them is a convenience and a
    # habit-former, NOT a data-preservation measure, and nothing here needed to
    # be rushed on that basis. Recorded rather than quietly dropped.
    shape = []
    for d in dates:
        vals, hold_vals = [], []
        for r in rows:
            if r["date"] != d or not num(r["g"]) or r["g"] == 0 or not num(r["h"]):
                continue
            ret = (r["h"] - r["g"]) / r["g"] * 100.0
            vals.append(ret)
            # The +/-3% band scores HOLD rows ONLY. A directional row is scored by
            # the sign test and can never "breach" - pooling it here would inflate
            # the count with rows the band was never applied to.
            if str(r["sig"]).strip().upper() == "HOLD":
                hold_vals.append(ret)
        if len(vals) < 5:
            continue
        mean, sd = st.mean(vals), st.pstdev(vals)
        breaches = [v for v in hold_vals if abs(v) > BAND_PCT]
        up = sum(1 for v in breaches if v > 0)
        shape.append((d, len(vals), mean, sd, (mean / sd if sd else float("nan")),
                      len(breaches), up, len(breaches) - up))

    if not args.quiet and shape:
        print("-" * 78)
        print("  COHORT SHAPE - context only, NOT a gate. Last %d resolved cohort(s):"
              % min(args.shape_n, len(shape)))
        print("    %-12s %4s %8s %7s %9s   %s" %
              ("cohort", "n", "mean%", "sd%", "off-ctr", "breach (UP/DOWN)"))
        for d, n_, mean, sd, oc, nb, up, dn in shape[-args.shape_n:]:
            print("    %-12s %4d %+8.2f %7.2f %9.2f   %3d (%d UP / %d DOWN)"
                  % (d, n_, mean, sd, oc, nb, up, dn))
        print("    off-ctr = mean/sd against a band fixed at 0 +/- %.0f%%. It is a"
              % BAND_PCT)
        print("    DEFINITIONAL restatement of the breach rate, not evidence.")

    # ---- COHORT COMPLETENESS -- which NAME went missing, and when -----------
    # ADDED 2026-09-08. The shape table above has been printing the evidence
    # for this since 2026-08-13 and nothing read it: cohort 2026-08-18 shows
    # n = 25 while every neighbouring cohort shows 26. The missing name is GM,
    # confirmed independently by h1_lag_trace, whose GM trace jumps 2026-08-17
    # -> 2026-08-19 while WMT carries an 08-18 row.
    #
    # GM IS ONE OF THE TWO PRE-REGISTERED WS2 TRACERS. Its episode clock reads
    # "0 post-deploy episode(s) in 42 session(s)" against WMT's 43 -- the gap
    # silently absorbed into a denominator. If the missing row carried a
    # trailing move, an episode could have been missed outright.
    #
    # WHY NOTHING CAUGHT IT. The calendar reconciliation checks SESSIONS ("no
    # unexplained missing sessions vs master", "no cohort rows on non-sessions")
    # and signal_scan checks membership against THE PREVIOUS LOG at run time.
    # Neither asks whether a cohort already in the master is short a name. A
    # per-ticker gap inside an otherwise-present cohort is invisible to every
    # gate in the chain.
    #
    # This reports and does not gate: a name legitimately leaves the watchlist,
    # and turning that into a failure would be wrong. What it must not do is
    # stay silent, which is what it did for three weeks.
    if not args.quiet and len(dates) >= 2:
        by_date = {}
        for r in rows:
            # FIXED 2026-09-16: this read r.get("ticker"), a key load() never
            # sets (it is "tkr"), so every cohort was the set {None} and the
            # detector added on 2026-09-08 could never fire. GM 2026-08-18 was
            # never reported by it.
            by_date.setdefault(r["date"], set()).add(r.get("tkr"))
        gaps = []
        ordered = sorted(by_date)
        for i in range(1, len(ordered) - 1):
            prev_s, cur_s, next_s = (by_date[ordered[i - 1]], by_date[ordered[i]],
                                     by_date[ordered[i + 1]])
            # Present either side, absent in the middle: a GAP, not a departure.
            missing = sorted((prev_s & next_s) - cur_s)
            if missing:
                gaps.append((ordered[i], missing, len(cur_s), len(prev_s)))
        if gaps:
            print("-" * 78)
            print("  COHORT COMPLETENESS - %d cohort(s) missing a name that is present"
                  % len(gaps))
            print("  on BOTH neighbours. Reported, NOT a gate: a name may legitimately")
            print("  leave the watchlist, but a name that returns the next session did")
            print("  not leave -- it was dropped, and any per-ticker denominator built")
            print("  over that window is one short without saying so.")
            for d, missing, n_cur, n_prev in gaps:
                print("    %-12s n=%d (neighbours %d)  MISSING: %s"
                      % (d, n_cur, n_prev, ", ".join(missing)))

    # ---- report -------------------------------------------------------------
    if not args.quiet:
        print("=" * 78)
        print("OUTCOME-COLUMN SANITY CHECK - %s" % datetime.date.today())
        print("=" * 78)
        print("  master  : %s" % args.tracker)
        print("  rows    : %d | cohorts %d | %s -> %s" % (len(rows), len(dates), dates[0], dates[-1]))
        print("  thresholds: quote-close %.1f%% | magnitude %s (x%.2f) | dispersion %.1f%%"
              % (args.quote_close_pct,
                 "/".join("%s %.0f%%" % (k, v) for k, v in MAG_PCT.items()),
                 args.mag_scale, args.sd_pct))
        print("  [A] quote-vs-close comparisons made: %d (skipped %d - no same-day reference)"
              % (checked_a, skipped_a))
        print("  [A/B] %d filled cell(s) resolve after the newest cohort (%s) - no"
              % (after_cohort, last_cohort))
        print("        same-day reference yet; each is checked by [G] below")
        print("  [G] settled through %s (%s)" % (settled_through, settled_src))
        print("  [C] allowlist: %d verified-real-move entry(ies)%s"
              % (len(VERIFIED_REAL_MOVES),
                 " - DISABLED (--no-allowlist)" if args.no_allowlist else ""))
        print("  [F] allowlist: %d verified log-adjustment entry(ies)%s"
              % (len(VERIFIED_LOG_ADJUSTED),
                 " - DISABLED (--no-allowlist)" if args.no_allowlist else ""))
        print("-" * 78)

    # ---- allowlist hygiene --------------------------------------------------
    # An entry that no longer matches anything is reported, never assumed
    # harmless: it means the cell, the row or the date moved under it. Not a
    # finding (it suppresses nothing, so it cannot hide a defect), but it is
    # dead weight in a gate and dead weight is how gates rot.
    stale = [k for k in VERIFIED_REAL_MOVES if k not in matched_keys]
    if stale and not args.no_allowlist and not args.quiet:
        print("  [!] %d STALE allowlist entry(ies) - matched no [C] hit this run:" % len(stale))
        for tkr, row in sorted(stale, key=lambda k: k[1]):
            d, lbl, px, _ = VERIFIED_REAL_MOVES[(tkr, row)]
            print("      %-5s row %-5d %s %s @ %.4f - row/date/price moved, or the"
                  % (tkr, row, d, lbl, px))
            print("      %s move aged out. Verify, then delete the entry." % (" " * 5))
        print("-" * 78)

    if suppressed:
        print("  %d SUPPRESSED [C] finding(s) - verified real moves, NOT gating:" % len(suppressed))
        for line, reason in suppressed:
            print("    " + line)
            for chunk in _wrap(reason, 68):
                print("        " + chunk)
        print("    Re-run with --no-allowlist to see these as findings.")
        print("-" * 78)

    if cal_notes and not args.quiet:
        print("  CALENDAR - pre-registered bot-absent session(s) in range:")
        for nline in cal_notes:
            print("      " + nline)
        print("      Horizons are mapped on the NYSE calendar, so these do NOT")
        print("      shift any resolution date. Recorded so the gap stays visible.")
        print("-" * 78)

    if info_b and not args.quiet:
        print("  %d SUB-TOLERANCE [b] disagreement(s) - two cells for one close that"
              % len(info_b))
        print("  differ by less than %.2f%%. INFO, not a finding; one of them is"
              % AGREE_PCT)
        print("  still wrong. Check F below says which, where a log carries it.")
        for line in info_b:
            print("    " + line)
        print("-" * 78)

    if not args.quiet:
        print("  [F] log-close comparisons made: %d cell(s), tolerance %.4f "
              "(the log's 2dp print)" % (checked_f, CHECK_F_TOL_ABS))
    if findings_f:
        print("  %d CHECK F FINDING(S) - independent price source disagrees "
              "with a manual cell%s:"
              % (len(findings_f), "" if CHECK_F_GATES_EXIT else " (REPORTING ONLY)"))
        n_digit = sum(1 for f in findings_f if "SINGLE-DIGIT" in f)
        n_trans = sum(1 for f in findings_f if "TRANSPOSITION" in f)
        if n_digit:
            print("    %d with a SINGLE MIS-KEYED DIGIT - a corporate-action adjustment"
                  % n_digit)
            print("    is proportional and cannot produce this, so these are the")
            print("    typo-class queue. Size does NOT rank them; the signature does.")
        if n_trans:
            print("    %d with a TRANSPOSITION (two digits swapped) - same argument:"
                  % n_trans)
            print("    an adjustment cannot swap two digits either. ADDED 2026-09-08")
            print("    after WMT 180.4200/108.4200 surfaced through magnitude checks")
            print("    alone; a low-order swap would have cleared all of them.")
        for f in findings_f:
            print("    " + f)
            if f in fix_f:
                print("      " + fix_f[f])
        print("    Resolve with the settled close (repair_outcome_close.py --price)")
        print("    before treating either value as correct. A corporate-action")
        print("    adjustment in Schwab's price history is a live alternative to a")
        print("    manual-entry error and would mean the two channels are not")
        print("    interchangeable.")
        print("-" * 78)
    if suppressed_f:
        print("  %d SUPPRESSED [F] item(s) - verified log-channel adjustments, NOT gating:"
              % len(suppressed_f))
        for line, reason in suppressed_f:
            print("    " + line)
            for chunk in _wrap(reason, 68):
                print("        " + chunk)
        print("    The master holds the official close; the log carries an adjusted")
        print("    one (D9, 2026-10-22). Re-run with --no-allowlist to see them.")
        print("-" * 78)
    stale_adj = [k for k in VERIFIED_LOG_ADJUSTED if k not in matched_adj]
    if stale_adj and not args.no_allowlist and not args.quiet:
        print("  [!] %d STALE log-adjustment allowlist entry(ies) - matched nothing:"
              % len(stale_adj))
        for k in sorted(stale_adj):
            print("      %s %s - a value moved, or the cell left the master. Verify," % k)
            print("      then delete the entry.")
        print("-" * 78)
    if findings_f_prec and not args.quiet:
        print("  %d CHECK F PRECISION-TIER item(s) - the cell differs from the log's"
              % len(findings_f_prec))
        print("  2dp close by more than half a cent but by less than 0.05%. Not")
        print("  a typo queue: most are a different price source (a quote or a")
        print("  consolidated last trade) typed as the close. ADDED 2026-09-16")
        print("  (DP-3C-ag) because MSFT 2026-09-15 sat in exactly this band.")
        for f in findings_f_prec:
            print("    " + f)
            if f in fix_f:
                print("      " + fix_f[f])
        print("-" * 78)

    if findings_g:
        print("  %d CHECK G FINDING(S) - a close for a session that has not settled:"
              % len(findings_g))
        for f in findings_g[:40]:
            print("    " + f)
        if len(findings_g) > 40:
            print("    ... and %d more" % (len(findings_g) - 40))
        print("    Clear these cells. A close cannot exist before its session ends;")
        print("    enter closes with enter_closes.py, which refuses unsettled sessions.")
        print("-" * 78)

    if findings_h:
        print("  %d CHECK H FINDING(S) - a settled session with blank closes:"
              % len(findings_h))
        for f in findings_h:
            print("    " + f)
        print("    Enter them: python enter_closes.py --catch-up   (dry run first;")
        print("    it fills every settled session with blank cells, oldest first).")
        print("    If it reports TARGET CELLS ABSENT, the K..N formulas ran out:")
        print("    see Check I below (F-9, 2026-11-17).")
        print("-" * 78)
    if not args.quiet:
        print("  [H] due-but-blank: %d cell(s) on %d settled session(s); %d blank cell(s)"
              % (sum(len(v) for v in due_blank.values()), len(due_blank), no_pxsig))
        print("      on rows with no Px@signal counted, not gated (nothing can fill them)")

    findings_i, info_i, cov_i = check_integrity(args.tracker, rows, detail=True)
    if not args.quiet:
        for line in info_i:
            print("  " + line)
    if findings_i:
        print("  %d CHECK I FINDING(S) - K..N formulas or cached returns are wrong:"
              % len(findings_i))
        for f in findings_i:
            print("    " + f)
        if cov_i.get("uncovered"):
            # F-9 (2026-11-17): absent formulas are not a repair_return_formulas
            # case; that tool rewrites formula cells, it never creates them.
            print("    ABSENT formulas: in Excel, copy K:N from row %d (the last complete"
                  % cov_i["last_formula"])
            print("    row) down through row %d, save, close, then re-run scan.bat."
                  % cov_i["fill_to"])
            print("    Until then enter_closes refuses these rows (nothing written).")
        print("    Non-canonical formulas: python repair_return_formulas.py (dry run),")
        print("    then --apply with Excel closed. A cache-only mismatch clears when")
        print("    Excel recalculates and saves the master (open, wait, save, close).")
        print("-" * 78)

    g_summary = (["[G] %d cell(s) hold a close for an unsettled session - listed above"
                  % len(findings_g)] if findings_g else [])
    findings = (findings_cal + g_summary + findings_h + findings_i + findings
                + (findings_f if CHECK_F_GATES_EXIT else []))

    if args.md:
        _append_md(args.md, _md_summary(
            args.tracker, findings, checked_f, findings_f, findings_f_prec, fix_f,
            findings_g, findings_h, due_blank, no_pxsig, findings_i, info_i, cov_i))

    if findings:
        print("  %d FINDING(S) - VERIFY BEFORE READING ANY RESOLUTION:" % len(findings))
        for f in findings:
            print("    " + f)
        print("-" * 78)
        print("  A manual outcome price is entered once and read by THREE cohorts")
        print("  (+5d, +10d, +20d all land on the same date). Fix at source in the")
        print("  master, then re-run. Do not read cohort accuracy until this is clean.")
        print("=" * 78)
        return 1

    if not args.quiet:
        if suppressed:
            print("  RESULT: CLEAN - no implausible outcome prices "
                  "(%d verified real move(s) suppressed above)." % len(suppressed))
        else:
            print("  RESULT: CLEAN - no implausible outcome prices.")
        print("=" * 78)
    return 0


def selftest():
    """Offline. Builds a five-row synthetic master and checks that Check H and
    Check I fire on the defect each exists for and stay quiet on a clean
    master. Negative cases first: a check that cannot fail is not a check."""
    import shutil
    import tempfile
    import zipfile
    import repair_outcome_close as _roc
    import repair_return_formulas as _rrf
    fails = []

    def build(path, chained=False, stale_cache=False, absent=False):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Signals"
        d0 = datetime.datetime(2026, 9, 1)
        rows = []
        for i, (tk, sig, g, h) in enumerate([("AAA", "HOLD", 100.0, 101.0),
                                              ("BBB", "BUY", 50.0, 49.0),
                                              ("CCC", "SELL", 20.0, 19.0)]):
            r = FIRST_DATA_ROW + i
            ws.cell(r, 1, d0)
            ws.cell(r, 2, tk)
            ws.cell(r, 4, sig)
            ws.cell(r, 7, g)
            ws.cell(r, 8, h)
            for col in "KLMN":
                if absent and i == 2:
                    continue        # F-9: the last data row has no K..N at all
                f = _rrf.CANON[col].format(r=r)
                if chained and col == "L":
                    f = 'IF(I{r}="","",(I{r}-H{r})/H{r})'.format(r=r)
                ws["%s%d" % (col, r)] = "=" + f
            rows.append((r, sig, g, h))
        wb.save(path)
        # give the formulas cached values, as Excel or enter_closes would
        zin = zipfile.ZipFile(path)
        part = _roc.signals_part(zin)
        xml = zin.read(part).decode("utf-8")
        items = [(it, zin.read(it.filename)) for it in zin.infolist()]
        zin.close()
        for r, sig, g, h in rows:
            if absent and r == FIRST_DATA_ROW + 2:
                continue
            k = (h - g) / g
            xml = _roc.set_cached(xml, "K%d" % r, repr(k + (0.01 if stale_cache else 0.0)))
            xml = _roc.set_cached(xml, "N%d" % r, _roc.band_flag(sig, k), numeric=False)
        with zipfile.ZipFile(path, "w") as zout:
            for it, data in items:
                zout.writestr(it, xml.encode("utf-8") if it.filename == part else data)

    tmp = tempfile.mkdtemp(prefix="os_selftest_")
    try:
        for name, kw, expect in (("clean", {}, 0), ("chained", dict(chained=True), 1),
                                 ("stale", dict(stale_cache=True), 1),
                                 ("absent", dict(absent=True), 1)):
            p = os.path.join(tmp, name + ".xlsx")
            build(p, **kw)
            f, _info = check_integrity(p, load(p))
            got = 1 if f else 0
            ok = got == expect
            if name == "absent":            # the coverage finding itself must fire
                ok = ok and any("carry NO K..N formula" in x and "rows 7" in x for x in f)
            elif name == "clean":           # and stay quiet on a covered master
                ok = ok and any(x.startswith("[I] coverage:") for x in _info)
            print("  [%s] Check I %-8s -> %d finding(s)%s"
                  % ("PASS" if ok else "FAIL", name, len(f),
                     "" if ok else "  (expected %s)" % ("some" if expect else "none")))
            if not ok:
                fails.append("I-" + name)
        # Check H's rule, isolated: settled + blank + usable Px@signal = due
        if _cal is None:                                      # pragma: no cover
            fails.append("H-calendar")
        else:
            d = datetime.date(2026, 10, 12)
            r5 = _cal.shift_sessions(d, 5)            # 2026-10-19, the real 10-19 gap
            base = dict(row=5, date=d, tkr="AAA", sig="HOLD", g=10.0,
                        h=None, i=None, j=None)
            cases = (("due", dict(base), r5, 1),
                     ("filled", dict(base, h=10.5), r5, 0),
                     ("not-yet", dict(base), _cal.prior_session(r5), 0),
                     ("no-pxsig", dict(base, g=None), r5, 0))
            for name, row, st_through, expect in cases:
                due, _nopx = due_but_blank([row], _cal.shift_sessions, st_through)
                got = sum(len(v) for v in due.values())
                ok = got == expect
                print("  [%s] Check H %-8s -> %d due-but-blank" % ("PASS" if ok else "FAIL", name, got))
                if not ok:
                    fails.append("H-" + name)
        # F-5 (c): the scan-exhibit summary replaces its own section and never
        # creates a missing exhibit (chain_check [1] reads the file's existence)
        md = os.path.join(tmp, "signal_scan_x.md")
        with open(md, "w", encoding="utf-8") as fh:
            fh.write("# signal_scan - x\n\n```\nbody\n```\n")
        sec1 = "%s\nfirst\n%s\n" % (MD_BEGIN, MD_END)
        sec2 = "%s\nsecond\n%s\n" % (MD_BEGIN, MD_END)
        _append_md(md, sec1)
        _append_md(md, sec2)
        with open(md, encoding="utf-8") as fh:
            body = fh.read()
        ok = body.count(MD_BEGIN) == 1 and "second" in body and "first" not in body \
            and body.startswith("# signal_scan - x")
        gone = os.path.join(tmp, "absent.md")
        ok2 = (_append_md(gone, sec1) is False) and not os.path.exists(gone)
        print("  [%s] md summary replaces its section" % ("PASS" if ok else "FAIL"))
        print("  [%s] md summary never creates the exhibit" % ("PASS" if ok2 else "FAIL"))
        if not ok:
            fails.append("md-replace")
        if not ok2:
            fails.append("md-create")
        # verdict sensitivity
        rb = {9: dict(row=9, g=100.0, sig="HOLD", h=102.99, i=None, j=None)}
        s1 = _verdict_sensitivity(rb, [(9, "+5d")], 103.01)
        s2 = _verdict_sensitivity(rb, [(9, "+5d")], 102.98)
        ok = ("N flips" in s1) and s2 == ""
        print("  [%s] verdict sensitivity (crossing / not)" % ("PASS" if ok else "FAIL"))
        if not ok:
            fails.append("sensitivity")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("  outcome_sanity selftest: %s" % ("ALL PASS" if not fails else "FAIL " + ", ".join(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

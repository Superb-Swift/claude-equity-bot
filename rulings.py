#!/usr/bin/env python3
"""
rulings.py — the settled decision points, and a durable log of instrument readings.

WHY THIS EXISTS (2026-09-08)
    Two defects with one cause, both found in the 2026-09-08 closing review.

    (1) `h4_dq_threshold.py` printed "H4 WATCHDOG — DQ-conditional threshold
        (DEMOTED)" and "VERDICT: H4 REOPENS — re-scope a DQ-conditional
        threshold" on 2026-09-08. DP-3C-x had ALREADY RULED H4 PROMOTED on
        2026-09-03, effective 2026-09-01. `run_daily_review.bat`'s closing
        banner said DEMOTED too. The toolchain was presenting a settled ruling
        as an open question, and the cost is not cosmetic: DP-3C-x's promotion
        LIFTED the E4 pre-registration §4 block on any filings -> data_quality
        coupling read, so a tool still printing DEMOTED actively suppresses
        work the ruling authorised.

    (2) The same tool disclaimed its own bar: "This tool does not track prior
        readings and therefore does NOT assert that condition" — the condition
        being "two consecutive readings at n >= 12". `monitor_strip.py` carried
        the identical disclaimer ("2 consecutive required, not tracked here").
        A bar that no instrument can evaluate is not a bar; it is a note asking
        the operator to remember. The record shows exactly how that goes: on
        2026-08-13 the H4 rate bar was misquoted as 50% (imported from KEEP-70)
        and a ruling was solicited on a malformed question before being
        retracted the same session.

    THE COMMON CAUSE: nothing in the chain persists a prior reading, so every
    instrument recomputes a live verdict from today's slice alone and cannot
    know either what it read yesterday or what has since been ruled.

WHAT THIS MODULE IS, AND IS NOT
    It is a REGISTRY, not a decider. It records what was ruled, by whom, on
    what date, with the source document — so a tool can ask "is this still my
    question?" before printing a verdict on it. It contains no thresholds that
    any instrument tests against, and it moves no bar. Adding an entry here is
    transcription from a ruling document; it is never where a ruling is made.

    The readings log is likewise a record, not an evaluator. It stores what an
    instrument read on a date. `consecutive_passes()` counts a streak; whether
    the streak clears a bar is the instrument's business, not this module's.

2026-09-16 UPDATE
    Transcribed DP-3C-u..ae (2026-09-03) in full, marked KEEP-70's basis
    (DP-3C-y) and the H1 window (applied 2026-08-31) as ruled, and added
    DP-T1 (advisory permanently) and DP-3C-af..am. `--standing` prints the
    closing block the daily runners now use instead of hardcoded text.
    `record_reading` stamps source and time on every reading.

2026-09-25 UPDATE
    Transcribed DP-3C-an..aw from claude/Phase3C_Rulings_2026-09-25.md
    (ruled under the operator's delegation of 2026-09-25). DP-3C-am's D9
    list gains MSFT; D9 stays an OWED operator check.

2026-09-30 UPDATE
    Transcribed DP-3C-ax (ruled by Rob, 2026-09-30) from
    claude/Phase3C_AbsenceGap_PreRegistration_2026-09-30.md §5.3: G1's
    trailing window is five NYSE sessions, not five tracker rows. Registry
    only -- the tools that measure the window change after 2026-10-06.

2026-10-12 UPDATE
    Transcribed DP-3C-ay (ruled by Rob, 2026-10-09) from
    claude/Phase3C_Ruling_DP-3C-ay_2026-10-09.md: Phase 3-C stays open until
    E4-3 reaches 20 events on its pre-registered definition (backstop
    2026-11-20), and every E4 endpoint is read once at the exit. The note
    carries the same-day count correction (10 of 20, from e4_counter.py).
    Registry only -- no tool's behaviour changes; e4_counter.py reads no
    ruling from here.

2026-10-22 UPDATE
    Transcribed DP-3C-az..DP-3C-bk from
    claude/Phase3C_Rulings_Delegated_2026-10-22.md. Ruled by Claude under
    Rob's delegation of 2026-10-22 ("make the best practice decisions when
    deciding rulings earned"); each is marked DELEGATED and is reversible by
    Rob at any time, with no evidence to wait for. DP-3C-bk is Rob's own
    decision (the watchlist change deferred to the exit), transcribed.
    Adds read_protection() (DP-3C-bb, R1): the one rule every one-time
    reading must pass before it is recorded. DP-3C-w and DP-3C-am carry
    dated notes; their status lines are unchanged except where ruled.

2026-10-23 UPDATE
    DP-3C-bk amended: Rob's reason recorded verbatim; the deferral
    re-examined under the 10-22 delegation and kept; the 10-22 note's list of
    measurement roles corrected (GLD and SNOW were missing); and a
    `measurement_only` tuple that value_card.py reads to label those names on
    the decision card (reporting only).

2026-11-06 UPDATE
    Transcribed DP-3C-bl (Rob) and DP-3C-bm..bo (DELEGATED, Rob 2026-11-06
    19:39 CT: "I authorize you to make the recommended decisions") from
    claude/Phase3C_Rulings_ExitCut_2026-11-06.md. Adds EXIT_CUT, the one
    place the Phase 3-C exit cut lives: e4_exit_read.py and
    build_actionable_registry.py --exit-read read it from here, so no exit
    read depends on the date it is run. Ruled before any E4 rate existed.

2026-11-07 UPDATE
    Phase 3-C EXIT. Rob ruled DP-3C-bp (the disclosure, option A) at 09:40 CT
    and approved DP-3C-bq..bu "as recommended" at 10:17 CT, from
    claude/Phase3C_ExitReview_2026-11-07.md. DP-3C-bk is APPLIED (open=False),
    so value_card.py's "measurement only" labels end. Adds PHASE_4A_FROM,
    WATCHLIST_ERA_W2 and BUY_CONFIDENCE_CAVEAT (DP-3C-w@exit, reporting only).
    No tool's measurement changes.

2026-11-10 UPDATE
    Display fix (Rob, 2026-11-10 09:04 CT: "fix finding 1 now please"; F-1 of
    claude/Phase4a_MonitoringReview_2026-11-09.md). DP-3C-w, DP-3C-av and
    DP-3C-aw still printed as OPEN / PRE-REGISTERED in the nightly standing
    block after the exit. Their status now carries the recorded exit
    disposition (DP-3C-w, DP-3C-av) or the adoption (DP-3C-aw -> DP-3C-bs),
    and open=False. Only H4 is tested with is_open(), so no tool's behaviour
    or measurement changes; the old text is kept in each entry's note.

2026-12-01 UPDATE
    Transcribed DP-V21, DP-V22 and DP-V23 (Rob, 2026-11-21; owed since then)
    from claude/V0V1_LongHorizonValuation_PreRegistration_DRAFT_2026-11-21.md;
    DP-V24, F-21's R-a (Rob, 2026-11-30 17:27 CT) from
    claude/Phase4a_MonitoringReview_2026-11-30.md; and DP-V25, watchlist era
    W3, with WATCHLIST_ERA_W3 (Rob, 2026-12-01). Registry only: no tool reads
    WATCHLIST_ERA_W3 yet, and no tool's behaviour or measurement changes.

ADDING A RULING
    Transcribe it from the `claude/` ruling document. `doc` is mandatory and is
    the audit trail: a status here with no document behind it is exactly the
    unsourced assertion the 2026-08-13 retraction was about.
"""

import datetime as dt
import json
import os
import sys

# Anchored to this file's folder (2026-11-06): a tool run from another folder
# must not consult, or write, a different readings log. Identical to the old
# relative path whenever the tools run from the repo root, as they always do.
READINGS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs",
                             "instrument_readings.json")
# The one-time Phase 3-C exit readings (DP-3C-bn i) live in their OWN file, written
# only by exit_read_guard.record_once, so no nightly writer can ever erase them.
# They are mirrored into READINGS_PATH for display; this file is authoritative.
EXIT_READINGS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs",
                                  "exit_readings.json")

# --------------------------------------------------------------------------- #
# SETTLED DECISION POINTS
#
# `status` is free text quoted from the ruling, not an enum, so it cannot drift
# from the document's own wording. Tools should test `is_open()` /
# `status_of()` rather than string-matching in their own bodies.
# --------------------------------------------------------------------------- #

# The date after which outcomes stop being discovery (Rob, 2026-09-16). Every
# outcome resolved on or before this date has been looked at. A prospective
# read may only use SIGNAL dates strictly after it.
DISCOVERY_CUTOFF = dt.date(2026, 9, 16)

# The 2026-10-22 delegated ruling set (DP-3C-az..bk).
DOC_1022 = "claude/Phase3C_Rulings_Delegated_2026-10-22.md"

# The 2026-11-06 exit-cut ruling set (DP-3C-bl..bo).
DOC_1106 = "claude/Phase3C_Rulings_ExitCut_2026-11-06.md"
DOC_1107 = "claude/Phase3C_ExitReview_2026-11-07.md"

# Phase 3-C closed at Rob's exit ruling (DP-3C-bq, 2026-11-07); Phase 4a opened at
# the same ruling with no prompt change (DP-3C-br). The watchlist era W2 (DP-3C-bt)
# starts at the first session after the ruling. Any cohort statistic quoted across
# WATCHLIST_ERA_W2 carries a composition split (DP-3C-ap).
PHASE_4A_FROM = dt.date(2026, 11, 7)
WATCHLIST_ERA_W2 = dt.date(2026, 11, 9)
# DP-V25 (2026-12-01): watchlist era W3 starts at the first log that shows the
# 2026-11-20 change (the 11-23 run). 15 names changed prompt class on that date,
# so any cohort or within-ticker statistic quoted across it carries the same
# composition split (DP-3C-ap).
WATCHLIST_ERA_W3 = dt.date(2026, 11, 23)

# PHASE 4b BATCH 1 (DP-V29, ruled 2026-12-08). None until the go-live session is
# ruled; then the first P4B1 session (main.PROMPT_VARIANT = "P4B1", generator
# claude-opus-5-5). p4b_arms.py opens SK-1 and DP-4b-w on this date and never
# counts an earlier row; PR-1/PR-3/PR-5 end the session before it (DP-3C-bf).
# AMENDED 2026-12-27: PR-2 ends there too (DP-V43); PR-6 S2 opens on it (DP-V9).
# Both are derived from this one date (B-3: discovery_scan, episodes).
PHASE_4B_FROM = None

# ACCOUNT SCOPE (DP-V34, ruled 2026-12-09). From this run date the experiment reads
# the Roth IRA only (schwab_client.ACTIVE_ACCOUNTS). A held/scout or executability
# statistic quoted across it carries a composition split (DP-3C-ap).
ACCOUNT_SCOPE_ROTH_FROM = dt.date(2026, 12, 10)

# DP-3C-w@exit read POSITIVE (2026-11-07). Shown beside the confidence column on
# the decision card; it changes no gate, no prompt and no recorded figure.
BUY_CONFIDENCE_CAVEAT = (
    "Conf is the model's operative confidence. It is NOT a validated conviction ranking "
    "for BUYs: DP-3C-w read POSITIVE at the Phase 3-C exit (2026-11-07; rho -0.517 over 18 "
    "BUY episodes, 10 tickers) - higher opening confidence preceded worse +5d returns.")

# DP-3C-bl (Rob, 2026-11-06): THE PHASE 3-C EXIT CUT. Fixed by date, so a read
# taken later -- after more cohorts are pasted -- reads exactly the same rows.
# Every one-time exit read takes its cut from here and nowhere else.
# `expected` holds the populations counted at the cut BEFORE any read (counts
# only); a read whose inputs do not reproduce them refuses (gate 5). Corrected
# the same day: E4-2 ADJACENT is 247, not the 250 first quoted, because three
# SND ADJACENT rows are fin=degraded and DP-3C-t (b) keeps them out of E4.
import types as _types
EXIT_CUT = _types.MappingProxyType(dict(
    review_date=dt.date(2026, 11, 7),          # DP-3C-ay (ii) "the exit-review date"
    e42_resolved_through=dt.date(2026, 11, 5),  # +5d session on or before (signals <= 10-29)
    e43_filed_from=dt.date(2026, 9, 1),         # DP-3C-ac restart
    e43_filed_through=dt.date(2026, 11, 5),     # next-session row is the 11-06 cohort
    episodes_resolved_through=dt.date(2026, 11, 5),  # DP-3C-w@exit, DP-3C-av: opening row's +5d
    expected=_types.MappingProxyType(dict(
        e42_adjacent=247, e42_quiet=295, e42_qualifiers=12, e42_degraded_excluded=3,
        e43_events=26, e43_observable=25,
    )),
    # Registry exit reads at the same cut, counted blind 2026-11-06 (no rho, no hit rate):
    # DP-3C-w resolved opening episodes; DP-3C-av resolved episodes per account.
    # Individual (8) is below DP-3C-av's 10, so only Roth IRA is readable at the exit.
    expected_registry=_types.MappingProxyType({
        "dp3cw_resolved": 18, "dp3cav_Individual": 8, "dp3cav_Roth IRA": 15,
    }),
))

RULINGS = {
    # ------------------------------------------------------------------ T1 --
    "DP-T1": dict(
        dp="DP-T1",
        question="terminal intent: will the bot ever place orders?",
        status="RULED — ADVISORY PERMANENTLY; no order path is ever built",
        open=False,
        ruled_on=dt.date(2026, 9, 16),
        effective=dt.date(2026, 9, 16),
        doc="claude/Rulings_DP-T1_and_DP-3C-af-am_2026-09-16.md",
        bar="none — this is a scope ruling, not a measurement",
        note=(
            "Ruled by Rob. T1 (advisory, human decides) is the permanent "
            "ceiling, not a phase gate. No place/submit/paper order code is "
            "written; every trade is Rob's decision, taken outside the system. "
            "Phase 4 is re-scoped from execution readiness to decision-support "
            "quality: X1-X4 survive as advice-quality gates, X5 is replaced by "
            "a pre-registered decision-support yardstick, X6 (loss limit, kill "
            "switch) and X7 (paper execution) are RETIRED. Reopening needs a "
            "new ruling by Rob and the retired gates reinstated in full. "
            "advisory_guard.py enforces the no-order-path clause."
        ),
    ),
    # ------------------------------------------------------ 3-C, 2026-09-03 --
    "DP-3C-u": dict(
        dp="DP-3C-u",
        question="ledger admission and executability",
        status="RULED — admit on CHECK 5; Executability is a reported attribute, never a filter",
        open=False, ruled_on=dt.date(2026, 9, 3), effective=dt.date(2026, 9, 3),
        doc="claude/Phase3C_Rulings_2026-09-03.md",
        bar="revisit if PARTIAL > 25% of post-era ledger rows",
        note=(
            "EXECUTABLE / PARTIAL / BLOCKED from the log's PER-ACCOUNT field, "
            "recorded at signal time. CORRECTION 2026-09-16: the ruling text "
            "said 'every prior row -> EXECUTABLE', which contradicts its own "
            "reasoning (CHECK 6 rejected every pre-DP-3C-o directional). The "
            "field is read from the log, so pre-era rows read as logged."
        ),
    ),
    "DP-3C-v": dict(
        dp="DP-3C-v",
        question="D1-window artefacts in registry populations",
        status="RULED — registries record what was emitted; D1/D2 era column; PWR 2026-08-27 flagged D1-WINDOW",
        open=False, ruled_on=dt.date(2026, 9, 3), effective=dt.date(2026, 9, 3),
        doc="claude/Phase3C_Rulings_2026-09-03.md",
        bar="no split reading is taken; n far too small",
    ),
    "DP-3C-w": dict(
        dp="DP-3C-w",
        question="the confidence inversion — prospective arm",
        status=("READ AT THE EXIT 2026-11-07 (recorded, final; DP-3C-bq): POSITIVE — "
                "rho -0.517, 18 episodes, 10 tickers, resolved through 2026-11-05; "
                "the arm is closed and never re-read"),
        open=False,
        ruled_on=dt.date(2026, 9, 3),
        effective=dt.date(2026, 9, 3),
        doc="claude/Phase3C_Rulings_2026-09-03.md",
        bar=("POSITIVE at n >= 10 new episodes AND >= 4 distinct tickers AND "
             "rho <= -0.40; NEGATIVE at n >= 10 and rho >= 0"),
        note=(
            "Population: post-DP-3C-o BUY rows (gate-clearing and near-miss "
            "pooled), coalesced under DP-3C-m, ONE ROW PER EPISODE — the opening "
            "row. Only episodes OPENING on or after 2026-09-03 count; episodes "
            "already open on that date are discovery and never enter. The "
            "discovery sample (21 rows, 3 names, 4 episodes, rho = -0.834, "
            "resolved on or before 2026-09-02) is FROZEN and is never re-read. "
            "Expected 0.41-0.47 episodes/session; time-to-read ~21-24 sessions. "
            "READ MECHANICS (DP-3C-ah, 2026-09-16): rho is not computed until "
            "10 qualifying episodes have resolved; the first such session is "
            "the read date and its reading is recorded. POSITIVE or NEGATIVE "
            "there is the disposition; otherwise the arm is read once more at "
            "the Phase 3-C exit review. "
            # extended 2026-10-22 (DP-3C-bl): provenance, recorded not rewritten
            "PROVENANCE (DP-3C-bl): the 2026-10-13 reading (NOT DECIDED, rho "
            "-0.334, n 10) was recorded 2026-10-13 15:37:12, BEFORE its resolving "
            "close (BBWI 2026-10-13) had been carried by a later log; it was "
            "verified 2026-10-14 against that log (BBWI 18.00 = 18.00), so the "
            "reading stands. The exit re-read goes through read_protection() "
            "(DP-3C-bb) and is recorded as instrument 'DP-3C-w@exit'. "
            # status updated 2026-11-10 (F-1, claude/Phase4a_MonitoringReview_2026-11-09.md)
            "STATUS UPDATED 2026-11-10: the entry still read 'DISCOVERY QUARANTINED; "
            "PROSPECTIVE ARM OPEN' (open=True) after the exit read; it now carries the "
            "recorded disposition (logs/exit_readings.json, commit 683b6e1). Display "
            "only: no tool gates on this entry's open flag."
        ),
    ),
    "H4": dict(
        dp="DP-3C-x",
        question="DQ-conditional KEEP threshold",
        status="PROMOTED — ACTIVE",
        open=False,
        ruled_on=dt.date(2026, 9, 3),
        effective=dt.date(2026, 9, 1),
        doc="claude/Phase3C_Rulings_2026-09-03.md",
        bar="n >= 12 resolved AND hit >= 60% on 2 consecutive readings",
        met_by="18/30 = 60.0% (08-31), 19/31 = 61.3% (09-01), 20/32 = 62.5% (09-02)",
        note=(
            "Promotion authorises DESIGNING a DQ-conditional test, not passing "
            "one. It lifts the E4 pre-registration §4 block on any filings -> "
            "data_quality coupling read. It does NOT move the 70% gate and does "
            "NOT create a DQ-conditional threshold. Any such threshold needs its "
            "own pre-registration with its own n, rate and time-to-read. "
            "CAVEAT THAT TRAVELS WITH THE RULING: DQ is drifting on names that "
            "receive no treatment — the T-C dark control moved -12.5pt in HIGH "
            "share and 7 of 8 T-C names changed DQ at least once. "
            "DP-3C-ak (2026-09-16): the reading has since fallen below the bar "
            "it was promoted on (22/39 = 56.4% on 2026-09-16). No demotion rule "
            "was pre-registered and none is invented with data in view; the "
            "promotion stands, and any DQ-conditional design must cite the "
            "current reading, compare within names or frozen tiers, use the "
            "episode basis, and carry a DQ-channel stability read."
        ),
    ),
    "KEEP-70_BASIS": dict(
        dp="DP-3C-y",
        question="row basis vs episode basis for the BUY-gate registry",
        status="RULED — EPISODE basis, opening row; bar '<= 50.0% supports keeping 70'",
        open=False,
        ruled_on=dt.date(2026, 9, 3),
        effective=dt.date(2026, 9, 3),
        doc="claude/Phase3C_Rulings_2026-09-03.md",
        bar="<= 50.0% of rejected near-miss BUY episodes paid at +5d supports keeping 70",
        met_by="ruled at EPISODE 11/20 = 55.00%, ROW 28/52 = 53.85% (both NOT SUPPORTED)",
        note=(
            "The ROW basis is printed beside it as descriptive and is never the "
            "verdict. Coalescing is DP-3C-m over consecutive COHORTS (DP-3C-ab). "
            "Does not extend to H4. A NOT SUPPORTED reading is not a reason to "
            "move the gate."
        ),
    ),
    "DP-3C-z": dict(
        dp="DP-3C-z",
        question="E4-1 pre-era baseline and disposition",
        status="RULED — stamped A-S1D1-B1 baseline; E4-1 INVALID (control shifted -12.5pt)",
        open=False, ruled_on=dt.date(2026, 9, 3), effective=dt.date(2026, 9, 3),
        doc="claude/Phase3C_Rulings_2026-09-03.md",
        bar="no E4-1 figure enters the exit disposition",
    ),
    "DP-3C-aa": dict(
        dp="DP-3C-aa",
        question="G1 post-deploy series after the H1 window fix",
        status="RULED — WMT 2026-08-20 response VACATED; only responses from 2026-09-01 count",
        open=False, ruled_on=dt.date(2026, 9, 3), effective=dt.date(2026, 9, 3),
        doc="claude/Phase3C_Rulings_2026-09-03.md",
        bar="G1 bar unchanged; corrected-channel episodes only",
        note="WMT 2026-07-23 survives recomputation and stands. GM untouched.",
    ),
    "DP-3C-ab": dict(
        dp="DP-3C-ab",
        question="coalescing across bot-absent sessions",
        status="RULED — consecutive COHORTS, not trading sessions",
        open=False, ruled_on=dt.date(2026, 9, 3), effective=dt.date(2026, 9, 3),
        doc="claude/Phase3C_Rulings_2026-09-03.md",
        bar="n/a — implemented once, in episodes.py",
    ),
    "DP-3C-ac": dict(
        dp="DP-3C-ac",
        question="pooling E4 endpoints across the D1/D2 line",
        status="RULED — E4-2 may pool; E4-1 may not (moot); E4-3 restarts 2026-09-01",
        open=False, ruled_on=dt.date(2026, 9, 3), effective=dt.date(2026, 9, 3),
        doc="claude/Phase3C_Rulings_2026-09-03.md",
        bar="n/a",
    ),
    "DP-3C-ad": dict(
        dp="DP-3C-ad",
        question="USO E4 scope",
        status="RULED — excluded from E4 (no frozen tier), as SPCX",
        open=False, ruled_on=dt.date(2026, 9, 3), effective=dt.date(2026, 9, 3),
        doc="claude/Phase3C_Rulings_2026-09-03.md",
        bar="ADJACENT-eligible denominator stays 13",
    ),
    "DP-3C-ae": dict(
        dp="DP-3C-ae",
        question="instrument fixes (trail label, cross-check count, blend INFO, regime bounds)",
        status="RULED — (i) points check + negative test; (ii) derived count; (iii) INFO; (iv) range FAIL, step > 0.50 WARN",
        open=False, ruled_on=dt.date(2026, 9, 3), effective=dt.date(2026, 9, 3),
        doc="claude/Phase3C_Rulings_2026-09-03.md",
        bar="step 0.50 is a reporting trigger; re-derive at 60+ observations",
        note="(ii) and (iii) applied 2026-09-08; (i) and (iv) applied 2026-09-16.",
    ),
    "DP-3C-s": dict(
        dp="DP-3C-s",
        question="X4: held/unheld directional asymmetry — the SELL path",
        status="DEFERRED TO PHASE 4 (decision-support quality) — recommendation only",
        open=True, ruled_on=None, effective=None,
        doc="claude/Phase3C_Rulings_2026-09-03.md",
        bar="Phase 4 gate: a demonstrated SELL-generation path on held names",
        note=(
            "Under DP-T1 this is advice quality, not capital control: a system "
            "that recommends buying and almost never recommends selling gives "
            "one-sided advice. It needs a prompt change, so it waits for Phase 4."
        ),
    ),
    "WS1_G2": dict(
        dp="WS1 / G2",
        question="blend vs base",
        status="DESCOPED",
        open=False,
        ruled_on=dt.date(2026, 7, 31),
        effective=dt.date(2026, 7, 31),
        doc="claude/Phase3C_ClosingReview_2026-08-27.md",
        bar="no live acceptance bar; reopens only on T-G2-a / T-G2-b / T-G2-c",
        note=(
            "Readings on this channel are CONTEXT ONLY and no disposition may be "
            "read from them. Recording a gate-flip is not an argument to reopen. "
            "The blend never admits a row to any ledger (DP-3C-af)."
        ),
    ),
    "H1_WINDOW": dict(
        dp="H1-WINDOW",
        question="trailing-window basis",
        status="RULED AND APPLIED — contract window; era D2 from 2026-09-01",
        open=False,
        ruled_on=dt.date(2026, 8, 27),
        effective=dt.date(2026, 8, 31),
        doc="claude/H1_Window_OffByOne_Defect_2026-08-26.md",
        bar="trail_basis_audit: a D2 log (>= 2026-09-01) whose window includes the in-progress session is a regression",
        note=(
            "Fix applied 2026-08-31; the first D2 cohort is 2026-09-01. Logs "
            "before that date are D1 and are reported as history, not findings "
            "(DP-3C-aj)."
        ),
    ),
    # ------------------------------------------------------ 3-C, 2026-09-16 --
    "DP-3C-af": dict(
        dp="DP-3C-af",
        question="which confidence channel admits a row to the actionable ledger",
        status="RULED — D.op admits; ChannelMargin records blend disagreement; never a filter",
        open=False, ruled_on=dt.date(2026, 9, 16), effective=dt.date(2026, 9, 16),
        doc="claude/Rulings_DP-T1_and_DP-3C-af-am_2026-09-16.md",
        bar="n/a — a reported attribute",
        note=(
            "The ledger records the decision the risk engine actually took, and "
            "CHECK 5 gates on json.confidence (D.op). ChannelMargin = ERASED when "
            "blend_op < gate <= D.op (MSFT 2026-08-27 and 2026-09-08 shape)."
        ),
    ),
    "DP-3C-ag": dict(
        dp="DP-3C-ag",
        question="outcome-entry safety (triage Action 8; cleanup items 5-7; D10)",
        status="RULED — Check G blocks unsettled/future cells; Check F reads every cell; enter_closes.py is the entry path",
        open=False, ruled_on=dt.date(2026, 9, 16), effective=dt.date(2026, 9, 16),
        doc="claude/Rulings_DP-T1_and_DP-3C-af-am_2026-09-16.md",
        bar="Check B tolerance unchanged (5%); sub-tolerance disagreements are INFO",
    ),
    "DP-3C-ah": dict(
        dp="DP-3C-ah",
        question="discovery cutoff and the prospective arms PR-1..PR-4 (D1, D3)",
        status="PRE-REGISTERED — PR-1/PR-2/PR-3 open and blind until their read dates; PR-4 report-only",
        open=True, ruled_on=dt.date(2026, 9, 16), effective=dt.date(2026, 9, 16),
        doc="claude/Rulings_DP-T1_and_DP-3C-af-am_2026-09-16.md",
        bar=("PR-1: IC(dconf,+5d) <= -0.05 and t <= -2 at 144 dates; "
             "PR-2: IC(trail_skip,+20d) <= -0.05 and block-t <= -2 at 125 dates; "
             "PR-3: IC(damped) - IC(raw) >= +0.03 and t >= 2 at 144 dates"),
        note=(
            "Signal dates >= 2026-09-17, HOLD rows, close basis. Before the read "
            "date discovery_scan --progress prints counts only, never an IC. "
            "Shadow damper lambda = 0.5, fixed now, never tuned."
        ),
    ),
    "DP-3C-f": dict(
        dp="DP-3C-f",
        question="extend the filing set to 40-F/6-K foreign private issuers",
        status="RULED (DP-3C-ai) — no change through the Phase 3-C exit",
        open=False,
        ruled_on=dt.date(2026, 9, 16),
        effective=dt.date(2026, 9, 16),
        doc="claude/Rulings_DP-T1_and_DP-3C-af-am_2026-09-16.md",
        bar="none set",
        note=("Affects AG and NTR at the valuation layer only. Changing the "
              "filing set mid-E4 would change what the treatment arm is shown."),
    ),
    "DP-3C-ai": dict(
        dp="DP-3C-ai",
        question="population and treatment parameters held through the exit",
        status="RULED — DP-3C-f, Form 4 code I, THETA = 5.0 and the frozen tier table unchanged through the exit",
        open=False, ruled_on=dt.date(2026, 9, 16), effective=dt.date(2026, 9, 16),
        doc="claude/Rulings_DP-T1_and_DP-3C-af-am_2026-09-16.md",
        bar="n/a",
        note="A sigma-scaled THETA is a Phase 4 pre-registration candidate.",
    ),
    "DP-3C-aj": dict(
        dp="DP-3C-aj",
        question="H1 instruments after the window fix (D2)",
        status="RULED — SUCCESS METRIC prints the forward sign; D1 logs are history; G1 counts corrected-channel responses only",
        open=False, ruled_on=dt.date(2026, 9, 16), effective=dt.date(2026, 9, 16),
        doc="claude/Rulings_DP-T1_and_DP-3C-af-am_2026-09-16.md",
        bar="G1 bar unchanged",
    ),
    "DP-3C-ak": dict(
        dp="DP-3C-ak",
        question="H4 standing and DQ-conditional design constraints (D8)",
        status="RULED — promotion stands; design must be within-name/tier, episode basis, with a DQ stability read",
        open=False, ruled_on=dt.date(2026, 9, 16), effective=dt.date(2026, 9, 16),
        doc="claude/Rulings_DP-T1_and_DP-3C-af-am_2026-09-16.md",
        bar="the H4 monitor stays on its row basis and is monitoring only",
    ),
    "DP-3C-al": dict(
        dp="DP-3C-al",
        question="reporting definitions (breach population, 1 - E/A label, within-name z, standing footer)",
        status="RULED — breach is HOLD-only everywhere; labels corrected; footer read from rulings.py",
        open=False, ruled_on=dt.date(2026, 9, 16), effective=dt.date(2026, 9, 16),
        doc="claude/Rulings_DP-T1_and_DP-3C-af-am_2026-09-16.md",
        bar="n/a",
    ),
    "DP-3C-am": dict(
        dp="DP-3C-am",
        question="price provenance (D9) and a wider shadow cross-section (D6)",
        status="D9 DONE 2026-10-22 (master closes = official unadjusted closes; the log channel can be back-adjusted); D6 DEFERRED (API cost is Rob's call)",
        open=True, ruled_on=dt.date(2026, 9, 16), effective=dt.date(2026, 9, 16),
        doc="claude/Rulings_DP-T1_and_DP-3C-af-am_2026-09-16.md",
        bar="D9: four closes (AAPL, PM, SCHD, MSFT) checked against an external source",
        note=("AMENDED 2026-09-25: MSFT added to D9 after two machine-vs-source "
              "disagreements in three sessions (09-15, 09-17). The MSFT 09-15 "
              "repair stays ON HOLD until D9 is done. "
              # extended 2026-10-22, recorded not rewritten
              "2026-10-22 [R: outcome_close_repairs.log 09:22-09:39]: the MATERIAL "
              "queue was repaired against external closes (GM 08-20 86.15, NVDA "
              "07-23 208.76, 08-07 223.96, 06-18 210.69) and JPM 07-02 by the "
              "dividend identity (master 332.97 = log 334.47 - 1.50 dividend). "
              "D9 SPOT CHECK, 2026-10-22 (claude/Phase3C_Rulings_Delegated_"
              "2026-10-22.md section D9): master sessions agree with an external "
              "official Close on AAPL 65/65, SCHD 49/49, SND 65/65, PM 1/1 and "
              "MSFT 20/21 (the one miss, 10-19, is the aggregator's: master and "
              "log both 533.52). AG 2026-09-16 18.38 is wrong (external 18.33 = "
              "the machine close) and is repaired. FINDING: the master holds "
              "official UNADJUSTED closes; the log's H1 series is unadjusted for "
              "regular dividends (JPM, SCHD) but was BACK-ADJUSTED for SND's "
              "~07-28 distribution. Source precedence: DP-3C-bd. D9 is closed; "
              "the entry stays open for D6."),
    ),
    # ------------------------------------------------ 2026-09-25 ruling set --
    "DP-3C-an": dict(
        dp="DP-3C-an",
        question="which confidence channel and which trailing-move basis G1 scores on",
        status="RULED — RAW channel; TRACKER basis (5 rows off Price at Signal); run basis cross-read beside; read once at pooled n = 4",
        open=False, ruled_on=dt.date(2026, 9, 25), effective=dt.date(2026, 9, 25), doc="claude/Phase3C_Rulings_2026-09-25.md",
        bar="unchanged: read at n = 4 evidence episodes (pooled WMT + GM); at the read, >= 1 responding <= 2 sessions",
        note=("Direction disclosed: the tracker basis gives 2 evidence episodes "
              "(both responded); the run basis would give 1 (GM 2026-09-21, no "
              "response <= 2). The tracker basis was the detection basis in use "
              "since July and was relied on by DP-3C-aa."),
    ),
    "DP-3C-ao": dict(
        dp="DP-3C-ao",
        question="departures from the dark/T-C control arm and its denominator",
        status="RULED — departures prospective; every dark-arm read reports N of 8; floor 4 names, below it the DQ-stability read is UNREADABLE",
        open=False, ruled_on=dt.date(2026, 9, 25), effective=dt.date(2026, 9, 25), doc="claude/Phase3C_Rulings_2026-09-25.md",
        bar="T-C floor = 4 of the 8 pre-registered names",
    ),
    "DP-3C-ap": dict(
        dp="DP-3C-ap",
        question="point estimates vs surfaces; cohort statistics across membership changes",
        status="RULED — an argmax travels with its surface and margin; a cohort statistic across a membership change travels with its composition split",
        open=False, ruled_on=dt.date(2026, 9, 25), effective=dt.date(2026, 9, 25), doc="claude/Phase3C_Rulings_2026-09-25.md", bar="n/a — reporting",
    ),
    "DP-3C-aq": dict(
        dp="DP-3C-aq",
        question="ROE input staleness until the TTM rebuild",
        status="RULED — implied_return section 1 carries anchor age and numerator age (quarters); no figure changes",
        open=False, ruled_on=dt.date(2026, 9, 25), effective=dt.date(2026, 9, 25), doc="claude/Phase3C_Rulings_2026-09-25.md", bar="n/a — reporting",
    ),
    "DP-3C-ar": dict(
        dp="DP-3C-ar",
        question="a ticker the run was asked about but never wrote (run-fault dropout) in episode coalescing",
        status="RULED — absent for that ticker only: bridges, never splits; evidence-gated on the log; applies to every episode consumer",
        open=False, ruled_on=dt.date(2026, 9, 25), effective=dt.date(2026, 9, 25), doc="claude/Phase3C_Rulings_2026-09-25.md",
        bar="n/a — population rule",
        note=("First instance MSFT 2026-09-23. Effect measured before ruling: "
              "DP-3C-w 10 -> 9 opened; actionable ledger 16 -> 15 episodes; "
              "KEEP-70 unchanged. Numbered DP-3C-ap in the 2026-09-25 weekly "
              "review by error (that letter was already proposed 2026-09-17)."),
    ),
    "DP-3C-as": dict(
        dp="DP-3C-as",
        question="gate logic that assumed BUY (ERASED; the WS1 gate-flip ledger)",
        status="RULED — signal-aware: SELL rows can be ERASED at 65; SELL gate-flips kept in a separate ledger",
        open=False, ruled_on=dt.date(2026, 9, 25), effective=dt.date(2026, 9, 25), doc="claude/Phase3C_Rulings_2026-09-25.md", bar="n/a — definitions",
        note="Corrects 3 rows: USO 2026-09-23, TWST 2026-09-24, TWST 2026-09-25 now ERASED.",
    ),
    "DP-3C-at": dict(
        dp="DP-3C-at",
        question="run faults vs watchlist edits; quote-fetch retry",
        status="RULED — ROW DROPPED is its own FAIL, never a membership change; one quote retry before a skip",
        open=False, ruled_on=dt.date(2026, 9, 25), effective=dt.date(2026, 9, 25), doc="claude/Phase3C_Rulings_2026-09-25.md",
        bar="n/a",
        note="A retry changes whether a row exists, never what the model is shown: not a DP-3C-ai change; era stamp unchanged.",
    ),
    "DP-3C-au": dict(
        dp="DP-3C-au",
        question="KEEP-70 at the bar — margin and symmetry",
        status="RULED — never a state without its margin; KNIFE-EDGE when one resolution flips it; neither state moves or certifies the gate",
        open=False, ruled_on=dt.date(2026, 9, 25), effective=dt.date(2026, 9, 25), doc="claude/Phase3C_Rulings_2026-09-25.md",
        bar="unchanged: <= 50.0% supports keeping 70 (DP-3C-y)",
    ),
    "DP-3C-av": dict(
        dp="DP-3C-av",
        question="per-account executability (DP-3C-u revisit condition, met 2026-09-16)",
        status=("READ AT THE EXIT 2026-11-07 (recorded, final; DP-3C-bq): descriptive — "
                "Roth IRA 7/15 resolved episodes; Individual not readable (8 of the 10 needed)"),
        open=False, ruled_on=dt.date(2026, 9, 25), effective=dt.date(2026, 9, 25), doc="claude/Phase3C_Rulings_2026-09-25.md",
        bar="descriptive only (DP-3C-l standard NONE); never pooled across accounts",
        note=("STATUS UPDATED 2026-11-10 (F-1, claude/Phase4a_MonitoringReview_2026-11-09.md): "
              "the entry still read 'PRE-REGISTERED - per-account episode counts only; read "
              "ONCE at the Phase 3-C exit' (open=True) after the exit read; it now carries the "
              "recorded reading 'DP-3C-av@exit' (logs/exit_readings.json, commit 683b6e1)."),
    ),
    "DP-3C-aw": dict(
        dp="DP-3C-aw",
        question="re-basing the damper's trailing move (owed since 2026-09-17)",
        status=("ADOPTED by DP-3C-bs (2026-11-07), effective at the first Phase 4b go-live; "
                "until then a shadow only (damper_rebase_table.py --since/--through)"),
        open=False, ruled_on=dt.date(2026, 9, 25), effective=dt.date(2026, 9, 25),
        doc="claude/Phase3C_Rulings_2026-09-25.md",
        bar=("adopt only if the before/after table (every D2 row; WMT 2026-07-23..08-26 "
             "window shown separately) is presented at the exit review and ruled on"),
        note=("STATUS UPDATED 2026-11-10 (F-1, claude/Phase4a_MonitoringReview_2026-11-09.md): "
              "the entry still read 'PRE-REGISTERED - lands only after the Phase 3-C exit' "
              "(open=True) after the table was presented and ruled on at the exit (DP-3C-bs)."),
    ),
    "DP-3C-ax": dict(
        dp="DP-3C-ax",
        question="G1 trailing windows across missing sessions (bot-absent days, run-fault dropouts)",
        status="RULED (Rob) — G1 window = 5 NYSE sessions; no row at the base = NOT EVALUABLE",
        open=False, ruled_on=dt.date(2026, 9, 30), effective=dt.date(2026, 9, 30),
        doc="claude/Phase3C_AbsenceGap_PreRegistration_2026-09-30.md",
        bar="unchanged: read at n = 4 pooled evidence episodes; >= 1 responding <= 2 sessions",
        note=("Amends DP-3C-an's window from 5 tracker rows to 5 NYSE sessions "
              "(trading_calendar); channel (RAW), basis (Price at Signal) and read "
              "point unchanged. Record-neutral when ruled: all 4 post-deploy "
              "episodes unchanged. Ruled before the 2026-10-01 / 10-05 bot-absent "
              "sessions and before any affected row existed. Code "
              "(monitor_strip.ws2_episodes, h1_lag_trace trailing series) changes "
              "after 2026-10-06; until then tracer rows 2026-10-02..10-12 are "
              "re-checked by hand before any G1 count."),
    ),
    "DP-3C-ay": dict(
        dp="DP-3C-ay",
        question="Phase 3-C exit timing: read E4-3 INSUFFICIENT now, or hold the exit for it",
        status="RULED (Rob) - Phase 3-C stays open until E4-3 reaches 20 events; all E4 endpoints read once at the exit",
        open=False, ruled_on=dt.date(2026, 10, 9), effective=dt.date(2026, 10, 9),
        doc="claude/Phase3C_Ruling_DP-3C-ay_2026-10-09.md",
        bar=("E4-3: 20 events on its pre-registered definition, backstop 2026-11-20 (then INSUFFICIENT); "
             "E4-2 read on every ADJACENT row resolved by the exit date; DP-3C-ai freeze runs to the exit"),
        note=("Ruled with E4-2 at 160/150 by count and E4-3 at >= 12 events (lower bound), "
              "no endpoint rate computed. Sub-items (i) backstop 2026-11-20 and (ii) E4-2 "
              "read on all rows resolved by the exit date proposed and confirmed by Rob "
              "the same day, before any arm rate existed. "
              # extended 2026-10-09 (later): count correction, recorded rather than rewritten
              "Count corrected the same day by e4_counter.py: E4-3 10 of 20 on the "
              "pre-registered definition (the >= 12 included GLD, tier T-B, and NKE 10-01, "
              "unobservable); expected exit ~2026-11-13..18; the backstop may bind."),
    ),
    # ------------------------------- 2026-10-22, ruled under delegation --
    # Ruled by Claude under Rob's delegation of 2026-10-22. Every entry is
    # reversible by Rob; none moves an E4 bar, arm, n, threshold or the freeze.
    "DP-3C-az": dict(
        dp="DP-3C-az",
        question="G1 disposition after its Phase 3-C read (n = 4 pooled, 2026-10-21)",
        status="RULED (DELEGATED) - G1 3-C read RECORDED BESIDE 3-B's INSUFFICIENT TEST CONDITIONS; it does not amend it",
        open=False, ruled_on=dt.date(2026, 10, 22), effective=dt.date(2026, 10, 22),
        doc=DOC_1022,
        bar="unchanged (>= 1 of 4 responding <= 2 sessions); read once, 2026-10-21: MET (weak)",
        note=("The read is MET at n = 4 (4 of 4 at lag 0) and carries four flags "
              "toward convenience: unfailable since 09-30; tracer pooling (DP-3C-an); "
              "3 of 4 episodes are GM with -3/-3/-6 steps; the run basis disagrees "
              "on every GM episode (cross-read 0 of 1 resolved). The 3-B closeout "
              "memo forbids lowering a bar after the fact, so the 3-B disposition "
              "stands and the 3-C read is recorded beside it as 'MET (weak)'. G1 is "
              "not re-read in Phase 3-C; the strip shows the recorded read, and the "
              "run-basis cross-read is reported, never scored. Rob may instead rule "
              "that the read amends 3-B; nothing would need to be recomputed."),
    ),
    "DP-3C-ba": dict(
        dp="DP-3C-ba",
        question="data-integrity guards proposed 2026-10-20 (G-a..G-d) and R9",
        status="RULED (DELEGATED) - adopted: Check H (due-but-blank) and Check I (K..N formula and cache) GATE; enter_closes --catch-up; UNGUARDED refused",
        open=False, ruled_on=dt.date(2026, 10, 22), effective=dt.date(2026, 10, 22),
        doc=DOC_1022,
        bar="n/a - integrity gates on the record, not on any endpoint",
        note=("enter_closes refuses a session whose cohort is not yet in the "
              "master (paste first) and any ticker with neither content guard "
              "unless --allow-unguarded (departed names, gap sessions), and labels "
              "such cells UNGUARDED in the ledger. Workflow step 2's drag check "
              "(G-d) is now made by Check I on every scan. run_daily_review.bat "
              "warns when the previous session's value.bat or step-7 refresh did "
              "not run."),
    ),
    "DP-3C-bb": dict(
        dp="DP-3C-bb",
        question="when may a one-time reading be recorded? (R1)",
        status="RULED (DELEGATED) - only when every resolving close predates the newest cohort in the master; before that, counts only, no statistic",
        open=False, ruled_on=dt.date(2026, 10, 22), effective=dt.date(2026, 10, 22),
        doc=DOC_1022,
        bar="n/a - recording rule; rulings.read_protection()",
        note=("Applies to the DP-3C-w exit re-read, PR-1..PR-3, the exit reads of "
              "E4-2 and E4-3, and any future one-time arm. A close entered in the "
              "evening has not been compared with any log; the next session's log "
              "carries it and Check F compares it. Implemented in "
              "build_actionable_registry.py and discovery_scan.py."),
    ),
    "DP-3C-bc": dict(
        dp="DP-3C-bc",
        question="how the P4 gates are read, and how Phase 4 opens",
        status="RULED (DELEGATED) - P4-1..P4-5 are Phase 4 ACCEPTANCE gates; Phase 4a (no prompt change) opens at the exit ruling, 4b (prompt changes) only after its own pre-registration and E4-3",
        open=False, ruled_on=dt.date(2026, 10, 22), effective=dt.date(2026, 10, 22),
        doc=DOC_1022,
        bar="Phase 4 closes only when P4-1..P4-5 are met",
        note=("P4-4 and P4-5 need work reserved for Phase 4, so they cannot be "
              "entry gates. Work that does not touch what the model sees may "
              "land before the exit: P4-1 rule tests (risk_engine --selftest) "
              "and the P4-3 console fix are reporting and test code."),
    ),
    "DP-3C-bd": dict(
        dp="DP-3C-bd",
        question="which close wins when a filled cell and the next session's log disagree (R10, D9 class)",
        status="RULED (DELEGATED) - PRECISION tier: the log close wins when every log carrying it agrees; MATERIAL tier: an external official close decides, one repair at a time",
        open=False, ruled_on=dt.date(2026, 10, 22), effective=dt.date(2026, 10, 22),
        doc=DOC_1022,
        bar=("PRECISION = |cell - log| > 0.0051 and < 0.05%; applied by "
             "enter_closes.py --settle-precision; MATERIAL (>= 0.05%) via "
             "repair_outcome_close.py --price with --source-note"),
        note=("Ratifies the 95-cell 'settle_precision R10' application of "
              "2026-10-22 09:22 [R: ledger], which predates this written ruling. "
              "The log close is the Schwab daily candle as carried by the next "
              "session's H1 trace, after Schwab's overnight settlement; an "
              "evening candle can still be a consolidated last trade. The log "
              "channel can also be BACK-ADJUSTED after a distribution (SND, D9 "
              "2026-10-22), so a MATERIAL item is never settled to the log "
              "without an external Close (and Adjusted Close) column read first, "
              "and --settle-precision skips any candidate whose logs disagree or "
              "that would flip a verdict (those go to D9). With the queue "
              "adjudicated, outcome_sanity Check F gates (DP-3C-bj)."),
    ),
    "DP-3C-be": dict(
        dp="DP-3C-be",
        question="where the G6 record lives (R8), and the tracked notes slice",
        status="RULED (DELEGATED) - G6 = the dated LOCAL notes master docs/analyst_notes_<date>.md (now 2026-10-09); never published; analyst_notes_current.md untracked (option A)",
        open=False, ruled_on=dt.date(2026, 10, 22), effective=dt.date(2026, 10, 22),
        doc=DOC_1022,
        bar="n/a - record location",
        note=("Each review's splice lands in the dated master the same session or "
              "the next; the claude/ project docs are its cited sources. "
              "docs/analyst_notes.md and analyst_notes_2026-08-17.md are frozen "
              "history. docs/analyst_notes_current.md is removed from the index "
              "(git rm --cached) and excluded locally, so a regenerated slice can "
              "never publish the master's content. A new dated master opens at "
              "the Phase 3-C exit review."),
    ),
    "DP-3C-bf": dict(
        dp="DP-3C-bf",
        question="the DP-3C-ah arms (PR-1..PR-3) against a Phase 4b prompt change",
        status="RULED (DELEGATED) - TRUNCATE: each arm's population ends the session before any 4b go-live; post-go-live rows reported separately, never pooled",
        open=False, ruled_on=dt.date(2026, 10, 22), effective=dt.date(2026, 10, 22),
        doc=DOC_1022,
        bar="unchanged; an arm short of its dates at its read date reads INSUFFICIENT",
        note=("Keeps every arm on the treatment it was registered on and spends no "
              "API budget. The alternative that keeps power, a frozen reference "
              "prompt run log-only beside 4b (option A), doubles calls and is "
              "Rob's budget decision; it must be decided before any 4b go-live."),
    ),
    "DP-3C-bg": dict(
        dp="DP-3C-bg",
        question="generator continuity (claude-sonnet-4-6, retirement not before 2027-02-17)",
        status="RULED (DELEGATED) - on any retirement notice, run old and new generators in parallel on identical inputs for the notice period; arms read on the old population only",
        open=False, ruled_on=dt.date(2026, 10, 22), effective=dt.date(2026, 10, 22),
        doc=DOC_1022,
        bar="n/a - pre-registered procedure",
        note=("The new model runs log-only; its output reaches no risk engine, "
              "paste, gate or daily view. A forced change truncates each open arm "
              "as in DP-3C-bf. Captured inputs (logs/inputs_<date>.jsonl) make "
              "the parallel run reproducible. No voluntary model change in 3-C."),
    ),
    "DP-3C-bh": dict(
        dp="DP-3C-bh",
        question="shadow calls, D6, and the gap-analysis pre-registrations (#1, #2)",
        status="RULED (DELEGATED) - a log-only shadow call is not a treatment change; #1 and #2 pre-registered now; #1 starts at Phase 4a; D6 stays DEFERRED (API cost, Rob)",
        open=False, ruled_on=dt.date(2026, 10, 22), effective=dt.date(2026, 10, 22),
        doc=DOC_1022,
        bar="as pre-registered in the 2026-10-22 rulings doc, sections #1 and #2",
        note=("A shadow call is outside DP-3C-ai only if its output reaches none "
              "of: the risk engine, the paste, any registry gate, Rob's daily "
              "view. #2 (baseline arm, PR-5) is counted blind from signal dates "
              "after 2026-10-22. The arithmetic-only 'advice followed' P&L is "
              "NOT ruled here: it borders DP-T1's retired X7, and DP-T1 is "
              "reopened only by Rob."),
    ),
    "DP-3C-bi": dict(
        dp="DP-3C-bi",
        question="where held/scout transition lines are recorded",
        status="RULED (DELEGATED) - in the local decision journal (logs/decision_journal.tsv), not in main.py",
        open=False, ruled_on=dt.date(2026, 10, 22), effective=dt.date(2026, 10, 22),
        doc=DOC_1022,
        bar="n/a - record location",
        note=("main.py is public and frozen under DP-3C-ai; a dated holding line "
              "is personal data and a code change. The journal is git-ignored "
              "and records each transition as an attribute, never a filter."),
    ),
    "DP-3C-bj": dict(
        dp="DP-3C-bj",
        question="Check F gating, and the remaining MATERIAL items",
        status="RULED (DELEGATED) - CHECK_F_GATES_EXIT = True (its precondition, GM 2026-08-20, was adjudicated 2026-10-22); SND 07-24/07-27 retired as LOG-side adjustments (master correct)",
        open=False, ruled_on=dt.date(2026, 10, 22), effective=dt.date(2026, 10, 22),
        doc=DOC_1022,
        bar="n/a - integrity gate",
        note=("outcome_sanity named its own condition for gating: 'Flip to True "
              "once that is settled'. A MATERIAL Check F item now turns the scan "
              "red; PRECISION items never gate. D9 (2026-10-22) found SND's two "
              "single-digit items were NOT typos: the master holds the official "
              "close (65 of 65 SND sessions agree with financialcontent.com's "
              "Close column) and the logs fetched after SND's ~07-28 ex-date "
              "carry the back-adjusted close (x0.9786; the external Adjusted "
              "Close). Both are retired through outcome_sanity's pinned "
              "VERIFIED_LOG_ADJUSTED allowlist; no master cell changes. The "
              "digit-signature heuristic is amended: on a low-priced name a "
              "proportional adjustment can move one digit."),
    ),
    "DP-3C-bk": dict(
        dp="DP-3C-bk",
        question="Rob's 2026-10-22 watchlist edit to main.py (WATCHLIST_SCOUT)",
        status=("RULED (Rob) - DEFERRED whole to the Phase 3-C exit review; APPLIED at the exit "
                "(DP-3C-bt, 2026-11-07): the post-exit list runs from 2026-11-09 (watchlist era W2)"),
        open=False, ruled_on=dt.date(2026, 10, 22), effective=dt.date(2026, 11, 9),
        doc=DOC_1022,
        bar=("applied at the first session after the exit ruling (DP-3C-ay), as an era "
             "change, never inside DP-3C-ai"),
        # APPLIED 2026-11-07 (DP-3C-bt): main.py carries the post-exit list from the
        # 2026-11-09 run; open=False ends the value card's labels.
        # The names the edit removes. Until the change is applied, the value card
        # labels them "thesis broken (Rob)": kept in the run for measurement only.
        measurement_only=("BBWI", "CORN", "EFA", "GLD", "NTR", "SNOW", "TWST"),
        note=("Rob's answer, 2026-10-22: 'Defer the whole change'. The edit would "
              "have removed CORN (T-A, E4-3's frozen population) and NTR (T-C, "
              "leaving the control arm at its 4-of-8 floor). Post-exit list, "
              "verbatim: GM, UNH, VHT, XLV, O, SPY, QQQ, VTI, IWM, VOE, USO, KRE, "
              "VXUS. His edited file is kept at Retired/patches/backups/"
              "main.py.edit-2026-10-22. OPEN until applied. "
              "REASON (Rob, 2026-10-23 07:48 CT, verbatim): 'The thesis for the tickers I "
              "removed earlier is broken, and that's why I changed them to include REITs, "
              "Healthcare, major index ETFs, and a single name, UNH.' "
              "RE-EXAMINED 2026-10-23 (DELEGATED): the reason is a portfolio reason; the "
              "cost of removing the names before the exit falls on the measurement, which "
              "it does not change. CORN supplied 1 of the 15 E4-3 events (2026-09-24); NTR "
              "keeps T-C at 5 of 8 (floor 4); GLD is in the frozen tier table (DP-3C-ai); "
              "SNOW and NTR are 2 of DP-3C-w's 8 tickers; TWST and EFA carry no role. "
              "CORRECTION to the 10-22 note: it named CORN and NTR only. Rob may apply the "
              "whole change, or the additions alone, at any time."),
    ),
    "DP-3C-bl": dict(
        dp="DP-3C-bl",
        question="the Phase 3-C exit cut (DP-3C-ay (ii) and DP-3C-bb on a weekend review)",
        status=("RULED (Rob) - exit-review date 2026-11-07; E4-2 rows whose +5d session is on or "
                "before 2026-11-05; E4-3 8-Ks filed 2026-09-01..2026-11-05; episode reads on "
                "opening rows resolved by 2026-11-05; fixed by date (EXIT_CUT)"),
        open=False, ruled_on=dt.date(2026, 11, 6), effective=dt.date(2026, 11, 6), doc=DOC_1106,
        bar="unchanged: E4-2 n >= 150 resolved ADJACENT; E4-3 20 events",
        note=("Rob, 2026-11-06 19:39 CT, verbatim: 'I confirm the cut (drafted in section 3): "
              "exit date 11-07; E4-2 counts rows that resolve by 11-05; E4-3 counts filings "
              "through 11-05.' The 11-06 closes are excluded because no later log has carried "
              "them (DP-3C-bb). Counts at the cut, none a rate: E4-2 247 resolved ADJACENT, 295 "
              "COVERED-QUIET, 12 of 13 primary; E4-3 25 observable of 26. CORRECTION (Claude, "
              "2026-11-06, found by the independent review before any read): the 250 quoted to "
              "Rob came from e4_counter, which never applied DP-3C-t (b); three SND ADJACENT rows "
              "(08-13, 08-14, 08-17) are fin=degraded and are excluded. The cut itself is "
              "unchanged."),
    ),
    "DP-3C-bm": dict(
        dp="DP-3C-bm",
        question="what 'Friday scan clean' (exit plan step 13) requires before the reads",
        status=("RULED (DELEGATED) - the OUTCOME gate clean (calendar, cross-check, outcome_sanity "
                "A..I, trail audit); the WS1 gate-loss FAIL is recorded, does not hold the reads, "
                "and is carried to Phase 4a beside P4-3"),
        open=False, ruled_on=dt.date(2026, 11, 6), effective=dt.date(2026, 11, 6), doc=DOC_1106,
        bar="n/a - read precondition",
        note=("No row the WS1 check named in 11-02..11-06 can enter an exit read: each resolves "
              "after the cut, DP-3C-w/-av score opening rows, E4-2 is HOLD-only, E4-3 is raw. "
              "Also approved: Check C allowlist entries CBRS 2357, CBRS 2777, TWST 2801 and the "
              "MATERIAL repairs AAPL 11-02 338.32, NVDA 11-04 200.13, SPCX 11-04 135.92 "
              "(DP-3C-bd; log and external agree)."),
    ),
    "DP-3C-bn": dict(
        dp="DP-3C-bn",
        question="E4-2 / E4-3 read mechanics where pre-registration v1.3 is silent",
        status=("RULED (DELEGATED, blind) - unweighted mean of d_ticker; disposition on the "
                "primary read only; +/-5.0pt with both robustness conditions; adequate "
                "qualifiers >= 7 of 13; four read gates; E4-3 date-keyed with every item code"),
        open=False, ruled_on=dt.date(2026, 11, 6), effective=dt.date(2026, 11, 6), doc=DOC_1106,
        bar="unchanged: >= 5pt accuracy-equivalent; sign survives leave-one-cohort-out and dropping the largest ticker",
        note=("Ruled before any E4 rate was computed. The adequacy bar was set with the count "
              "(12 of 13) in view; any bar from 1 to 12 gives the same answer. Implemented in "
              "e4_exit_read.py."),
    ),
    "DP-3C-bo": dict(
        dp="DP-3C-bo",
        question="is DP-3C-aw's before/after damper table built for the exit review?",
        status="RULED (DELEGATED) - yes; descriptive, reads no outcome; DP-3C-aw adoption still waits on it",
        open=False, ruled_on=dt.date(2026, 11, 6), effective=dt.date(2026, 11, 6), doc=DOC_1106,
        bar="DP-3C-aw unchanged",
    ),
    "DP-3C-bp": dict(
        dp="DP-3C-bp",
        question="how to treat the builder having seen E4-3's counts before the official read",
        status=("RULED (Rob) - option A: read as planned; the disclosure goes into the exit "
                "record (rulings doc, readings commit 683b6e1, exit review)"),
        open=False, ruled_on=dt.date(2026, 11, 7), effective=dt.date(2026, 11, 7), doc=DOC_1106,
        bar="n/a",
        note=("Rob, 2026-11-07 09:40 CT, verbatim: 'I choose A: read as planned and note the "
              "disclosure in the exit record.' A scratch-copy rehearsal at ~09:20 ran the E4 read "
              "for real; the builder saw E4-3's descriptive counts and nothing of E4-2. The "
              "official read's provenance carries the same tool blob ids."),
    ),
    "DP-3C-bq": dict(
        dp="DP-3C-bq",
        question="exit Phase 3-C?",
        status=("RULED (Rob) - EXIT. E4-1 VERDICT-descriptive INVALID; E4-2 VERDICT INSUFFICIENT "
                "(dacc -1.61pt, LOCO 47/49; n 247/150, 12 of 13); E4-3 VERDICT-descriptive "
                "(25 of 26; disclosure DP-3C-bp); SHAKEDOWN 1, PENDING VERIFICATION 0, DEGRADED 3; "
                "DP-3C-w POSITIVE; DP-3C-av Roth IRA 7/15, Individual not readable"),
        open=False, ruled_on=dt.date(2026, 11, 7), effective=dt.date(2026, 11, 7), doc=DOC_1107,
        bar="pre-registration v1.3 section 7; DP-3C-ay; DP-3C-bb",
        note=("Rob, 2026-11-07 10:17 CT, verbatim: 'Approve as recommended'. Reads recorded "
              "2026-11-07 09:58-09:59 CT in logs/exit_readings.json (commit 683b6e1)."),
    ),
    "DP-3C-br": dict(
        dp="DP-3C-br",
        question="does Phase 4a open (DP-3C-bc)?",
        status=("RULED (Rob) - Phase 4a opens at the exit ruling, NO prompt change; first "
                "session 2026-11-09. 4b waits for its own pre-registration (E4-3 is now read)"),
        open=False, ruled_on=dt.date(2026, 11, 7), effective=dt.date(2026, 11, 7), doc=DOC_1107,
        bar="Phase 4 closes on the acceptance gates P4-1..P4-5 (DP-3C-bc); advisory-only (DP-T1)",
    ),
    "DP-3C-bs": dict(
        dp="DP-3C-bs",
        question="DP-3C-aw: adopt the re-based damper (signal-time trail, quote(D)/close(D-5) - 1)?",
        status=("RULED (Rob) - ADOPTED, effective at the first Phase 4b go-live (where the PR arms "
                "truncate under DP-3C-bf); until then a shadow, recomputed offline from the logs by "
                "damper_rebase_table.py, reaching no gate, paste or daily view"),
        open=False, ruled_on=dt.date(2026, 11, 7), effective=dt.date(2026, 11, 7), doc=DOC_1107,
        bar="n/a - adoption ruling; the table read no outcome",
        note=("Why not at once: PR-1, PR-3 and PR-5 read the master's operative (damped) "
              "confidence; switching now changes ~1 row in 10 inside all three arms, a second "
              "break before the 4b one. Table: 1,248/1,248 D2 rows; damp differs 118; "
              "admissions 6 lost, 2 gained."),
    ),
    "DP-3C-bt": dict(
        dp="DP-3C-bt",
        question="applying DP-3C-bk (Rob's watchlist change) at the exit",
        status=("RULED (Rob) - applied verbatim from 2026-11-09: scout list GM, UNH, VHT, XLV, O, "
                "SPY, QQQ, VTI, IWM, VOE, USO, KRE, VXUS; run 28 -> 30 (BBWI stays, held); "
                "watchlist era W2 by date, no prompt-variant change"),
        open=False, ruled_on=dt.date(2026, 11, 7), effective=dt.date(2026, 11, 9), doc=DOC_1107,
        bar=("departing names (CORN, EFA, GLD, NTR, SNOW, TWST): 210 outcome cells entered "
             "UNGUARDED from the Schwab feed through 2026-12-07; S1 state pruned on or after "
             "2026-12-07; T-C at its 4-of-8 floor (one more departure = UNREADABLE)"),
    ),
    "DP-3C-bu": dict(
        dp="DP-3C-bu",
        question="the analyst-notes master after the exit (DP-3C-be)",
        status=("RULED (Rob) - docs/analyst_notes_2026-11-07.md opens, local only (in "
                ".git/info/exclude); docs/analyst_notes_2026-10-09.md is frozen as the Phase 3-C master"),
        open=False, ruled_on=dt.date(2026, 11, 7), effective=dt.date(2026, 11, 7), doc=DOC_1107,
        bar="n/a",
    ),
    "DP-V4": dict(
        dp="DP-V4",
        question=("the value card's class basis: Schwab's last-fiscal-year ROE, or 12-month ROE "
                  "from SEC filings"),
        status=("RULED (Rob) - the class reads 12-month ROE (SEC filings, point in time); the "
                "DP-V2 ledger is rebuilt on it from 2026-08-24 and the last-FY ledger CLOSED, "
                "never pooled"),
        open=False, ruled_on=dt.date(2026, 10, 24), effective=dt.date(2026, 10, 24),
        doc="claude/DP-V4_ValueCard_TTM_2026-10-24.md",
        bar=("unchanged: the 2.00x / 1.50x lines, r = 9%, g = 3%, and DP-V2's bar (12 flip rows "
             "on 3 tickers by 2026-12-31, else withdrawn)"),
        note=("Rob, 2026-10-24 11:23 CT, verbatim: 'what the project needs is the most "
              "informative version possible ... The goal of the valuation card is to provide an "
              "under the hood view of the vehicle and help inform a buy, hold, sell decision "
              "from the user.' Asked how to build it, he chose 'Full build now (Recommended)' "
              "in the same conversation. "
              "DEFINITIONS, fixed here before anything further was read: ROE = 12-month net "
              "income / shareholders' equity at the latest period end (ttm_eps.read_name's "
              "rule); fallback tags only labelled; no 12-month figure -> NO READ, never a "
              "last-FY fallback; point in time: the card reads filings made on or before its "
              "date, the DP-V2 ledger only filings made BEFORE the session (the BUY was decided "
              "that morning); rebuilt rows count (each uses only what was public before its "
              "session and the exhibit written that day); robustness = the r 7/9/11% grid on "
              "this basis plus the distance to the nearest line; the last-FY class is printed "
              "for reference only. The forward panel (Finnhub's adjusted consensus) is context "
              "and never enters the class or the ledger. "
              "AMENDS DP-V3 (2026-10-22): TTM is no longer only context beside the class. "
              "KNOWN WHEN RULED (counts, no outcome): on the 12-month basis the ledger reads 6 "
              "rows, all FTI REJECT->ADMIT (10-15..10-23), 1 of 3 tickers; the closed last-FY "
              "ledger reads 3 (NVDA 09-14, 09-21; SPCX 10-23), all ADMIT->REJECT. Four classes "
              "change today (NVDA, SND DEMANDING->NEUTRAL; GM, FTI NEUTRAL->UNDEMANDING); SPCX "
              "becomes NO READ (no 10-K yet). The basis is chosen on B1 of the 2026-08-24 memo "
              "(written before any of these counts), not on which rows survive."),
    ),
    # ADDED 2026-11-18: DP-V7 and DP-V8. (DP-V5 and DP-V6 are recorded in their docs only.)
    "DP-V7": dict(
        dp="DP-V7",
        question=("the FINC 5133 build (claude/FINC5133_CourseReview_2026-11-18.md section 7): "
                  "steps 0-3 as one reporting-only build"),
        status=("RULED (Rob) - build now, reporting only (DP-V1): corpfin, beta_probe, cost_of_equity "
                "and the class at own r on the value card; beta 2y daily (3y weekly check), Blume "
                "0.67/0.33, RPM 5.0%; steps 4-7 each get their own pre-registration"),
        open=False, ruled_on=dt.date(2026, 11, 18), effective=dt.date(2026, 11, 18),
        doc="claude/DP-V7_Steps0-1_Build_2026-11-18.md",
        bar="each tool's bars are fixed in its header before its first live run",
        note=("Rob, 2026-11-18 12:35 CT, four AskUserQuestion answers, the recommended option each "
              "time, before any probe figure existed. Step 2 doc: "
              "claude/DP-V7_Step2_CostOfEquity_2026-11-18.md. AMENDED by DP-V8 the same day: the "
              "headline class no longer stays at 9%."),
    ),
    "DP-V8": dict(
        dp="DP-V8",
        question="the value card's headline cost of equity: the pre-registered 9%, or rRF + RPM",
        status=("RULED (Rob) - the class reads r = rRF + RPM (the 10-year Treasury dated before the "
                "session + 5.0%); the DP-V2 ledger is rebuilt on it from 2026-08-24 and the 12-month "
                "9% ledger CLOSED, never pooled"),
        open=False, ruled_on=dt.date(2026, 11, 18), effective=dt.date(2026, 11, 18),
        doc="claude/DP-V8_HeadlineRate_2026-11-18.md",
        bar=("unchanged: the 2.00x / 1.50x lines, g = 3%, and DP-V2's bar (12 flip rows on 3 "
             "tickers by 2026-12-31, else withdrawn)"),
        note=("Rob, 2026-11-18 13:56 CT, verbatim: 'For the headline r, change to rRF + RPM'. "
              "Asked how the DP-V2 ledger should take it, before any rebuilt count was computed, he "
              "chose 'Rebuild, close 9% (Recommended)' (the DP-V4 precedent). DEFINITIONS, fixed by "
              "Claude before the rebuilt count existed: rRF = the latest FRED DGS10 observation "
              "dated BEFORE the session, from valuation_cache/dgs10.json (written by "
              "cost_of_equity.py), one rule for the card and every ledger date; no yield -> NO "
              "READ, never a 9% fallback; robustness = r -/+ 2 points; the class at 9% printed for "
              "reference; section 6 keeps implied_return's own 9% identity. KNOWN WHEN RULED "
              "(counts, no outcome): the 12-month 9% ledger read 3 rows (FTI 10-28, 11-04, 11-09), "
              "1 of 3 tickers. AFTER the choice, a code check at a FLAT 5.12% (not the real "
              "series) read 10 rows on 2 tickers; it is not the count [?]. The count is the "
              "first value.bat run on the real series."),
    ),
    # ADDED 2026-11-18: DP-V9 (FINC 5133 step 4, F1).
    "DP-V9": dict(
        dp="DP-V9",
        question=("F1, scoring BUYs net of the market (FINC 5133 step 4): PR-6, gate-cleared BUY "
                  "episodes on abnormal return, plus AR twins for PR-1, PR-3 and PR-5"),
        status=("RULED (Rob) - PR-6 OPEN from 2026-11-19, blind: BUY conf >= 70 episodes (DP-3C-m/"
                "ab/ar, opening row), AR5 = r5 - beta_adj x r_SPY5 (r_f = 0), point-in-time beta "
                "from cost_of_equity_<D>.json; a 4b go-live starts a new segment, never pooled; "
                "AR twins defined now, built before PR-1's read, no disposition"),
        open=False, ruled_on=dt.date(2026, 11, 18), effective=dt.date(2026, 11, 19),
        doc="claude/F1_CAPMAlpha_PreRegistration_2026-11-18.md",
        bar=("read at the shortest resolved opening-order prefix with n >= 40 (ties dropped) on "
             ">= 6 tickers, once, under DP-3C-bb. POSITIVE: hits >= k (one-sided sign test p <= "
             "0.05; k = 26 at n = 40) AND >= 60% without the most frequent ticker. NEGATIVE: "
             "share <= 50%. Otherwise INCONCLUSIVE, not extended. Backstop 2027-06-30 for S1, "
             "else WITHDRAWN, NOT EXTENDED. Code: episodes.pr6_arm (bars in its header), "
             "printed and recorded by build_actionable_registry.pr6_block"),
        note=("Rob, 2026-11-18 14:58 CT, verbatim: \"I'm comfortable ruling your recommendations. "
              "Please proceed\" - R1 gate-cleared population (near-miss 60-69 printed beside it, "
              "no bar), R2 n = 40, R3 segment by prompt variant, R4 twins ruled now. The same "
              "message said yes to F-10 (section 5 refuses a P/E below 1: price and EPS on "
              "different share classes) and to the value.bat 5b note carrying --tracker. KNOWN "
              "WHEN RULED (signal columns only, no outcome): 16 gate-cleared episodes opened "
              "09-17..11-18 on 8 tickers, 0.38-0.53 per cohort, so the read is expected about "
              "2027-03-18..04-30; power 0.32 at a true 60% hit rate. F1-B TWINS, DEFINED NOW: at "
              "each of PR-1, PR-3 and PR-5's own read dates, after its primary is recorded, the "
              "same statistic with r5 replaced by AR5 = r5 - beta x r_SPY5, beta rebuilt point "
              "in time (2y daily ending the close before each date, Blume, step 7c's estimator); "
              "printed as 'AR twin, no disposition', never replacing the primary. F1-C: at "
              "PR-6's read, 1 - var(AR)/var(r) and R^2 of r on beta x r_SPY per horizon, report "
              "only."),
    ),
    # ADDED 2026-11-18: DP-V10 (FINC 5133 step 5).
    "DP-V10": dict(
        dp="DP-V10",
        question=("step 5: the options market's own 5-day move and P(|move| > 3%) for each "
                  "watchlist name, on the value card"),
        status=("RULED (Rob) - build now, reporting only (DP-V1): implied_vol.py (value.bat step 7d) "
                "and value card panel 2f; the horizon expiry is the earliest on or after the +5 "
                "session, every watchlist name, the card only; D4 and the near-miss registry wait "
                "for D4's own pre-registration"),
        open=False, ruled_on=dt.date(2026, 11, 18), effective=dt.date(2026, 11, 19),
        doc="claude/DP-V10_Step5_ImpliedMove_2026-11-18.md",
        bar=("implied_vol.py's header, fixed before its first run: ATM = the strike nearest the "
             "underlying with a usable vol, mean of call and put; sigma_5 = IV x sqrt(5/252); "
             "P = 2(1 - N(3% / sigma_5)); SPY must read with a horizon IV in [5%, 80%], else a "
             "FINDING; a past date is refused; a missing chain is printed, never filled"),
        note=("Rob, 2026-11-18 15:20 CT, verbatim: 'Build step 5 now, but don't apply it before "
              "tonight's review' - his reply to three defaults put to him at 15:16 (the horizon "
              "expiry, every watchlist name, the card only), read as accepting them. The option-"
              "chain call was confirmed by beta_probe.py on 2026-11-18 (SPY, AAPL, NVDA). It is "
              "applied the session after DP-V9's patch is committed. P is risk-neutral, the "
              "market's price of the move (Web 26B), and is printed as such."),
    ),
    "DP-V11": dict(
        dp="DP-V11",
        question=("step 6 (course item E1): a descriptive trace of typed corporate actions - equity "
                  "issue, debt issue, convertible, dividend change, buyback, insider purchase or sale"),
        status=("RULED (Rob) - INFEASIBLE by type on this watchlist; step 6 stops at its probe. No "
                "pre-registration, no trace, no log-only typing. event_probe.py (read-only, committed) "
                "and the results doc are the record (its dated outputs stay on disk, git-ignored); "
                "re-run it if the watchlist grows"),
        open=False, ruled_on=dt.date(2026, 11, 19), effective=dt.date(2026, 11, 19),
        doc="claude/Step6_EventProbe_Results_2026-11-19.md",
        bar=("event_probe.py's header, fixed before its first run: the trailing-12-month rate "
             "carried to 2027-06-30 (PR-6's backstop); READABLE >= 40 projected, THIN 20-39. "
             "Corrected 12-month counts: equity issue 5 (SPCX, O), debt issue 14, convertible 2, "
             "shelf takedown 30 ex-JPM, dividend change about 10 raises and 0 cuts, buybacks not "
             "measurable from XBRL; only insider sales reach READABLE"),
        note=("Rob, 2026-11-19 17:51 CT, verbatim: 'I authorize your recommendations' - his reply "
              "to three rulings put to him at about 17:45: step 6 (a) INFEASIBLE, stop; F-15 (a) "
              "fix (DP-V12); next build step 8. The probe's own defects P-1 (program rule on 424B2 "
              "only), P-2 (zero-value dividend quarters), P-3 (buyback tag) and P-4 (Form 4 issuer) "
              "were corrected by hand in the results doc and change no conclusion; the probe is "
              "committed as it ran (v1). Inconvenient, flagged: the course's informative events "
              "(equity issues, dividend cuts) are the rare ones here."),
    ),
    "DP-V12": dict(
        dp="DP-V12",
        question=("F-15: Form 4s about OTHER issuers reached a name's insider line (BRK.B carried "
                  "Berkshire's own Sirius XM purchase and DaVita sale as BRK insider trades)"),
        status=("RULED (Rob) - fix: extract_form4 counts a Form 4 only when its issuerCik is the "
                "name's own CIK; excluded filings leave filings, dates and every tally and are "
                "logged; a filing that states no issuer is kept. An L0 data correction: the prompt "
                "template is unchanged"),
        open=False, ruled_on=dt.date(2026, 11, 19), effective=dt.date(2026, 11, 20),
        doc="claude/F15_Form4Issuer_Runbook_2026-11-19.md",
        bar=("edgar_client --selftest: the synthetic SIRI/DVA case reads form4=+2/-0 (the code "
             "before the fix reads +5/-1 on the same fixture); the first live run after apply "
             "logs the exclusion for BRK.B and its tag drops the SIRI buys and the DVA sell"),
        note=("Found 2026-11-19 by the step-6 event probe (DP-V11) and reproduced with the bot's "
              "own parser: BRK.B form4=+5/-1 = SIRI 3 buys ($26.9M) + DVA 1 sell ($69.0M), both "
              "filed by Berkshire as a 10% owner, + 2 buys by the General Counsel ($250K). Rows "
              "before the fix stand as recorded (DP-3C-bb): BRK.B 11-17 BUY 72 (gate-cleared; "
              "quoted '5 discretionary buys versus 1 sell'), 11-18 HOLD 62, 11-19 HOLD 60. Scope "
              "in the cached sample: BRK.B only, 2 of its 4 insider-coded filings (77 checked "
              "across 13 names)."),
    ),
    "DP-V13": dict(
        dp="DP-V13",
        question=("step 8 (course item F3): portfolio beta, sigma and concentration per account "
                  "(Roth IRA, Individual, and both together)"),
        status=("RULED (Rob) - build, reporting only (DP-V1): portfolio_risk.py (value.bat step 7e) "
                "and value card panel 2g; account labels and weights only, never a dollar amount, "
                "quantity or account number; nothing reaches the class, a gate, the prompt or "
                "risk_engine"),
        open=False, ruled_on=dt.date(2026, 11, 19), effective=dt.date(2026, 11, 20),
        doc="claude/DP-V13_Step8_PortfolioRisk_2026-11-19.md",
        bar=("portfolio_risk.py's header, fixed before its first run: weights = market value over "
             "the account's invested total (schwab_client's equity/ETF rule, cash equivalents "
             "out); beta = sum w x the card's adjusted beta, re-weighted over covered names, a "
             "FINDING below 95% covered; sigma = sd of today's weights on 2 years of daily simple "
             "returns on common dates x sqrt(252), SHORT below 250 returns; market share = R^2 on "
             "SPY; N_eff = 1 / sum w^2; pairs rho >= 0.70, 5 printed; a past date is refused. "
             "AMENDED 2026-11-19 ~20:30 CT (v1.1, after the first live read, before Part B): a held "
             "name with under 250 returns of its own is left out of sigma, R^2, own beta and pairs "
             "and named with its weight (sigma below 95% covered is a FINDING); SHORT applies only "
             "when every name is young. 'w/ cash' becomes 'whole account' (cash and every other "
             "asset at beta 0) and the other-asset share reaches the card"),
        note=("Rob, 2026-11-19 17:51 CT, 'I authorize your recommendations' (next build step 8), "
              "and 18:08, 'if no blockers lets move to the next step'. The defaults were put to him "
              "at 18:1x and are Claude's under DP-V13 until he changes one; any change lands before "
              "Part B. The course oracle is Ch 6 slide 71's 0.70 x 0.603 + 0.30 x 1.300 = 0.8121. "
              "Caveat printed on the card: today's holdings on 2 years of returns, as if held "
              "throughout; individual betas are noisy (Ch 25 slides 40-47). The v1.1 amendment "
              "exists because on 11-19 CBRS (1.4% of the Individual account, listed 2026-05-15) cut "
              "that account and the combined book from 499 returns to 130: a structural failure of "
              "the common-date rule, not a choice made for its numbers. The 11-19 v1 file stays on "
              "disk as read."),
    ),
    # ADDED 2026-11-20: DP-V14 and DP-V15 (the watchlist change of 2026-11-20).
    "DP-V14": dict(
        dp="DP-V14",
        question=("ANT (Anthropic, PBC; Nasdaq from 2026-11-19) on the watchlist: the bot's "
                  "signal model is Claude, made by Anthropic, and so is the reviewer, so the "
                  "model would rate its maker's stock"),
        status=("RULED (Rob) - (c) not run: ANT was removed from WATCHLIST_SCOUT before any "
                "run. No ANT row exists in any log, the master or any arm"),
        open=False, ruled_on=dt.date(2026, 11, 20), effective=dt.date(2026, 11, 20),
        doc="claude/Watchlist_W3_ANT_2026-11-20.md",
        bar=("none: a scope ruling. Options put at 12:45 CT: (a) run it in every arm with every "
             "read printed with and without ANT (Claude's recommendation), (b) run it outside "
             "the pre-registered arms, (c) do not run it"),
        note=("Rob, 2026-11-20 18:22 CT, verbatim: 'I took ANT off the list and updated main.py.' "
              "Disclosed before the ruling: nothing in the record can show whether the model "
              "rates ANT differently from a comparable name, and weeks of rows on one name "
              "could not settle it, so the treatment had to be set before the first row. If "
              "ANT is proposed again, this ruling is the precedent and the question is re-put, "
              "not assumed."),
    ),
    "DP-V15": dict(
        dp="DP-V15",
        question=("CBRS not carried to the scout list after its sale (the only formerly held "
                  "name left out on 2026-11-20); what follows for its cells, its S1 state and "
                  "DP-3's Q4 2026 Path-A review"),
        status=("RULED (Rob) - CBRS leaves the run. Its open outcome cells are entered UNGUARDED "
                "(enter_closes --allow-unguarded) through the +20d of its last cohort; its S1 "
                "state is pruned only after that (the DP-3C-bt rule); DP-3's Path-A review is "
                "CLOSED AS MOOT. SKIP_TICKERS keeps CBRS, inert while it is out of the run"),
        open=False, ruled_on=dt.date(2026, 11, 20), effective=dt.date(2026, 11, 23),
        doc="claude/Watchlist_W3_ANT_2026-11-20.md",
        bar=("none: a population ruling. The last cohort is the last run whose log shows CBRS; "
             "if that is 2026-11-20, its cells resolve +5d 11-30, +10d 12-07, +20d 12-21"),
        note=("Rob, 2026-11-20 18:22 CT, verbatim: 'CBRS thesis is broken and harvested.' CBRS "
              "was held from its 2026-05 IPO; it supplied the gate-cleared ledger's first "
              "episode (SELL 68, 2026-06-26). Its rows stand as recorded (DP-3C-bb). Recorded "
              "the same night: Schwab's positions read at 18:21 CT (portfolio_risk, step 7e) "
              "still listed CBRS and the other 15 formerly held names, so the run that first "
              "shows them unheld fixes the date, not this ruling."),
    ),
    # ADDED 2026-11-21: DP-V16 .. DP-V20. Rob, 2026-11-21 07:59 CT, verbatim: "For rulings
    # F-14, F-12, F-13, F-11, and the guards, I want you to apply the best-practice rulings
    # here. the valuation-model question ((a) 5-day calls vs (b) a long-horizon view) before
    # V0/V1 is drafted, I choose the books recommendation and teachings of a long-horizon view."
    "DP-V16": dict(
        dp="DP-V16",
        question=("F-14: the headline r (and 2e's spreads) read 'the latest observation dated "
                  "before the session', but FRED posts each day's value the next afternoon, so "
                  "the r depended on when value.bat ran and the ledger had up to one session of "
                  "look-ahead"),
        status=("RULED (DELEGATED, Claude, best practice: point in time) - (a) re-cut: the "
                "latest observation RELEASED before the session (dated X, released the first "
                "Fed business day after X; value_card.known_at_open), for the card, section 1, "
                "every DP-V2 ledger date, cost_of_equity's rRF and every spread. Section 1 reads "
                "yesterday's r from yesterday's snapshot, as recorded. The DP-V2 ledger is "
                "rebuilt once (a dated re-cut)"),
        open=False, ruled_on=dt.date(2026, 11, 21), effective=dt.date(2026, 11, 23),
        doc="claude/Phase4a_Rulings_Delegated_2026-11-21.md",
        bar=("rebuilt on 2026-11-21 from the device's own 11-20 inputs, before the rule went "
             "live: the same 7 flip rows (FTI, MSFT) stand, none enters or leaves; across the "
             "43 exhibit dates r moves -0.15 to +0.06 points (-0.07 to +0.01 on the 7 rows); "
             "no class on the 11-20 card changes"),
        note=("Why it is best practice: a backtest or a ledger may use only data that was "
              "published before the decision it scores (vintage, not observation date). FRED's "
              "fredgraph CSV carries no vintages, so the release day is computed: H.15 and the "
              "ICE BofA series both reached the 11-20 18:21 fetch only through 11-19. A Fed "
              "holiday on a trading day (Columbus Day, Veterans Day) holds the release a day. "
              "Conservative where a series posts sooner. Against convenience: the ledger and "
              "the card's r move."),
    ),
    "DP-V17": dict(
        dp="DP-V17",
        question=("F-12: panel 2f flagged 'a report inside the window: the IV carries it' for a "
                  "report BEFORE the open on the session itself (WMT 11-19 bmo)"),
        status=("RULED (DELEGATED, Claude, best practice: event timing against the capture) - "
                "fix: a report on D before the open or during the session is out before the "
                "capture (neither the IV nor the +5 window carries it); after the close on D, "
                "or any day after D, is ahead of both; after the +5 close or the expiry close is "
                "outside that window; no time given says so (value_card.report_timing)"),
        open=False, ruled_on=dt.date(2026, 11, 21), effective=dt.date(2026, 11, 23),
        doc="claude/Phase4a_Rulings_Delegated_2026-11-21.md",
        bar="value_card selftest: WMT's own 11-19 case reads 'out before the capture'",
        note=("Wording on panel 2f only: no number, class, gate or ledger reads the flag. "
              "Neutral."),
    ),
    "DP-V18": dict(
        dp="DP-V18",
        question=("F-13: panel 2f had no liquidity screen; KRE's 11-19 term hump (80.8% at the "
                  "11-27 weekly) looked like a stale or wide mark, and no quote was stored"),
        status=("RULED (DELEGATED, Claude, best practice: option-quote hygiene) - screen: at the "
                "ATM strike a side with no bid, no ask or a crossed quote, or (ask - bid) / mid "
                "> 0.50, is refused; both sides refused -> the next expiry, never an off-the-"
                "money strike; bid, ask and open interest stored; the count screened is printed; "
                "a fetch after 16:00 ET is marked CLOSING MARKS; SPY without quote fields is a "
                "FINDING"),
        open=False, ruled_on=dt.date(2026, 11, 21), effective=dt.date(2026, 11, 23),
        doc="claude/Phase4a_Rulings_Delegated_2026-11-21.md",
        bar=("implied_vol selftest: a KRE-like weekly (169%-of-mid call, no-bid put) falls to the "
             "next expiry; exactly 50% passes; every expiry refused -> no read with the reason"),
        note=("Why it is best practice: research on option data drops zero-bid quotes and very "
              "wide spreads before reading an implied vol, because the vendor's vol is "
              "computed from a mid that may not be a price anyone could trade at. The 0.50 line "
              "is the one put to Rob on 11-19; it is lenient on purpose (a weekly's spread is "
              "wide by nature) and catches the gross case. Against convenience: fewer reads. "
              "Run-time note kept: value.bat before 15:00 CT reads live marks."),
    ),
    "DP-V19": dict(
        dp="DP-V19",
        question=("F-11: the adverse-move roster reads trail5d, which ends at the prior close, so "
                  "a gap at the open on a held name is not in it (UNH -5.7% on 11-18)"),
        status=("RULED (DELEGATED, Claude, best practice: monitor at the latest price) - "
                "signal_scan prints, under the roster, an OPEN GAP line for HELD names (price at "
                "signal / prior close - 1) and says when the roster missed it. REPORT ONLY: the "
                "damper and every count read trail5d"),
        open=False, ruled_on=dt.date(2026, 11, 21), effective=dt.date(2026, 11, 23),
        doc="claude/Phase4a_Rulings_Delegated_2026-11-21.md",
        bar=("selftest on UNH's case (-5.70%); on the real logs it reproduces 11-18 UNH -5.71% "
             "and also shows CBRS -6.59% that day, both missed by the roster"),
        note=("Report-only so that no measured treatment moves mid-arm (the damper is part of "
              "the D generation). Against convenience: more lines on a down day."),
    ),
    "DP-V20": dict(
        dp="DP-V20",
        question=("the valuation model's horizon: should the value card guide (a) the 5-day calls "
                  "or (b) a long-horizon position view"),
        status=("RULED (Rob) - (b) the long-horizon view, the textbook's. V0 (a blind, "
                "pre-registered long-horizon prediction read at its horizon) and V1 (a "
                "long-horizon position view for Rob's decisions) are DRAFTED for his ruling; "
                "nothing is live. DP-V1 stands until V1 is ruled: nothing from the valuation "
                "layer reaches the prompt, a gate or the risk engine. DP-V2 runs to its own "
                "12-31 stop unchanged"),
        open=False, ruled_on=dt.date(2026, 11, 21), effective=dt.date(2026, 11, 21),
        doc="claude/V0V1_LongHorizonValuation_PreRegistration_DRAFT_2026-11-21.md",
        bar="none yet: V0's bars are fixed in its own ruling, before its first formation",
        note=("Rob, 2026-11-21 07:59 CT, verbatim: 'I choose the books recommendation and "
              "teachings of a long-horizon view.'"),
    ),
    # ADDED 2026-12-01: DP-V21 .. DP-V23 (Rob, 2026-11-21; transcribed late, owed since
    # 11-21), DP-V24 (F-21's R-a, Rob 2026-11-30) and DP-V25 (watchlist era W3).
    "DP-V21": dict(
        dp="DP-V21",
        question=("V1a-T, the long-horizon price target: its method (R7a), what V0 tests "
                  "(R7b), and the line below which no target prints (R7c)"),
        status=("RULED (Rob) - (R7a) a fixed fade: about 10 years of explicit forecast, the "
                "return on NEW capital fading in a straight line from today's 12-month ROIC "
                "to WACC by year 10, no vendor forecasts; (R7b) V0 tests upside to the "
                "target (R2 superseded); (R7c, delegated to Claude) a target prints only "
                "when its range spans at most 50% of the price and equity value stays "
                "positive across the range. DRAFT: nothing is live; DP-V1 stands"),
        open=False, ruled_on=dt.date(2026, 11, 21), effective=dt.date(2026, 11, 21),
        doc="claude/V0V1_LongHorizonValuation_PreRegistration_DRAFT_2026-11-21.md",
        bar=("none yet: V0's bars (R3, R4, R6, still open) are fixed in their own ruling "
             "before its first formation, 2026-12-31"),
        note=("Rob, 2026-11-21 08:45 CT, verbatim: '1. (a) a fixed fade rule: about 10 years "
              "of explicit forecast, with ROIC drifting down to WACC. It's transparent and "
              "uses no vendor forecasts. This is my recommendation. 2. upside to the target "
              "3. I authorize your recommendation here.' Existing capital keeps its return; "
              "only new capital fades (the standard continuing-value convention, set by "
              "Claude under the delegation). Rob may change any specific before 12-31."),
    ),
    "DP-V22": dict(
        dp="DP-V22",
        question=("V0's universe (R1): the watchlist's classed names only, or those plus a "
                  "fixed shadow universe valued by the same code"),
        status=("RULED (Rob) - (b) the S&P 100 as of 2026-11-21, FROZEN: 100 companies keyed "
                "by SEC CIK (v0_universe_2026-11-21.json, issue 2, SHA-256 374edce998401552...), "
                "valued with no model calls; no additions or replacements, so the 12-21 and "
                "later rebalances are ignored. V0-A and the HARM rule read the frozen list "
                "only; watchlist names outside it print as their own rows"),
        open=False, ruled_on=dt.date(2026, 11, 21), effective=dt.date(2026, 11, 21),
        doc="claude/V0_Universe_SP100_Frozen_2026-11-21.md",
        bar=("none: a population ruling, fixed before any formation exists. An off-cycle "
             "S&P 100 change found at build is a dated correction before the first "
             "formation, never after"),
        note=("Rob, 2026-11-21 09:09 CT, verbatim: 'Yes lets make R1 clean by adding the S&P "
              "100 means to compute targets for about 100 more names.' Confirmed 11:19 CT: "
              "'1. makes sense to separate them'. The list was applied and committed "
              "2026-11-30 (6bec6365)."),
    ),
    "DP-V23": dict(
        dp="DP-V23",
        question="R7d: does negative book equity block a price target",
        status=("RULED (Rob) - (b) no: a target needs a capital read (FCF branch: 12-month "
                "NOPAT and invested capital > 0; EQ branch: 12-month ROE on positive "
                "equity), not positive book equity. Negative book equity still blocks the "
                "ratio, the class and the stance, which are built on ROE"),
        open=False, ruled_on=dt.date(2026, 11, 21), effective=dt.date(2026, 11, 21),
        doc="claude/V0V1_LongHorizonValuation_PreRegistration_DRAFT_2026-11-21.md",
        bar="none: a method ruling",
        note=("Rob, 2026-11-21 11:19 CT, verbatim: '2. I like your recommendation that it "
              "comes from return on capital not equity.' On the 11-20 card PM (negative book "
              "equity, a capital read) gains a target; BRK.B, PAA, SPCX and CBRS (no capital "
              "read) still get none."),
    ),
    "DP-V24": dict(
        dp="DP-V24",
        question=("F-21 (R-a): the implied_return exhibits of 12 sessions (2026-10-12 .. "
                  "10-27) are lost (gone between the 11-05 and 11-06 cards; cause unknown), "
                  "so the DP-V2 rows that rest on them are UNSCORED. (a) restore originals "
                  "only, (b) leave them unscored, or (c) rebuild from inputs"),
        status=("RULED (Rob) - (c) rebuild from inputs: the twelve implied_return exhibits "
                "regenerated with the code of their day and each session's own inputs, each "
                "marked REBUILT-F21; a DP-V2 row resting on one prints 'regen' in every "
                "ledger, and the card counts them. band_price, value_anchor and signal_scan "
                "for those dates are NOT rebuilt (they would read later outcomes or today's "
                "code) and stay lost; nothing counts from them"),
        open=False, ruled_on=dt.date(2026, 11, 30), effective=dt.date(2026, 11, 30),
        doc="claude/Phase4a_MonitoringReview_2026-11-30.md",
        bar=("verification before apply: the rebuild reproduces all 10 surviving cards "
             "(10-14 .. 10-27) on every classed name; 10-13 matches the 10-14 card's change "
             "line; 10-12 has no witness"),
        note=("Rob, 2026-11-30 17:27 CT, verbatim: 'Rebuild them from inputs'. Claude had "
              "recommended (a) and listed (c) as rejected (a value for a date it did not "
              "capture, the 10-30 precedent). DIRECTION, toward convenience: the six regen "
              "rows (MSFT 10-20 .. 10-27, ADMIT -> REJECT) take DP-V2's live count from 9 to "
              "15 of 12, which meets its n condition; without them it is 9. Applied and "
              "committed 0ede5548."),
    ),
    "DP-V25": dict(
        dp="DP-V25",
        question=("watchlist era W3: the 2026-11-20 change (14 names to the scout list, BBWI "
                  "back, CBRS out under DP-V15, ANT not run under DP-V14) and its boundary"),
        status=("RULED (Rob) - era W3 from 2026-11-23 (WATCHLIST_ERA_W3), the first log that "
                "shows the change (F-18 resolved). Rows of the 15 names whose prompt class "
                "changed are not prompt-comparable across it; any cohort or within-ticker "
                "statistic quoted across it carries the DP-3C-ap composition split. No "
                "recorded row changes (DP-3C-bb)"),
        open=False, ruled_on=dt.date(2026, 12, 1), effective=dt.date(2026, 11, 23),
        doc="claude/Registry_W3_DPV21-25_2026-12-01.md",
        bar="none: an era boundary",
        note=("The operator's reasons are personal and live locally, in his words, in "
              "docs/analyst_notes_2026-11-07.md and logs/decision_journal.tsv (DP-3C-bi). The "
              "market context he cited on 2026-12-01, measured from the master's closes "
              "(price only): SPY -5.45% and QQQ -6.27% over the 5 sessions to the 2026-11-19 "
              "close, the last before the change; -8.56% and -10.51% to the 11-20 close; "
              "-3.02% and -4.68% for November. Reported at the time as the S&P 500's worst "
              "November since 2008. Risk-engine dispositions on the 15 names changed because "
              "the book changed, not the model; the gate-cleared ledger (CHECK 5) is "
              "unaffected."),
    ),
    "DP-V26": dict(
        dp="DP-V26",
        question=("DP-V2's single read: where the arm closes, which rows are read, how a hit "
                  "is scored and tested, what a result is called, and the mechanics (memo 6 "
                  "set the endpoints, arms, n bar, direction and horizon, but no test and no "
                  "numeric disposition bar)"),
        status=("READ TAKEN 2026-12-17 08:29 CT (DP-V39): NOT SUPPORTED - DP-V2 not activated; the arm "
                "is closed, not re-read, not extended (claude/DPV2_Read_2026-12-17.md). "
                "RULED (DELEGATED, Claude, best practice: a cleaner read) - the arm CLOSED at "
                "signal date 2026-11-27, the first session n held (15 flip rows, 3 tickers, 6 "
                "regen); 12-31 no longer applies. Primary: gate-cleared BUY, DEMANDING vs "
                "UNDEMANDING + NEUTRAL, +5d; estimate on rows, one-sided Fisher on "
                "de-overlapped windows at 0.05. SUPPORTED needs the direction, p <= 0.05, the "
                "sign without regen and with each arm's largest ticker out; else NOT SHOWN or "
                "NOT SUPPORTED. Read ONCE by dpv2_read.py (--counts, then --read on Rob's go, "
                "on or after the 2026-12-07 evening)"),
        open=False, ruled_on=dt.date(2026, 12, 2), effective=dt.date(2026, 12, 2),
        doc="claude/DP-V2_ReadDesign_DP-V26_2026-12-02.md",
        bar=("the read itself: SUPPORTED makes DP-V2 ELIGIBLE for an activation ruling, which "
             "is Rob's (nothing activates; memo 7's costs stand); NOT SHOWN or NOT SUPPORTED "
             "closes the arm, not re-read, not extended. No disposition if the population "
             "checks fail: the tool refuses"),
        note=("Rob, 2026-12-02 07:14 CT, verbatim: 'On the decision for the valuation test's "
              "read, I authorize you to decide on the best practice for producing a cleaner "
              "read.' Ruled about 07:30 CT, before the 09:30 run; no outcome was read. 07:42 CT, "
              "verbatim: '1. no I haven't yet. 2. no this is good.' (no prior look at the class "
              "x outcome cross; unamended). DIRECTION, against convenience twice: the close "
              "keeps the regen caveat and excludes PWR 12-01, the only second DEMANDING name. "
              "The asymmetric checks guard only a positive claim, so a null is likelier than "
              "under a symmetric design (flagged). Implementation readings I-1..I-6 fixed "
              "2026-12-04 in dpv2_read.py, before any outcome. Claude computes no class x "
              "outcome cross before Rob's go. Reversible by Rob before the read, never after."),
    ),
    "DP-V27": dict(
        dp="DP-V27",
        question=("F-26: the prompt's volume line ('Volume: X (10-day avg: Y)', "
                  "claude_signal.py) sets X, volume so far in the session about an hour after "
                  "the open, beside Y, a full-day average, and nothing tells the model so. Fix "
                  "it now, which is a Phase 4a prompt change, or defer"),
        status=("RULED (Rob) - note it and defer: the fix is 4b-7 in Phase 4b batch 1. Phase "
                "4a stays no-prompt-change. Until then a morning 'thin volume' flag is read as "
                "the artifact by default"),
        open=False, ruled_on=dt.date(2026, 12, 4), effective=dt.date(2026, 12, 4),
        doc="claude/F26_VolumeLine_DP-V27_2026-12-04.md",
        bar="none: a deferral; the fix is pre-registered as 4b-7",
        note=("Rob, 2026-12-04 09:17 CT, verbatim: 'I am most concerned about The prompt shows "
              "\"Volume: X (10-day avg: Y)\". X is volume so far today, about an hour in; Y is "
              "a full-day average. Nothing tells the model that.' 09:23 CT, verbatim: 'It seems "
              "like the best thing to do is to note it and be ready for the change in 4b'. No "
              "prompt, gate or recorded row changes."),
    ),
    "DP-V28": dict(
        dp="DP-V28",
        question=("F-27: 23/5 trading from Sun 2026-12-06 21:00 ET (20:00 CT). Overnight "
                  "prints (21:00-04:00 ET) belong to the NEXT trade date; whether Schwab's "
                  "daily candles date them by trade date or by calendar day is not known. "
                  "Exposed: the evening close entry (F-19's channel and names) and every "
                  "candle reader with no session-calendar check (H1, trail5d, WS1, beta, "
                  "fetch_daily_closes). Also: 4b-7's volume basis is unstated"),
        status=("RULED (Rob) - implement the recommendations: (1) a daily candle dated on a "
                "non-session day is dropped with a FINDING in get_price_history, "
                "fetch_daily_closes and beta_probe (trading_calendar.is_trading_day; output "
                "unchanged on ordinary data); (2) a close is SOURCED only 16:15-20:00 ET "
                "(15:15-19:00 CT) the same evening or from 04:00 ET (03:00 CT) the next day "
                "(repair_outcome_close.candle_close_ready; market_settled keeps its question); "
                "(3) candle_probe.py, read-only, answers dating, the extended-hours flag, "
                "official closes, the volume basis; (4) 4b-7's volume basis is pinned before "
                "any 4b row. Not an era boundary; Phase 4a stays no-prompt-change"),
        open=False, ruled_on=dt.date(2026, 12, 6), effective=dt.date(2026, 12, 6),
        doc="claude/F27_23-5Trading_DP-V28_2026-12-06.md",
        bar=("none for the guards (each is shown to reject its negative case in --selftest). "
             "F-19's standing choice (evening window vs next-morning entry) stays Rob's, "
             "decided from candle_probe's Q1/Q3 after 12-07; the morning entry is safe only "
             "if Schwab dates overnight prints by trade date"),
        note=("Rob, 2026-12-06 16:59 CT, verbatim: 'Let's implement your recommendations so "
              "we can be most prepared for the substantive change.' Ruled before the first "
              "23/5 session and before any 23/5 data was seen. Prompt bytes change only if a "
              "non-session candle appears, and then the guard keeps the pre-23/5 content. "
              "Ride-along fix, recorded: market_settled compares ET dates (23:00-24:00 CT "
              "had read today's session as NOT settled). DATED SELF-CORRECTION: Claude's "
              "12-06 reply called the next-morning entry 'the robust one'; that holds only "
              "under trade-date dating, which is [?] until candle_probe reads it."),
    ),
    "DP-V29": dict(
        dp="DP-V29",
        question=("Phase 4b section 0 and the generator: which model carries batch 1, how the "
                  "PR arms are treated at the boundary, and what must pass before the go-live"),
        status=("AMENDED 2026-12-28 by DP-V44: RR-1 restarts 2026-12-29 and the go-live target moves to "
                "2027-01-19. "
                "AMENDED 2026-12-27 by DP-V43: PR-2 truncates the session before the go-live as well. "
                "RULED (Rob: the model; DELEGATED, Claude, best practice: the rest) - batch 1 goes "
                "live on claude-opus-5-5 at ONE boundary with the P4B1 prompt; G-1 (PR-1/PR-3/PR-5 "
                "truncate the session before, DP-3C-bf; PR-6 segment 1 ends, DP-V9); a log-only "
                "dress rehearsal (shadow_4b.py: RA = Opus 5.5 on the live prompt, RB = Opus 5.5 on "
                "P4B1, on captured inputs) runs from 2026-12-09; the go-live needs RR-1 (>= 10 "
                "complete sessions, zero RB format errors) and the 4a exit review; target 2027-01-11"),
        open=False, ruled_on=dt.date(2026, 12, 8), effective=dt.date(2026, 12, 8),
        doc="claude/Phase4b_PreRegistration_v1_1_RULED_2026-12-08.md",
        bar=("RR-1 gates the go-live; RR-2..RR-5 (momentum, direction balance, concentration, "
             "cost) are reported at the go-live ruling, never tuned on (the P4B1 text is frozen by "
             "hash in claude_signal --selftest)"),
        note=("Rob, 2026-12-08 06:35 CT, verbatim: '1. I want to use a more advanced model than "
              "sonnet-4.6'. Delegated in the same message: 'Remedy, develop, and fix all the "
              "problems found using your best practices.' Model chosen: claude-opus-5-5 (retirement "
              "not before 2027-09-22, after SK-1's 2027-08-31 backstop; $4/$20 per MTok) over "
              "claude-fable-5-2 (2x the price; Fable/Mythos access was suspended 2026-06-12..07-01, a "
              "continuity risk for a pre-registered arm). G-1 follows: a reference prompt (G-2) would "
              "have to run on claude-sonnet-4-6, retirable from 2027-02-17, before PR-1/PR-3 read. "
              "Reversible by Rob before the go-live, never after."),
    ),
    "DP-V30": dict(
        dp="DP-V30",
        question=("What the launch certifies: the P4 acceptance gates only, or the gates plus one "
                  "pre-registered skill condition fixed before the first 4b row"),
        status=("RULED (Rob: gates + one skill condition; DELEGATED, Claude, best practice: its "
                "design) - Phase 4 closes when P4-1..P4-5 are met AND SK-1 reads POSITIVE. SK-1: "
                "directional episodes (BUY or SELL, conf >= 60, DP-3C-m coalescing, opening row) from "
                "PHASE_4B_FROM; edge = sign x (+5d return - the same day's equal-weight cohort mean); "
                "a ticker contributes at most floor(0.20 n) episodes to a look; >= 8 tickers; looks at "
                "n = 60 and 120, Pocock one-sided alpha 0.0294 each way; POSITIVE = p <= 0.0294 for "
                "mean > 0, sign share > 50%, every leave-one-ticker-out mean > 0; HARMFUL = p <= 0.0294 "
                "for mean < 0; else NOT SHOWN at L2; backstop 2027-08-31"),
        open=False, ruled_on=dt.date(2026, 12, 8), effective=dt.date(2026, 12, 8),
        doc="claude/Phase4b_PreRegistration_v1_1_RULED_2026-12-08.md",
        bar=("SK-1 POSITIVE is required for the launch. HARMFUL or NOT SHOWN: Phase 4 does not close "
             "as launched; Rob rules between iterating 4b (a new SK-2, pre-registered before its "
             "first row) and closing Phase 4 labelled 'process met, skill not shown'"),
        note=("Rob, 2026-12-08 06:35 CT, verbatim: '2. What launch certifies is the P4 gates can all "
              "be met and I'd like to add one pre-registered skill condition before the first 4b "
              "row.' Power [A], from the discovery-period sd of cohort-relative +5d excess on "
              "directional rows (3.57%): at a true edge of +1.0% about 0.60 at L1 and 0.88 at L2; at "
              "+0.75% about 0.39 and 0.65. Episode rate in 4a (outcome-free) 1.17 a session, so L1 "
              "about 2027-04-05 and L2 about 2027-06-16 from a 01-11 go-live. Code: p4b_arms.sk1_arm, "
              "counts only before a look. Reversible by Rob before the first 4b row, never after."),
    ),
    "DP-V31": dict(
        dp="DP-V31",
        question="F-19's standing choice: how a session's close is entered",
        status=("AMENDED 2026-12-18 by DP-V42: the stamp window now runs to 16:10:00.999 ET. "
                "RULED (Rob) - option (c), R-3: the close is entered from the quote's regular-session "
                "price (regular.regularMarketLastPrice) stamped on that session at its close "
                "(13:00-16:00:xx ET), only when the daily candle agrees within 0.0051; a disagreement "
                "HOLDS the cell for the next morning's settled candle (FINDING). A same-evening entry "
                "without a usable regular price is held; an older session uses the settled candle"),
        open=False, ruled_on=dt.date(2026, 12, 8), effective=dt.date(2026, 12, 8),
        doc="claude/Phase4_Status_Assessment_2026-12-08.md",
        bar="none: a sourcing rule (enter_closes --selftest, 10 R-3 cases incl. F-19's 12-03 NVDA)",
        note=("Rob, 2026-12-08 06:35 CT, verbatim: '4. I agree with your R-3 option.' Built in "
              "repair_outcome_close.dual_channel_close and schwab_client.get_regular_closes; applied to "
              "the device 12-08 before the evening chain. The DP-V28 window (16:15-20:00 ET, or from "
              "04:00 ET the next day) still applies first."),
    ),
    "DP-V32": dict(
        dp="DP-V32",
        question="4b-7's volume basis (R-2): F-26 s.6's 'regular session' basis cannot be built",
        status=("RULED (DELEGATED, Claude, best practice: one buildable basis) - every number is "
                "Schwab's CONSOLIDATED volume: today so far = quote totalVolume, labelled 'consolidated, "
                "including pre-market' with its ET time; the last completed session and the 10-session "
                "average = daily-candle volumes of completed NYSE sessions"),
        open=False, ruled_on=dt.date(2026, 12, 8), effective=dt.date(2026, 12, 8),
        doc="claude/F26_VolumeLine_DP-V27_2026-12-04.md",
        bar="none: a rendering rule (claude_signal --selftest)",
        note=("candle_probe 2026-12-07 [V]: on NVDA, QQQ, SPY, AAPL and MSFT the daily-candle volume "
              "equals quote totalVolume; Schwab's 1-minute history starts 07:00 ET and its "
              "regular-session minutes sum to 58-67% of it. Corrects Claude's own 12-06 amendment "
              "(F-26 s.6), dated."),
    ),
    "DP-V33": dict(
        dp="DP-V33",
        question=("Solutions to the 12-08 review's findings: momentum-following BUY confidence, "
                  "one-sided direction on held names, BUY concentration, and the batch-1 text"),
        status=("RULED (DELEGATED, Claude, best practice) - batch 1 = 4b-1 (rewritten: the H1 "
                "'account for that move NOW' paragraph is replaced by 'price moves are not forecasts'; "
                "BUY/SELL/HOLD defined against the S&P 500 over 1-4 weeks), 4b-2 (event line, point in "
                "time), 4b-3 (YoY at or above +300.0% renders 'n/m (small base)'), 4b-4, 4b-7 (DP-V32), "
                "4b-8 NEW (held names judged as if not held; the SELL-only tax clause removed). JSON "
                "schema unchanged. DP-4b-w keeps its bars and gains a +20d twin (report only). P4-4's "
                "rate test starts at the go-live on 4b-8. SK-1 and DP-4b-w never pool across a later "
                "prompt boundary, so 4b-5 (P4B2) waits for SK-1's final read unless Rob rules otherwise "
                "before it (bring it forward if the 4b-8 held-SELL rate misses P4-4's bar). "
                "Concentration: SK-1's 20% cap and RR-4; no universe change at the boundary"),
        open=False, ruled_on=dt.date(2026, 12, 8), effective=dt.date(2026, 12, 8),
        doc="claude/Phase4b_PreRegistration_v1_1_RULED_2026-12-08.md",
        bar="as in DP-V29/DP-V30; the P4B1 system prompt's SHA-256 (c5695ae2...) is frozen",
        note=("Root cause, outcome-free [V]: BUY confidence rose with the trailing move in every "
              "phase (rho +0.20 to +0.82); on the same names, scouts drew BUY on 19.6% of rows and "
              "held names on 7.0%, with held SELL 0.06%; NVDA was 76%/92%/42% of BUY rows in Phase "
              "2/3-B/3-C discovery but the top name is 17% in 4a (14 names). Also fixed 12-08: R-1 "
              "(Juneteenth before 2022), R-4 (claude_signal and log_tracker_crosscheck selftests; "
              "thinking-safe parsing), R-5 (decision_journal --thesis-add), R-7 (PR-6 betas found in "
              "exhibits\\archive). Reversible by Rob before the go-live, never after."),
    ),
    "DP-V34": dict(
        dp="DP-V34",
        question="Account scope: which brokerage accounts the experiment reads",
        status=("RULED (Rob) - the Roth IRA only, from the 2026-12-10 run "
                "(rulings.ACCOUNT_SCOPE_ROTH_FROM; schwab_client.ACTIVE_ACCOUNTS). The Individual "
                "account is no longer fetched: none of its positions, cash or per-account verdicts "
                "reach the run, the risk engine, input_capture or portfolio_risk. At the boundary: "
                "SND and SPY change prompt class (held -> scout; both stay on the scout list); TSLL "
                "leaves the run (its 12-09 cells go on the departing-names line: +5d 12-16, +10d "
                "12-23, +20d 2027-01-08); per-account verdicts and Executability read the Roth alone"),
        open=False, ruled_on=dt.date(2026, 12, 9), effective=dt.date(2026, 12, 10),
        doc="claude/Phase4b_PreRegistration_v1_1_RULED_2026-12-08.md",
        bar=("none moves. The PR arms continue with a composition split, as through W2 and W3. "
             "SK-1 and DP-4b-w are defined on all names, held and scout, and are unchanged. "
             "P4-4's window: RULED the same evening in DP-V35 (20 sessions gives about 60 held "
             "rows at 3 held names, below its own per-100 basis; it is read at the first 100 held "
             "rows from the go-live instead)"),
        note=("Rob, 2026-12-09 19:50 CT, verbatim: 'I think now is a good time for the experiment "
              "to only read the ROTH account, the individual should no longer be seen by the bot.' "
              "Context he gave at 19:42 CT: short-term trades in the Individual account, and "
              "memberships that will keep changing into January. Held set on 12-09 under the new "
              "scope: GLD, SCHD, SPYM (all ETFs). The run reads longQuantity only, so a short sale "
              "would show as held with 0 shares; that blind spot is moot while only the Roth is "
              "read (a short sale needs a margin account). Built 2026-12-09 by Claude: one list in "
              "schwab_client plus a guard for an unset Roth number, with selftests."),
    ),
    "DP-V35": dict(
        dp="DP-V35",
        question=("P4-4's rate window under DP-V34: when the held-name SELL rate is read, now that "
                  "the held set is the Roth's (3 names on 12-09)"),
        status=("RULED (Rob, on Claude's recommendation) - P4-4's rate is read at the FIRST 100 "
                "HELD ROWS from PHASE_4B_FROM, not after 20 sessions. Bar unchanged: >= 1 SELL or "
                "TRIM recommendation per 100 held rows (the 4b draft's 4b-5 bar). Held row = a row "
                "the run marks [HELD] under DP-V34's scope. It is a count of signal columns, not an "
                "outcome read, so no DP-3C-bb wait applies; DP-3C-s is then ruled on that evidence"),
        open=False, ruled_on=dt.date(2026, 12, 9), effective=dt.date(2026, 12, 9),
        doc="claude/Phase4b_PreRegistration_v1_1_RULED_2026-12-08.md",
        bar=(">= 1 per 100 held rows, read once at the 100th held row; fewer than 1: NOT MET, and "
             "4b-5 (the thesis SELL path) is the next step, with its own boundary"),
        note=("Rob, 2026-12-09 20:03 CT, verbatim: 'I agree with your recommendation.' The "
              "recommendation (19:5x CT): at 3 held names a 20-session window is about 60 held "
              "rows, short of the 100 the rate is defined on. At 3 held rows a session the 100th "
              "held row falls about 34 sessions after a 01-11 go-live, about 2027-03-01 [A]; a "
              "change in the Roth's holdings moves the date. Fixed before any 4b row exists."),
    ),
    "DP-V36": dict(
        dp="DP-V36",
        question=("F-28: Schwab's position field currentDayProfitLoss is wrong from 2026-12-07 "
                  "(the day's change minus each pre-12-07 position's whole cost basis); what the "
                  "held-name prompt's 'Day P&L' line carries"),
        status=("RULED (Rob) - the line carries quantity x the quote's netChange (last minus "
                "previous close), from one get_quotes() call at portfolio load, the moment "
                "marketValue comes from; if that call fails, main.py fills it from the ticker's own "
                "quote. Schwab's field is kept only as a cross-check that prints a FINDING. Same "
                "line, place and format: only the number's source changes, back to what the line "
                "meant through 12-04. The overview prints the same figure, n/a for an unquoted CD"),
        open=False, ruled_on=dt.date(2026, 12, 10), effective=dt.date(2026, 12, 11),
        doc="docs/note splices/splice_2026-12-10.md",
        bar="none: an input-defect fix (schwab_client --selftest, 7 checks on the 12-10 Roth as fixture)",
        note=("Rob, 2026-12-10 16:42 CT, verbatim: 'Yes stage and execute the four fixes, also, "
              "we might have another issue with this output'. Evidence: every [HELD] line 11-02..12-10 "
              "against the same log's quote; 277 of 277 right through 12-04, then every pre-12-07 lot "
              "cost-shifted to the cent (SCHD 12-10: -12.50 true, -627.13 field). Exposure, kept as "
              "logged and captured: 11 held rows, SCHD and SPYM 12-07..12-10 and SND 12-07..12-09. "
              "Nothing else reads the field (risk_engine, portfolio_risk, value_card, decision_journal). "
              "A share bought the same day differs by design (Schwab counts from the purchase price)."),
    ),
    "DP-V37": dict(
        dp="DP-V37",
        question=("RR-1 (4b pre-registration v1.1 section 5.2): do the rehearsal sessions missed on "
                  "2026-12-11, 12-14 and 12-15 count when replayed later from their captures "
                  "(shadow_4b.py --date <D>; capture_version 2)?"),
        status=("RULED (Rob, on Claude's recommendation) - yes: each is replayed from its own "
                "morning capture and counts toward RR-1, recorded with its replay date beside it. "
                "RR-1's text, bar (10 sessions, zero RB replies truncated, unparseable or out of "
                "schema) and restart rule are unchanged; the replay is the same computation the "
                "morning run makes (section 5.4: inputs identical by construction)"),
        open=False, ruled_on=dt.date(2026, 12, 16), effective=dt.date(2026, 12, 16),
        doc="claude/Phase4a_Rulings_CloseOut_2026-12-16.md",
        bar="unchanged: RR-1 as pre-registered",
        note=("Rob, 2026-12-16 15:58 CT, verbatim: '1. I authorize this recommendation'. Context: "
              "claude/Phase4a_CloseOut_FolderReview_2026-12-16.md section 7 (D-1). Effect: RR-1's "
              "earliest date stays 2026-12-22, and any single restart can still finish by 2027-01-08. "
              "RESULT (2026-12-18): the replays of 12-11 and 12-14 each produced one RB parse error; "
              "the 12-16 readout read RR-1 FAIL; the defect is fixed and the count restarted (DP-V41)."),
    ),
    "DP-V38": dict(
        dp="DP-V38",
        question="V0's first formation (V0/V1 pre-registration draft, 2026-11-21): 2026-12-31 or the slip date",
        status=("RULED (Rob) - the draft's own slip date: the first formation is 2027-01-29. R3, R4 "
                "and R6 are ruled after the Phase 4b go-live, not by 2026-12-18. No formation is "
                "backfilled. The build (v0_formation.py, value.bat step 7f, the 100-name shadow "
                "universe) waits for the freeze to end (DP-V40); if it is not ready for 01-29, a "
                "later month-end needs its own dated ruling"),
        open=False, ruled_on=dt.date(2026, 12, 16), effective=dt.date(2026, 12, 16),
        doc="claude/Phase4a_Rulings_CloseOut_2026-12-16.md",
        bar="unchanged: the draft's bars; nothing about V0 is read before its read dates",
        note=("Rob, 2026-12-16 15:58 CT, verbatim: '2. Let's use the slip date'. The draft: 'If any "
              "of it slips, the first formation is 2027-01-29. No formation is ever backfilled.'"),
    ),
    "DP-V39": dict(
        dp="DP-V39",
        question="DP-V2's one read (DP-V26; arm closed at 2026-11-27): take it now or park it",
        status=("RULED (Rob) - take it, with dpv2_read.py as built and committed 2026-12-04 "
                "(DP-V26 and I-1..I-6 fixed). Rob's 15:58 words are the go, CONDITIONAL on "
                "--counts matching the 12-04 smoke test exactly (spec and code hashes; gate 2 "
                "15 rows / 3 tickers / 6 regen / windows 6 and 5; DEMANDING 29 rows / 7 windows, "
                "NOT-DEMANDING 41 / 12, NO READ 30, UNSCORED 11). Any difference: no --read"),
        open=False, ruled_on=dt.date(2026, 12, 16), effective=dt.date(2026, 12, 17),
        doc="claude/Phase4a_Rulings_CloseOut_2026-12-16.md",
        bar="DP-V26 (e) unchanged; the result recorded in advance was NOT SHOWN or NOT SUPPORTED",
        note=("Rob, 2026-12-16 15:58 CT, verbatim: '3. Let's take the read'. Timing: after a "
              "morning enter_closes catch-up, so Check H is 0 (R-3 holds same-evening closes, F-30), "
              "with --counts and --read both before that day's 09:30 run. TAKEN 2026-12-17 08:29 CT: "
              "counts matched; gates 0-6 OK; NOT SUPPORTED (DEMANDING 14/29 = 48.3% vs NOT-DEMANDING "
              "19/41 = 46.3%); claude/DPV2_Read_2026-12-17.md."),
    ),
    "DP-V40": dict(
        dp="DP-V40",
        question="Scope for the rest of Phase 4a (2026-12-16 to the 4b go-live)",
        status=("RULED (Rob, on Claude's recommendation) - FREEZE: no new probe, panel, arm, "
                "value.bat step or course tool, and no V0 build, until the go-live ruling. "
                "Allowed: defect fixes (F-30 included); the 4b build B-1..B-3 and the rehearsal; "
                "reads already registered (DP-V2); 4a's own items (WS1 flag, P4-1 table, the "
                "shadow #1 / P4-5 decision, the journal and thesis rows); the record; the clean-up; "
                "the 4a exit review; the go-live ruling. Any other change needs a dated ruling "
                "that names it as an exception"),
        open=False, ruled_on=dt.date(2026, 12, 16), effective=dt.date(2026, 12, 16),
        doc="claude/Phase4a_Rulings_CloseOut_2026-12-16.md",
        bar="none: a scope ruling",
        note=("Rob, 2026-12-16 15:58 CT, verbatim: '4. I authorize this recommendation'. Why: 15 of "
              "4a's 30 rulings (DP-V7..V36) went to the valuation layer while 3 of 4a's 6 mandate "
              "items stayed open (claude/Phase4a_CloseOut_FolderReview_2026-12-16.md section 5)."),
    ),
    "DP-V41": dict(
        dp="DP-V41",
        question=("F-31: RR-1 FAILED in the 2026-12-16 readout on two RB replies rejected as 'JSON parse "
                  "error: Extra data' (SND 12-11 and RTX 12-14, both replays, stop_reason end_turn); the "
                  "same strict parse sits in claude_signal's P4B1 path, so in 4b such a reply would be a "
                  "HOLD at confidence 0"),
        status=("AMENDED 2026-12-28 by DP-V44: the one-object recovery could return an object the model "
                "closed early (F-33); that shape is now repaired or refused, and the count restarts 2026-12-29. "
                "RULED (Rob, on Claude's recommendation) - fix the defect and restart the count: "
                "(1) claude_signal.parse_reply_p4b1, used by the P4B1 variant and both rehearsal arms: the "
                "whole text as before; failing that, EXACTLY ONE top-level JSON object is accepted and a "
                "parse_note records the text outside it; two or more objects are an error (ambiguous), "
                "none the original error; the live variant's parse is unchanged; (2) the raw reply (first "
                "4,000 characters) is kept on any P4B1 parse or schema error; (3) rehearsal_report: a "
                "format error in any attempt stands, a call failure fixed by a re-run does not; (4) RR-1 "
                "restarts at the first session rehearsed under the fix, read with "
                "rehearsal_report.py --since <that date> (planned 2026-12-18)"),
        open=False, ruled_on=dt.date(2026, 12, 18), effective=dt.date(2026, 12, 18),
        doc="claude/F31_RR1_ParseFailure_2026-12-18.md",
        bar="unchanged: RR-1 as pre-registered (10 complete sessions, zero RB format errors), from the restart",
        note=("Rob, 2026-12-18 08:21 CT, verbatim: 'Yes, lets execute what needs to be done to get back on "
              "track'. Before the fix: 2 of 232 RB rows, so about a 5% chance of 10 clean sessions [A]. "
              "Designed after the two failures and fixed before any reply it touches; if they were "
              "two-object replies it does not help, and the kept raw reply will show it. Sessions "
              "12-09..12-17 stay as recorded (RR-2..RR-5 only). Never re-run shadow_4b for a date that "
              "already has a file. A defect fix under DP-V40; applied live under Rob's 12-08 go."),
    ),
    "DP-V42": dict(
        dp="DP-V42",
        question=("F-30 (D-9): R-3 holds about two thirds of the names each evening because Schwab "
                  "stamps their regular-session price 16:10:00.00x ET, outside DP-V31's 13:00-16:00:xx "
                  "window; is that stamp a close?"),
        status=("RULED (Rob, on Claude's recommendation) - option A: DP-V31's window runs from 13:00 to "
                "16:10:00.999 ET on the session (repair_outcome_close R3_STAMP_UNTIL = (16, 10, 1), "
                "compared to the second); the candle agreement within 0.0051 is unchanged and still "
                "HOLDS any disagreement; nothing else in R-3 or the DP-V28 window changes"),
        open=False, ruled_on=dt.date(2026, 12, 18), effective=dt.date(2026, 12, 18),
        doc="claude/Phase4a_MonitoringReview_2026-12-18.md",
        bar="none: a sourcing rule (enter_closes --selftest, R-3 cases 10 -> 14, 4 for DP-V42)",
        note=("Rob, 2026-12-18 16:58 CT, verbatim: 'Your recommendation makes the most sense for D-9'. "
              "Evidence (F-30): on 12-10, 23 of 33 names carried 16:10:00.00x stamps; the 5 probed "
              "(SPY, KO, JPM, XLV, SCHD) equalled the evening candle and the settled master cells, 13 of "
              "13 cells across 7 names, and AAPL's closes 12-10..12-15 equal outside price pages, 4 of "
              "4. On 12-18 the guard held AAPL (regular 337.76 at 16:00 vs candle 337.932) whatever the "
              "stamp. Options not taken: B (to the end of the evening window; beyond the evidence), C "
              "(as ruled). Ruled before Saturday's catch-up, which stays a confirming read: a 16:10 "
              "price that differs from its settled close reopens this. A defect fix under DP-V40; "
              "applied live under Rob's 12-08 go."),
    ),
    "DP-V43": dict(
        dp="DP-V43",
        question=("Close-out D-10: does PR-2 (IC(trail_skip, +20d) over HOLD rows) truncate at the "
                  "Phase 4b go-live with PR-1/PR-3/PR-5 (DP-3C-bf), or keep counting (DP-V29's G-1 list)?"),
        status=("RULED (Rob, on Claude's recommendation) - PR-2 truncates: its population ends the "
                "session before rulings.PHASE_4B_FROM; post-go-live rows are reported separately, never "
                "pooled; short of 125 dates at its read date it reads INSUFFICIENT (DP-3C-bf's bar). "
                "Amends DP-V29's G-1 list, which was delegated"),
        open=False, ruled_on=dt.date(2026, 12, 27), effective=dt.date(2026, 12, 27),
        doc="claude/B3_TruncationMechanics_2026-12-27.md",
        bar="DP-3C-bf's, unchanged: INSUFFICIENT if short of its dates; no statistic is read for it",
        note=("Rob, 2026-12-27 20:17 CT, verbatim: 'close PR-2', in reply to Claude's 'Do you want "
              "PR-2 to end at the go-live as well?'. The ground DP-V29 took for leaving PR-2 open (it "
              "reads no confidence; the 11-07 draft) was Claude's and has a hole: PR-2's population is "
              "the HOLD rows, which the generator chooses, and DP-V29 moves the generator to "
              "claude-opus-5-5 at the same boundary (DP-3C-bg truncates every open arm at a generator "
              "change; DP-3C-bf's text names PR-1..PR-3). Ruled before the go-live and while PR-2 is "
              "blind (counts only). Implemented by B-3 (discovery_scan.TRUNCATE_AT_4B), staged "
              "2026-12-27; the code and this entry go live together."),
    ),
    "DP-V44": dict(
        dp="DP-V44",
        question=("F-33 (D-11): RR-1 FAILED in the 2026-12-28 readout on two RB replies (UNH, NVDA) that "
                  "closed the JSON object after 'reasoning' and wrote the remaining fields after the brace; "
                  "DP-V41's one-object recovery returned the early object and the rehearsal's schema check "
                  "refused it (data_quality missing). The live P4B1 path has no schema check, so after the "
                  "go-live such a reply would have been used with its later fields silently dropped"),
        status=("RULED (Rob, on Claude's recommendation) - option A: (1) claude_signal.parse_reply_p4b1: "
                "when the one object is followed by text starting with ',', exactly one repair is tried, "
                "dropping that one stray '}'; accepted only as ONE object with no key given twice, every "
                "early field unchanged, and no further object or stray field after it; otherwise an error "
                "('truncated'), never the early object; (2) the live P4B1 path checks the same three fields "
                "as the rehearsal (signal, confidence, data_quality) and a failing reply is a HOLD at 0 with "
                "the raw reply kept; the live variant is unchanged; (3) RR-1 restarts at the first session "
                "rehearsed under the fix (rehearsal_report.RR1_RESTART 2026-12-29); (4) the go-live target "
                "moves from 2027-01-11 to 2027-01-19, the ruling from 2027-01-08 to 2027-01-15"),
        open=False, ruled_on=dt.date(2026, 12, 28), effective=dt.date(2026, 12, 28),
        doc="claude/F33_RR1_EarlyClose_2026-12-28.md",
        bar="unchanged: RR-1 as pre-registered (10 complete sessions, zero RB format errors), from the restart",
        note=("Rob, 2026-12-28 10:16 CT, verbatim: 'Yes, your recommendation makes sense', in reply to "
              "'Do you rule D-11 option A ...?'. Options not taken: B (JSON enforced at the API: a larger, "
              "untested change to the frozen 4b call), C (loosen RR-1's bar: moves a pre-registered bar "
              "after failing it), D (no change: RR-1 out of reach). Stated plainly: the repair makes the "
              "gate easier to pass and was designed after seeing the two failures, as DP-V41 was; it "
              "repairs syntax only and both repaired replies keep their signal and confidence. Rate before "
              "it: about 4 such replies in about 334 RB rows [A], so about a 2% chance of 10 clean sessions. "
              "F-31's 'Extra data' failures (SND 12-11, RTX 12-14) are probably the same shape; their raw "
              "replies were not kept, so that is [?]. Sessions 12-18, 12-22 and 12-28 stay as recorded "
              "(RR-2..RR-5 only). Never re-run shadow_4b for a date that already has a file. A defect fix "
              "under DP-V40; installed with B-3 on Rob's 12-27 and 12-28 go."),
    ),
}

def status_of(key):
    """Ruling status for one key, or None when the key is not registered."""
    r = RULINGS.get(key)
    return r["status"] if r else None


def is_open(key):
    """True when the question is still live. An UNREGISTERED key is treated as
    OPEN, deliberately: a tool must never be silenced by a missing entry."""
    r = RULINGS.get(key)
    return True if r is None else bool(r.get("open", True))


def banner(key, width=80):
    """One block a tool can print instead of re-litigating a settled question."""
    r = RULINGS.get(key)
    if not r:
        return ""
    out = [f"   RULED {r['dp']}: {r['status']}"]
    if r.get("ruled_on"):
        eff = r.get("effective")
        out.append(f"   ruled {r['ruled_on']}"
                   + (f", effective {eff}" if eff and eff != r["ruled_on"] else "")
                   + f" — {r['doc']}")
    if r.get("met_by"):
        out.append(f"   met by: {r['met_by']}")
    if r.get("note"):
        words, line = r["note"].split(), "  "
        for w in words:
            if len(line) + len(w) + 1 > width - 3:
                out.append("  " + line)
                line = "  "
            line += (" " if line.strip() else "") + w
        if line.strip():
            out.append("  " + line)
    return "\n".join(out)


# --------------------------------------------------------------------------- #
# READINGS LOG — so "N consecutive readings" is mechanical rather than recalled
# --------------------------------------------------------------------------- #

def read_protection(resolution_sessions, as_of):
    """DP-3C-bb (R1): may a one-time reading be RECORDED now?

    resolution_sessions: the sessions whose closes the reading rests on (the
        +h resolution date of every row it scores). as_of: the newest cohort
        date in the master.

    A close entered on the evening of session S has not been compared with
    any log: the log of the session after S carries it, and Check F compares
    it there. So a reading is recordable only when EVERY resolving close is
    strictly before the newest cohort. Returns (ok, last_session). Before
    that point a caller prints counts only - no rho, mean or verdict - so an
    evening run cannot show a value that the next morning then records.

    Never raises: an empty list is (False, None), i.e. nothing to read yet."""
    sess = [d for d in resolution_sessions if d is not None]
    if not sess or as_of is None:
        return False, None
    last = max(sess)
    return last < as_of, last


def _load(path=READINGS_PATH):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _load_for_write(path):
    """(data, readable). A missing file is ({}, True); a file that exists but
    cannot be read or parsed is ({}, False) and must not be overwritten."""
    if not os.path.exists(path):
        return {}, True
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return (d, True) if isinstance(d, dict) else ({}, False)
    except (OSError, ValueError):
        return {}, False


def record_reading(instrument, cohort_date, passed, detail=None,
                   path=READINGS_PATH):
    """Append one dated reading. Idempotent per (instrument, cohort_date), so
    re-running a session's tools does not inflate a streak — which would be a
    way of manufacturing consecutive passes by re-running, and is exactly the
    failure a streak counter must not have.

    Returns the stored list for this instrument, oldest first. Never raises:
    a failed write costs the streak, not the run.

    AMENDED 2026-11-06 (exit-tool review): the file is written ATOMICALLY (temp
    file, then os.replace), and an existing file that cannot be read is never
    overwritten - before, a corrupt or locked file was read as empty and the
    next write erased every other instrument's history. A one-time "@exit"
    reading that is already on record is never replaced."""
    data, readable = _load_for_write(path)
    if not readable:
        return data.get(instrument, [])
    if instrument.endswith("@exit") and data.get(instrument):
        return data[instrument]
    series = data.setdefault(instrument, [])
    key = str(cohort_date)
    detail = dict(detail or {})
    # PROVENANCE (added 2026-09-16): which tool wrote this reading, and when.
    # A backfilled entry already carries its own `source`; a live one is
    # stamped here so a reading is never an unattributed number.
    detail.setdefault("source", os.path.basename(sys.argv[0]) or "interactive")
    detail.setdefault("recorded_at", dt.datetime.now().isoformat(timespec="seconds"))
    for e in series:
        if e.get("date") == key and e.get("pass") == bool(passed):
            # Same verdict on a re-run: keep the FIRST provenance stamp, so a
            # re-run cannot rewrite when a reading was first taken.
            for k in ("source", "recorded_at"):
                if k in e.get("detail", {}):
                    detail[k] = e["detail"][k]
    entry = {"date": key, "pass": bool(passed), "detail": detail}
    for i, e in enumerate(series):
        if e.get("date") == key:
            series[i] = entry
            break
    else:
        series.append(entry)
    series.sort(key=lambda e: e.get("date", ""))
    import tempfile
    tmp = None
    try:
        folder = os.path.dirname(os.path.abspath(path))
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".readings_", suffix=".json", dir=folder)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        tmp = None
    except OSError:
        pass
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    return series


def readings(instrument, path=READINGS_PATH):
    return _load(path).get(instrument, [])


def consecutive_passes(instrument, path=READINGS_PATH):
    """Length of the current run of passing readings, counting back from the
    most recent. Counts READINGS, not sessions — a session with no reading
    neither extends nor breaks a streak, because absence of evidence is not a
    failed reading."""
    n = 0
    for e in reversed(readings(instrument, path)):
        if e.get("pass"):
            n += 1
        else:
            break
    return n


def streak_line(instrument, required, path=READINGS_PATH):
    """A one-line, quotable statement of the streak against its bar."""
    series = readings(instrument, path)
    if not series:
        return (f"   [streak] no prior readings recorded for {instrument} — "
                f"this is reading 1 of {required}")
    run = consecutive_passes(instrument, path)
    dates = [e["date"] for e in series[-required:]]
    marks = "".join("P" if e["pass"] else "." for e in series[-required:])
    return (f"   [streak] {run} consecutive passing reading(s) of {required} "
            f"required   [{marks}]  {', '.join(dates)}")


def standing_lines(width=100):
    """The closing-banner block for the daily runners (DP-3C-al).

    run_daily_review.bat and scan.bat used to hardcode their closing state
    ("H4 DEMOTED", "WMT 1 post-deploy episode") and went stale within days of
    each ruling. They now print this, which is read from the registry, so the
    banner cannot contradict a ruling that has been transcribed here."""
    out = []
    t1 = RULINGS.get("DP-T1")
    if t1:
        out.append(f"  {t1['dp']}: {t1['status']}")
    out.append(f"  Discovery cutoff: outcomes resolved on or before "
               f"{DISCOVERY_CUTOFF} are discovery; prospective reads use "
               f"signal dates after it.")
    opened = [(k, r) for k, r in RULINGS.items() if r.get("open", True)]
    ruled = [(k, r) for k, r in RULINGS.items()
             if not r.get("open", True) and k != "DP-T1"]
    out.append("  OPEN:")
    for k, r in opened:
        out.append(f"    {r['dp']:<10} {r['status']}"[:width])
    out.append("  RULED (most recent first):")
    for k, r in sorted(ruled, key=lambda kr: (kr[1].get("ruled_on") or dt.date.min),
                       reverse=True):
        out.append(f"    {r['dp']:<10} {r['status']}"[:width])
    return out


if __name__ == "__main__":
    if "--standing" in sys.argv:
        print("STANDING (from rulings.py — transcribed, never decided here)")
        print("\n".join(standing_lines()))
        sys.exit(0)
    print("RULINGS REGISTRY")
    print("=" * 78)
    for k, r in RULINGS.items():
        flag = "OPEN " if r.get("open", True) else "RULED"
        print(f"  [{flag}] {k:<16} {r['dp']:<12} {r['status']}")
    print()
    print(f"discovery cutoff: {DISCOVERY_CUTOFF}")
    print(f"readings log: {READINGS_PATH}")
    for inst, series in sorted(_load().items()):
        run = consecutive_passes(inst)
        print(f"  {inst:<24} {len(series)} reading(s), current streak {run}")

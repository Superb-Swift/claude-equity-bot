# =============================================================================
# main.py
# =============================================================================
# PURPOSE:
#   Entry point for the Claude Equity Bot.
#
#   MULTI-ACCOUNT MONITORING + SCOUTING + NEWS + SUGGESTIONS WORKFLOW:
#     1. Pull all active accounts from Schwab
#     2. Print portfolio overview per account + aggregate summary
#     3. Build deduplicated watchlist with consolidated position context
#     4. For each unique ticker: fetch quote + news, generate signal
#     5. Generate ticker suggestions based on portfolio + market context
#     6. Log everything for review
#
# ANALYST NOTE:
#   Held-ticker signals now use CONSOLIDATED position context across all
#   accounts — one Claude call per ticker instead of one per account.
#   This eliminates duplicate token spend when you hold the same ticker
#   in multiple accounts. The signal mentions both account positions
#   in its analysis.
#
# USAGE:
#   python main.py
#   python main.py --selftest     # offline: no broker, no model, no log file (B-1)
# =============================================================================

import os
import sys
import json
import logging
import time
from datetime import datetime
from dotenv import load_dotenv

from schwab_client import (
    get_quote,
    get_price_history,
    get_all_portfolios,
    get_position_detail,
    day_pnl_from_quote,      # ADDED 2026-12-10 (DP-V36)
    ACCOUNT_LABELS,
)
from claude_signal    import get_signal, print_signal
from risk_engine      import (evaluate_signal, evaluate_signal_per_account,
                              print_risk_report,
                              calculate_position_size, apply_conf_damping,
                              damp_confidence_value)
from news_client      import get_recent_headlines
from ticker_suggester import suggest_tickers, print_suggestions, log_suggestions
from signal_state     import load_signal_state, save_signal_state, update_signal_state
from context_providers import run_blend_scores, run_prompt_context
from blend_engine      import blend_confidence
import blend_providers  # noqa: F401 — registers the sector + regime blend providers

load_dotenv()

# B-1 (2026-12-19): `python main.py --selftest` must not open today's signals
# log (the parsers would read a selftest's lines as a run's), so the logging
# setup below checks this first.
_SELFTEST = __name__ == "__main__" and "--selftest" in sys.argv[1:]

# Phase 3-C: registering edgar_client is what puts the EDGAR section on the
# prompt-provider registry. Gated so that run_prompt_context() stays generic —
# a future WS3 commodity provider would register independently of this flag.
if os.environ.get("EQUITY_EDGAR", "0") == "1":
    import edgar_client  # noqa: F401 — registers the EDGAR prompt provider


# =============================================================================
# CONFIGURATION
# =============================================================================

PHASE = "3-C"   # advisory-only development (WS2 live); set to 2 to replay the Phase 2 handler
# CHANGE-ORDER STEP 7 + 7b, 2026-08-11 — BOUND TOGETHER, DO NOT SPLIT.
#   D-8: this constant and the dispatch tuple below are independent, and
#   moving PHASE without extending the tuple sends EVERY ticker to the
#   else-branch log.error at the dispatch. The run then emits ZERO
#   "Signal JSON:" lines while STILL having spent all 24 API calls
#   (get_signal is called before the dispatch) and STILL advancing
#   signal_state.json (the S1 write sits outside the dispatch). The
#   parser audit cannot see it because it never executes main.py.
#   phase_dispatch_audit.py now gates exactly this pairing.

# A/B testing (H2 — direction asymmetry). When AB_TEST is True, every ticker is
# scored under each prompt variant on identical inputs and logged separately, so
# h2_direction_asymmetry.py can compare the arms. PROMPT_VARIANT is the single
# arm used when AB_TEST is off. Prefer toggling via run_ab_test.bat (which sets
# EQUITY_AB_TEST=1) over editing source, so the daily run never accidentally A/Bs.
AB_TEST = os.environ.get("EQUITY_AB_TEST", "0") == "1"
AB_VARIANTS = ("A", "B")
# ANALYST NOTE (2026-07-06, WS2): "A-S1D1" is a generator-ERA stamp, not an
#   A/B arm — the single live arm continues. S1 = prior-signal state input;
#   D1 = the confidence-damping rule (risk_engine.apply_conf_damping). Never
#   set this to bare "B": build_system_prompt() and the tracker parser both
#   treat exact "B" as the retired H2 experimental arm.
# ANALYST NOTE (2026-07-10, WS1): "-B1" adds the shadow-parallel triple
#   blend (C2 sector + C3 regime). Still ONE live arm, not an A/B. The
#   base signal remains the official advisory output; the blend is logged
#   (confidence_blend) and measured for G2 but does not drive the gate.
# ANALYST NOTE (2026-08-02, Phase 3-C / EW1): "-E1" adds the EDGAR SEC filing
#   prompt section. Still ONE live arm, not an A/B (DP-2 default; DP-2 is not
#   yet ruled — rule it at the kickoff review before EQUITY_EDGAR is set).
#
#   THE FLAG AND THE ERA STAMP MOVE TOGETHER, DELIBERATELY. E4 stratifies
#   pre/post-EDGAR cohorts on the era stamp. If EDGAR could go live while the
#   stamp still read "A-S1D1-B1", treated rows would be filed as control rows
#   and the endpoint would be silently poisoned with no way to recover the
#   split after the fact. Deriving one from the other makes that
#   unrepresentable rather than merely discouraged.
#
#   DEFAULT OFF. EW2 order is non-negotiable: pre-deploy parser audit -> PM
#   diagnostic smoke -> go-live next AM. Set EQUITY_EDGAR=1 at go-live only.
EDGAR_ENABLED = os.environ.get("EQUITY_EDGAR", "0") == "1"

# ERA BUMP 2026-08-26, ruled by the operator. The H1 trailing window was
# shifted one session forward and ended on a live intraday print; see
# H1_Window_OffByOne_Defect_2026-08-26.md. risk_engine.compute_trail_pct()
# reads that series and feeds THETA damping, so the D generation is what
# changes. S1, B1 and E1 are untouched and keep their numbers deliberately:
# the stamp should say WHICH channel moved, not merely that something did.
#
# DO NOT POOL ACROSS THIS LINE. H1 trailing moves before and after are
# different measurements, so any lag, damping or episode series spanning it
# is measuring two things. Same discipline as DP-3C-o.
PROMPT_VARIANT = "A-S1D2-B1-E1" if EDGAR_ENABLED else "A-S1D2-B1"

# B-1 (Phase 4b pre-registration v1.1 section 4; built 2026-12-19, applied on
# Rob's go). THE GO-LIVE AND THE STAMP MOVE TOGETHER, for the same reason as
# EDGAR's flag and stamp above: PROMPT_VARIANT is DERIVED from
# rulings.PHASE_4B_FROM and is never set by hand.
#   * While PHASE_4B_FROM is None (dark) it is the era stamp above, byte for
#     byte, and get_signal is called exactly as before B-1.
#   * From the ruled session it is "P4B1": get_signal then uses
#     GENERATORS["P4B1"] (claude-opus-5-5) and the frozen P4B1 system prompt,
#     and process_ticker passes the three P4B1-only inputs (4b-7's volume
#     history, 4b-2's event, line 1's as-of clock). They come from the SAME
#     functions as the rehearsal's RB arm (shadow_4b.volume_history,
#     calendar_event, as_of_et), so the live P4B1 prompt is the rehearsed
#     prompt byte for byte (--selftest; and its captured-day check, which
#     compares each v3 capture with the same day's RB row).
# The line above stays word for word: edgar_parser_audit reads the era label
# from it as text.
P4B1 = "P4B1"
PRE_4B_VARIANT = PROMPT_VARIANT


def live_variant(on_date, phase_4b_from, pre_4b=PRE_4B_VARIANT):
    """The variant main.py sends on `on_date`: "P4B1" from rulings.PHASE_4B_FROM
    (inclusive), the pre-4b era stamp before it or while it is None."""
    if phase_4b_from is not None and on_date >= phase_4b_from:
        return P4B1
    return pre_4b


from rulings import PHASE_4B_FROM                                    # noqa: E402
PROMPT_VARIANT = live_variant(datetime.now().date(), PHASE_4B_FROM)

WATCHLIST_SCOUT = [
    "GM",
    "UNH",
    "XLV",
    "O",
    "SPY",
    "QQQ",
    "VTI",
    "IWM",
    "VOE",
    "USO",
    "KRE",
    "VXUS",
    "SPCX",
    "WMT",
    "BRK.B",
    "NVDA",
    "DOW",
    "NKE",
    "FTI",
    "JPM",
    "MSFT",
    "PM",
    "PWR",
    "AAPL",
    "BBWI",
    "PAA",
    "SND",
    "RTX",
    "MCD",
    "KO",
    #  Cleaned up watchlist on 2026-10-22 with the aim to remove broken thesis tickers and to add new thesis sector gaps and flavorful ETFs
    #
    # WATCHLIST ERA W2 FROM 2026-11-09 (DP-3C-bk, deferred whole to the Phase 3-C exit and
    # applied there by DP-3C-bt; rulings.WATCHLIST_ERA_W2). The prompt template is unchanged
    # and PROMPT_VARIANT does not move: this is a POPULATION change, recorded by date. Any
    # cohort statistic quoted across 2026-11-09 carries a composition split (DP-3C-ap).
    #   ADDED to the scout list 2026-11-09: UNH, VHT, XLV, O, IWM, VOE, KRE, VXUS
    #     (sector_map pre-mapped 2026-10-22).
    #   REMOVED from the scout list 2026-11-09: SNOW, GLD, NTR, CORN, BBWI, TWST, EFA.
    #   A held name stays in the run whatever this list says (the build below dedupes
    #   sorted(all_held) + WATCHLIST_SCOUT); held/scout transitions are recorded in the
    #   local decision journal, not here (DP-3C-bi).
    #   Departing names' open outcome cells are entered UNGUARDED through 2026-12-07 and
    #   their S1 state is pruned only after that (DP-3C-bt).
    #   ADDED to the scout list 2026-11-10: SPCX (Rob, 2026-11-10 09:17 CT). Exited from the
    #     Individual account after the 2026-11-09 morning run to take profit and cut risk
    #     while volatile; thesis intact; kept in the run to watch for re-entry. A HELD ->
    #     SCOUT transition: the run stays at the same 30 names, so cohort membership is
    #     unchanged and no outcome cell goes UNGUARDED. Recorded in the decision journal.
    #   ADDED to the scout list 2026-11-12: WMT (Rob, 2026-11-12 19:07 CT: "I exited WMT in the
    #     roth and individual account so it needs to be added to the watchlist"). Sold from both
    #     accounts after the 2026-11-12 morning run (HOLD 58). Another HELD -> SCOUT transition:
    #     the run stays at 30 names. WMT is also a G1 / WS2 tracer (h1_lag_trace_WMT), so keeping
    #     it in the run keeps that series unbroken. The reason goes in the decision journal.
    #   ADDED to the scout list 2026-11-16: BRK.B (Rob). A NEW name, so this is a population
    #     change: on its first written session the scan reads membership CHANGED 30 -> 31
    #     (added BRK.B) with an S1 cold start, both expected. First entered as "BRK/B" at
    #     09:23 CT; that run's quote request became /marketdata/v1/BRK/B/quotes, returned 404,
    #     and the row was dropped (ROW DROPPED, a run fault, not a watchlist change). The repo
    #     spells class shares with a dot, which every log parser reads; schwab_client
    #     translates to Schwab's "BRK/B" (CLASS-SHARE SYMBOLS, 2026-11-16).
    #   ADDED to the scout list 2026-11-20 (Rob, 12:00 CT): "Things are getting very volatile
    #     and I sold everything except for SCHD and fixed income of course." Sold after the
    #     2026-11-20 morning run. Added so coverage continues: NVDA, DOW, NKE, FTI, JPM, MSFT,
    #     PM, PWR, AAPL, PAA, SND, RTX (UNH and BRK.B were already scouts). HELD -> SCOUT for
    #     14 names at once: from their first run as scouts their rows carry the scout prompt
    #     and are NOT prompt-comparable to earlier rows (the CORN caveat below). The boundary
    #     date is the first run whose log shows them unheld (expected 2026-11-23).
    #   RE-ADDED to the scout list 2026-11-20: BBWI (Rob). Held until the 2026-11-17 run, out
    #     of the run 2026-11-18..11-20, back as a scout from the next run. Its S1 state was never
    #     pruned, so its first row back carries priors dated 2026-11-13..11-17. Its departing
    #     cells were entered UNGUARDED on 11-18..11-20 and are guarded again once it runs.
    #   NOT CARRIED: CBRS (Rob, 2026-11-20 18:22 CT: "CBRS thesis is broken and harvested").
    #     Leaves the run at the first run whose log shows it unheld (expected 2026-11-23): a
    #     population change (membership CHANGED, -CBRS +BBWI). Its open cells are entered
    #     UNGUARDED through the +20d of its last cohort (2026-12-21 if that is 2026-11-20)
    #     and its S1 state is pruned only after that. DP-3's Path-A review (edgar_client
    #     SKIP_TICKERS) is moot (rulings DP-V15).
    #   ANT (Anthropic, PBC) was added and removed on 2026-11-20 before any run: not run
    #     (rulings DP-V14; the bot's signal model is Anthropic's).
    #   ADDED to the scout list 2026-12-02: MCD, KO (Rob, 2026-12-02 09:04 CT: "I want to start
    #     scouting MCD and KO"). NEW names, so a population change: on their first run the scan
    #     reads membership CHANGED 31 -> 33 (added KO, MCD) with an S1 cold start, both expected.
    #     Not an era boundary (the TWST, EFA and BRK.B precedent); a cohort statistic quoted
    #     across the first run date carries a composition split (DP-3C-ap). sector_map maps
    #     MCD -> XLY and KO -> XLP from the first run. Both went ex-dividend 2026-12-01, before
    #     their first row. Not in DP-V2's read (its arm closed 2026-11-27, DP-V26).
    #   REMOVED from the scout list 2026-12-02: VHT (Rob, 2026-12-02 14:10 CT: "It seems like VHT
    #     should be cut"). It duplicates XLV: 87% overlap by weight, and since 2026-11-09 the bot
    #     gave the two the same signal on 13 of 14 sessions with confidence correlated 0.86.
    #     XLV stays: it is the SPDR sector fund sector_map already uses as UNH's backbone. A
    #     population change: the first run without it reads membership CHANGED 33 -> 32 (-VHT);
    #     DP-3C-ap composition split. Its last row is 2026-12-02. Its open cells are entered
    #     UNGUARDED through 2026-12-31 (the +20d of that row) and its S1 state is pruned only
    #     after that (the DP-3C-bt rule).
    #
    # ---- HISTORY, ERA W1 (kept: this block is the watchlist's only written record) ----
    # CORN — added 2026-08-14 to PREVENT AN E4 SUPPLY SHORTFALL.
    # GM   — added 2026-08-18 to PREVENT AN E4 SUPPLY SHORTFALL.
    # NTR  — added 2026-08-25 to PREVENT AN E4 SUPPLY SHORTFALL.
    # USO  — added 2026-08-25 to PREVENT AN E4 SUPPLY SHORTFALL.
    # BBWI — added 2026-09-09, one-off candidate, outside the E4 population.
    # TWST — added 2026-09-21 Barchart's chart of the day callout
    # EFA  - added 2026-09-30 suggested by the equity bot.
    #   Why: Headlines highlight international ETFs beating the S&P 500 by 20%+
    #   in 2026, signaling a sustained rotation into non-US developed markets;
    #   EFA provides broad, liquid exposure to Europe, Australasia, and the Far East with $60B+ in AUM.
    #   Related to: Headlines: International ETFs outperforming S&P 500 in 2026
    # USO  — LEFT THE HELD SET between the 2026-09-22 and 2026-09-23 runs
    #        (held 17 -> 16) and stays in the cohort through this entry, so the
    #        cohort did not change. RECORDED CONSEQUENCE (the CORN caveat
    #        below): USO's prompt changed class that day, held -> scout, so its
    #        rows from 2026-09-23 are NOT prompt-comparable to earlier rows.
    #        Recorded 2026-09-25.
    #
    # ANALYST NOTE:
    #   CORN left the held set on 2026-08-14 and would
    #   otherwise have dropped out of the run entirely. It is a T-A covered
    #   name inside E4's denominator, which was FROZEN at its 2026-08-13
    #   membership by the ruling of 2026-08-14. Losing its rows would take
    #   practical coverage from 15/24 = 62.5% to 14/24 = 58.3% while the
    #   pre-registered denominator stayed at 62.5%. Scouting preserves supply
    #   without touching the frozen population.
    #
    #   THIS IS IDEMPOTENT AND SAFE EITHER WAY. The watchlist build below
    #   dedupes `sorted(all_held) + WATCHLIST_SCOUT`, so if any CORN position
    #   remains at Schwab the name is still classified [HELD] and this entry is
    #   discarded; only a genuinely unheld CORN becomes [SCOUT].
    #
    #   RECORDED CONSEQUENCE — THIS CHANGES CORN'S PROMPT, and it is written
    #   down rather than discovered later. Held names receive cost basis, share
    #   count, account and open-P&L context; scouts receive "scouting only — no
    #   current position held." CORN's rows from 2026-08-17 forward are
    #   therefore NOT prompt-comparable to its rows before that date. Any
    #   within-ticker CORN read — E4-2 §3.2 in particular — must segment on
    #   2026-08-17 or state explicitly that it pools two prompt regimes. The
    #   same caveat will apply to any future held -> scout transition.
]

MONITOR_HOLDINGS = True
QUOTE_RETRY_WAIT_S = 3      # DP-3C-at: one retry on an empty quote, then skip
ENABLE_SUGGESTIONS = False  # Set False to skip the daily suggester call
# DISABLED 2026-12-02 (Rob, 14:10 CT). The suggester cost about $0.019 a session, and its
# portfolio summary misdescribed the holdings on 2026-12-01 and 12-02: SPYM called "leveraged"
# and "2x", "zero technology exposure", and no fixed income (it cannot see fixed income) -- F-24.
# It ran after every signal (STEP 5) and never fed a prompt, the watchlist or any instrument,
# so turning it off changes no row and no era. ticker_suggester.py is unchanged; set True to
# restore. logs\suggestions_history.txt stays as the record of what it said.

NEWS_DAYS_BACK = 7
NEWS_LIMIT     = 5

# --- Logging Setup ---
LOG_DIR = "logs"

if _SELFTEST:
    # No file handler and no logs folder: a selftest is not a run (B-1).
    log_filename = None
    logging.basicConfig(level=logging.WARNING,
                        format="%(asctime)s | %(levelname)s | %(message)s",
                        handlers=[logging.StreamHandler()])
else:
    os.makedirs(LOG_DIR, exist_ok=True)

    log_filename = os.path.join(
        LOG_DIR,
        f"signals_{datetime.now().strftime('%Y-%m-%d')}.log"
    )

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        handlers=[
            logging.FileHandler(log_filename, encoding="utf-8"),
            logging.StreamHandler()
        ]
    )

log = logging.getLogger(__name__)


# --- Input capture (gap #5 / R6, added 2026-10-22; DP-3C-bg, DP-3C-bh) ---
# What the model was shown is only partly in the log: headline TEXT goes into
# the prompt but only its count is logged, so a figure in a rationale cannot
# be traced (TWST's "1-year move" on 2026-09-22..25) and a forced generator
# change could not be replayed on identical inputs. This writes one JSON line
# per ticker to logs/inputs_<date>.jsonl, BESIDE the log: the log line and the
# prompt are untouched, so no parser changes and nothing the model sees moves
# (not a DP-3C-ai change). Holdings are never written; logs/ is git-ignored.
# FAIL-OPEN: any error here is a warning and the run carries on.
#
# AMENDED 2026-11-03 (change D, approved by Rob 2026-11-03; SPCX risk-flag
# review s.4/s.5): the record now ALSO carries the quote line and the position
# block exactly as the prompt renders them, the raw quote, and a fingerprint of
# the whole user prompt (input_capture.py, capture_version 2). This SUPERSEDES
# "Holdings are never written" above: the rendered position block (account
# labels only, never account numbers) now reaches logs/inputs_<date>.jsonl,
# which stays git-ignored. Still not a DP-3C-ai change: the section is built
# from the same objects BEFORE get_signal, read-only, and its own try/except
# leaves the version-1 record and the run untouched if it fails.
INPUTS_PATH = os.path.join(LOG_DIR, f"inputs_{datetime.now().strftime('%Y-%m-%d')}.jsonl")
_inputs_warned = False


def capture_inputs(ticker: str, headlines, price_history, prior_signals,
                   extra_context, quote, position=None, clock=None, p4b1=None,
                   prompt_variant=None) -> None:
    # AMENDED 2026-12-19 (B-1/B-2): input_capture version 3. `clock` is the one
    # datetime the ticker's P4B1 as-of time is built from, so the record's
    # "time" and the prompt's line 1 cannot disagree; `p4b1` and
    # `prompt_variant` add version 3's fields. All three are optional: called
    # without them it writes what it wrote before (with capture_version 3).
    global _inputs_warned
    try:
        import hashlib
        ctx = extra_context or ""
        clock = clock or datetime.now()
        rec = {
            "date": clock.strftime("%Y-%m-%d"),
            "time": clock.strftime("%H:%M:%S"),
            "ticker": ticker,
            "headlines": headlines or [],
            "price_history": price_history or [],
            "prior_signals": prior_signals or [],
            "last_price": (quote or {}).get("lastPrice"),
            "extra_context_chars": len(ctx),
            "extra_context_sha256": hashlib.sha256(ctx.encode("utf-8")).hexdigest() if ctx else None,
            "extra_context": ctx,
        }
        # Change D (2026-11-03): quote line + position block as rendered.
        # Own try: a failure here costs only these fields, never the record.
        try:
            from input_capture import prompt_sections
            rec.update(prompt_sections(quote, position, headlines, price_history,
                                       prior_signals, extra_context, p4b1=p4b1,
                                       prompt_variant=prompt_variant))
        except Exception as e2:             # noqa: BLE001 - fail-open by design
            rec["prompt_sections_error"] = f"{type(e2).__name__}: {e2}"
        with open(INPUTS_PATH, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
    except Exception as e:                      # noqa: BLE001 - fail-open by design
        if not _inputs_warned:
            log.warning(f"input capture skipped ({e}); the run is unaffected.")
            _inputs_warned = True


# --- Phase 4b batch 1 inputs (B-1, 2026-12-19) ---
def p4b1_inputs(ticker: str, clock, sh=None) -> dict:
    """The three P4B1-only prompt inputs for `ticker` on clock's date, built
    by the rehearsal's own functions (shadow_4b), so live and rehearsal cannot
    drift: as_of_et (line 1's clock, CT + 1 h), volume_history (4b-7,
    completed sessions before the date) and event / calendar_file_date (4b-2,
    the newest earnings calendar dated before the session). Built on EVERY run,
    dark too, so input_capture v3 records them; while dark they reach no
    prompt. FAIL-OPEN: a failed input keeps its 'unavailable' form (the
    rehearsal's own fallbacks) and is listed in "errors"."""
    if sh is None:
        import shadow_4b as sh
    d = clock.date()
    out = {"as_of_et": sh.as_of_et({"time": clock.strftime("%H:%M:%S")}),
           "volume_history": [], "event": None, "calendar_file_date": None, "errors": []}
    try:
        out["volume_history"] = sh.volume_history(ticker, d)
    except Exception as e:                      # noqa: BLE001 - fail-open by design
        out["errors"].append(f"volume history: {type(e).__name__}: {e}")
    try:
        ev, cal = sh.calendar_event(ticker, d)
        out["event"] = ev
        out["calendar_file_date"] = cal.isoformat() if cal else None
    except Exception as e:                      # noqa: BLE001 - fail-open by design
        out["errors"].append(f"event calendar: {type(e).__name__}: {e}")
    return out


def p4b1_kwargs(variant, p4: dict) -> dict:
    """The extra get_signal arguments for `variant`: the three P4B1 inputs under
    "P4B1", nothing otherwise (so a dark run calls get_signal exactly as before)."""
    if str(variant).upper() != P4B1:
        return {}
    p4 = p4 or {}
    return {"volume_history": p4.get("volume_history") or [], "event": p4.get("event"),
            "as_of_et": p4.get("as_of_et")}


def calendar_status(on_date, roots=None):
    """4b-2's freshness (B-1; folder review 2026-12-16, A-2). The P4B1 event line
    reads the newest earnings_calendar_<D'>.json dated BEFORE the session
    (shadow_4b.calendar_event's rule), written by value.bat step 6. From the
    go-live a missed value.bat therefore degrades the live prompt, so the run
    says so. Returns (status, D' or None, prior session): FRESH when D' is the
    prior session, STALE when older, MISSING when there is none."""
    import glob
    import datetime as _dt
    import trading_calendar as _TC
    here = os.path.dirname(os.path.abspath(__file__))
    roots = roots or [here, os.path.join(here, "exhibits", "archive")]
    best = None
    for r in roots:
        for p in glob.glob(os.path.join(r, "earnings_calendar_*.json")):
            ds = os.path.basename(p)[len("earnings_calendar_"):-len(".json")]
            try:
                fd = _dt.date.fromisoformat(ds)
            except ValueError:
                continue
            if fd < on_date and (best is None or fd > best):
                best = fd
    prev = _TC.prior_session(on_date)
    if best is None:
        return "MISSING", None, prev
    return ("FRESH" if best >= prev else "STALE"), best, prev


def report_p4b1_state(on_date, variant=None, roots=None) -> str:
    """One run-level line: the variant, and the 4b-2 calendar's freshness.
    WARNING when P4B1 is live and the calendar is not fresh; INFO otherwise."""
    variant = variant or PROMPT_VARIANT
    live = str(variant).upper() == P4B1
    status, cal, prev = calendar_status(on_date, roots)
    head = (f"Prompt variant {variant} (Phase 4b batch 1 LIVE from {PHASE_4B_FROM})" if live else
            f"Prompt variant {variant} (Phase 4b dark: rulings.PHASE_4B_FROM is {PHASE_4B_FROM})")
    if live and status != "FRESH":
        msg = (f"{head}. P4B1 EVENT CALENDAR {status}: every name's event line reads "
               f"earnings_calendar {cal or '(none)'}, not the prior session's ({prev}). "
               f"value.bat (step 6) did not run for {prev}; run the evening chain tonight.")
        log.warning(msg)
    else:
        msg = (f"{head}. 4b-2 event calendar {status}: the newest earnings_calendar dated "
               f"before today is {cal or 'none'}, the prior session is {prev}"
               + ("" if live else " (read by the rehearsal's RB arm)"))
        log.info(msg)
    if live and not EDGAR_ENABLED:
        log.warning("P4B1 is live but EQUITY_EDGAR is not 1: the SEC block the rehearsal "
                    "carried is missing from every prompt. Set EQUITY_EDGAR=1.")
    return msg


# =============================================================================
# PORTFOLIO DISPLAY
# =============================================================================

def print_portfolio_overview(portfolio: dict) -> None:
    """Print a clean overview of a single account's portfolio."""
    label     = portfolio.get("account_label", "Account")
    positions = portfolio.get("positions", [])

    print("\n" + "="*72)
    print(f"  PORTFOLIO OVERVIEW — {label}")
    print("="*72)
    print(f"  Total Value     : ${portfolio.get('portfolio_value', 0):>12,.2f}")
    print(f"  Cash Available  : ${portfolio.get('cash_available', 0):>12,.2f}")
    print(f"  Position Count  : {len(positions):>13}")

    if not positions:
        print("-"*72)
        print("  No equity positions in this account.")
        print("="*72 + "\n")
        return

    print("-"*72)
    print(f"  {'Ticker':<8} {'Shares':>10} {'Avg Price':>12} "
          f"{'Mkt Value':>12} {'Day P&L':>14}")
    print("-"*72)

    for position in positions:
        instrument = position.get("instrument", {})
        symbol     = instrument.get("symbol", "?")
        shares     = position.get("longQuantity", 0)
        avg_price  = position.get("averagePrice", 0)
        mkt_value  = position.get("marketValue", 0)
        # AMENDED 2026-12-10 (F-28 / DP-V36): the quote-based day P&L that
        # schwab_client.annotate_day_pnl() set, not Schwab's currentDayProfitLoss
        # (wrong from 12-07 by each pre-12-07 position's whole cost basis).
        # None for an unquoted position (a CD or bond) prints "n/a".
        day_pnl    = position.get("dayProfitLoss")

        if day_pnl is None:
            pnl_str = f"{'n/a':>12}"
        elif day_pnl > 0:
            pnl_str = f"\033[92m+${day_pnl:>10,.2f}\033[0m"
        elif day_pnl < 0:
            pnl_str = f"\033[91m-${abs(day_pnl):>10,.2f}\033[0m"
        else:
            pnl_str = f" ${day_pnl:>10,.2f}"

        print(f"  {symbol:<8} {shares:>10.0f} ${avg_price:>11,.2f} "
              f"${mkt_value:>11,.2f}  {pnl_str}")

    print("="*72 + "\n")


def print_aggregate_summary(portfolios: list) -> None:
    """Print a roll-up summary across all analyzed accounts."""
    total_value     = sum(p.get("portfolio_value", 0) for p in portfolios)
    total_cash      = sum(p.get("cash_available", 0)  for p in portfolios)
    total_positions = sum(len(p.get("positions", [])) for p in portfolios)

    print("\n" + "="*72)
    print(f"  AGGREGATE SUMMARY — {len(portfolios)} Account(s)")
    print("="*72)
    for p in portfolios:
        label  = p.get("account_label", "Account")
        value  = p.get("portfolio_value", 0)
        cash   = p.get("cash_available", 0)
        pcount = len(p.get("positions", []))
        print(f"  {label:<20} ${value:>12,.2f} value | "
              f"${cash:>10,.2f} cash | {pcount} positions")
    print("-"*72)
    print(f"  {'TOTAL':<20} ${total_value:>12,.2f} value | "
          f"${total_cash:>10,.2f} cash | {total_positions} positions")
    print("="*72 + "\n")


# =============================================================================
# CONSOLIDATED POSITION CONTEXT (NEW)
# =============================================================================

def build_consolidated_position(ticker: str, portfolios: list) -> dict:
    """
    Build a unified position context for a ticker across all accounts.

    ANALYST NOTE:
        When you hold the same ticker in multiple accounts (e.g. NTR in
        both Roth IRA and Individual), this function combines them into
        one position context. Claude gets the full picture:
        - Total shares held across accounts
        - Weighted-average cost basis
        - Combined market value and P&L
        - Per-account breakdown for granular awareness

        This replaces the previous behavior of generating one Claude
        signal per account per ticker — cutting token spend roughly in
        half for duplicated tickers.

    Args:
        ticker     (str):  Ticker symbol
        portfolios (list): All account portfolios

    Returns:
        dict: Consolidated position dict, or {"is_held": False} if not held anywhere
    """
    holdings = []
    for portfolio in portfolios:
        position = get_position_detail(portfolio.get("positions", []), ticker)
        if position.get("is_held"):
            holdings.append({
                "account_label": portfolio.get("account_label", "?"),
                **position,
            })

    if not holdings:
        return {"is_held": False}

    # Aggregate across accounts
    total_shares      = sum(h.get("quantity", 0)        for h in holdings)
    total_market_val  = sum(h.get("market_value", 0)    for h in holdings)
    # AMENDED 2026-12-10 (DP-V36): None when any account's quote-based figure is
    # missing; fill_day_pnl() then sets every figure from the ticker's own quote.
    _day = [h.get("current_day_pnl") for h in holdings]
    total_day_pnl     = None if any(v is None for v in _day) else round(sum(_day), 2)
    total_open_pnl    = sum(h.get("long_open_pnl", 0)   for h in holdings)

    # ANALYST NOTE: Weighted-average cost basis is shares-weighted, not
    # dollar-weighted. This matches how brokers calculate consolidated cost.
    weighted_cost = 0
    if total_shares > 0:
        weighted_cost = sum(
            h.get("average_price", 0) * h.get("quantity", 0)
            for h in holdings
        ) / total_shares

    return {
        "is_held"            : True,
        "quantity"           : total_shares,
        "average_price"      : weighted_cost,
        "market_value"       : total_market_val,
        "current_day_pnl"    : total_day_pnl,
        "current_day_pnl_pct": 0,   # Not meaningful when consolidated
        "long_open_pnl"      : total_open_pnl,
        "account_breakdown"  : holdings,   # Per-account detail for Claude
        "held_in_accounts"   : [h["account_label"] for h in holdings],
    }


def fill_day_pnl(position_detail: dict, quote: dict, ticker: str = "?") -> dict:
    """ADDED 2026-12-10 (F-28 / DP-V36). A held name's day P&L comes from the
    quote taken at portfolio load (schwab_client.annotate_day_pnl). If that
    call failed, every account's figure is None: fill each one here from this
    ticker's own quote (quantity x netChange) so the prompt always carries a
    quote-based number and never Schwab's currentDayProfitLoss. Unchanged when
    the figures are already there or the name is not held."""
    if not position_detail.get("is_held") or position_detail.get("current_day_pnl") is not None:
        return position_detail
    for acct in position_detail.get("account_breakdown", []):
        if acct.get("current_day_pnl") is None:
            acct["current_day_pnl"] = day_pnl_from_quote(acct.get("quantity", 0), quote) or 0.0
    total = round(sum(a.get("current_day_pnl") or 0.0
                      for a in position_detail.get("account_breakdown", [])), 2)
    position_detail["current_day_pnl"] = total
    print(f"[main] {ticker}: day P&L filled from the ticker's own quote "
          f"({total:,.2f}; DP-V36)")
    return position_detail


# =============================================================================
# PHASE HANDLER (now account-agnostic)
# =============================================================================

def handle_phase2(ticker: str, signal: dict, position_detail: dict,
                  portfolios: list) -> None:
    """
    Phase 2: Dry run — log signal and risk decision, no execution.

    ANALYST NOTE:
        Uses the FIRST portfolio for risk engine evaluation since position
        limits are account-level. In Phase 3+ we may need to evaluate
        per-account separately if we add cross-account rules.
    """
    # Use the first portfolio for risk eval — simplest for Phase 2
    portfolio = portfolios[0] if portfolios else {}
    approved, reason = evaluate_signal(signal, portfolio)

    held_marker = "[HELD]" if position_detail.get("is_held") else "[SCOUT]"
    accounts = ",".join(position_detail.get("held_in_accounts", []))
    account_tag = f"[{accounts}]" if accounts else "[—]"

    log.info(
        f"Signal JSON: {json.dumps(signal)} | "
        f"[PHASE 2 DRY RUN] {account_tag} {held_marker} {ticker} | "
        f"Signal: {signal.get('signal')} | "
        f"Confidence: {signal.get('confidence')}% | "
        f"Risk: {'APPROVED' if approved else 'REJECTED'} | "
        f"Reason: {reason}"
    )

    print_signal(signal)
    print_risk_report(signal, portfolio)
    print(f"  >>> PHASE 2: No order placed. Signal logged to {log_filename}\n")


def handle_phase3a(ticker: str, signal: dict, position_detail: dict,
                   portfolios: list, price_history: list = None,
                   variant: str = None, prior_signals: list = None,
                   blend_caches: dict = None, edgar_meta: dict = None) -> None:
    """
    Phase 3-A: Advisory-only dry run WITH the H1 prior-5-day price input.

    ANALYST NOTE:
        Behaviorally identical to Phase 2 (no orders placed, human stays in
        the loop, same Risk Engine), with two additions that make the run
        measurable for H1:
          1. Logs are tagged [PHASE 3-A DRY RUN] so 3-A signals are cleanly
             separable from the Phase 2 backlog in the same log/tracker.
          2. The H1 price trajectory the model actually saw (trailing N-day
             move + the prior closes) is recorded on the log line, so
             h1_lag_trace.py can measure the confidence-update lag against
             the Phase 2 baseline.

        The bracket-tag block keeps the EXACT
            [PHASE 3-A DRY RUN] [<accounts>] [HELD|SCOUT]
        shape that parse_log_to_tracker.py expects; the H1[...] marker is
        appended after the existing fields and is ignored by the parser.
    """
    # D-1 (RULED RW 2026-08-11): `portfolios[0]` fed the risk engine ONE
    # arbitrary account. It is retained ONLY for print_risk_report and the
    # display path below; every RISK DECISION now goes through
    # evaluate_signal_per_account(), which walks every account. Do not
    # reintroduce `portfolio` as a risk input.
    portfolio = portfolios[0] if portfolios else {}

    # WS2 Lever A (H1 feature-level): mechanical confidence damping runs
    # BEFORE the risk engine, so risk, print, log, and tracker all see the
    # OPERATIVE confidence. apply_conf_damping only ever lowers confidence
    # and always stamps signal["confidence_raw"] — the raw (model-side)
    # channel stays auditable on every line.
    signal, damp_meta = apply_conf_damping(signal, price_history)

    # WS1 SHADOW-PARALLEL blend (C2 sector + C3 regime). Computed on the model's
    # RAW confidence and damped through the SAME D1 (via damp_confidence_value)
    # for an apples-to-apples compare with the base operative. Logged + measured
    # for G2 but NOT driving the risk gate — the base path above is untouched.
    trail = damp_meta.get("trail")
    blend_scores, _blend_metas = run_blend_scores(ticker, blend_caches or {})
    conf_blend, blend_meta = blend_confidence(signal, blend_scores)
    conf_blend_op, _ = damp_confidence_value(conf_blend, signal.get("signal"), trail)
    signal["confidence_blend"] = conf_blend_op
    signal["sector_score"] = round(blend_scores.get("sector", 0.0), 3)
    signal["regime_score"] = round(blend_scores.get("regime", 0.0), 3)

    # D-1/D-2 + DP-3C-o (ii), RW 2026-08-11: per-account evaluation.
    # position_detail carries account_breakdown for held names; a scout
    # has none, and every account is then a candidate for the BUY.
    approved, reason = evaluate_signal_per_account(
        signal, portfolios, position_detail.get("account_breakdown"))

    held_marker = "[HELD]" if position_detail.get("is_held") else "[SCOUT]"
    accounts = ",".join(position_detail.get("held_in_accounts", []))
    account_tag = f"[{accounts}]" if accounts else "[\u2014]"

    # H1 trajectory marker — what the model saw (for the lag harness).
    h1_tag = "H1[trajectory unavailable]"
    if price_history:
        closes = [p.get("close") for p in price_history if p.get("close") is not None]
        if len(closes) >= 2 and closes[0]:
            trail = (closes[-1] / closes[0] - 1) * 100
            path = ">".join(f"{c:.2f}" for c in closes)
            h1_tag = f"H1[trail{len(closes)}d={trail:+.2f}%; closes={path}]"

    # S1 tag — the prior-signal state the model saw (two-channel harness).
    if prior_signals:
        s1_tag = ("S1[prior=" +
                  ",".join(str(int(p.get("conf", 0))) for p in prior_signals) +
                  f"; dconf={int(prior_signals[-1].get('conf', 0)) - int(prior_signals[0].get('conf', 0)):+d}]")
    else:
        s1_tag = "S1[no prior state]"

    # D tag — Lever A audit trail (raw vs operative confidence).
    if damp_meta.get("trail") is None:
        d_tag = "D[trail n/a]"
    else:
        d_tag = (f"D[raw={damp_meta['raw']}; op={damp_meta['op']}; "
                 f"trail={damp_meta['trail']:+.2f}%; damp={damp_meta['damp']}]")

    # phase tag carries the A/B variant when running an A/B (H2).
    # ANALYST NOTE (2026-07-06): the tag must keep the literal "DRY RUN" —
    #   analyze_log.py's summary_pattern anchors on it. The phase token itself
    #   is regex-agnostic on both parsers as of this deploy.
    # B tag — WS1 blend audit (base raw -> pure blend -> blend operative).
    b_tag = (f"B[sec={signal.get('sector_score')}; reg={signal.get('regime_score')}; "
             f"w=0.15/0.15; base={damp_meta.get('raw')}; "
             f"blend={blend_meta.get('blend')}; blend_op={signal.get('confidence_blend')}]")

    # E tag — Phase 3-C EDGAR filing context (Scope Spec §3). Appended AFTER
    # B[...]. ANALYST NOTE (E3, verified 2026-08-02 on synthetic 3-C lines):
    #   both parsers tolerate trailing tags — analyze_log.py absorbs them into
    #   its `reason` capture and parse_log_to_tracker.py never reads past
    #   [HELD|SCOUT]. The ERA STAMP stays in the JSON prompt_variant field and
    #   NEVER inside the phase bracket: analyze_log.py hardcodes
    #   `DRY RUN(?: A)?\]` and returns ZERO signals silently on anything else.
    e_tag = ""
    if EDGAR_ENABLED:
        from edgar_client import edgar_tag
        e_tag = f" | {edgar_tag(edgar_meta)}"

    phase_tag = f"[PHASE {PHASE} DRY RUN{(' ' + variant) if variant else ''}]"
    log.info(
        f"Signal JSON: {json.dumps(signal)} | "
        f"{phase_tag} {account_tag} {held_marker} {ticker} | "
        f"Signal: {signal.get('signal')} | "
        f"Confidence: {signal.get('confidence')}% | "
        f"Risk: {'APPROVED' if approved else 'REJECTED'} | "
        f"Reason: {reason} | "
        f"{h1_tag} | {s1_tag} | {d_tag} | {b_tag}{e_tag}"
    )

    print_signal(signal)
    # D-1: pass the decision that was actually logged, and every account,
    # so the console cannot print a second, differently-computed verdict.
    print_risk_report(signal, portfolio, approved, reason, portfolios)
    print(f"  >>> PHASE {PHASE} (advisory-only): No order placed. "
          f"Signal logged to {log_filename}\n")


# =============================================================================
# CORE PROCESSING
# =============================================================================

def process_ticker(ticker: str, portfolios: list,
                   quote_cache: dict, news_cache: dict,
                   history_cache: dict, signal_state: dict,
                   blend_caches: dict = None,
                   prompt_caches: dict = None) -> None:
    """
    Process a single ticker ONCE across all accounts.

    ANALYST NOTE:
        Major change from previous version — we no longer loop per account.
        Each ticker gets exactly one Claude call. The consolidated position
        context tells Claude what's held in each account so it can still
        give account-aware advice in a single signal.

        Cache usage:
          - quote_cache: avoids duplicate Schwab quote calls
          - news_cache:  avoids duplicate Finnhub news calls
          - No scout cache needed — each ticker is processed once total
    """
    log.info(f"\nProcessing: {ticker}")

    try:
        # Quote (cached)
        if ticker in quote_cache:
            quote = quote_cache[ticker]
        else:
            quote = get_quote(ticker)
            quote_cache[ticker] = quote

        if not quote:
            # DP-3C-at (RULED 2026-09-25): ONE retry before a row is dropped.
            #   2026-09-23: MSFT's quote returned nothing after a 21.6 s stall
            #   and the name was skipped; Schwab served its close the same
            #   evening, so it was transient. The dropped row split a live
            #   episode and manufactured a DP-3C-w episode (see episodes.py,
            #   DP-3C-ar). A retry changes WHETHER a row exists, never what the
            #   model is shown, so it is not a DP-3C-ai treatment change and
            #   the era stamp does not move.
            #   The skip line below is UNCHANGED WORD FOR WORD on purpose:
            #   episodes.dropouts_from_logs() and signal_scan.log_faults() key
            #   on it. The retry line deliberately does not match it.
            log.warning(f"Quote for {ticker} came back empty — retrying once in "
                        f"{QUOTE_RETRY_WAIT_S}s (DP-3C-at).")
            time.sleep(QUOTE_RETRY_WAIT_S)
            quote = get_quote(ticker)
            quote_cache[ticker] = quote
            if quote:
                log.info(f"{ticker} | quote retry succeeded (DP-3C-at)")
        if not quote:
            log.warning(f"No quote data for {ticker} — skipping.")
            log.error(f"ROW DROPPED (run fault): {ticker} was analysed and will NOT be "
                      f"written this session. It is NOT a watchlist change "
                      f"(signal_scan DP-3C-at; episode counts bridge it, DP-3C-ar).")
            return

        log.info(
            f"{ticker} | Price: ${quote.get('lastPrice', 'N/A')} | "
            f"Change: {quote.get('netPercentChange', 0):.2f}%"
        )

        # Prior-5-day price trajectory (H1) — cached
        if ticker in history_cache:
            price_history = history_cache[ticker]
        else:
            price_history = get_price_history(ticker, days=5)
            history_cache[ticker] = price_history

        if price_history:
            log.info(f"{ticker} | Prior {len(price_history)} closes loaded for H1 trajectory")

        # News (cached)
        if ticker in news_cache:
            headlines = news_cache[ticker]
        else:
            log.info(f"Fetching news for {ticker}...")
            headlines = get_recent_headlines(
                ticker,
                days_back=NEWS_DAYS_BACK,
                limit=NEWS_LIMIT
            )
            news_cache[ticker] = headlines

        if headlines:
            log.info(f"Found {len(headlines)} headline(s) for {ticker}")
        else:
            log.info(f"No recent news for {ticker}")

        # Consolidated position across all accounts
        position_detail = build_consolidated_position(ticker, portfolios)
        position_detail = fill_day_pnl(position_detail, quote, ticker)
        position_context = position_detail if position_detail.get("is_held") else None

        if position_detail.get("is_held"):
            accounts = ", ".join(position_detail.get("held_in_accounts", []))
            log.info(
                f"[HELD] {ticker} | "
                f"Total Shares: {position_detail.get('quantity'):.0f} | "
                f"Weighted Cost: ${position_detail.get('average_price', 0):,.2f} | "
                f"Day P&L: ${position_detail.get('current_day_pnl', 0):,.2f} | "
                f"In: {accounts}"
            )
        else:
            log.info(f"[SCOUT] {ticker} | Not currently held")

        # Generate the signal(s) for this ticker — one per A/B variant when
        # AB_TEST is on (H2), a single variant otherwise. Both arms see
        # identical inputs (same quote, news, position, price history).
        log.info(f"Requesting Claude signal for {ticker}...")
        variants = AB_VARIANTS if AB_TEST else (PROMPT_VARIANT,)

        # WS2 Lever B (S1): the model's own prior outputs for this ticker —
        # RAW confidences (state is updated with confidence_raw below), so
        # the model-side channel is never contaminated by Lever A's damping.
        prior_signals = signal_state.get(ticker, [])

        # Phase 3-C: prompt-mode provider registry (EDGAR filings section).
        # Returns "" when no provider is registered or the fetch degraded —
        # the run then proceeds on price + news exactly as before. This ONE
        # PARAMETER is the entire integration (Scope Spec §3); it never
        # touches confidence, the blend or the risk gate (DP-4).
        extra_context = run_prompt_context(ticker, prompt_caches or {})
        edgar_meta = {}
        if EDGAR_ENABLED:
            from edgar_client import last_meta
            edgar_meta = last_meta(ticker)

        # B-1 (2026-12-19): the three P4B1 inputs, on every run (fail-open).
        # While dark they go to the capture only; under P4B1 to get_signal too.
        clock = datetime.now()
        live_4b = str(variants[0]).upper() == P4B1
        try:
            p4 = p4b1_inputs(ticker, clock)
        except Exception as e:                  # noqa: BLE001 - fail-open by design
            p4 = {"as_of_et": None, "volume_history": [], "event": None,
                  "calendar_file_date": None, "errors": [f"p4b1_inputs: {e}"]}
        for err in p4.get("errors", []):
            (log.warning if live_4b else log.info)(
                f"{ticker} | P4B1 input unavailable ({err})"
                + ("" if live_4b else "; dark, no prompt affected"))

        # Gap #5 (2026-10-22): record the inputs, fail-open. Same objects the
        # call below receives; nothing is altered. Change D (2026-11-03): the
        # position block the call below receives is recorded too. B-2
        # (2026-12-19): with the P4B1 inputs and the variant (version 3).
        capture_inputs(ticker, headlines, price_history, prior_signals,
                       extra_context, quote, position=position_context,
                       clock=clock, p4b1=p4, prompt_variant=variants[0])

        for variant in variants:
            signal = get_signal(
                ticker=ticker,
                quote=quote,
                position=position_context,
                headlines=headlines,
                metrics=None,
                price_history=price_history,
                prior_signals=prior_signals,
                prompt_variant=variant,
                extra_context=extra_context,
                **p4b1_kwargs(variant, p4)          # B-1: {} unless P4B1
            )

            signal["lastPrice"] = quote.get("lastPrice", 0)
            tag_variant = variant if AB_TEST else None

            if PHASE == 2:
                handle_phase2(ticker, signal, position_detail, portfolios)
            elif PHASE in ("3-A", "3A", 3, "3-B", "3B", "3-C", "3C"):
                handle_phase3a(ticker, signal, position_detail, portfolios,
                               price_history, variant=tag_variant,
                               prior_signals=prior_signals,
                               blend_caches=blend_caches,
                               edgar_meta=edgar_meta)
            else:
                log.error(f"Phase {PHASE} handler not implemented in this build.")

            # WS2 S1 state update — RAW confidence only (Lever A stamps
            # confidence_raw before any damping mutates "confidence").
            # Guards: parse-error signals (error key / conf 0) never enter
            # the chain; only the first (control) arm writes, so a
            # re-enabled A/B could never double-write the same date.
            if variant == variants[0] and not signal.get("error"):
                raw_conf = signal.get("confidence_raw", signal.get("confidence"))
                if isinstance(raw_conf, (int, float)) and raw_conf > 0:
                    update_signal_state(
                        signal_state, ticker,
                        datetime.now().strftime("%Y-%m-%d"),
                        signal.get("signal", ""), int(raw_conf),
                    )
                    save_signal_state(signal_state)

    except Exception as e:
        log.error(f"Error processing {ticker}: {e}")


# =============================================================================
# SUGGESTION RUNNER
# =============================================================================

def run_suggester(portfolios: list, news_cache: dict) -> None:
    """
    Generate ticker suggestions based on portfolio and market context.

    ANALYST NOTE:
        Uses SPY headlines as the broad-market signal since SPY is in
        the default scout list. If you remove SPY from scout, this falls
        back to a generic prompt without market context.
    """
    log.info("\n" + "#"*60)
    log.info("# GENERATING TICKER SUGGESTIONS")
    log.info("#"*60)

    # Collect all unique held tickers across accounts
    all_held = set()
    for p in portfolios:
        all_held.update(p.get("held_tickers", []))

    # Use SPY headlines as proxy for broad-market context (cached from earlier)
    market_headlines = news_cache.get("SPY", [])

    result = suggest_tickers(
        held_tickers=sorted(all_held),
        scout_list=WATCHLIST_SCOUT,
        market_headlines=market_headlines
    )

    print_suggestions(result)
    history_path = log_suggestions(result, LOG_DIR)

    log.info(f"Suggestions saved to: {history_path}")
    log.info(f"Suggestion tokens: {result.get('input_tokens', '?')} in / "
             f"{result.get('output_tokens', '?')} out")


# =============================================================================
# MAIN PIPELINE
# =============================================================================

def prefetch_blend_context(watchlist, days_sector=20, days_regime=20):
    """Fetch, ONCE per run, the unique sector-backbone ETFs and the regime
    series (SPY/GLD) the WS1 blend needs. Returns
    {"sector": {etf: closes}, "regime": {"SPY": closes, "GLD": closes}}.
    Failures degrade to absent keys (the blend scores those neutral)."""
    from sector_map import sector_reference
    sector_cache = {}
    refs = {sector_reference(t) for t in watchlist}
    refs.discard(None)
    for etf in sorted(refs):
        try:
            ph = get_price_history(etf, days=days_sector)
            sector_cache[etf] = [p.get("close") for p in ph if p.get("close") is not None]
        except Exception as e:
            log.warning(f"[WS1] sector prefetch failed for {etf}: {e}")
    regime_cache = {}
    for a in ("SPY", "GLD"):
        try:
            ph = get_price_history(a, days=days_regime)
            regime_cache[a] = [p.get("close") for p in ph if p.get("close") is not None]
        except Exception as e:
            log.warning(f"[WS1] regime prefetch failed for {a}: {e}")
    log.info(f"[WS1] blend context: {len(sector_cache)} sector ETF(s), "
             f"regime {sorted(regime_cache)} loaded")
    return {"sector": sector_cache, "regime": regime_cache}


def run_bot():
    """Main execution pipeline — runs once per call."""
    log.info("="*60)
    log.info(f"Claude Equity Bot — Phase {PHASE} — "
             f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    log.info("="*60)

    # STEP 1: Pull all active portfolios
    log.info("Fetching all account portfolios from Schwab...")

    try:
        portfolios = get_all_portfolios()
        if not portfolios:
            log.error("No active portfolios found.")
            return

        log.info(f"Loaded {len(portfolios)} active account(s): "
                 f"{', '.join(p['account_label'] for p in portfolios)}")

    except Exception as e:
        log.error(f"Portfolio fetch failed: {e}")
        return

    # STEP 2: Print overviews
    for portfolio in portfolios:
        print_portfolio_overview(portfolio)
    print_aggregate_summary(portfolios)

    # STEP 3: Build deduplicated watchlist
    # ANALYST NOTE: We combine all held tickers across accounts into one
    # unique set, then add scout tickers. Each ticker is processed exactly
    # once regardless of how many accounts hold it.
    all_held = set()
    for p in portfolios:
        all_held.update(p.get("held_tickers", []) if MONITOR_HOLDINGS else [])

    seen = set()
    watchlist = []
    for ticker in sorted(all_held) + WATCHLIST_SCOUT:
        if ticker not in seen:
            watchlist.append(ticker)
            seen.add(ticker)

    held_count  = sum(1 for t in watchlist if t in all_held)
    scout_count = len(watchlist) - held_count

    # B-1 (2026-12-19): the variant and the 4b-2 calendar's freshness, once.
    try:
        report_p4b1_state(datetime.now().date())
    except Exception as e:                       # never fail the run on a log line
        log.warning(f"P4B1 state line unavailable: {e}")

    log.info("\n" + "#"*60)
    log.info(f"# ANALYZING {len(watchlist)} UNIQUE TICKERS")
    log.info(f"# {held_count} held + {scout_count} scouting")
    log.info(f"# (Held tickers analyzed once with consolidated cost basis)")
    log.info("#"*60)

    # STEP 4: Process each ticker with shared caches
    quote_cache   = {}
    news_cache    = {}
    history_cache = {}

    # WS2 S1: per-ticker prior-signal state (raw confidences, last 5
    # sessions). Missing/corrupt file degrades to {} — the prompt section
    # renders its "no prior state" form and the chain rebuilds from today.
    # Re-seedable any time from the tracker via seed_signal_state.py.
    signal_state = load_signal_state()
    log.info(f"Prior-signal state loaded: {len(signal_state)} ticker(s)")

    # WS1 blend context — prefetched once for the whole run.
    blend_caches = prefetch_blend_context(watchlist)

    # Phase 3-C: warm the CIK map + per-ticker submissions once per run.
    # Bounded by EDGAR_MAX_SECONDS; any failure degrades that ticker to
    # no-EDGAR rather than failing the run (E3 graceful degradation).
    prompt_caches = {}
    if EDGAR_ENABLED:
        from edgar_client import prefetch_edgar_context
        prompt_caches = prefetch_edgar_context(watchlist)

    for ticker in watchlist:
        process_ticker(ticker, portfolios, quote_cache, news_cache,
                       history_cache, signal_state, blend_caches,
                       prompt_caches)

    # DP-3C-j (2026-08-20): report how much EDGAR fetch/extract time the run
    # actually spent against EDGAR_MAX_SECONDS. Until the budget was moved
    # inside edgar_client it measured run wall clock, so this number could not
    # be stated at all — the 2026-08-03 estimate of "~6%" was inferred from
    # timestamps rather than measured. It is measured now, and it is the line
    # that says whether the ceiling is anywhere near binding.
    if EDGAR_ENABLED:
        try:
            from edgar_client import budget_report
            log.info(budget_report())
        except Exception as e:                       # never fail the run on a log line
            log.warning(f"[EDGAR] budget report unavailable: {e}")

    # STEP 5: Generate ticker suggestions
    if ENABLE_SUGGESTIONS:
        try:
            run_suggester(portfolios, news_cache)
        except Exception as e:
            log.error(f"Suggester failed: {e}")

    log.info("\nBot run complete.")
    log.info(f"Full log saved to: {log_filename}")


# =============================================================================
# SELFTEST (B-1, 2026-12-19)
# =============================================================================

def _selftest() -> int:
    """Offline, for selftest.bat: no broker, no model, no signals log, temp
    files only. The Anthropic client is stubbed and shadow_4b's two network
    inputs are fixtures. Proves B-1's 'done when' (pre-registration v1.1
    section 4): the P4B1 prompt main.py builds is byte-identical to the
    rehearsal's RB prompt, and while dark the prompt sent is unchanged. Each
    check has a failing case. The last check runs only on the device: on the
    newest day with both a version-3 capture and a rehearsal file, every
    name's recorded P4B1 fingerprint must equal that day's RB prompt."""
    global INPUTS_PATH
    import copy
    import datetime as _dt
    import glob
    import hashlib
    import re
    import tempfile
    import types
    import claude_signal as cs
    import input_capture as ic
    import shadow_4b as sh

    fails = []

    def chk(label, ok, detail=""):
        print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  ({detail})" if detail and not ok else ""))
        if not ok:
            fails.append(label)

    def sha(t):
        return hashlib.sha256(t.encode("utf-8")).hexdigest()

    def sent(variant, kw, args):
        stub, real = ic._StubClient(), cs.client
        cs.client = stub
        try:
            cs.get_signal(ticker=args["quote"]["ticker"], metrics=None, prompt_variant=variant,
                          **args, **kw)
        finally:
            cs.client = real
        call = stub.calls[-1]
        return call["messages"][0]["content"], call

    # ---- 1. the variant follows rulings.PHASE_4B_FROM ----------------------
    g = _dt.date(2027, 1, 11)
    chk("variant: dark (PHASE_4B_FROM None) -> the era stamp", live_variant(g, None) == PRE_4B_VARIANT)
    chk("variant: the session before the go-live -> the era stamp",
        live_variant(g - _dt.timedelta(days=3), g) == PRE_4B_VARIANT)
    chk("variant: the go-live session -> P4B1", live_variant(g, g) == P4B1)
    chk("variant: after the go-live -> P4B1", live_variant(g + _dt.timedelta(days=1), g) == P4B1)
    if PHASE_4B_FROM is None:
        chk("variant: today, with the registry as it stands (dark) -> the era stamp, not P4B1",
            PROMPT_VARIANT == PRE_4B_VARIANT != P4B1, PROMPT_VARIANT)
    else:
        chk("variant: today, with the registry as it stands -> derived from PHASE_4B_FROM",
            PROMPT_VARIANT == live_variant(datetime.now().date(), PHASE_4B_FROM), PROMPT_VARIANT)
    src = open(os.path.abspath(__file__), encoding="utf-8").read()
    m = re.search(r'^PROMPT_VARIANT\s*=\s*"([^"]+)"\s+if\s+EDGAR_ENABLED\s+else\s+"([^"]+)"', src, re.M)
    chk("the era line edgar_parser_audit reads is intact", bool(m) and PRE_4B_VARIANT in m.groups())
    chk("a selftest opens no signals log (no file handler)",
        log_filename is None and not any(isinstance(h, logging.FileHandler)
                                         for h in logging.getLogger().handlers))

    # ---- 2. the 4b-2 calendar's freshness (folder review A-2) -------------
    logging.disable(logging.CRITICAL)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            root, arch = os.path.join(tmp, "root"), os.path.join(tmp, "archive")
            os.makedirs(root)
            os.makedirs(arch)
            day = _dt.date(2026, 12, 21)                        # Monday; prior session Fri 12-18

            def put(where, ds):
                with open(os.path.join(where, f"earnings_calendar_{ds}.json"), "w") as fh:
                    fh.write("[]")
            chk("calendar: no file -> MISSING", calendar_status(day, [root, arch])[0] == "MISSING")
            put(arch, "2026-12-16")
            st = calendar_status(day, [root, arch])
            chk("calendar: newest 12-16, in the archive -> STALE against Fri 12-18",
                st == ("STALE", _dt.date(2026, 12, 16), _dt.date(2026, 12, 18)), st)
            put(root, "2026-12-21")
            chk("calendar: a file dated the session itself is not used (point in time)",
                calendar_status(day, [root, arch])[0] == "STALE")
            put(root, "2026-12-18")
            chk("calendar: the prior session's file -> FRESH",
                calendar_status(day, [root, arch])[:2] == ("FRESH", _dt.date(2026, 12, 18)))
            with open(os.path.join(root, "earnings_calendar_notadate.json"), "w") as fh:
                fh.write("[]")
            chk("calendar: a name that is not a date is ignored",
                calendar_status(day, [root, arch])[0] == "FRESH")
            os.remove(os.path.join(root, "earnings_calendar_2026-12-18.json"))
            chk("run line: P4B1 live and a stale calendar -> the EVENT CALENDAR STALE warning",
                "P4B1 EVENT CALENDAR STALE" in report_p4b1_state(day, P4B1, [root, arch]))
            chk("run line: dark and a stale calendar -> informational only",
                "EVENT CALENDAR" not in report_p4b1_state(day, PRE_4B_VARIANT, [root, arch]))
    finally:
        logging.disable(logging.NOTSET)

    # ---- 3. the three P4B1 inputs come from shadow_4b's functions ---------
    vh = [{"date": (_dt.date(2026, 12, 1) + _dt.timedelta(days=i)).isoformat(),
           "volume": 2000000 + 1000 * i} for i in range(11)]
    ev = {"date": "2027-01-28", "hour": "amc", "sessions_ahead": 26}

    def stub_sh(v, e):
        return types.SimpleNamespace(
            as_of_et=sh.as_of_et, volume_history=lambda t, d: copy.deepcopy(v),
            calendar_event=lambda t, d: (copy.deepcopy(e), _dt.date(2026, 12, 18) if e else None))
    clk = datetime(2026, 12, 21, 9, 32, 7)
    p4 = p4b1_inputs("SPCX", clk, sh=stub_sh(vh, ev))
    chk("inputs: the as-of clock is the capture clock + 1 h (shadow_4b.as_of_et)", p4["as_of_et"] == "10:32")
    chk("inputs: volume history, event and calendar date as shadow_4b returns them",
        p4["volume_history"] == vh and p4["event"] == ev and p4["calendar_file_date"] == "2026-12-18"
        and p4["errors"] == [])

    def boom(*a, **k):
        raise ConnectionError("connection reset")
    bad = p4b1_inputs("SPCX", clk, sh=types.SimpleNamespace(as_of_et=sh.as_of_et, volume_history=boom,
                                                              calendar_event=boom))
    chk("inputs: FAIL-OPEN, both network inputs failing -> [] and None, two errors, no exception",
        bad["volume_history"] == [] and bad["event"] is None and len(bad["errors"]) == 2)
    chk("kwargs: nothing for the era stamp (a dark run calls get_signal as before)",
        p4b1_kwargs(PRE_4B_VARIANT, p4) == {})
    chk("kwargs: the three inputs for P4B1",
        p4b1_kwargs(P4B1, p4) == {"volume_history": vh, "event": ev, "as_of_et": "10:32"})

    # ---- 4. the 'done when': live P4B1 prompt == the rehearsal's RB prompt -
    ctx_big = ic._FIX_CTX + "Revenue $2.1M, YoY +626.5%; net loss YoY +12.5%\n"
    cases = [
        ("held, SEC block with a low-base YoY, dated event",
         dict(quote=ic._FIX_QUOTE, position=ic._FIX_POS_ONE, headlines=ic._FIX_HEADS,
              price_history=ic._FIX_HIST, prior_signals=ic._FIX_PRIOR, extra_context=ctx_big),
         clk, vh, ev),
        ("scout, no news, pre-open clock, 4 sessions of volume, not in the calendar",
         dict(quote=ic._FIX_QUOTE, position=None, headlines=[], price_history=[], prior_signals=[],
              extra_context=""),
         datetime(2026, 12, 21, 8, 15, 0), vh[-4:], None),
        ("ETF, none scheduled",
         dict(quote=ic._FIX_ETF, position=None, headlines=ic._FIX_HEADS[:2],
              price_history=ic._FIX_HIST, prior_signals=ic._FIX_PRIOR, extra_context=ic._FIX_CTX),
         datetime(2026, 12, 21, 9, 40, 59), vh, {"date": None, "note": "none scheduled"}),
    ]
    first = {}
    saved_path = INPUTS_PATH
    with tempfile.TemporaryDirectory() as tmp:
        try:
            for n, (label, args, ck, vhx, evx) in enumerate(cases):
                p4x = p4b1_inputs(args["quote"]["ticker"], ck, sh=stub_sh(vhx, evx))
                before = copy.deepcopy(args)
                INPUTS_PATH = os.path.join(tmp, f"inputs_case{n}.jsonl")
                capture_inputs(args["quote"]["ticker"], args["headlines"], args["price_history"],
                               args["prior_signals"], args["extra_context"], args["quote"],
                               position=args["position"], clock=ck, p4b1=p4x, prompt_variant=P4B1)
                with open(INPUTS_PATH, encoding="utf-8") as fh:
                    rec = [json.loads(x) for x in fh if x.strip()][-1]
                live_p, call = sent(P4B1, p4b1_kwargs(P4B1, p4x), args)
                arms = sh.build_prompts(rec, ck.date(), cs, ic, copy.deepcopy(vhx), copy.deepcopy(evx))
                chk(f"identity, {label}: live P4B1 prompt == the rehearsal's RB prompt, byte for byte",
                    live_p == arms["RB"][1])
                chk(f"identity, {label}: the v3 record's P4B1 and sent fingerprints == the prompt sent",
                    rec.get("capture_version") == 3
                    and (rec.get("p4b1") or {}).get("user_prompt_sha256") == sha(live_p)
                    and rec.get("sent_prompt_sha256") == sha(live_p), rec.get("prompt_sections_error"))
                chk(f"identity, {label}: the record replays to it (rebuild_from_record_p4b1)",
                    ic.rebuild_from_record_p4b1(rec)[1])
                chk(f"identity, {label}: claude-opus-5-5 and the frozen P4B1 system prompt",
                    call["model"] == cs.GENERATORS[cs.P4B1]["model"]
                    and call["system"] == cs.SYSTEM_PROMPT_P4B1)
                dark_p, dcall = sent(PRE_4B_VARIANT, p4b1_kwargs(PRE_4B_VARIANT, p4x), args)
                chk(f"dark, {label}: the prompt sent is the version-2 prompt (its fingerprint)",
                    sha(dark_p) == rec["user_prompt_sha256"] and "Volume today so far" not in dark_p)
                chk(f"dark, {label}: the live generator and system prompt, unchanged",
                    dcall["model"] == cs.GENERATORS["live"]["model"]
                    and dcall["system"] == cs.build_system_prompt(PRE_4B_VARIANT))
                chk(f"dark, {label}: the rehearsal's RA arm still reproduces the v3 record",
                    arms["RA"][2]["fingerprint_ok"] is True)
                chk(f"{label}: the capture leaves the run's objects unchanged", args == before)
                if n == 0:
                    first = dict(args=args, live=live_p, dark=dark_p)

            # NEGATIVE cases: each would make the identity checks above fail.
            a0 = first["args"]
            later = p4b1_inputs("SPCX", clk + _dt.timedelta(minutes=1), sh=stub_sh(vh, ev))
            chk("NEGATIVE: a capture clock one minute later gives a different P4B1 prompt",
                sent(P4B1, p4b1_kwargs(P4B1, later), a0)[0] != first["live"])
            vh2 = copy.deepcopy(vh)
            vh2[-1]["volume"] += 1
            chk("NEGATIVE: one session's volume changed gives a different P4B1 prompt",
                sent(P4B1, p4b1_kwargs(P4B1, dict(p4, volume_history=vh2)), a0)[0] != first["live"])
            chk("NEGATIVE: the dark prompt is not the P4B1 prompt", first["dark"] != first["live"])

            INPUTS_PATH = os.path.join(tmp, "no such folder", "inputs.jsonl")
            try:
                capture_inputs("SPCX", [], [], [], "", ic._FIX_QUOTE, clock=clk, p4b1=p4,
                               prompt_variant=P4B1)
                ok = not os.path.exists(INPUTS_PATH)
            except Exception:                                   # noqa: BLE001
                ok = False
            chk("capture: FAIL-OPEN on an unwritable path (no exception, no file)", ok)
        finally:
            INPUTS_PATH = saved_path

    # ---- 5. on the device: a real captured day against the same day's RB --
    here = os.path.dirname(os.path.abspath(__file__))
    checked = False
    for cp in sorted(glob.glob(os.path.join(here, "logs", "inputs_*.jsonl")), reverse=True):
        ds = os.path.basename(cp)[len("inputs_"):-len(".jsonl")]
        shp = os.path.join(here, "logs", f"shadow_4b_{ds}.jsonl")
        if not os.path.exists(shp):
            continue
        with open(cp, encoding="utf-8") as fh:
            recs = [json.loads(x) for x in fh if x.strip()]
        v3 = {r.get("ticker"): r for r in recs
              if r.get("capture_version", 1) >= 3 and isinstance(r.get("p4b1"), dict)
              and not r.get("position_lines_masked")}
        if not v3:
            continue
        rb = {}
        with open(shp, encoding="utf-8") as fh:
            for x in fh:
                if x.strip():
                    j = json.loads(x)
                    if j.get("arm") == "RB" and j.get("user_sha") and j.get("ticker") not in rb:
                        rb[j["ticker"]] = j["user_sha"]
        both = sorted(set(v3) & set(rb))
        same = [t for t in both if v3[t]["p4b1"].get("user_prompt_sha256") == rb[t]]
        told = [t for t in both if t not in same and v3[t]["p4b1"].get("errors")]
        chk(f"captured {ds}: {len(same)} of {len(both)} names' live P4B1 prompt == that day's RB prompt"
            + (f"; {len(told)} differ with a recorded fetch error" if told else ""),
            len(both) > 0 and len(same) + len(told) == len(both))
        checked = True
        break
    if not checked:
        print("  [SKIP] no day yet with both a version-3 capture and a rehearsal file; "
              "the fixture checks above still ran")

    print("  main selftest: %s" % ("ALL PASS" if not fails else "FAIL " + ", ".join(fails)))
    return 1 if fails else 0


# =============================================================================
# ENTRY POINT
# =============================================================================

if __name__ == "__main__":
    if _SELFTEST:
        sys.exit(_selftest())
    run_bot()

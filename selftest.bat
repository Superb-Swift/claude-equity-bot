@echo off
REM ============================================================================
REM  selftest.bat - every instrument that can be shown to FAIL, shown to pass
REM  Claude Equity Bot - advisory-only - no orders (DP-T1)
REM
REM  ADDED 2026-09-16. "A gate that has never been shown to fail is not a gate"
REM  (Phase 3-C exit review 6.2). Each tool below carries a --selftest that
REM  includes at least one NEGATIVE case: synthetic input the check must reject.
REM  Run this after any code change and before trusting a clean scan.
REM
REM  Reads nothing but the master (read-only) and writes nothing.
REM  Exit 0 = all pass. Exit 1 = at least one selftest failed.
REM ============================================================================
setlocal
set PYTHONUTF8=1
set "MASTER=logs\claude_equity_bot_tracker.xlsx"

call venv\Scripts\activate
if errorlevel 1 (
    echo ERROR: could not activate venv
    exit /b 2
)

set "RC=0"
REM Offline selftests. value_anchor, xbrl_sweep and edgar_client run on fixtures
REM (no network), added 2026-09-17 per repo remediation R8b.
REM AMENDED 2026-10-22: e4_counter (it had a selftest and was never in this
REM list), outcome_sanity (Checks H and I), enter_closes (catch-up, R9),
REM risk_engine (P4-1: every declared rule), run_guard (R2), and the new local
REM tools decision_journal, prune_signal_state, ttm_eps, earnings_calendar.
REM AMENDED 2026-10-24: sec_facts (the shared SEC reader) and sec_data_audit.
REM AMENDED 2026-11-03: feed_consistency (change E) and input_capture (change D;
REM its selftest proves the captured prompt fingerprint equals what get_signal
REM sends, with the API client stubbed - no network, no tokens).
REM AMENDED 2026-11-06 (DP-3C-bn): the Phase 3-C exit read tools - exit_read_guard,
REM e4_exit_read, build_actionable_registry (exit-read code) and
REM damper_rebase_table. Synthetic data only; none of them reads an outcome here.
REM AMENDED 2026-11-18 (DP-V7): corpfin (44 textbook fixtures) and beta_probe
REM (step 1, committed 0dd90ef); cost_of_equity (step 2). Offline fixtures only.
REM AMENDED 2026-11-19 (DP-V11): event_probe (step 6's read-only probe; 38 offline
REM fixture checks, no network).
REM AMENDED 2026-11-19 (DP-V13): portfolio_risk (step 8; 27 offline fixture checks,
REM no account read, no network).
REM AMENDED 2026-12-04 (DP-V26): dpv2_read (DP-V2's one read; SYNTHETIC outcomes
REM only, never the master; its read record is written to a temp folder).
REM AMENDED 2026-12-06 (DP-V28, 23/5 trading): schwab_client (the non-session
REM candle guard on H1; a stub client, no network, no token) and candle_probe
REM (the read-only Schwab probe; fixture JSON only, writes no file).
REM AMENDED 2026-12-08 (DP-V29..V33): claude_signal (frozen system-prompt
REM hashes, the live prompt byte for byte, thinking-safe parsing), shadow_4b and
REM rehearsal_report (the 4b dress rehearsal; stubbed clients, temp files),
REM p4b_arms (SK-1 and DP-4b-w on synthetic rows) and log_tracker_crosscheck
REM (the 24/24 cross-check on a synthetic log and workbook).
REM AMENDED 2026-12-19 (B-1/B-2): main (the P4B1 wiring: the live P4B1 prompt is
REM the rehearsal's RB prompt byte for byte, the dark prompt is unchanged, and a
REM version-3 capture is checked against the same day's RB row once one exists;
REM it opens no signals log). input_capture is already listed (now version 3).
for %%T in (episodes advisory_guard trail_basis_audit shadow_damper signal_scan band_price implied_return value_anchor xbrl_sweep edgar_client value_card e4_counter outcome_sanity enter_closes risk_engine run_guard decision_journal prune_signal_state ttm_eps earnings_calendar sec_facts sec_data_audit feed_consistency input_capture exit_read_guard e4_exit_read build_actionable_registry damper_rebase_table corpfin beta_probe cost_of_equity implied_vol event_probe portfolio_risk dpv2_read schwab_client candle_probe claude_signal shadow_4b rehearsal_report p4b_arms log_tracker_crosscheck main) do (
    python %%T.py --selftest >nul 2>&1
    if errorlevel 1 (
        echo   [FAIL] %%T --selftest   detail: python %%T.py --selftest
        set "RC=1"
    ) else (
        echo   [PASS] %%T
    )
)

python trading_calendar.py --selftest --tracker "%MASTER%" >nul 2>&1
if errorlevel 1 (
    echo   [FAIL] trading_calendar --selftest   detail: python trading_calendar.py --selftest --tracker "%MASTER%"
    set "RC=1"
) else (
    echo   [PASS] trading_calendar
)

python discovery_scan.py --selftest --tracker "%MASTER%" >nul 2>&1
if errorlevel 1 (
    echo   [FAIL] discovery_scan --selftest   detail: python discovery_scan.py --selftest
    set "RC=1"
) else (
    echo   [PASS] discovery_scan
)

REM Pre-deploy audits: the four log parsers against a synthetic log (the era
REM label is read from main.py), and the phase dispatcher.
for %%A in (edgar_parser_audit phase_dispatch_audit) do (
    python %%A.py >nul 2>&1
    if errorlevel 1 (
        echo   [FAIL] %%A   detail: python %%A.py
        set "RC=1"
    ) else (
        echo   [PASS] %%A
    )
)

python rulings.py >nul 2>&1
if errorlevel 1 (
    echo   [FAIL] rulings.py does not import
    set "RC=1"
) else (
    echo   [PASS] rulings registry imports
)

echo.
if "%RC%"=="0" (
    echo SELFTEST CLEAN - every gate was shown to reject what it exists to reject.
) else (
    echo SELFTEST FAILURES - fix before trusting any scan result.
)
exit /b %RC%

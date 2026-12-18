# Phase 4a Session Manifest v3: what a Claude session reads, checks and leaves behind

*Claude Equity Bot · v3.0 · written 2026-12-01 · **supersedes `docs\Phase 3-C docs\Phase3C_Session_Manifest_v2.md` (2026-10-21/22)**. Companion to Daily Workflow v9.1 §11 (step 8, the Claude monitoring session). Advisory-only · no orders · not financial advice.*

*AMENDED 2026-12-09 (Claude, on Rob's go of 2026-12-08 09:40 CT): every Workflow reference now points to v9.1 (`docs\Daily_Workflow_v9_1_Phase4a.docx`, written 12-08, effective 12-09), Tier 1 row 5 is updated, and §8 item 2 is closed. Nothing else in this manifest changed.*

*AMENDED 2026-12-18 (Claude, owed since 12-10; DP-V41 applied the same morning): §0's code rule now matches Rob's 12-08 go for live fixes; boot check B6 is added for the 4b rehearsal (F-31); §2E points to the 2026-12-16 clean-up script and its weekly cadence. Nothing else changed.*

**Why v3 (F-23, found 2026-11-30).**
- Followed literally, v2 loads the wrong record. Its Tier 1 row 1 is `docs\analyst_notes_2026-10-09.md`, frozen since 11-07 (DP-3C-bu). The record is now `docs\analyst_notes_2026-11-07.md`.
- Its Tier 1 row 4 is the Phase 3-C kickoff, and its §6 says Phase 3-C is OPEN.
- It lists none of the exhibits added in November: cost of equity, implied move, portfolio risk and feed consistency.
- **It also had no step that checks the session left the record current.** Six sessions (11-18 … 11-30) were reviewed into the project and never spliced into the notes master (F-22). v3 makes that a boot check and an exit check (§2.1, §7).

---

## 0 · How a session gets its files

| Route | When | What happens |
|---|---|---|
| **A. Linked computer** (the standard) | The chat is linked to this computer through the Claude desktop app | Claude reads `C:\Users\rober\claude-equity-bot` directly, pulls the tiers below itself, and re-runs checks on scratch copies in its own workspace. Nothing is uploaded |
| **B. Upload** (fallback) | No link | Upload Tier 1 and the Tier 2 set for the session type. Code can come from the repo (`Superb-Swift/claude-equity-bot`), but the repo lags the working tree |

**Writing to the computer (route A).**
- Claude writes only when asked, and says what it wrote.
- Before any write: a backup of the target, and an mtime guard so a file Rob changed since it was read is never overwritten.
- After any write: re-stage the file and compare SHA-256 with the built copy. A write is "done" only when the hashes match.
- **Code is written live only on Rob's go** (his standing go of 2026-12-08, "dont concern yourself with the live fixes, we need them", used for DP-V36, F-29 and DP-V41), and then only with: a selftest run on a scratch copy first; a backup of every target in `Retired\patches\backups\<date>_<tag>\`; an mtime guard; a SHA-256 read-back; and Rob's `selftest.bat` before the next run. Never during a run. Without that go, code is staged in `Retired\patches\staged\<date>_<tag>\` with an `apply_<tag>.py` (hash-checked, with `--rollback`) and a commit message, and Rob applies it by hand, one command at a time. *(Amended 2026-12-18; it read "Code is never written live".)*
- Documents Claude writes for Rob go to the project (`claude/…`) and, when asked, to `Claude outputs\`.
- The local notes master is spliced directly, with a backup to `Retired\patches\backups\analyst_notes_2026-11-07.md.bak-<date>`.

**Also attached to every session:**
- **The Claude project.** Reviews, rulings, pre-registrations and runbooks are filed under `claude/`. A session reads them directly.
- **Memory.** It carries the story (phases, conventions, verdicts), not file contents.

**Source of truth, unchanged:** device files beat project copies, and project copies beat the repo. Where two disagree, say so.

**Naming, unchanged and load-bearing:**
- `logs\claude_equity_bot_tracker.xlsx` is **THE MASTER**.
- `tracker_with_registry.xlsx` is the **GENERATED REPORT COPY**: an output, refused as an input by every tool that reads the master.
- Never write a bare "tracker".

---

## 1 · Tier 0: never read into a review, never uploaded, never pushed

| File | Why |
|---|---|
| `token.json` | Schwab OAuth token. Only its creation time may be read, to predict the 7-day re-login |
| `.env` | Anthropic, Finnhub and `SEC_USER_AGENT` secrets |
| `signal_state.json` | S1 runtime state. Derived; re-seed with `seed_signal_state.py` against the master |
| `edgar_cache\`, `valuation_cache\` | Derived caches. A count-only check may read them; nothing edits them by hand |
| `logs\inputs_<date>.jsonl` | What the model was shown, positions included. Local. Read only to answer "what did the model see", never as account data |
| `logs\decision_journal.tsv`, `logs\thesis_registry.tsv` | Rob's decisions and reasons (DP-3C-bi). Local. Read only to report what is still owed (F-7); never quoted into a public file |
| `venv\` | Environment |

**Personal data never enters a tracked file** (DP-3C-bi). That covers which names are held and in which account, share counts, cost, and the reasons for buying or selling.

Before any commit:
- screen the staged diff for account names and trade words. The command is in each commit runbook, e.g. `claude/DP-V4_ValueCard_TTM_2026-10-24.md` §8, and it is not quoted here, so this file never trips it;
- then commit by path. Never use `git add -A`.

Lines that only repeat an account label a file already carries (e.g. `rulings.py`'s DP-3C-av text) are expected hits.

---

## 2 · Tier 1: the boot set (start of every session)

| # | File (location) | Role | How to read it |
|---|---|---|---|
| 1 | `docs\analyst_notes_2026-11-07.md` | **The record (G6), Phase 4a.** Local only, excluded from git (DP-3C-bu). `docs\analyst_notes_2026-10-09.md` is the frozen Phase 3-C record: read it only to look something up, never append to it | About 90 KB. Read the header, the last three or four dated entries, and `# Upcoming — CURRENT` at the end |
| 2 | The latest review in the project: `claude/Phase4a_MonitoringReview_<date>.md`, plus any later rulings, pre-registration or runbook doc | Current findings, owed items, the Standing line | Whole, including addenda |
| 3 | `python rulings.py --standing` (Claude runs it on a scratch copy of `rulings.py`) | The standing rulings registry. The notes' Standing line is a summary; the registry governs | Whole |
| 4 | `claude/Phase3C_ExitReview_2026-11-07.md` §7–§8 (project) | **The Phase 4a mandate**: DP-3C-bq..bu, the no-prompt-change rule, the watchlist era rule and what 4a contains. It replaces the Phase 3-C kickoff in this row | §7 and §8 |
| 5 | `docs\Daily_Workflow_v9_1_Phase4a.docx` | The operating procedure, **v9.1 (written 12-08, effective 12-09)**. It covers value.bat 7c–7e, PR-6, DP-V16..V19, era W3, the F-19 lesson (R-3), 23/5 trading (DP-V28) and the 4b rehearsal (step 1b). Every change from v9.0 is tracked in `docs\Daily_Workflow_v9_1_Phase4a_redline.docx` beside it | §3, §6, §11, §22 on any session; the rest as needed |

The Phase 3-C kickoff prompt and the 3-B closeout memo move to §3 2F. They are history, read only to revisit a closed question.

### 2.1 · Boot checks (before any review work; each takes one listing)

Each check exists because the gap it catches has happened.

| # | Check | How | Caught by it, had it existed |
|---|---|---|---|
| B1 | **The record is current:** the notes master's last dated entry is the last session that has a review | Compare the last `## <date>` heading with the latest review in the project | F-22 (11-18 … 11-30) |
| B2 | **The registry is current:** every DP number cited as RULED in a review since the last session is in `rulings.py` | Grep the registry for each | DP-V21..V23, R-a (11-30) |
| B3 | **Git state:** what is committed, what is pushed, what is staged but not applied | `.git\logs\HEAD`; `refs\heads\main` against `refs\remotes\origin\main`; the folders in `Retired\patches\staged\` | The patch chain left unapplied 11-21 → 11-30; six unpushed commits on 11-30 |
| B4 | **No lost exhibit:** every `value_card_<date>.json` has its `implied_return_<date>.md` in the root or `exhibits\archive\` | Two listings (until the proposed F-21 guard lands) | F-21 (lost 11-05/06, found 11-30) |
| B5 | **The evening chain ran in order:** file times of closes → scan → review → value → report-copy save | Device mtimes | The 11-23 cohort never pasted; the late 11-27 card |
| B6 | **The 4b rehearsal ran every session and was read:** a `logs\shadow_4b_<date>.jsonl` for every session since the RR-1 restart (2026-12-18, DP-V41), each written once (no date re-run), and a `rehearsal_report_<date>.md` after the newest, read with `--since` the restart date | Listing of `logs\` and the root; the readout's RR-1 line | 12-11..12-15 not rehearsed; the 12-16 RR-1 FAIL unread for two days (F-31) |

Each failed check is reported in the session's verdict, never fixed silently.

---

## 3 · Tier 2: add-ons by session type

### 2A · Daily monitoring and closing review (Workflow step 8)

**Before the session**, the evening block (Workflow v9.1 §3) has run in order:
1. paste and save;
2. `enter_closes --catch-up`, then the departing-names line;
3. `scan.bat`;
4. `run_daily_review.bat`;
5. `value.bat`;
6. the Excel refresh of the report copy.

| File | Notes |
|---|---|
| `logs\claude_equity_bot_tracker.xlsx` | **THE MASTER. The monitoring input** |
| `logs\signals_<date>.log` and the previous session's log | The cross-check, and the log that carries last night's closes for Check F |
| `signal_scan_<date>.md` | Must exist and be written **before** the review. Since F-5 (c) it carries the outcome_sanity summary (Checks F, G, H, I), so the console is needed only when the banner names a step with findings |
| `feed_consistency_<date>.md` | Reports only: feed EPS vs P/E (ZERO / GAP …), DQ stability over 10 sessions |
| `near_miss_registry.md`, `actionable_registry.md`, `monitor_strip.md` | KEEP-70, the gate-cleared ledger, H4's near-miss view, the PR arm counts (PR-6 included), G1, the WS1 context |
| `e4_counter.md` | CLOSED at the exit; context only |
| `h4_dq_threshold_baseline.md` and the six `h1_lag_trace_{WMT,GM}{,_3B,_raw_3B}.md` | H4; the G1 tracers |
| `value_card_<date>.md` and `.json` | What changed; the decision card; DP-V2's ledger (§4, `regen` rows since F-21); panels 2d (own r), 2e (capital and credit), 2f (implied move), 2g (portfolio risk) |
| `cost_of_equity_<date>.md/.json`, `implied_vol_<date>.md/.json`, `portfolio_risk_<date>.md/.json` | The exhibits behind 2d, 2f and 2g. Context only (DP-V1) |
| `ttm_eps_<date>`, `earnings_calendar_<date>`, `sec_data_audit_<date>` | Context beside the class (DP-V3, DP-V6) |
| The last lines of `logs\outcome_close_repairs.log`; `logs\formula_repairs.log` if changed | Every close entered, settled or repaired since the last session, with UNGUARDED marked |
| `logs\instrument_readings.json` | The readings ledger |
| `tracker_with_registry.xlsx` | Secondary. **Check that step 7 ran:** cached returns present, Dashboard B53/B54 filled, a Value Card sheet dated today |
| *For a full re-run:* every `logs\signals_*.log`, including the month folders | `scan.bat` reads them recursively (8,000+ Check F comparisons). A November-only re-run is a valid partial check; say which |

**Checks the session makes:**
1. Cross-check N/N; era `A-S1D2-B1-E1`; the trail audit and the advisory guard clean.
2. Check F: no MATERIAL item from last night's closes. Check G 0. **Check H 0 due-but-blank.** Check I: formulas canonical, cache matched, and formula coverage (rows left before the K-N block ends; F-9).
3. `signal_scan_<date>.md` predates the review; no STALE or ABSENT line; the banner names any step with findings.
4. **Evening closes:** a sub-cent close is the signature of a provisional evening print (F-19). The next morning's Check F catches run names only; departed names are UNGUARDED and need an outside Close.
5. No arm printed anything but a count. A one-time read is never taken inside a review.
6. DR's lines read: the OPEN GAP block (held names), the 2f liquidity-screen line, and the "as recorded" headline r (DP-V16).
7. Held-set changes since the last session, and every directional row's executability, are listed as owed to the journal (F-7). The reasons are Rob's.
8. **Re-run on scratch copies:** the cross-check, `outcome_sanity`, and `repair_return_formulas.py` as a dry run ("Nothing to do"). Run the selftests of any module changed since the last session.

### 2B · One-time reads (DP-V2's read; any PR arm at its read date; V0 formations from 2026-12-31)

Everything in 2A, plus:
- the pre-registration doc;
- the ruling in `rulings.py`;
- the read-protection rule (DP-3C-bb, `rulings.read_protection`);
- a **runbook written before the read**.

**Rules:**
- Nothing outcome-bearing is read until Rob says go.
- Each read is taken once and recorded in `logs\instrument_readings.json`.
- An INCONCLUSIVE at the read date is final.
- State any row that exists only because of an after-the-fact decision (e.g. DP-V2's six `regen` rows under F-21), and its direction.

### 2C · Master repair and maintenance

The master, its newest backups (`logs\` and `logs\Retired\`), and both ledgers. The tools: `enter_closes.py`, `settle_precision.py`, `repair_outcome_close.py`, `repair_return_formulas.py`, `outcome_sanity.py`, `trading_calendar.py`.

**Rules:**
- Rehearse on a scratch copy.
- The device write goes through the tool, never an openpyxl save.
- A MATERIAL item needs an outside official Close (and Adj Close) with a `--source-note`.
- `--force` only when the close is verified twice (the NVDA 11-20 precedent).
- Departed names' cells are UNGUARDED: enter them only after an outside check.

### 2D · Valuation layer (DP-V1: nothing reaches the prompt, a gate or the risk engine)

| Part | Files |
|---|---|
| `value.bat` | In run order: paste guard (0); quote dump (1); band_price (2); value_anchor (3); implied_return (4); earnings calendar (6); TTM (7); SEC audit (7b); cost of equity (7c); implied vol (7d); portfolio risk (7e); **then the card (5) and its sheet (5b), last**, because the card reads every exhibit before it |
| Modules | `value_card.py`, `implied_return.py`, `value_anchor.py`, `band_price.py`, `sec_facts.py`, `ttm_eps.py`, `earnings_calendar.py`, `sec_data_audit.py`, `corpfin.py`, `beta_probe.py`, `cost_of_equity.py`, `implied_vol.py`, `portfolio_risk.py` |
| Inputs and caches | `quote_dump.json` (only `eps` and `divYield` are used); `valuation_cache\` (DGS10 and spreads, betas, SEC facts); `v0_universe_2026-11-21.json` (frozen; DP-V22) |
| Exhibits | Dated, in the root (3 newest sessions) and `exhibits\archive\`. **`value_card` reads every `implied_return` in both places. Archive old exhibits; never delete them** (F-21) |
| Timing | In the standard order `value.bat` runs after the closes (15:15 CT at the earliest), so 2f reads closing marks and says so (DP-V18). That is expected, not a finding. The headline r uses the yield released before the session (DP-V16), so the run time no longer moves it |
| Docs | The DP-V4..DP-V23 docs in the project; `claude/V0V1_LongHorizonValuation_PreRegistration_DRAFT_2026-11-21.md` (R3, R4 and R6 still open) |

### 2E · Repo and housekeeping

- `.gitignore`, `.git\info\exclude` (the notes masters), and `git status --short`.
- The latest clean-up script and its manifest. `Retired\patches\cleanup_2026-12-16.py` (successor to 11-30's) is the model: dry run, then APPLY; it moves and never deletes; it writes an undo script. **Run it weekly** (Fridays, or the last session of the week), so the root keeps three sessions of exhibits.
- `Retired\patches\staged\` (applied folders move to `backups\staged\` at the next clean-up).
- Workflow v9.1 §22 governs.
- One git command at a time, in Command Prompt, not PowerShell.

### 2F · History (only to revisit a closed question)

- `prompts\Phase3C_Kickoff_Prompt.md` (the 3-C mandate and exit clause).
- `docs\Phase 3-B docs\Phase3B_Closeout_Memo.md` (3-B dispositions, the measurement lesson).
- `docs\Phase 3-C docs\` (E4 pre-registrations, the frozen tier table, 3-C rulings).
- `docs\analyst_notes_2026-10-09.md` (frozen 3-C record).
- `Retired\` (retired harnesses).

### 2G · Watchlist or holdings change

- `main.py` (CRLF; the dated blocks above `WATCHLIST_SCOUT`).
- `rulings.py` (the era constant and the ruling).
- The journal commands (DP-3C-bi).
- The departing-names line in the evening block, and `prune_signal_state.py` after their last +20d.

**Before any new name runs:** check for a conflict of interest (the DP-V14 precedent: the model and the reviewer are Anthropic's). A held → scout move changes the prompt class: rows across it are not prompt-comparable (the CORN caveat; DP-3C-ap split).

---

## 4 · Map: who writes what

| Runner / tool | Writes |
|---|---|
| `run_daily.bat` (09:30 CT) | `run_guard.py` first: it refuses a non-session, a declared no-run day (`trading_calendar.BOT_ABSENT`) or a second run, asks for CONTROL if `EQUITY_EDGAR` is not 1, and warns on a late start. Then `logs\signals_<date>.log`, `logs\inputs_<date>.jsonl`, `paste_today.tsv`, `signal_state.json` and the history files |
| Rob, in Excel (step 2) | The day's rows in the master (paste, drag K:N, save). The K-N block is pre-filled to row 4000 (F-9) |
| `enter_closes.py --catch-up` (step 3) | The master's H/I/J cells for every settled session still blank, PRECISION settles, cached returns, a timestamped backup, `logs\outcome_close_repairs.log`. It refuses an unpasted cohort and checks each target cell exists (guard b) |
| `scan.bat` (step 4) | `signal_scan_<date>.md` (with the outcome_sanity summary), `feed_consistency_<date>.md`, the console (calendar selftest, cross-check, outcome_sanity, trail audit, advisory guard) and a banner that names each step with findings |
| `run_daily_review.bat` (step 5) | `chain_check.py` first; then the six H1 traces, H4, both registries, `monitor_strip`, `e4_counter.md`, `logs\instrument_readings.json`, and a rebuilt `tracker_with_registry.xlsx` |
| `value.bat` (step 6) | The steps in §3 2D; `value_card_<date>.md/.json` and the Value Card sheet (5b); `cost_of_equity_`, `implied_vol_` and `portfolio_risk_<date>` (.md/.json) |
| Excel refresh (step 7) | The report copy's formula cache |
| `decision_journal.py` (Rob) | `logs\decision_journal.tsv` and `logs\thesis_registry.tsv` |
| `prune_signal_state.py` (Rob) | Departed names out of `signal_state.json`, with a backup |

---

## 5 · Conventions a new session must not relearn

**Data and procedure**
- **The formula cache.** Any openpyxl save blanks Excel's cached results. Step 7 restores them. Compute from the Price columns wherever possible.
- **K–N formulas measure from the signal price** (column G). The block is pre-filled to row 4000; extend it before the data reaches it (F-9; about 12-29 at 30 rows a session).
- **Closes are entered after 16:15 ET and can still be provisional** (F-19). A sub-cent close is the tell. The master holds official unadjusted closes; the log series can be back-adjusted after a distribution (SND, F-17), so Check F items are adjudicated against an outside Close, never by digit signature alone.
- **Bot-absent sessions** are declared in `trading_calendar.BOT_ABSENT` before they happen. One added afterwards is an AMENDMENT (the TG/TG2 precedent).
- **One-time reads are protected in code** (DP-3C-bb).
- **The phase token stays `[PHASE 3-C DRY RUN]`** and the era `A-S1D2-B1-E1` (Workflow v9.1, "READ THIS FIRST"). Parsers read it; renaming it is its own change.
- **`main.py` is CRLF.** Check line endings after any edit.

**Instruments**
- **Channels:** `confidence_raw` → `confidence` (operative), with `confidence_blend` alongside; FLOOR 35. A blend-margin line on an admitted row is recorded with no disposition (WS1 descoped).
- **BUY confidence is not a conviction ranking** (DP-3C-w, POSITIVE at the exit). Never read 70 vs 74 as stronger or weaker.
- **Arms print counts only** until their read dates. PR-1..PR-3, PR-5 and PR-6 truncate at a Phase 4b go-live (DP-3C-bf).
- **DP-V2** is a counterfactual, counts only, stop 2026-12-31. Rows resting on a regenerated exhibit print `regen` (F-21, DP-V24).

**The record**
- **Every session ends with its splice** in `docs\analyst_notes_2026-11-07.md`, the same session or the next (Workflow v9.1 §11). A review in the project is not the record (F-22).
- **Upcoming is a single block,** replaced, never appended beside. The superseded block is stamped in place.
- **Corrections are dated and attributed,** never silent. Inconvenient findings are flagged, and a ruling that moves a count says which way.
- **Rob's words are quoted verbatim** with time; reasons go to the journal (local), and only public context goes to the registry (DP-3C-bi).
- **Verification taxonomy:** `[V]` verified this session, `[R]` from the record, `[?]` needs confirmation. Conclusions first.

---

## 6 · Standing constraints (as of 2026-12-01)

| Constraint | Status |
|---|---|
| **T1, advisory only** | **Permanent** (DP-T1, 2026-09-16) |
| **Era / generator** | `A-S1D2-B1-E1`; `claude-sonnet-4-6` (pinned; retirement not before 2027-02-17) |
| **Phase** | 3-C CLOSED (DP-3C-bq). **4a OPEN, no prompt change** (DP-3C-br). The 4b pre-registration is a draft (G-1/G-2/G-3) |
| **Watchlist** | **Era W3 from 2026-11-23** (DP-V25, staged 12-01). 31 names, 3 of them held (which ones is in the local notes, not here). ANT not run (DP-V14). CBRS out (DP-V15; unguarded cells to 12-21). The W2 six unguarded to 12-07 |
| **KEEP-70** | Episode basis (DP-3C-y). 26/51 = 51.0%, NOT SUPPORTED, KNIFE-EDGE. The gate does not move (DP-3C-au) |
| **H4** | PROMOTED; monitoring (46/101) |
| **Gate-cleared ledger** | 152 rows / 35 episodes; reading standard NONE (DP-3C-l) |
| **Prospective arms** | PR-1..PR-3, PR-5 and PR-6 (from 11-19) counting, BLIND; PR-4 report-only |
| **Valuation** | Off-prompt (DP-V1). DP-V2 counterfactual: n met only with 6 `regen` rows (F-21); its single read waits on a runbook and Rob's go; stop 12-31. The class reads r = rRF + RPM, the yield released before the session (DP-V8, DP-V16). V0/V1 drafted (DP-V20..V23); first formation 2026-12-31 |
| **Held fixed** | WS1 DESCOPED; the ±3% band not re-baselined; the frozen tier table not re-cut |

`python rulings.py --standing` governs where this table and a ruling disagree.

---

## 7 · Paste-ready opener, and how a session ends

> **Phase 4a session: [monitoring review for <dates> / one-time read <name> / master repair / valuation build / watchlist change / housekeeping].**
> Files: linked computer, read per Session Manifest v3 (Tier 1 + Tier 2<x>); run the boot checks (§2.1) first.
> Goal: [one line].
> State in force: advisory-only, permanently (DP-T1); era **A-S1D2-B1-E1**; Phase 4a, no prompt change (DP-3C-br); watchlist era W3; arms blind; DP-V1.

**A session is finished when all four exist:**
1. The review (or ruling or runbook) in the project.
2. **Its dated entry spliced into `docs\analyst_notes_2026-11-07.md`** (backup first, hash-verified).
3. A replacement `# Upcoming — CURRENT` block, with the previous one stamped SUPERSEDED.
4. Any new ruling transcribed into `rulings.py` (staged), or listed as owed in the Upcoming block.

---

## 8 · Housekeeping for this manifest

1. v2 stays at `docs\Phase 3-C docs\Phase3C_Session_Manifest_v2.md`, with a SUPERSEDED line at its top (2026-12-01). The next clean-up may move it to `docs\Archived\` with `git mv`.
2. ~~Daily Workflow v9.1 is owed.~~ **Closed 2026-12-08:** v9.1 is written (`docs\Daily_Workflow_v9_1_Phase4a.docx`, with its redline). It points to this manifest for the boot checks (B1–B5) rather than copying them. v9.0 stays in `docs\` until the next clean-up moves it to `docs\Archived\` with `git mv`.
3. **Keep this manifest current.** Add a row whenever a runner starts writing a new exhibit, and update §6 at each ruling. B2 checks the registry; nothing checks this file except the next session's read of it.

*Advisory-only · no orders · not financial advice.*

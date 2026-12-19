#!/usr/bin/env python3
"""cleanup_2026-12-16.py -- claude-equity-bot -- Phase 4a close-out tidy.

Successor to Retired\\patches\\cleanup_2026-11-30.py, with the same discipline
(Daily Workflow v9.1 section 22; Session Manifest v3 section 3 2E): a DRY RUN by
default, a manifest of every action, APPLY only with Excel closed, and an undo
script for every move. Archive, never delete: NOTHING IS DELETED. Safe to re-run:
it moves only what its rules select, and leaves name conflicts and tracked files
alone. Written read-only from the device listing of 2026-12-16 and rehearsed on a
replica of that tree (claude/Phase4a_CloseOut_Runbook_2026-12-16.md, section 3).

RUN IT FROM THE PROJECT ROOT (close Excel first; not while a runner is running)
    python Retired\\patches\\cleanup_2026-12-16.py          DRY RUN: writes a manifest, changes nothing
    python Retired\\patches\\cleanup_2026-12-16.py APPLY    performs it and writes undo_cleanup_<stamp>.bat

WHAT IT DOES (A..G as on 11-30, with the changes marked NEW)
  A. Dated exhibits older than the three newest sessions -> exhibits\\archive
     ("sessions" = the three newest signal_scan_<date>.md in the root). Families
     as on 11-30, plus NEW: rehearsal_report_ (.md) and candle_probe_ (.md and
     .json, stamped <date>_<HHMM>). The stamped quote_dump_*.json beyond the
     newest three. Readers re-checked 2026-12-16 against the device code:
       - value_card reads implied_return_<d>.md from the root AND exhibits\\archive;
       - shadow_4b.calendar_event reads earnings_calendar_*.json from both;
       - chain_check needs only the previous session's value_card_<d>.md;
       - rehearsal_report rebuilds from logs\\shadow_4b_*.jsonl, never from an
         older rehearsal_report_<d>.md;
       - candle_probe writes its exhibits and reads none back.
  B. Source backups (*.bak, *.bak-*) in the root     -> Retired\\patches\\backups
  C. Spent commit-message files (commit_msg_*.txt)   -> Retired\\patches\\backups\\commit_msgs
  D. Applied patch folders in Retired\\patches\\staged -> Retired\\patches\\backups\\staged.
     NEW: only the folders on the APPLIED list below, each with its evidence. A
     folder not on the list is LEFT IN PLACE and reported (11-30 moved every one).
  E. logs\\
     E1. master backups older than the two newest -> logs\\Retired
     E2. signals_<date>.log of a COMPLETED month -> logs\\<MM> <Month> Signals.
         On 12-16 this is November (December runs exist). Every reader that
         needs history walks the month folders (signal_logs.discover,
         outcome_sanity, enter_closes, feed_consistency); the readers of the
         newest log only (earnings_calendar, prune_signal_state, quote_dump,
         ttm_eps, sec_data_audit, value_anchor) still find December loose.
     E3. spent paste files (paste_<date>.tsv in the root) -> logs\\Retired
  F. docs\\: NEW: the superseded Daily_Workflow_v9_0_Phase4a.docx -> docs\\Archived,
     only while v9.1 is present (Session Manifest v3 section 8 item 2).
  G. .gitignore: NEW patterns candle_probe_*.md, candle_probe_*.json and
     rehearsal_report_*.md (generated exhibits that show in git status today).
     Original kept for the undo.
  H. NEW: spent run artifacts in the root -> Retired\\patches\\backups (where the
     10-14 manifests already are): earlier clean-ups' cleanup_manifest_*.txt
     and undo_cleanup_*.bat stamped before 2026-12-16 (never this script's own
     runs, so a second APPLY cannot park the first one's undo); and the zero-byte file named
     "python" (written 2026-12-09 19:16, almost certainly a stray redirect) ->
     Retired\\patches\\backups\\strays, only while it is still zero bytes.
     A moved undo script refuses to run where it lands (it checks for main.py
     beside itself): move it back to the root first to use it.
  I. NEW: Claude outputs\\ (the local Project mirror; no code reads it): the
     Phase 3-C documents -> Claude outputs\\Phase 3-C. "Phase 3-C" = a date in the
     name before 2026-11-07 (the exit ruling), or Phase3C in the name, or the
     three undated Phase 3-C helpers listed in I_PHASE3C. reference_*.csv stays
     (sec_data_audit --reference points at this folder). Phase 4a documents stay
     where they are.

WHAT IT NEVER TOUCHES
  Any .py module or runner in the root; anything git tracks (a tracked file is
  LEFT IN PLACE and reported, never moved); .env; token.json; signal_state.json;
  quote_dump.json; paste_today.tsv; v0_universe_*.json; the master and its two
  newest backups; logs\\exit_readings.json; logs\\instrument_readings.json;
  logs\\outcome_close_repairs.log; logs\\formula_repairs.log; logs\\decision_journal.tsv;
  logs\\thesis_registry.tsv; logs\\inputs_*.jsonl and logs\\shadow_4b_*.jsonl (the
  rehearsal replays and reads them loose); the Phase 3-C exit write-ups
  (e4_exit_read_2026-11-07.md and its two companions); the current exhibits;
  any Office lock file (~$*); docs\\analyst_notes*.md (DP-3C-be / DP-3C-bu);
  docs\\note splices\\; Daily_Workflow_v9_1 and its redline; edgar_cache\\;
  valuation_cache\\; venv\\; __pycache__\\; .git\\; .github\\.

Advisory-only - no orders - not financial advice.
"""
import datetime as dt
import fnmatch
import os
import re
import shutil
import subprocess
import sys

NAME = "cleanup_2026-12-16.py"
EXH = os.path.join("exhibits", "archive")
BAK = os.path.join("Retired", "patches", "backups")
MSGS = os.path.join(BAK, "commit_msgs")
STRAYS = os.path.join(BAK, "strays")
STAGED = os.path.join("Retired", "patches", "staged")
STAGED_BAK = os.path.join(BAK, "staged")
LOGRET = os.path.join("logs", "Retired")
DOCARC = os.path.join("docs", "Archived")
CO = "Claude outputs"
CO_P3C = os.path.join(CO, "Phase 3-C")

KEEP_SESSIONS = 3
KEEP_QUOTE_DUMPS = 3
KEEP_MASTER_BACKUPS = 2
PHASE_4A_OPENED = "2026-11-07"       # DP-3C-bq / -br, the exit ruling

FAM_MD = ("band_price", "implied_return", "value_anchor", "signal_scan",
          "feed_consistency", "sweep", "damper_shadow", "rehearsal_report")
FAM_BOTH = ("value_card", "ttm_eps", "earnings_calendar", "sec_data_audit", "hood_gap_probe",
            "cost_of_equity", "implied_vol", "portfolio_risk", "beta_probe", "event_probe",
            "candle_probe")
EXHIBIT_RE = re.compile(r"^(?P<fam>%s)_(?P<rest>\d{4}-\d{2}-\d{2}[A-Za-z0-9_\-]*)\.(?P<ext>md|json)$"
                        % "|".join(FAM_MD + FAM_BOTH))
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
SESSION_RE = re.compile(r"^signal_scan_(\d{4}-\d{2}-\d{2})\.md$")
QD_RE = re.compile(r"^quote_dump_(\d{8}_\d{6})\.json$")
MB_RE = re.compile(r"^claude_equity_bot_tracker_backup_(\d{4}-\d{2}-\d{2}_\d{6})\.xlsx$")
LOG_RE = re.compile(r"^signals_(\d{4})-(\d{2})-(\d{2})\.log$")
PASTE_RE = re.compile(r"^paste_\d{4}-\d{2}-\d{2}\.tsv$")
RUN_ARTIFACT_RE = re.compile(r"^(cleanup_manifest_\d{8}_\d{6}(_\d+)?\.txt|undo_cleanup_\d{8}_\d{6}(_\d+)?\.bat)$")
DATE_STAMP_RE = re.compile(r"_(\d{8})_\d{6}")
H_BEFORE = "20261216"                # this script's own runs are never moved by section H
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")

# D. Staged folders verified applied on 2026-12-16 (read-only): each is committed
# (git reflog, main = origin/main = 6f28bcb3, pushed 2026-12-10 17:28 CT), and the
# newest copy of every file in the 12-04 and 12-10 folders has the byte size of the
# live file. Earlier folders' files were superseded by later committed versions.
APPLIED = {
    "2026-12-01_REG": "commit 'rulings: era W3 (DP-V25) ...' 2026-12-01",
    "2026-12-02_MCDKO": "commit 'Watchlist: add MCD and KO ...' 2026-12-02",
    "2026-12-02_VHT_SUG": "commit 'Watchlist: remove VHT; turn off the ticker suggester' 2026-12-02",
    "2026-12-04_DPV2READ": "commit 'DP-V2 read tool (DP-V26) ...' 2026-12-04; dpv2_read.py, value_card.py sizes = live",
    "2026-12-08_CI_SELFTESTS": "commit 'DP-V29..V33 ...' 2026-12-08; ci.yml size = live",
    "2026-12-08_R1_JUNETEENTH": "commit 'R-1: Juneteenth ...' 2026-12-08; superseded by R-1b (12-10)",
    "2026-12-09_ROTH_ONLY": "commits 'DP-V34 ...' 2026-12-09; superseded by the 12-10 batch",
    "2026-12-10_FIXES": "commit 'F-28/DP-V36 ...' 2026-12-10; all six .py sizes = live",
    "2026-12-10_SIGNAL_SCAN": "commit 'signal_scan: a row without a D block ...' 2026-12-10; size = live",
}

F1_DOCS = ["Daily_Workflow_v9_0_Phase4a.docx"]

GITIGNORE_ADD = ["candle_probe_*.md", "candle_probe_*.json", "rehearsal_report_*.md"]

# I. Undated Phase 3-C helpers in Claude outputs\ (dated by the record, not the name).
I_PHASE3C = ["diag_form4.py", "purge_replacements.txt", "repo_purge_history_v2.bat"]
I_KEEP_RE = re.compile(r"^reference_.*\.csv$", re.I)

# Belt and braces: whatever the rules above select, these are never moved.
PROTECTED = {p.lower() for p in (
    ".env", "token.json", "signal_state.json", "quote_dump.json", ".gitignore", "paste_today.tsv",
    os.path.join("logs", "claude_equity_bot_tracker.xlsx"),
    os.path.join("logs", "exit_readings.json"),
    os.path.join("logs", "instrument_readings.json"),
    os.path.join("logs", "outcome_close_repairs.log"),
    os.path.join("logs", "formula_repairs.log"),
    os.path.join("logs", "decision_journal.tsv"),
    os.path.join("logs", "thesis_registry.tsv"),
    "e4_exit_read_2026-11-07.md", "exit_read_registry_2026-11-07.txt",
    "damper_rebase_table_2026-11-07.md", "v0_universe_2026-11-21.json",
    os.path.join("docs", "Daily_Workflow_v9_1_Phase4a.docx"),
    os.path.join("docs", "Daily_Workflow_v9_1_Phase4a_redline.docx"),
)}
PROTECTED_TOP = {"edgar_cache", "valuation_cache", "venv", "claude outputs", ".git", ".github",
                 "__pycache__"}


class Run:
    def __init__(self, apply):
        self.apply = apply
        base = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        self.stamp, k = base, 1
        while any(os.path.exists(p % self.stamp) for p in
                  ("cleanup_manifest_%s.txt", "undo_cleanup_%s.bat",
                   os.path.join(BAK, "gitignore_%s.orig"))):
            k += 1                           # never overwrite an earlier run's undo script
            self.stamp = "%s_%d" % (base, k)
        self.manifest_path = "cleanup_manifest_%s.txt" % self.stamp
        self.undo_path = "undo_cleanup_%s.bat" % self.stamp
        self.n = dict(moved=0, kept=0, missing=0, conflict=0, tracked=0, failed=0, edited=0)
        self.tracked = set()
        self.tracked_dirs = set()
        self.mf = open(self.manifest_path, "w", encoding="utf-8", newline="\r\n")
        self.undo = None
        self.undo_lines = []
        if apply:
            self.undo = open(self.undo_path, "w", encoding="ascii", newline="\r\n")
            u = self.undo
            u.write("@echo off\nsetlocal EnableExtensions\n")
            u.write("REM Reverses %s run %s. Run it from the project root.\n" % (NAME, self.stamp))
            u.write("REM Each line moves a file or folder back only if it is still where the\n")
            u.write("REM clean-up put it and nothing has taken its old place. Close Excel first.\n")
            u.write("REM Moves are undone newest first.\n")
            u.write('cd /d "%~dp0"\n')
            u.write('if not exist "main.py" (echo   REFUSING: run from the project root & exit /b 1)\n')
            u.flush()

    # ---- output -----------------------------------------------------------
    def log(self, line=""):
        self.mf.write(line + "\n")
        self.mf.flush()

    def head(self, title):
        print("--- " + title)
        self.log("== " + title)

    def undo_line(self, text):
        # Collected, then written newest-first at the end, so a folder created by
        # one move is emptied before anything that depends on it is reversed.
        self.undo_lines.append(text)

    # ---- checks -----------------------------------------------------------
    def load_tracked(self):
        try:
            out = subprocess.run(["git", "ls-files", "-z"], capture_output=True, check=True).stdout
        except (OSError, subprocess.CalledProcessError) as e:
            return "git ls-files failed (%s)" % e
        for p in out.decode("utf-8", "replace").split("\0"):
            if p:
                p = os.path.normpath(p).lower()
                self.tracked.add(p)
                d = os.path.dirname(p)
                while d:
                    self.tracked_dirs.add(d)
                    d = os.path.dirname(d)
        return None

    def is_tracked(self, rel):
        r = os.path.normpath(rel).lower()
        return r in self.tracked or r in self.tracked_dirs

    def guard(self, rel, allow_code=False, allow_top=None):
        r = os.path.normpath(rel)
        top = r.split(os.sep)[0].lower()
        if r.lower() in PROTECTED or (top in PROTECTED_TOP and top != (allow_top or "").lower()):
            return "PROTECTED"
        if os.path.basename(r).startswith("~$"):
            return "OFFICE LOCK FILE"
        if r.lower().endswith((".py", ".bat")) and os.sep not in r and not allow_code:
            return "CODE"
        if os.path.normpath(r).lower() in (self.manifest_path.lower(), self.undo_path.lower()):
            return "THIS RUN'S OWN MANIFEST OR UNDO SCRIPT"
        return None

    # ---- the one move primitive -------------------------------------------
    def move(self, src, dst_dir, new_name=None, allow_code=False, allow_top=None):
        base = new_name or os.path.basename(src)
        dst = os.path.join(dst_dir, base)
        why = self.guard(src, allow_code=allow_code, allow_top=allow_top)
        if why:
            self.log("  [keep ] %s  (%s -- never moved by a clean-up)" % (src, why))
            self.n["kept"] += 1
            return
        if not os.path.exists(src):
            self.log("  [none ] %s  (not present)" % src)
            self.n["missing"] += 1
            return
        if not (src + dst).isascii():
            self.log("  [keep ] %s  (non-ASCII name: the undo script could not name it -- move it by hand)" % src)
            self.n["kept"] += 1
            return
        if self.is_tracked(src):
            self.log("  [TRKD ] %s  (git tracks it -- LEFT IN PLACE; tracked files move only as git mv)" % src)
            self.n["tracked"] += 1
            return
        if os.path.exists(dst):
            self.log("  [CONF ] %s  -> %s already exists -- LEFT IN PLACE" % (src, dst))
            self.n["conflict"] += 1
            return
        if self.apply:
            try:
                os.makedirs(dst_dir, exist_ok=True)
                os.rename(src, dst)          # same volume; never overwrites on Windows
            except OSError as e:
                self.log("  [FAIL ] %s  (%s -- open in Excel or locked?)" % (src, e))
                self.n["failed"] += 1
                return
            s, d = win(src), win(dst)
            self.undo_line('if exist "%s" if not exist "%s" (move "%s" "%s" >nul || echo   FAILED: %s)'
                           % (d, s, d, s, s))
        self.log("  [move ] %s  ->  %s%s" % (src, dst_dir + os.sep, "" if not new_name else new_name))
        self.n["moved"] += 1

    def keep(self, what, why):
        self.log("  [keep ] %s  (%s)" % (what, why))
        self.n["kept"] += 1

    def finish_undo(self):
        if not self.undo:
            return
        for line in reversed(self.undo_lines):
            self.undo.write(line + "\n")
        self.undo.write("echo   Undo complete. Re-check with: git status --short\n")
        self.undo.close()


def win(p):
    return p.replace("/", "\\")


def root_files():
    return sorted(f for f in os.listdir(".") if os.path.isfile(f))


# =========================================================================== #
def section_a(r):
    r.head("A. Dated exhibits older than the %d newest sessions -> %s" % (KEEP_SESSIONS, EXH))
    files = root_files()
    sessions = sorted({m.group(1) for f in files for m in [SESSION_RE.match(f)] if m})
    if len(sessions) < KEEP_SESSIONS:
        r.log("  [STOP ] fewer than %d signal_scan_<date>.md in the root -- section A skipped" % KEEP_SESSIONS)
        r.n["failed"] += 1
        return
    keep = set(sessions[-KEEP_SESSIONS:])
    r.log("  sessions kept in the root: %s" % ", ".join(sorted(keep)))
    print("    keeping sessions %s" % ", ".join(sorted(keep)))
    for f in files:
        m = EXHIBIT_RE.match(f)
        if not m:
            continue
        if m.group("fam") in FAM_MD and m.group("ext") != "md":
            continue
        newest = max(DATE_RE.findall(m.group("rest")))
        if newest >= min(keep):
            r.keep(f, "current: on or after the oldest of the %d newest sessions" % KEEP_SESSIONS)
        else:
            r.move(f, EXH)
    stamps = sorted((m.group(1), f) for f in files for m in [QD_RE.match(f)] if m)
    for i, (_, f) in enumerate(stamps):
        if i >= len(stamps) - KEEP_QUOTE_DUMPS:
            r.keep(f, "one of the %d newest stamped quote dumps" % KEEP_QUOTE_DUMPS)
        else:
            r.move(f, EXH)
    r.keep("quote_dump.json", "the live dump")
    r.log()


def section_b(r):
    r.head("B. Source backups (*.bak, *.bak-*) -> " + BAK)
    hits = [f for f in root_files() if fnmatch.fnmatch(f, "*.bak") or fnmatch.fnmatch(f, "*.bak-*")]
    if not hits:
        r.log("  (none)")
    for f in hits:
        r.move(f, BAK)
    r.log()


def section_c(r):
    r.head("C. Spent commit-message files -> " + MSGS)
    hits = [f for f in root_files() if fnmatch.fnmatch(f.lower(), "commit_msg_*.txt")]
    if not hits:
        r.log("  (none)")
    for f in hits:
        r.move(f, MSGS)
    r.log()


def section_d(r):
    r.head("D. Applied patch folders (verified list only) -> " + STAGED_BAK)
    if not os.path.isdir(STAGED):
        r.log("  (no %s)" % STAGED)
        r.log()
        return
    folders = sorted(d for d in os.listdir(STAGED) if os.path.isdir(os.path.join(STAGED, d)))
    if not folders:
        r.log("  (none)")
    for d in folders:
        src = os.path.join(STAGED, d)
        if d not in APPLIED:
            r.keep(src, "NOT on the verified-applied list -- check it is applied, then move it by hand")
            continue
        r.log("    evidence: %s" % APPLIED[d])
        for root, _, fs in os.walk(src):
            for f in sorted(fs):
                r.log("    holds %s" % os.path.join(root, f))
        r.move(src, STAGED_BAK)
    r.keep(STAGED, "the folder itself stays for the next patch")
    r.log()


def section_e(r):
    r.head("E1. logs\\ : master backups older than the %d newest -> %s" % (KEEP_MASTER_BACKUPS, LOGRET))
    r.keep(os.path.join("logs", "claude_equity_bot_tracker.xlsx"), "LIVE MASTER")
    names = sorted(f for f in os.listdir("logs") if os.path.isfile(os.path.join("logs", f)))
    backups = sorted((m.group(1), f) for f in names for m in [MB_RE.match(f)] if m)
    for i, (_, f) in enumerate(backups):
        p = os.path.join("logs", f)
        if i >= len(backups) - KEEP_MASTER_BACKUPS:
            r.keep(p, "one of the %d newest restore points" % KEEP_MASTER_BACKUPS)
        else:
            r.move(p, LOGRET)
    for f in names:
        if fnmatch.fnmatch(f, "claude_equity_bot_tracker_backup_*.xlsx") and not MB_RE.match(f):
            r.keep(os.path.join("logs", f), "backup with an unusual name -- left for Rob")
    r.keep(os.path.join("logs", "exit_readings.json") + ", " + os.path.join("logs", "instrument_readings.json"),
           "exit and instrument records -- never moved")
    r.keep(os.path.join("logs", "inputs_*.jsonl") + ", " + os.path.join("logs", "shadow_4b_*.jsonl"),
           "the rehearsal replays and reads them loose")
    r.log()

    r.head("E2. logs\\ : signals logs of completed months -> logs\\<MM> <Month> Signals")
    loose = sorted((m.group(1) + "-" + m.group(2), f) for f in names for m in [LOG_RE.match(f)] if m)
    if not loose:
        r.log("  (no loose signals logs)")
    else:
        newest_month = loose[-1][0]
        r.log("  newest loose log: %s (its month, %s, stays loose)" % (loose[-1][1], newest_month))
        moved_any = False
        for ym, f in loose:
            if ym >= newest_month:
                continue
            mm = int(ym[5:7])
            r.move(os.path.join("logs", f), os.path.join("logs", "%02d %s Signals" % (mm, MONTHS[mm - 1])))
            moved_any = True
        if not moved_any:
            r.log("  (nothing to move: every loose log is from %s -- it moves once a later month's"
                  " run exists; re-run this script after that run)" % newest_month)
    r.log()

    r.head("E3. Spent paste files in the root -> " + LOGRET)
    hits = [f for f in root_files() if PASTE_RE.match(f)]
    if not hits:
        r.log("  (none)")
    for f in hits:
        r.move(f, LOGRET)
    r.keep("paste_today.tsv", "the live paste file")
    r.log()


def section_f(r):
    r.head("F. docs\\")
    v91 = os.path.join("docs", "Daily_Workflow_v9_1_Phase4a.docx")
    r.log("  F1. Superseded workflow -> " + DOCARC)
    for f in F1_DOCS:
        if not os.path.exists(v91):
            r.keep(os.path.join("docs", f), "v9.1 is not in docs\\ -- the workflow it supersedes stays")
            continue
        r.move(os.path.join("docs", f), DOCARC)
    r.keep("docs\\analyst_notes*.md", "DP-3C-be / DP-3C-bu: frozen history and the live 11-07 master stay put")
    r.keep("docs\\note splices\\, docs\\rebuild_notes.py, docs\\value_notes.html", "reference material")
    r.keep(v91 + " and its redline, docs\\Phase4a_Session_Manifest_v3.md", "current")
    r.log("  (tracked files such as docs\\Phase 3-C docs\\Phase3C_Session_Manifest_v2.md move only by git mv;"
          " see the runbook)")
    r.log()


def section_g(r):
    r.head("G. .gitignore")
    raw = open(".gitignore", "rb").read()
    text = raw.decode("utf-8")
    eol = "\r\n" if b"\r\n" in raw else "\n"
    have = {ln.strip() for ln in text.splitlines()}
    add = [p for p in GITIGNORE_ADD if p not in have]
    for p in GITIGNORE_ADD:
        if p in have:
            r.log("  [skip ] already ignored: " + p)
    if not add:
        r.log()
        return
    orig = os.path.join(BAK, "gitignore_%s.orig" % r.stamp)
    if r.apply:
        os.makedirs(BAK, exist_ok=True)
        shutil.copy2(".gitignore", orig)
        block = "" if text.endswith(("\n", "\r")) else eol
        block += ("# The 23/5 candle probe's and the 4b rehearsal's dated exhibits "
                  "(cleanup 2026-12-16)") + eol
        block += eol.join(add) + eol
        with open(".gitignore", "ab") as fh:
            fh.write(block.encode("utf-8"))
        r.undo_line('copy /Y "%s" ".gitignore" >nul' % win(orig))
    for p in add:
        r.log("  [edit ] .gitignore  + " + p)
    r.log("  (original kept as %s)" % orig)
    r.n["edited"] += 1
    r.log()


def section_h(r):
    r.head("H. Spent run artifacts in the root -> " + BAK)
    # Only EARLIER clean-ups' artifacts (stamped before this script was written), so a
    # second APPLY of this script never parks the first APPLY's undo script.
    hits = [f for f in root_files() if RUN_ARTIFACT_RE.match(f)
            and DATE_STAMP_RE.search(f).group(1) < H_BEFORE
            and f.lower() not in (r.manifest_path.lower(), r.undo_path.lower())]
    if not hits:
        r.log("  (no earlier clean-up manifests or undo scripts)")
    for f in hits:
        r.move(f, BAK, allow_code=f.lower().endswith(".bat"))
    if hits:
        r.log("  (a moved undo script refuses to run where it lands: move it back to the root to use it)")
    r.log("  H2. The stray zero-byte file named 'python' -> " + STRAYS)
    if os.path.isfile("python"):
        if os.path.getsize("python") == 0:
            r.move("python", STRAYS)
        else:
            r.keep("python", "NOT zero bytes any more -- left for Rob to look at")
    else:
        r.log("  [none ] python  (not present)")
        r.n["missing"] += 1
    r.log()


def section_i(r):
    r.head("I. Claude outputs\\ : Phase 3-C documents -> " + CO_P3C)
    if not os.path.isdir(CO):
        r.log("  (no %s)" % CO)
        r.log()
        return
    names = sorted(f for f in os.listdir(CO) if os.path.isfile(os.path.join(CO, f)))
    for f in names:
        p = os.path.join(CO, f)
        if I_KEEP_RE.match(f):
            r.keep(p, "reference file: sec_data_audit --reference points at this folder")
            continue
        dates = DATE_RE.findall(f)
        p3c = (f in I_PHASE3C or "phase3c" in f.lower()
               or (dates and max(dates) < PHASE_4A_OPENED))
        if p3c:
            r.move(p, CO_P3C, allow_top=CO)
        else:
            r.n["kept"] += 1                 # Phase 4a document: stays, not listed one by one
    r.log("  (Phase 4a documents, dated %s or later, stay in %s)" % (PHASE_4A_OPENED, CO))
    r.log()


# =========================================================================== #
def excel_check():
    """None when it is safe to APPLY, else the reason it is not."""
    locks = [os.path.join(d, f) for d in (".", "logs", "docs") if os.path.isdir(d)
             for f in os.listdir(d) if f.startswith("~$")]
    if locks:
        return "Office lock file(s) present: " + ", ".join(locks)
    if os.name != "nt":
        return None
    try:
        out = subprocess.run(["tasklist", "/fi", "imagename eq EXCEL.EXE"], capture_output=True,
                             text=True).stdout
    except OSError as e:
        return "could not check for Excel (%s)" % e
    return "Excel is running" if "excel.exe" in out.lower() else None


def main(argv):
    args = [a.upper().lstrip("-") for a in argv[1:]]
    if any(a not in ("APPLY",) for a in args):
        print(__doc__)
        return 2
    apply = "APPLY" in args
    for need in ("main.py", "signal_scan.py", ".gitignore", "logs", "docs",
                 os.path.join("Retired", "patches")):
        if not os.path.exists(need):
            print("\n  REFUSING TO RUN. This does not look like the claude-equity-bot root")
            print("  (expected main.py, signal_scan.py, .gitignore, logs\\, docs\\, Retired\\patches\\).")
            print("  Current directory: %s\n" % os.getcwd())
            return 1
    if apply:
        why = excel_check()
        if why:
            print("\n  REFUSING TO APPLY: %s. Save and close every workbook, then run again." % why)
            print("  (A dry run is still allowed.)\n")
            return 1
    r = Run(apply)
    err = r.load_tracked()
    if err:
        r.mf.close()
        print("\n  REFUSING TO RUN: %s. Every move checks that git does not track the file.\n" % err)
        return 1
    print("\n  MODE: %s" % ("APPLY   -- files will be moved (nothing is deleted)" if apply
                             else "DRY RUN -- nothing will be changed"))
    print("  Manifest: %s\n" % r.manifest_path)
    r.log("# claude-equity-bot clean-up 2026-12-16 -- run %s" % r.stamp)
    r.log("# mode: %s" % ("APPLY" if apply else "DRY RUN"))
    r.log("# git tracks %d files; a tracked file is never moved by this script" % len(r.tracked))
    r.log()
    for sec in (section_a, section_b, section_c, section_d, section_e, section_f, section_g,
                section_h, section_i):
        sec(r)
    n = r.n
    lines = ["moved/would move : %d" % n["moved"], "kept in place    : %d" % n["kept"],
             "not present      : %d" % n["missing"], "name conflicts   : %d" % n["conflict"],
             "tracked, skipped : %d" % n["tracked"], "files edited     : %d" % n["edited"],
             "failures         : %d" % n["failed"]]
    r.log("== SUMMARY")
    for ln in lines:
        r.log("  " + ln)
    r.mf.close()
    r.finish_undo()
    print()
    for ln in lines:
        print("  " + ln)
    print()
    if not apply:
        print("  DRY RUN only. Read %s, then re-run as:" % r.manifest_path)
        print("      python Retired\\patches\\%s APPLY" % NAME)
    else:
        print("  Done. Undo script: %s" % r.undo_path)
        print("  Next: selftest.bat, then python advisory_guard.py, then git status --short")
    print()
    return 1 if n["failed"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

#!/usr/bin/env python3
"""cleanup_2026-11-30.py -- claude-equity-bot -- root and folder tidy, end of November.

Same discipline as the 2026-10-14 clean-up and the 2026-11-07 script it replaces
(written, never run): Daily Workflow v9.0 section 22. A DRY RUN by default, a
manifest of every action, APPLY only with Excel closed, and an undo script for
every move. Archive, never delete: NOTHING IS DELETED. Safe to re-run: it moves
only what its rules select, and leaves name conflicts and tracked files alone.

RUN IT FROM THE PROJECT ROOT (close Excel first)
    python Retired\\patches\\cleanup_2026-11-30.py          DRY RUN: writes a manifest, changes nothing
    python Retired\\patches\\cleanup_2026-11-30.py APPLY    performs it and writes undo_cleanup_<stamp>.bat

WHAT IT DOES
  A. Dated exhibits older than the three newest sessions -> exhibits\\archive
     ("sessions" = the three newest signal_scan_<date>.md in the root). Families:
     band_price_, implied_return_, value_anchor_, signal_scan_, feed_consistency_,
     sweep_, damper_shadow_ (.md) and value_card_, ttm_eps_, earnings_calendar_,
     sec_data_audit_, hood_gap_probe_, cost_of_equity_, implied_vol_,
     portfolio_risk_, beta_probe_, event_probe_ (.md and .json); and the stamped
     quote_dump_*.json beyond the newest three.
     Why nothing daily loses an input (checked 2026-11-30 against the code):
       - value_card reads implied_return_<d>.md from the root AND exhibits\\archive;
       - value_card reads value_card_<prev>.json (the previous session only, F-14);
       - value_card reads ttm_eps_/earnings_calendar_/cost_of_equity_/implied_vol_/
         portfolio_risk_<d>.json for its OWN date only;
       - portfolio_risk reads cost_of_equity_<d>.json for its own date only;
       - chain_check needs only the previous session's value_card_<d>.md.
  B. Source backups (*.bak, *.bak-*) in the root     -> Retired\\patches\\backups
  C. Spent commit-message files (commit_msg_*.txt)   -> Retired\\patches\\backups\\commit_msgs
  D. Applied patch folders in Retired\\patches\\staged -> Retired\\patches\\backups\\staged
     (one folder at a time; staged\\ itself stays for the next patch). Every one
     was applied and committed by 2026-11-30 08:14 (git log: a5b58fe7, 1fb1c58a,
     6bec6365 and earlier). Their apply scripts' --rollback is superseded by git.
  E. logs\\
     E1. master backups older than the two newest -> logs\\Retired
     E2. signals_<date>.log of a COMPLETED month -> logs\\<MM> <Month> Signals,
         only once a top-level log from a later month exists. The newest log
         always stays loose: earnings_calendar.py and prune_signal_state.py read
         the newest logs\\signals_*.log without recursing. Every other reader
         (signal_logs.discover, outcome_sanity, enter_closes, decision_journal)
         walks the month folders. On 11-30 nothing moves here: November moves
         after the first December run (re-run this script then).
     E3. spent paste files (paste_<date>.tsv in the root) -> logs\\Retired
  F. docs\\: superseded workflows v8.0 / v8.1 and the corpus-hub e-mail PDF
     -> docs\\Archived; the loose 10-14 closing review -> docs\\Phase 3-C docs;
     the 10-27 console transcript -> logs\\Retired (where 09-14's went)
  G. .gitignore: ignore the exhibit patterns that are not ignored yet
     (hood_gap_probe_, e4_exit_read_, exit_read_registry_, damper_rebase_table_,
     damper_shadow_, implied_vol_, paste_<date>.tsv) and commit_msg_*.txt.
     Original kept for the undo.

WHAT IT NEVER TOUCHES
  Any .py module or runner in the root; anything git tracks (a tracked file is
  LEFT IN PLACE and reported, never moved); .env; token.json; signal_state.json;
  quote_dump.json; paste_today.tsv; v0_universe_*.json; the master and its two
  newest backups; logs\\exit_readings.json; logs\\instrument_readings.json;
  logs\\outcome_close_repairs.log; logs\\formula_repairs.log; logs\\decision_journal.tsv;
  logs\\thesis_registry.tsv; logs\\inputs_*.jsonl (no reader looks in month folders
  for them); the exit write-up e4_exit_read_2026-11-07.md and its two companion
  exit exhibits; the current exhibits; any Office lock file (~$*);
  docs\\analyst_notes*.md (DP-3C-be / DP-3C-bu); docs\\note splices\\; the open
  Daily_Workflow_v9_0_Phase4a.docx; edgar_cache\\; valuation_cache\\; venv\\;
  Claude outputs\\ (the Project mirror); __pycache__\\; .git\\; .github\\.

Advisory-only - no orders - not financial advice.
"""
import datetime as dt
import fnmatch
import os
import re
import shutil
import subprocess
import sys

NAME = "cleanup_2026-11-30.py"
EXH = os.path.join("exhibits", "archive")
BAK = os.path.join("Retired", "patches", "backups")
MSGS = os.path.join(BAK, "commit_msgs")
STAGED = os.path.join("Retired", "patches", "staged")
STAGED_BAK = os.path.join(BAK, "staged")
LOGRET = os.path.join("logs", "Retired")
DOCARC = os.path.join("docs", "Archived")
P3C = os.path.join("docs", "Phase 3-C docs")

KEEP_SESSIONS = 3
KEEP_QUOTE_DUMPS = 3
KEEP_MASTER_BACKUPS = 2

FAM_MD = ("band_price", "implied_return", "value_anchor", "signal_scan",
          "feed_consistency", "sweep", "damper_shadow")
FAM_BOTH = ("value_card", "ttm_eps", "earnings_calendar", "sec_data_audit", "hood_gap_probe",
            "cost_of_equity", "implied_vol", "portfolio_risk", "beta_probe", "event_probe")
EXHIBIT_RE = re.compile(r"^(?P<fam>%s)_(?P<rest>\d{4}-\d{2}-\d{2}[A-Za-z0-9_\-]*)\.(?P<ext>md|json)$"
                        % "|".join(FAM_MD + FAM_BOTH))
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
SESSION_RE = re.compile(r"^signal_scan_(\d{4}-\d{2}-\d{2})\.md$")
QD_RE = re.compile(r"^quote_dump_(\d{8}_\d{6})\.json$")
MB_RE = re.compile(r"^claude_equity_bot_tracker_backup_(\d{4}-\d{2}-\d{2}_\d{6})\.xlsx$")
LOG_RE = re.compile(r"^signals_(\d{4})-(\d{2})-(\d{2})\.log$")
PASTE_RE = re.compile(r"^paste_\d{4}-\d{2}-\d{2}\.tsv$")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")

F1_DOCS = ["Daily_Workflow_v8_0_Phase3C.docx", "Daily_Workflow_v8_1_Phase3C.docx",
           "Gmail - claude-equity-bot_ selected for the XERJ Corpus Hub.pdf"]
F2_DOCS = ["Phase3C_ClosingReview_2026-10-14.md"]
F3_DOCS = ["TODAYS RUN 10272026.txt"]

GITIGNORE_ADD = ["hood_gap_probe_*.md", "hood_gap_probe_*.json", "e4_exit_read_*.md",
                 "exit_read_registry_*.txt", "damper_rebase_table_*.md", "damper_shadow_*.md",
                 "implied_vol_*.md", "implied_vol_*.json", "paste_*.tsv", "commit_msg_*.txt"]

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
    "damper_rebase_table_2026-11-07.md",
    os.path.join("docs", "Daily_Workflow_v9_0_Phase4a.docx"),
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

    def guard(self, rel):
        r = os.path.normpath(rel)
        if r.lower() in PROTECTED or r.split(os.sep)[0].lower() in PROTECTED_TOP:
            return "PROTECTED"
        if os.path.basename(r).startswith("~$"):
            return "OFFICE LOCK FILE"
        if r.lower().endswith((".py", ".bat")) and os.sep not in r:
            return "CODE"
        return None

    # ---- the one move primitive -------------------------------------------
    def move(self, src, dst_dir, new_name=None):
        base = new_name or os.path.basename(src)
        dst = os.path.join(dst_dir, base)
        why = self.guard(src)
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
    r.head("D. Applied patch folders -> " + STAGED_BAK)
    if not os.path.isdir(STAGED):
        r.log("  (no %s)" % STAGED)
        r.log()
        return
    folders = sorted(d for d in os.listdir(STAGED) if os.path.isdir(os.path.join(STAGED, d)))
    if not folders:
        r.log("  (none)")
    for d in folders:
        src = os.path.join(STAGED, d)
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
    r.keep(os.path.join("logs", "inputs_*.jsonl"), "no reader looks in month folders for them")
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
    v90 = os.path.join("docs", "Daily_Workflow_v9_0_Phase4a.docx")
    r.log("  F1. Superseded -> " + DOCARC)
    for f in F1_DOCS:
        if f.startswith("Daily_Workflow_v8") and not os.path.exists(v90):
            r.keep(os.path.join("docs", f), "v9.0 is not in docs\\ yet -- the workflow it supersedes stays")
            continue
        r.move(os.path.join("docs", f), DOCARC)
    r.log("  F2. Loose Phase 3-C review -> " + P3C)
    for f in F2_DOCS:
        r.move(os.path.join("docs", f), P3C)
    r.log("  F3. Console transcript -> " + LOGRET)
    for f in F3_DOCS:
        r.move(os.path.join("docs", f), LOGRET)
    r.keep("docs\\analyst_notes*.md", "DP-3C-be / DP-3C-bu: frozen history and the live 11-07 master stay put")
    r.keep("docs\\note splices\\, docs\\rebuild_notes.py, docs\\value_notes.html", "reference material")
    r.keep(v90 + ", docs\\Phase4_Execution_Readiness_Register_v1.md", "current")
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
        block += ("# Exit and probe exhibits, the 4a damper shadow, the implied-move exhibit, spent "
                  "paste files and commit-message files (cleanup 2026-11-30)") + eol
        block += eol.join(add) + eol
        with open(".gitignore", "ab") as fh:
            fh.write(block.encode("utf-8"))
        r.undo_line('copy /Y "%s" ".gitignore" >nul' % win(orig))
    for p in add:
        r.log("  [edit ] .gitignore  + " + p)
    r.log("  (original kept as %s)" % orig)
    r.n["edited"] += 1
    r.log()


# =========================================================================== #
def excel_check():
    """None when it is safe to APPLY, else the reason it is not."""
    locks = [os.path.join(d, f) for d in (".", "logs") for f in os.listdir(d) if f.startswith("~$")]
    if locks:
        return "Excel lock file(s) present: " + ", ".join(locks)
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
    r.log("# claude-equity-bot clean-up 2026-11-30 -- run %s" % r.stamp)
    r.log("# mode: %s" % ("APPLY" if apply else "DRY RUN"))
    r.log("# git tracks %d files; a tracked file is never moved by this script" % len(r.tracked))
    r.log()
    for sec in (section_a, section_b, section_c, section_d, section_e, section_f, section_g):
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

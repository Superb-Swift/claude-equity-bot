#!/usr/bin/env python3
"""
p4b_arms.py -- the Phase 4b arms, one definition each, counted BLIND.
Claude Equity Bot - advisory-only - no orders (DP-T1).

  SK-1      the LAUNCH SKILL CONDITION (DP-V30): do the 4b system's directional
            calls beat the same day's cohort?
  DP-4b-w   4b-1's test (draft 2026-11-07, ruled DP-V29): is the BUY-confidence
            inversion gone? With its +20d twin (report only, DP-V33).

Pre-registration: claude/Phase4b_PreRegistration_v1_1_RULED_2026-12-08.md
(sections 6 and 7). The bars below are copied from it and are not tuned.

NOTHING IS READ BEFORE ITS LOOK. Until a look's read set exists, every
function returns counts only (episodes opened, resolved, tickers, cap
exclusions). The caller prints or records a read only under DP-3C-bb (every
resolving close predates the newest cohort in the master).

BOTH ARMS ARE CLOSED UNTIL THE GO-LIVE: rulings.PHASE_4B_FROM is None until
the batch-1 session is ruled, and then it is the first P4B1 session. No row
before it is ever counted, and no row is pooled across a later generator or
prompt boundary (DP-3C-bf, DP-V9 segment rule).

  python p4b_arms.py --counts      # blind counts from the master (read-only)
  python p4b_arms.py --selftest    # synthetic rows only; failing cases included
"""

from __future__ import annotations

import argparse
import datetime as dt
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import episodes as EP                                                # noqa: E402

# ---------------------------------------------------------------- SK-1 bars
SK1_MIN_CONF = 60.0          # BUY or SELL at operative confidence >= 60 (gate-cleared + near-miss)
SK1_LOOKS = (60, 120)        # the two looks, by episode count after the cap
SK1_ALPHA = 0.0294           # Pocock, two looks, one-sided 0.05 overall (each direction)
SK1_MIN_TICKERS = 8
SK1_CAP = 0.20               # one ticker contributes at most floor(0.20 x n) episodes to a look
SK1_BACKSTOP = dt.date(2027, 8, 31)   # before claude-opus-5-5's earliest retirement (2027-09-22)

# ------------------------------------------------------------- DP-4b-w bars
W_MIN_CONF = 60.0            # BUY episodes, gate-cleared and near-miss pooled
W_MIN_N, W_MIN_TICKERS = 10, 4
W_REREAD_N = 20
W_FIXED, W_NOT_FIXED = 0.0, -0.40


def phase_4b_from():
    try:
        import rulings
        return getattr(rulings, "PHASE_4B_FROM", None)
    except Exception:                                              # noqa: BLE001
        return None


# ------------------------------------------------------------ statistics
def _betacf(a, b, x):
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > 1e-300 else 1e-300)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > 1e-300 else 1e-300)
        c = 1.0 + aa / c if abs(c) > 1e-300 else 1e-300
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > 1e-300 else 1e-300)
        c = 1.0 + aa / c if abs(c) > 1e-300 else 1e-300
        de = d * c
        h *= de
        if abs(de - 1.0) < 1e-12:
            break
    return h


def _betai(a, b, x):
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
    front = math.exp(lbeta + a * math.log(x) + b * math.log(1 - x))
    if x < (a + 1) / (a + b + 2):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1 - x) / b


def t_sf(t, df):
    """P(T > t) for Student's t with df degrees of freedom (no scipy needed)."""
    x = df / (df + t * t)
    tail = 0.5 * _betai(df / 2.0, 0.5, x)
    return tail if t > 0 else 1.0 - tail


def one_sample_t(xs):
    n = len(xs)
    m = sum(xs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))
    t = m / (sd / math.sqrt(n)) if sd > 0 else (math.inf if m > 0 else -math.inf)
    return m, sd, t


# ------------------------------------------------------------ populations
def cohort_means(rows, h=5):
    """{date: equal-weight mean of every row's +h return that date} (the cohort)."""
    acc = {}
    for r in rows:
        v = r.get("ret%d" % h)
        if v is not None:
            acc.setdefault(r["date"], []).append(v)
    return {d: sum(v) / len(v) for d, v in acc.items()}


def directional_episodes(rows, cohort_dates, start, min_conf, signals=("BUY", "SELL"), dropouts=None):
    eps = []
    for sig in signals:
        pop = [r for r in rows if r["date"] >= start and r.get("signal") == sig
               and isinstance(r.get("conf"), (int, float)) and r["conf"] >= min_conf]
        for e in EP.coalesce(pop, cohort_dates, dropouts=dropouts):
            e["direction"] = sig
            eps.append(e)
    eps.sort(key=lambda e: (e["opened"], e["ticker"], e["direction"]))
    return eps


# ------------------------------------------------------------ SK-1
def sk1_arm(rows, cohort_dates, as_of, start=None, dropouts=None):
    """SK-1. Counts until a look's read set exists; then the look's read."""
    start = start or phase_4b_from()
    out = dict(arm="SK-1", start=start, state="NOT OPEN", read=None,
               verdict="NOT OPEN - no Phase 4b go-live yet (rulings.PHASE_4B_FROM is None)")
    if start is None:
        return out
    cm = cohort_means(rows, 5)
    eps = directional_episodes(rows, cohort_dates, start, SK1_MIN_CONF, dropouts=dropouts)
    for e in eps:
        r = e["open_row"]
        r5, c5 = r.get("ret5"), cm.get(r["date"])
        s = 1.0 if e["direction"] == "BUY" else -1.0
        e["edge"] = s * (r5 - c5) if (r5 is not None and c5 is not None) else None
    # the opening-order prefix of RESOLVED episodes (an unresolved one stops it)
    prefix = []
    for e in eps:
        if e["edge"] is None:
            break
        prefix.append(e)

    def read_set_for(n):
        cap = int(math.floor(SK1_CAP * n))
        used, take, excluded = {}, [], 0
        for e in prefix:
            k = used.get(e["ticker"], 0)
            if k >= cap:
                excluded += 1
                continue
            used[e["ticker"]] = k + 1
            take.append(e)
            if len(take) == n:
                break
        return (take if len(take) == n and len(used) >= SK1_MIN_TICKERS else None), excluded
    out.update(state="COLLECTING", n_open=len(eps), n_resolved_prefix=len(prefix),
               tickers_prefix=len({e["ticker"] for e in prefix}),
               verdict="COLLECTING - counts only; L1 at n = %d after the %.0f%% cap, on >= %d tickers"
                       % (SK1_LOOKS[0], SK1_CAP * 100, SK1_MIN_TICKERS))
    looks = []
    for i, n in enumerate(SK1_LOOKS, 1):
        rs, excl = read_set_for(n)
        out["cap_excluded_L%d" % i] = excl
        if rs is None:
            break
        if EP._shift5(rs[-1]["opened"]) > SK1_BACKSTOP:
            break
        looks.append((i, n, rs))
    final = False
    if not looks:
        if as_of and as_of > SK1_BACKSTOP:
            out.update(state="WITHDRAWN", verdict="WITHDRAWN - L1 (n = %d) not reached by the backstop %s"
                       % (SK1_LOOKS[0], SK1_BACKSTOP))
        return out
    # read every look that exists, in order; stop at the first decisive one
    reads = []
    for i, n, rs in looks:
        rd = _sk1_read(rs, i, n)
        reads.append(rd)
        if rd["disposition"] in ("POSITIVE", "HARMFUL"):
            final = True
            break
    if not final and len(looks) == len(SK1_LOOKS):
        reads[-1]["disposition"] = "NOT SHOWN"
        final = True
    if not final and as_of and as_of > SK1_BACKSTOP:
        reads[-1]["disposition"] = "NOT SHOWN (backstop)"
        final = True
    last = reads[-1]
    out.update(state="READ" if final else "L1 READ, CONTINUE", read=reads,
               verdict="%s at L%d (n = %d): mean edge %+.2f%%, t %.2f, p+ %.4f / p- %.4f, sign share %.1f%%, "
                       "LOTO min %+.2f%%, %d tickers"
                       % (last["disposition"], last["look"], last["n"], last["mean"] * 100, last["t"],
                          last["p_pos"], last["p_neg"], last["sign_share"], last["loto_min"] * 100,
                          last["tickers"]))
    return out


def _sk1_read(rs, look, n):
    xs = [e["edge"] for e in rs]
    m, sd, t = one_sample_t(xs)
    p_pos, p_neg = t_sf(t, n - 1), t_sf(-t, n - 1)
    share = 100.0 * sum(1 for x in xs if x > 0) / n
    by_tk = {}
    for e in rs:
        by_tk.setdefault(e["ticker"], []).append(e["edge"])
    loto = []
    for tk in by_tk:
        rest = [e["edge"] for e in rs if e["ticker"] != tk]
        loto.append(sum(rest) / len(rest))
    disp = "CONTINUE"
    if p_neg <= SK1_ALPHA:
        disp = "HARMFUL"
    elif p_pos <= SK1_ALPHA and share > 50.0 and min(loto) > 0 and len(by_tk) >= SK1_MIN_TICKERS:
        disp = "POSITIVE"
    return dict(look=look, n=n, mean=m, sd=sd, t=t, p_pos=p_pos, p_neg=p_neg, sign_share=share,
                loto_min=min(loto), tickers=len(by_tk), disposition=disp,
                buys=sum(1 for e in rs if e["direction"] == "BUY"),
                sells=sum(1 for e in rs if e["direction"] == "SELL"),
                episodes=[e["id"] for e in rs])


# ------------------------------------------------------------ DP-4b-w
def dp4bw_arm(rows, cohort_dates, start=None, dropouts=None):
    start = start or phase_4b_from()
    out = dict(arm="DP-4b-w", start=start, state="NOT OPEN", read=None,
               verdict="NOT OPEN - no Phase 4b go-live yet")
    if start is None:
        return out
    eps = directional_episodes(rows, cohort_dates, start, W_MIN_CONF, signals=("BUY",), dropouts=dropouts)
    prefix = []
    for e in eps:
        if e["open_row"].get("ret5") is None:
            break
        prefix.append(e)
    out.update(state="COLLECTING", n_open=len(eps), n_resolved_prefix=len(prefix),
               tickers_prefix=len({e["ticker"] for e in prefix}),
               verdict="COLLECTING - counts only; read at n >= %d on >= %d tickers" % (W_MIN_N, W_MIN_TICKERS))

    def read_at(nmin):
        seen = set()
        for i, e in enumerate(prefix, 1):
            seen.add(e["ticker"])
            if i >= nmin and len(seen) >= W_MIN_TICKERS:
                return prefix[:i]
        return None
    rs = read_at(W_MIN_N)
    if rs is None:
        return out
    reads = [_w_read(rs, 1)]
    if reads[0]["disposition"] == "INCONCLUSIVE":
        rs2 = read_at(W_REREAD_N)
        if rs2 is not None:
            r2 = _w_read(rs2, 2)
            if r2["disposition"] == "INCONCLUSIVE":
                r2["disposition"] = "INCONCLUSIVE (closed)"
            reads.append(r2)
    last = reads[-1]
    out.update(state="READ" if last["disposition"] != "INCONCLUSIVE" else "READ 1, RE-READ AT n >= %d" % W_REREAD_N,
               read=reads, verdict="%s: rho %+.3f at n = %d on %d tickers (+20d twin, report only: %s)"
               % (last["disposition"], last["rho"], last["n"], last["tickers"],
                  "%+.3f" % last["rho20"] if last["rho20"] is not None else "n/a (unresolved or undefined)"))
    return out


def _w_read(rs, k):
    conf = [e["open_row"]["conf"] for e in rs]
    rho = EP.spearman(conf, [e["open_row"]["ret5"] for e in rs])
    r20 = [e["open_row"].get("ret20") for e in rs]
    rho20 = EP.spearman(conf, r20) if all(x is not None for x in r20) else None
    disp = ("FIXED" if rho is not None and rho >= W_FIXED else
            "NOT FIXED" if rho is not None and rho <= W_NOT_FIXED else "INCONCLUSIVE")
    return dict(read=k, n=len(rs), tickers=len({e["ticker"] for e in rs}), rho=rho, rho20=rho20,
                disposition=disp, episodes=[e["id"] for e in rs])


# ------------------------------------------------------------ master loader (read-only)
def load_master(path):
    """Rows from the master's Signals sheet: date, ticker, signal, conf (%),
    ret5/ret10/ret20 computed from the PRICE columns (formula-cache safe).
    Opened read-only; never saved."""
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb["Signals"]
    rows = []
    for v in ws.iter_rows(min_row=5, values_only=True):
        if not v or v[0] is None or v[1] is None:
            continue
        d = v[0].date() if hasattr(v[0], "date") else v[0]
        conf = v[4]
        conf = conf * 100.0 if isinstance(conf, (int, float)) and conf <= 1.0 else conf
        g = v[6]

        def ret(p):
            return (p - g) / g if isinstance(p, (int, float)) and isinstance(g, (int, float)) and g else None
        rows.append(dict(date=d, ticker=str(v[1]).strip().upper(), signal=v[3], conf=conf,
                         ret5=ret(v[7]), ret10=ret(v[8]), ret20=ret(v[9])))
    wb.close()
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--counts", action="store_true")
    ap.add_argument("--tracker", default=os.path.join(HERE, "logs", "claude_equity_bot_tracker.xlsx"))
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    rows = load_master(a.tracker)
    dates = sorted({r["date"] for r in rows})
    as_of = dates[-1] if dates else None
    for arm in (sk1_arm(rows, dates, as_of), dp4bw_arm(rows, dates)):
        blind = {k: v for k, v in arm.items() if k not in ("read",)}
        if arm["read"] is not None:
            print("%s: a look's read set EXISTS. It is printed and recorded only by the read path under "
                  "DP-3C-bb, not by --counts." % arm["arm"])
            blind["verdict"] = "(withheld by --counts)"
        print("%s  %s" % (arm["arm"], {k: v for k, v in blind.items() if k != "arm"}))
    return 0


# ------------------------------------------------------------ selftest
def selftest():
    import random
    checks = []

    def ok(name, cond, detail=""):
        checks.append((name, bool(cond), detail))
    # the t tail against known values
    ok("t_sf(2.0, 59) ~ 0.0251", abs(t_sf(2.0, 59) - 0.02505) < 3e-4, round(t_sf(2.0, 59), 5))
    ok("t_sf(1.0, 10) ~ 0.1704", abs(t_sf(1.0, 10) - 0.17044) < 3e-4, round(t_sf(1.0, 10), 5))
    ok("t_sf(-2.0, 59) = 1 - t_sf(2.0, 59)", abs(t_sf(-2.0, 59) - (1 - t_sf(2.0, 59))) < 1e-12)

    start = dt.date(2027, 1, 11)
    import trading_calendar as TC
    sess, d = [], start
    while len(sess) < 220:
        if TC.is_trading_day(d):
            sess.append(d)
        d += dt.timedelta(1)

    def make(edge_mu, n_tk=12, every=1, nvda_heavy=False, seed=1, sell_every=4):
        """Each session: one directional row per ticker on a rota (fresh episodes,
        since a ticker never repeats on consecutive cohorts), plus HOLD filler
        that sets the cohort mean to 0."""
        rnd = random.Random(seed)
        rows = []
        tks = ["T" + chr(65 + i) for i in range(n_tk)]
        for i, dd in enumerate(sess):
            for j in range(6):
                rows.append(dict(date=dd, ticker="H%d" % j, signal="HOLD", conf=50.0, ret5=0.0, ret20=0.0))
            if i % every:
                continue
            if nvda_heavy:          # every other session NVDA; the rest rotate over all 12 names
                tk = "NVDA" if i % 2 == 0 else tks[(i // 2) % n_tk]
            else:
                tk = tks[i % n_tk]
            sig = "SELL" if i % sell_every == 3 else "BUY"
            e = edge_mu + rnd.gauss(0, 0.035)
            r5 = e if sig == "BUY" else -e
            rows.append(dict(date=dd, ticker=tk, signal=sig, conf=65.0 + rnd.random() * 10, ret5=r5, ret20=r5))
        # cohort mean: re-centre so the cohort mean per date is ~0 by construction
        return rows
    before = [dict(date=dt.date(2026, 12, 1), ticker="NVDA", signal="BUY", conf=80.0, ret5=-0.5)]
    rows = before + make(0.012)
    dates = sorted({r["date"] for r in rows})
    st = sk1_arm(rows, dates, sess[-1], start=None)
    ok("SK-1 is NOT OPEN while PHASE_4B_FROM is None", st["state"] == "NOT OPEN", st["state"])
    a = sk1_arm(rows, dates, sess[-1], start=start)
    ok("SK-1: a pre-go-live row is never counted", all(not str(e).startswith("NVDA-20261201")
                                                         for rd in (a["read"] or []) for e in rd["episodes"]))
    ok("SK-1: true edge +1.2% -> POSITIVE", a["read"] and a["read"][-1]["disposition"] == "POSITIVE", a["verdict"])
    b = sk1_arm(before + make(-0.015, seed=2), dates, sess[-1], start=start)
    ok("SK-1: true edge -1.5% -> HARMFUL", b["read"] and b["read"][-1]["disposition"] == "HARMFUL", b["verdict"])
    c = sk1_arm(before + make(0.0, seed=3), dates, sess[-1], start=start)
    ok("SK-1: no edge -> read at L1 then L2, NOT SHOWN (never POSITIVE)",
       c["read"] and len(c["read"]) == 2 and c["read"][-1]["disposition"] == "NOT SHOWN", c["verdict"])
    # counts only before L1
    early = [r for r in make(0.012) if r["date"] <= sess[40]]
    e = sk1_arm(early, sorted({r["date"] for r in early}), sess[40], start=start)
    ok("SK-1: before L1 -> counts only, no read", e["read"] is None and e["state"] == "COLLECTING", e["verdict"])
    # the concentration cap: half of all directional calls on one name
    h = sk1_arm(before + make(0.012, nvda_heavy=True, seed=4), dates, sess[-1], start=start)
    if h["read"]:
        ids = h["read"][0]["episodes"]
        nv = sum(1 for x in ids if x.startswith("NVDA-"))
        ok("SK-1 cap: NVDA contributes at most 12 of 60 at L1", nv <= 12, "%d of %d" % (nv, len(ids)))
        ok("SK-1 cap: capped episodes are counted as excluded", h["cap_excluded_L1"] > 0, h["cap_excluded_L1"])
    else:
        ok("SK-1 cap: read set formed under the cap", False, h["verdict"])
    # fewer than 8 tickers -> no read set
    f = sk1_arm(before + make(0.012, n_tk=5, seed=5), dates, sess[-1], start=start)
    ok("SK-1: 5 tickers -> no read (>= 8 needed)", f["read"] is None, f["verdict"])
    # backstop
    g = sk1_arm(early, sorted({r["date"] for r in early}), dt.date(2027, 9, 1), start=start)
    ok("SK-1: L1 not reached by the backstop -> WITHDRAWN", g["state"] == "WITHDRAWN", g["state"])

    # DP-4b-w: momentum-style inversion vs fixed
    rnd = random.Random(7)
    rows_w = []
    for i, dd in enumerate(sess[:60]):
        tk = "W" + chr(65 + (i // 2) % 6)
        if i % 2:
            continue
        conf = 60 + rnd.random() * 25
        rows_w.append(dict(date=dd, ticker=tk, signal="BUY", conf=conf, ret5=-(conf - 60) / 500 + rnd.gauss(0, 0.002),
                           ret20=0.01))
    dw = sorted({r["date"] for r in rows_w})
    w1 = dp4bw_arm(rows_w, dw, start=start)
    ok("DP-4b-w: confidence inversely tied to +5d -> NOT FIXED", w1["read"] and w1["read"][-1]["disposition"] == "NOT FIXED",
       w1["verdict"])
    rows_f = [dict(r, ret5=(r["conf"] - 60) / 500) for r in rows_w]
    w2 = dp4bw_arm(rows_f, dw, start=start)
    ok("DP-4b-w: confidence aligned with +5d -> FIXED", w2["read"] and w2["read"][-1]["disposition"] == "FIXED", w2["verdict"])
    ok("DP-4b-w: +20d twin reported, no disposition of its own", "rho20" in w2["read"][-1])
    w3 = dp4bw_arm(rows_w[:6], dw, start=start)
    ok("DP-4b-w: n < 10 -> counts only", w3["read"] is None, w3["verdict"])

    w = max(len(n) for n, _, _ in checks)
    for n, p, dtl in checks:
        print("  %s  %-*s  %s" % ("PASS" if p else "FAIL", w, n, str(dtl)[:110]))
    failed = [n for n, p, _ in checks if not p]
    print("p4b_arms selftest: %d checks, %d PASS, %d FAIL" % (len(checks), len(checks) - len(failed), len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

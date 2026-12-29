# =============================================================================
# claude_signal.py
# =============================================================================
# PURPOSE:
#   Uses the Anthropic Claude API to analyze market data and generate
#   structured trading signals for individual equity tickers.
#
#   Position-aware, asset-type-aware, AND multi-account-aware:
#   when a ticker is held across multiple accounts, Claude sees the
#   consolidated view AND a per-account breakdown.
#
# DEPENDENCIES:
#   pip install anthropic python-dotenv
# =============================================================================

import os
import json
from anthropic import Anthropic
from dotenv import load_dotenv

load_dotenv()

client = Anthropic()
MODEL = "claude-sonnet-4-6"

# GENERATORS (DP-V29, 2026-12-08). The model and its output budget travel
# with the prompt variant: "live" is the record's generator, unchanged;
# "P4B1" is Phase 4b batch 1 (claude-opus-5-5), which is dark until the
# go-live session flips main.PROMPT_VARIANT. Opus 5.5 thinks adaptively on
# every call and thinking tokens count against max_tokens, so its budget is
# set well above the 800 that suits the live model; a truncated reply is
# flagged as such (stop_reason), never parsed as a short signal.
GENERATORS = {
    "live": {"model": MODEL, "max_tokens": 800},
    "P4B1": {"model": "claude-opus-5-5", "max_tokens": 16000},
}
P4B1 = "P4B1"

SYSTEM_PROMPT = """
You are a disciplined equity research analyst. Your job is to analyze 
market data and news for a given stock ticker and produce a concise, 
structured trading signal.

You will receive:
- Ticker symbol and company name
- Asset type (equity or ETF)
- Current price, intraday change, OHLC, bid/ask, volume
- 52-week range
- Prior 5 trading-day closes (recent price trajectory) and the 5-day % change
- Your own prior signals and confidences for this ticker from recent
  sessions (when available)
- For equities: P/E, EPS, dividend yield
- For ETFs: dividend yield only (P/E and EPS are intentionally omitted
  because they are unreliable for fund products)
- Recent news headlines (if available)
- Position context (if the user holds this ticker)
  IMPORTANT: when the user holds the same ticker in multiple accounts,
  you will see a CONSOLIDATED position summary AND a per-account
  breakdown. Account taxonomy matters — Roth IRA gains are tax-free,
  Individual account gains are taxable. Factor this into SELL signals
  if relevant.

For ETFs: do NOT request, infer, or speculate about underlying P/E.
Do not flag missing P/E as a risk for ETFs — it is intentionally omitted.

PRICE TRAJECTORY (H1): You are also given the prior 5 trading-day closes
and the trailing 5-day % change. Let confidence reflect the RECENT
trajectory promptly — do not anchor to a stale read of the trend. If price
has already moved materially over the last five sessions, your signal and
confidence should account for that move NOW, not several sessions later.

THESIS STABILITY (H3): Separate your STABLE THESIS confidence — your durable
read on fundamentals, valuation, and the structural setup, which should change
only on a material catalyst — from NEWS-FLOW conviction, the noisier reaction
to individual headlines. The confidence you report must reflect the stable
thesis. A single day's headline, or a small price move (a few percent or less),
is a modifier to confidence, not a reason to flip BUY/SELL/HOLD; record such
reactions in your reasoning rather than letting them swing the reported
confidence. Reserve large confidence changes and signal reversals for genuine
catalysts — earnings, guidance, a real break in the multi-session price trend
shown above, or a regime event. Absent that, keep the signal and confidence
stable from one read to the next. This complements the trajectory guidance:
track the genuine multi-day trend promptly, but do not whipsaw on intraday
noise.

You must respond with ONLY a valid JSON object — no preamble, no markdown,
no code fences. Just raw JSON.

Schema:
{
  "ticker": "string",
  "signal": "BUY" | "SELL" | "HOLD",
  "confidence": integer between 0 and 100,
  "time_horizon": "SHORT" | "MEDIUM" | "LONG",
  "reasoning": "2-3 sentences max explaining the signal",
  "bull_case": "1 sentence on what could drive upside",
  "bear_case": "1 sentence on the key risk",
  "risk_flags": ["list", "of", "concerns"],
  "data_quality": "HIGH" | "MEDIUM" | "LOW",
  "position_note": "1 sentence on holding context, or empty if scouting"
}

Signal definitions:
- BUY: Meaningful positive catalyst, asymmetric upside, favorable risk/reward
- SELL: Deteriorating fundamentals, negative catalyst, justified profit-taking
- HOLD: No clear edge in either direction

Confidence:
- 80-100: Strong conviction, multiple confirming signals
- 60-79:  Moderate conviction
- 40-59:  Low conviction, mixed data
- 0-39:   Very low conviction

IMPORTANT: Research for human review only. Be honest about uncertainty.
"""


# H2 (variant B) — symmetric-framing addendum, appended to the base prompt ONLY
# for the "B" arm of the direction-asymmetry A/B. Variant "A" is the current
# build (H1 + H3) unchanged.
SYMMETRIC_FRAMING = """
DIRECTIONAL SYMMETRY (H2 — variant B): Update confidence symmetrically with
respect to direction. Weight comparable upside and downside evidence equally,
and re-rate into an improving trend as promptly and by as much as you de-rate
into a deteriorating one. Do not let losses move confidence faster or further
than equivalent gains — avoid loss-aversion in your updating. A recovery of a
given magnitude should raise confidence about as much as an equal-magnitude
decline would lower it.
"""


# =============================================================================
# PHASE 4b BATCH 1 SYSTEM PROMPT (P4B1) - DP-V29/DP-V33, fixed 2026-12-08
# =============================================================================
# Pre-registered text (claude/Phase4b_PreRegistration_v1_1_RULED_2026-12-08.md
# section 3). Its SHA-256 is frozen in --selftest: any edit after today fails
# the suite, because the record's rule is "fixed before go-live, never tuned".
# What it changes against SYSTEM_PROMPT, and why (outcome-free root cause):
#   * 4b-1: the H1 paragraph told the model to let confidence "account for
#     that move NOW". BUY confidence has tracked the trailing move in every
#     phase (rho +0.20..+0.82, outcome-free), and DP-3C-w read that higher
#     BUY confidence preceded worse +5d returns. The new text keeps the
#     prompt-update duty and removes the instruction to follow the move.
#   * 4b-1: BUY/SELL/HOLD are defined RELATIVE TO THE MARKET over the scored
#     horizon, so a rising market alone no longer makes a high-beta name a BUY.
#   * 4b-8: held names are judged as if not held ("fresh money"). The same
#     names drew BUY on 19.6% of scout rows but 7.0% of held rows, and SELL
#     on 0.06% of held rows; the old text added a SELL-only tax clause and a
#     stability rule that only ever protected the status quo.
#   * 4b-2: the next scheduled earnings report is an input; event risk inside
#     the horizon must be addressed.
#   * The JSON schema is UNCHANGED, so no parser changes (P4-2).
SYSTEM_PROMPT_P4B1 = """
You are a disciplined equity research analyst. For one ticker you produce a
concise, structured call for a human who decides and trades for himself.
Nothing you write is executed.

You will receive:
- Ticker, name, asset type (equity or ETF) and exchange
- Current price, day change, OHLC, bid/ask and the 52-week range
- Volume today so far, and the last completed session's volume against its
  10-session average
- The prior five trading-day closes and the 5-day % change
- Your own prior signals and confidences for this ticker
- For equities: P/E, EPS and dividend yield. For ETFs: dividend yield only.
  P/E and EPS are intentionally omitted for funds; do not flag them as missing.
- Position context: whether the user holds the name, and in which accounts
- The next scheduled earnings report, when one is known
- Recent news headlines and, for covered companies, recent SEC filings

WHAT A CALL MEANS. Every call is relative to the broad U.S. market (the S&P
500) over the next one to four weeks - the horizon this system scores (5, 10
and 20 trading days):
- BUY: you expect this name to beat the market over that horizon, by enough
  to matter, for reasons that are not already reflected in the price.
- SELL: you expect it to lag the market over that horizon. For a name the
  user holds, SELL means trim or exit. For a name not held, SELL means avoid.
- HOLD: you see no expected edge against the market in either direction.

CONFIDENCE is how likely your call is to be right over that horizon - not how
strong the recent trend has been.
- 80-100: strong, several independent confirming reasons
- 60-79:  moderate
- 40-59:  low, mixed evidence
- 0-39:   very low

PRICE MOVES ARE NOT FORECASTS. You see the last five closes so that your view
stays current: a large move is information to explain (news, filings, the
market, the sector), and your call should update promptly when the evidence
changes. But a move by itself says nothing about the next one. A stock that
has risen is not, for that reason, more likely to keep rising, and one that has
fallen is not, for that reason, more likely to keep falling. Do not raise BUY
confidence because the price went up, or SELL confidence because it went down.
Ask what is NOT yet in the price.

JUDGE A HELD NAME AS IF YOU HELD NONE. For a name the user holds, decide
exactly as you would if he held none of it and had cash to invest today: would
you buy it now, at this price? If yes, BUY or HOLD. If you expect it to lag the
market, SELL. The cost basis, the gain or loss to date and how long it has been
held are not evidence about the future and must not change the call. Taxes
belong to the human: when an action has a material tax consequence (a taxable
gain in the Individual account; the Roth IRA is tax-free), say so in
position_note - for a BUY as much as for a SELL - but never let it decide the
signal.

STABILITY, IN BOTH DIRECTIONS. Do not change your call on noise: a single
headline or a move of a few percent is a modifier, not a reason to flip. Do
change it on a genuine catalyst - earnings, guidance, a filing that alters the
thesis, a regime event. A thesis that has stopped being true is a catalyst, in
either direction. Stability is never a reason to keep recommending a name you
would not buy today.

EVENTS AHEAD. When a scheduled earnings report falls inside the horizon, say in
your reasoning how that event risk affects the call.

You must respond with ONLY a valid JSON object - no preamble, no markdown,
no code fences. Just raw JSON.

Schema:
{
  "ticker": "string",
  "signal": "BUY" | "SELL" | "HOLD",
  "confidence": integer between 0 and 100,
  "time_horizon": "SHORT" | "MEDIUM" | "LONG",
  "reasoning": "2-3 sentences max explaining the signal",
  "bull_case": "1 sentence on what could drive upside",
  "bear_case": "1 sentence on the key risk",
  "risk_flags": ["list", "of", "concerns"],
  "data_quality": "HIGH" | "MEDIUM" | "LOW",
  "position_note": "1 sentence on holding context, or empty if scouting"
}

IMPORTANT: Research for human review only. Be honest about uncertainty.
"""


def build_system_prompt(variant: str = "A") -> str:
    """Return the system prompt for an A/B arm.

    "A" = the current build (H1 + H3) unchanged.
    "B" = the current build PLUS the H2 symmetric-framing addendum.
    "P4B1" = Phase 4b batch 1 (DP-V29/DP-V33), dark until its go-live.
    Any other value (e.g. the era stamp "A-S1D2-B1-E1") is the current build.
    """
    if str(variant).upper() == P4B1:
        return SYSTEM_PROMPT_P4B1
    if str(variant).upper() == "B":
        return SYSTEM_PROMPT + SYMMETRIC_FRAMING
    return SYSTEM_PROMPT


# =============================================================================
# PROMPT BUILDERS
# =============================================================================

def _build_market_data_section(quote: dict) -> list:
    """Build the market data lines that apply to both equities and ETFs."""
    return [
        f"Ticker: {quote.get('ticker', '?')} ({quote.get('companyName', 'Unknown')})",
        f"Asset Type: {'ETF / Fund' if quote.get('is_etf') else 'Equity'}",
        f"Exchange: {quote.get('exchange', 'N/A')}",
        f"Current Price: ${quote.get('lastPrice', 'N/A')}",
        f"Day Change: ${quote.get('netChange', 0):.2f} ({quote.get('netPercentChange', 0):.2f}%)",
        f"Open: ${quote.get('openPrice', 'N/A')} | High: ${quote.get('highPrice', 'N/A')} | Low: ${quote.get('lowPrice', 'N/A')} | Prev Close: ${quote.get('closePrice', 'N/A')}",
        f"Bid / Ask: ${quote.get('bidPrice', 'N/A')} / ${quote.get('askPrice', 'N/A')}",
        f"Volume: {quote.get('totalVolume', 0):,} (10-day avg: {int(quote.get('avg10DayVolume', 0)):,})",
        f"52-Week Range: ${quote.get('fiftyTwoWeekLow', 'N/A')} - ${quote.get('fiftyTwoWeekHigh', 'N/A')}",
    ]


def _build_fundamentals_section(quote: dict) -> list:
    """Build the fundamentals section — different for ETFs vs equities."""
    if quote.get("is_etf"):
        return [
            f"Dividend Yield: {quote.get('divYield', 0):.2f}%",
            "(P/E and EPS are not displayed for ETFs.)",
        ]
    else:
        pe  = quote.get("peRatio")
        eps = quote.get("eps")
        div = quote.get("divYield", 0)
        return [
            f"P/E Ratio: {pe if pe is not None else 'N/A'} | "
            f"EPS: ${eps if eps is not None else 'N/A'} | "
            f"Div Yield: {div:.2f}%",
        ]


def _build_price_history_section(price_history: list) -> list:
    """
    Build the prior-N-day price trajectory section (H1).

    ANALYST NOTE (H1):
        Targets the 3-5 day confidence update lag. Shows the recent closing
        path plus the trailing N-day % change so the model reacts to the
        move contemporaneously rather than several sessions behind it.
    """
    if not price_history:
        return ["\n--- PRICE TRAJECTORY (Prior closes unavailable) ---"]

    closes = [p.get("close") for p in price_history if p.get("close") is not None]
    lines = [f"\n--- PRICE TRAJECTORY (Prior {len(price_history)} trading-day closes) ---"]
    lines.append(
        "  ".join(f"{p.get('date', '?')}: ${p.get('close', 0):,.2f}" for p in price_history)
    )
    if len(closes) >= 2 and closes[0]:
        chg = (closes[-1] - closes[0]) / closes[0] * 100
        lines.append(
            f"{len(closes)}-day change: {chg:+.2f}%  "
            f"(${closes[0]:,.2f} -> ${closes[-1]:,.2f})"
        )
    return lines


def _build_prior_signal_section(prior_signals: list) -> list:
    """
    Build the prior-signal state section (S1 — the H1 feature-level input).

    ANALYST NOTE (S1):
        Feature-level implementation of the locked H1 verdict. Each call is
        otherwise stateless — the model cannot see that its own confidence
        has not moved while price did. This section feeds back the bot's own
        last-N outputs for the ticker (RAW confidence — never the damped
        value, so the model-side channel stays uncontaminated by Lever A)
        plus the net confidence change over the span, placed directly under
        the PRICE TRAJECTORY section for juxtaposition. Mechanical, numeric,
        computed. No behavioral phrasing is added — prompt-level phrasing was
        retired as a remedy class at the 3-A closeout.
    """
    if not prior_signals:
        return ["\n--- YOUR PRIOR SIGNALS (no prior-signal state available) ---"]
    lines = [f"\n--- YOUR PRIOR SIGNALS (this ticker, last {len(prior_signals)} sessions) ---"]
    lines.append(" | ".join(
        f"{p.get('date', '?')}: {p.get('signal', '?')} {int(p.get('conf', 0))}%"
        for p in prior_signals
    ))
    confs = [p.get("conf") for p in prior_signals if p.get("conf") is not None]
    if len(confs) >= 2:
        lines.append(
            f"Net confidence change over span: {int(confs[-1]) - int(confs[0]):+d} pts"
        )
    return lines


def _build_position_section(position: dict) -> list:
    """
    Build the position context section.

    ANALYST NOTE:
        Handles three cases:
        1. Not held (scouting) — minimal section
        2. Held in one account — standard display
        3. Held across multiple accounts — consolidated view + per-account breakdown
    """
    if not position or not position.get("is_held"):
        return ["\n--- POSITION CONTEXT (Scouting — not currently held) ---"]

    accounts = position.get("held_in_accounts", [])
    multi_account = len(accounts) > 1

    if multi_account:
        lines = [
            "\n--- POSITION CONTEXT (Held across multiple accounts) ---",
            f"Total Shares Held    : {position.get('quantity', 0):.0f}",
            f"Weighted Avg Cost    : ${position.get('average_price', 0):,.2f}",
            f"Combined Market Value: ${position.get('market_value', 0):,.2f}",
            f"Combined Day P&L     : ${position.get('current_day_pnl', 0):,.2f}",
            f"Total Open P&L       : ${position.get('long_open_pnl', 0):,.2f}",
            f"Held in Accounts     : {', '.join(accounts)}",
            "",
            "Per-Account Breakdown:",
        ]
        # ANALYST NOTE: Per-account detail lets Claude reason about
        # tax-aware decisions — selling from Roth has no tax impact,
        # selling from Individual triggers capital gains.
        for account in position.get("account_breakdown", []):
            lines.append(
                f"  • {account.get('account_label', '?'):<15} "
                f"{account.get('quantity', 0):.0f} shares @ "
                f"${account.get('average_price', 0):,.2f} avg = "
                f"${account.get('market_value', 0):,.2f} market value "
                f"(P&L: ${account.get('long_open_pnl', 0):,.2f})"
            )
        return lines
    else:
        # Single-account holding — standard display
        return [
            "\n--- POSITION CONTEXT (You currently hold this) ---",
            f"Account        : {accounts[0] if accounts else '?'}",
            f"Shares Held    : {position.get('quantity', 0):.0f}",
            f"Avg Cost Basis : ${position.get('average_price', 0):,.2f}",
            f"Market Value   : ${position.get('market_value', 0):,.2f}",
            f"Day P&L        : ${position.get('current_day_pnl', 0):,.2f}",
            f"Total Open P&L : ${position.get('long_open_pnl', 0):,.2f}",
        ]


# =============================================================================
# PHASE 4b BATCH 1 USER-PROMPT SECTIONS (dark until go-live; DP-V29..V33)
# =============================================================================
import re as _re

LOW_BASE_YOY_PCT = 300.0      # 4b-3, fixed 2026-12-08: at or above +300.0% the
                              # prior-year base is under a quarter of the current
                              # value, so the percentage reads as news when it is
                              # arithmetic. edgar_client already withholds YoY when
                              # either endpoint is <= 0 (2026-08-02), so only the
                              # upside case is left to guard.
_YOY_RE = _re.compile(r"YoY \+(\d+\.\d)%")


def guard_low_base_yoy(text):
    """(text, n_guarded). 4b-3: 'YoY +626.5%' -> 'YoY n/m (small base)' when the
    RENDERED value is >= LOW_BASE_YOY_PCT. Applied to edgar_client's rendered
    block, whose format is fixed ('  YoY {yoy:+.1f}%'), so this equals guarding
    at render time without touching edgar_client."""
    if not text:
        return text, 0
    n = [0]

    def sub(m):
        if float(m.group(1)) >= LOW_BASE_YOY_PCT:
            n[0] += 1
            return "YoY n/m (small base)"
        return m.group(0)
    return _YOY_RE.sub(sub, text), n[0]


def _build_volume_lines_p4b1(quote, volume_history, as_of_et):
    """4b-7 on the R-2 basis (DP-V32): every number is Schwab's CONSOLIDATED
    volume. X = quote totalVolume so far (includes pre-market); V and A = daily
    candle volumes of completed sessions (the candle's volume equals the
    consolidated full day: candle_probe Q4, 2026-12-07). One basis, so the
    ratio is like for like. `volume_history`: completed sessions, oldest first,
    [{"date", "volume"}]."""
    x = quote.get("totalVolume")
    when = f" as of {as_of_et} ET" if as_of_et else ""
    if as_of_et and as_of_et < "09:30":
        line1 = (f"Volume today so far: {int(x or 0):,}{when} - pre-open; the regular "
                 "session has not started (overnight and pre-market trading only)")
    else:
        line1 = (f"Volume today so far: {int(x or 0):,}{when} - consolidated, including "
                 "pre-market; the regular session opened 09:30 ET, so this is a partial "
                 "day and not comparable to a full-day figure")
    vols = [v for v in (volume_history or []) if v.get("volume")]
    if len(vols) < 10:
        line2 = (f"Volume, last completed session: unavailable ({len(vols)} completed "
                 "session(s) with volume; 10 needed)")
    else:
        last = vols[-1]
        avg = sum(v["volume"] for v in vols[-10:]) / 10.0
        ratio = last["volume"] / avg if avg else 0.0
        line2 = (f"Volume, last completed session ({last['date']}): {int(last['volume']):,} - "
                 f"10-session average of completed sessions: {int(round(avg)):,} "
                 f"(ratio {ratio:.1f}x)")
    return [line1, line2]


def _build_event_line_p4b1(event):
    """4b-2: the next scheduled earnings report, from the newest
    earnings_calendar_<D'>.json dated BEFORE the session (point in time).
    `event`: None (name not in the calendar), or {"date", "hour", "note",
    "sessions_ahead"} with sessions_ahead recomputed against the session."""
    if not event:
        return "\nNext scheduled earnings report: not tracked for this name (fund or no coverage)"
    if not event.get("date"):
        note = event.get("note") or "none scheduled"
        return f"\nNext scheduled earnings report: none scheduled ({note})"
    hour = event.get("hour")
    hour_txt = f" ({hour})" if hour and hour != "?" else ""
    k = event.get("sessions_ahead")
    if k is None:
        ahead = ""
    elif k == 0:
        ahead = " - today"
    else:
        ahead = f" - {k} trading session{'s' if k != 1 else ''} from today"
    return f"\nNext scheduled earnings report: {event['date']}{hour_txt}{ahead}"


def build_user_prompt(quote, position=None, headlines=None, metrics=None,
                      price_history=None, prior_signals=None, extra_context="",
                      variant="A", position_lines=None, volume_history=None,
                      event=None, as_of_et=None):
    """(user_prompt, info). For every variant except P4B1 this is EXACTLY the
    assembly get_signal has used since 2026-11-03 (input_capture mirrors it and
    --selftest compares them byte for byte). P4B1 replaces the one volume line
    with two (4b-7), adds the event line after the position block (4b-2) and
    guards low-base YoY in the filings block (4b-3). `position_lines` lets a
    replay use the rendered block from an inputs record."""
    p4 = str(variant).upper() == P4B1
    info = {"yoy_guarded": 0}
    parts = []
    mkt = list(_build_market_data_section(quote))
    if p4:
        mkt = [ln for ln in mkt if not ln.startswith("Volume: ")]
        mkt[-1:-1] = _build_volume_lines_p4b1(quote, volume_history, as_of_et)
    parts.extend(mkt)
    parts.extend(_build_fundamentals_section(quote))
    parts.extend(_build_price_history_section(price_history))  # H1
    parts.extend(_build_prior_signal_section(prior_signals))   # S1 (H1 feature-level)
    parts.extend(position_lines if position_lines is not None else _build_position_section(position))
    if p4:
        parts.append(_build_event_line_p4b1(event))

    if headlines:
        parts.append("\nRecent News Headlines:")
        for i, headline in enumerate(headlines[:5], 1):
            parts.append(f"  {i}. {headline}")
    else:
        parts.append("\nRecent News Headlines: None provided")

    if metrics:
        parts.append("\nKey Financial Metrics:")
        for key, value in metrics.items():
            parts.append(f"  {key}: {value}")

    if extra_context:
        ctx = extra_context.strip()
        if p4:
            ctx, info["yoy_guarded"] = guard_low_base_yoy(ctx)
        parts.append("\n" + ctx)

    parts.append("\nBased on this data, generate your structured JSON signal.")
    return "\n".join(parts), info


def _response_text(response):
    """The reply's text. A thinking model (Opus 5.5 thinks adaptively on every
    call) returns a thinking block before the text block, so content[0] is not
    the answer; the old content[0].text would raise and the row would become an
    'unknown_error' HOLD at 0. Only 'text' blocks are joined; a block with no
    type but a .text (the selftest stubs) counts as text."""
    out = []
    for b in getattr(response, "content", None) or []:
        t = getattr(b, "type", None)
        if t == "text" or (t is None and hasattr(b, "text")):
            out.append(b.text)
    return "".join(out)


def _p4b1_no_dupes(pairs):
    """object_pairs_hook for the F-33 repair: a key given twice is refused."""
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate key in a repaired reply")
    return dict(pairs)


def schema_errors_p4b1(sig):
    """F-33 (DP-V44): the fields a P4B1 reply must carry, the same three that
    shadow_4b's rehearsal checks (signal, confidence, data_quality). Returns the
    names that fail; empty means the reply may be used."""
    bad = []
    if sig.get("signal") not in ("BUY", "SELL", "HOLD"):
        bad.append("signal")
    if not isinstance(sig.get("confidence"), int) or not 0 <= sig["confidence"] <= 100:
        bad.append("confidence")
    if sig.get("data_quality") not in ("HIGH", "MEDIUM", "LOW"):
        bad.append("data_quality")
    return bad


def parse_reply_p4b1(raw_text):
    """F-31 (DP-V41): the P4B1 reply parser. Returns (signal_dict, note).

    The live variant keeps its own one-line json.loads in get_signal, byte for
    byte. For P4B1 (and the rehearsal's two arms) a reply is read as follows:
      1. code fences stripped, then json.loads on the whole text, as before;
      2. if that fails, every top-level JSON object in the text is decoded
         (json.JSONDecoder.raw_decode at each '{' outside an object already read);
         EXACTLY ONE object -> accepted, and the note says how many characters
         of text sat outside it; TWO OR MORE -> an error ("ambiguous"), never a
         guess between drafts; NONE -> the original JSONDecodeError.
      3. F-33 (DP-V44, 2026-12-28): if the one object is followed by text that
         starts with ',' the object was closed early and its remaining fields
         sit after the brace (UNH and NVDA, RB 2026-12-28:
         '..."reasoning":"..."},"bull_case":...,"data_quality":"HIGH",...}').
         Exactly one repair is tried: drop that one stray '}'. It is accepted
         only if the result is ONE object with no key given twice, keeping
         every field of the early object unchanged, with no further object
         or stray field after it (one repair only). Anything else is an error
         ("truncated"), never the early object alone and never a guess.
    Raises json.JSONDecodeError on failure, so callers keep their except path."""
    txt = raw_text.replace("```json", "").replace("```", "").strip()
    try:
        return json.loads(txt), None
    except json.JSONDecodeError as first:
        dec, objs, i = json.JSONDecoder(), [], txt.find("{")
        while i != -1:
            try:
                obj, end = dec.raw_decode(txt, i)
            except json.JSONDecodeError:
                i = txt.find("{", i + 1)
                continue
            if isinstance(obj, dict):
                objs.append((i, end, obj))
            i = txt.find("{", end)
        if len(objs) == 1:
            i, end, obj = objs[0]
            if txt[end:].lstrip().startswith(","):                  # F-33 (DP-V44)
                fixed = txt[:end - 1] + txt[end:]
                try:
                    full, end2 = json.JSONDecoder(object_pairs_hook=_p4b1_no_dupes).raw_decode(fixed, i)
                except (json.JSONDecodeError, ValueError):
                    full, end2 = None, None
                if (isinstance(full, dict) and len(full) > len(obj)
                        and all(k in full and full[k] == v for k, v in obj.items())
                        and "{" not in fixed[end2:]
                        and not fixed[end2:].lstrip().startswith(",")):
                    outside = len(fixed[:i].strip()) + len(fixed[end2:].strip())
                    last = list(obj)[-1] if obj else ""
                    return full, ("repaired: one stray '}' after the field \"%s\" removed; "
                                  "%d char(s) of text outside it" % (last, outside))
                raise json.JSONDecodeError("truncated: one object closed early, with fields after it",
                                           txt, end)
            outside = len(txt[:i].strip()) + len(txt[end:].strip())
            return obj, "recovered: one JSON object, %d char(s) of text outside it" % outside
        if len(objs) > 1:
            raise json.JSONDecodeError("ambiguous: %d JSON objects in the reply" % len(objs), txt, objs[1][0])
        raise first


# =============================================================================
# SIGNAL GENERATION
# =============================================================================

def get_signal(ticker: str, quote: dict, position: dict = None,
               headlines: list = None, metrics: dict = None,
               price_history: list = None, prior_signals: list = None,
               prompt_variant: str = "A", extra_context: str = "",
               position_lines: list = None, volume_history: list = None,
               event: dict = None, as_of_et: str = None) -> dict:
    """
    Generate a structured trading signal for a ticker using Claude.

    Args:
        ticker     (str):  Stock symbol
        quote      (dict): Quote data from schwab_client.get_quote()
        position   (dict): Optional consolidated position context
        headlines  (list): Optional list of recent headlines
        metrics    (dict): Optional financial metrics
        price_history (list): Optional prior-N-day closes (H1 trajectory input)
        prior_signals (list): Optional last-N own outputs for this ticker
                              (S1 prior-signal state input)
        prompt_variant (str): "A" (base build) or "B" (H2 symmetric framing)
        extra_context (str): Optional pre-rendered prompt sections from the
                             WS1 provider registry (context_providers.
                             run_prompt_context). Phase 3-C: the EDGAR SEC
                             filing section. "" contributes nothing.

    ANALYST NOTE (2026-08-02, Phase 3-C / EW1):
        extra_context is THE ENTIRE INTEGRATION SURFACE for prompt-mode
        context providers — one parameter, appended as a prompt section.
        It is deliberately opaque: this module never parses it, never
        inspects it, and never lets it reach confidence, the blend or the
        risk gate. DP-4 holds — filings shape the signal only through the
        model's reasoning on the text below.
        AMENDED 2026-12-08 (4b-3, DP-V33): under the P4B1 variant ONLY, the
        rendered block passes through guard_low_base_yoy(), which rewrites
        "YoY +NNN.N%" at or above +300.0% to "YoY n/m (small base)". That is
        the one place this module reads the block's text. It still never
        reaches confidence, the blend or the gate. Every other variant sends
        the block byte for byte as before (--selftest).

    Returns:
        dict: Structured signal, or error dict
    """
    user_prompt, prompt_info = build_user_prompt(
        quote, position=position, headlines=headlines, metrics=metrics,
        price_history=price_history, prior_signals=prior_signals,
        extra_context=extra_context, variant=prompt_variant,
        position_lines=position_lines, volume_history=volume_history,
        event=event, as_of_et=as_of_et)
    gen = GENERATORS[P4B1 if str(prompt_variant).upper() == P4B1 else "live"]

    try:
        response = client.messages.create(
            model=gen["model"],
            max_tokens=gen["max_tokens"],
            system=build_system_prompt(prompt_variant),
            messages=[{"role": "user", "content": user_prompt}]
        )

        stop = getattr(response, "stop_reason", None)
        if stop == "max_tokens":
            # A reply cut off by the budget is not a signal (DP-V29).
            print(f"[claude_signal] {ticker}: reply truncated at max_tokens={gen['max_tokens']}")
            return {
                "ticker"     : ticker,
                "signal"     : "HOLD",
                "confidence" : 0,
                "reasoning"  : "Signal generation failed — reply truncated at max_tokens.",
                "risk_flags" : ["parse_error", "truncated"],
                "error"      : "stop_reason=max_tokens",
                "model"      : gen["model"],
                "prompt_variant": prompt_variant,
            }

        raw_text = _response_text(response).strip()
        is_p4b1 = str(prompt_variant).upper() == P4B1
        if is_p4b1:
            signal, parse_note = parse_reply_p4b1(raw_text)     # F-31 (DP-V41)
            if parse_note:
                signal["parse_note"] = parse_note
            bad = schema_errors_p4b1(signal)                    # F-33 (DP-V44)
            if bad:
                # A reply missing a required field is never used live: it is a
                # HOLD at 0 with the raw reply kept, exactly as a parse error.
                print(f"[claude_signal] P4B1 reply out of schema: {', '.join(bad)}")
                return {
                    "ticker"        : ticker,
                    "signal"        : "HOLD",
                    "confidence"    : 0,
                    "reasoning"     : "Signal generation failed — reply out of schema.",
                    "risk_flags"    : ["parse_error", "schema_error"],
                    "error"         : "schema: " + ", ".join(bad),
                    "raw_reply"     : raw_text[:4000],
                    "prompt_variant": prompt_variant,
                    **({"parse_note": parse_note} if parse_note else {}),
                }
        else:
            clean_text = raw_text.replace("```json", "").replace("```", "").strip()
            signal = json.loads(clean_text)

        signal["model"]         = gen["model"]
        signal["input_tokens"]  = response.usage.input_tokens
        signal["output_tokens"] = response.usage.output_tokens
        signal["prompt_variant"] = prompt_variant
        if str(prompt_variant).upper() == P4B1:
            signal["stop_reason"] = stop
            signal["yoy_guarded"] = prompt_info["yoy_guarded"]

        return signal

    except json.JSONDecodeError as e:
        print(f"[claude_signal] Failed to parse Claude's response as JSON: {e}")
        return {
            "ticker"     : ticker,
            "signal"     : "HOLD",
            "confidence" : 0,
            "reasoning"  : "Signal generation failed — JSON parse error.",
            "risk_flags" : ["parse_error"],
            "error"      : str(e),
            **({"raw_reply": raw_text[:4000], "prompt_variant": prompt_variant}
               if str(prompt_variant).upper() == P4B1 else {}),
        }

    except Exception as e:
        print(f"[claude_signal] Unexpected error: {e}")
        return {
            "ticker"     : ticker,
            "signal"     : "HOLD",
            "confidence" : 0,
            "reasoning"  : "Signal generation failed — unexpected error.",
            "risk_flags" : ["unknown_error"],
            "error"      : str(e)
        }


# =============================================================================
# SIGNAL DISPLAY
# =============================================================================

def print_signal(signal: dict) -> None:
    """Pretty-print a signal dict to the terminal for human review."""
    COLORS = {
        "BUY"  : "\033[92m",
        "SELL" : "\033[91m",
        "HOLD" : "\033[93m",
        "RESET": "\033[0m"
    }

    sig   = signal.get("signal", "HOLD")
    conf  = signal.get("confidence", 0)
    raw   = signal.get("confidence_raw")
    conf_str = f"{conf}%" if raw in (None, conf) else f"{conf}% (raw {raw}%)"
    color = COLORS.get(sig, COLORS["RESET"])

    print("\n" + "="*60)
    print(f"  SIGNAL: {color}{sig}{COLORS['RESET']}  |  "
          f"Ticker: {signal.get('ticker')}  |  "
          f"Confidence: {conf_str}")
    print("="*60)
    print(f"  Reasoning   : {signal.get('reasoning')}")
    print(f"  Bull Case   : {signal.get('bull_case')}")
    print(f"  Bear Case   : {signal.get('bear_case')}")
    print(f"  Time Frame  : {signal.get('time_horizon')}")
    print(f"  Data Quality: {signal.get('data_quality')}")

    position_note = signal.get("position_note", "")
    if position_note:
        print(f"  Position    : {position_note}")

    flags = signal.get("risk_flags", [])
    if flags:
        print(f"  Risk Flags  : {', '.join(flags)}")

    print(f"  Tokens Used : {signal.get('input_tokens', '?')} in / "
          f"{signal.get('output_tokens', '?')} out")
    print("="*60 + "\n")


# =============================================================================
# SELFTEST (ADDED 2026-12-08, R-4 / DP-V33) - offline, the API client stubbed
# =============================================================================
# Run: python claude_signal.py --selftest
# Frozen hashes: an edit to either system prompt fails here. The live prompt is
# the record's treatment (era A-S1D2-B1-E1); P4B1 is pre-registered text.
FROZEN_SYSTEM_SHA = {
    "live": "a4dcf01e9bb08756fde802051cf36bec35ddd56af9ce82c2c56876566a65b4e5",
    "P4B1": "c5695ae2506aec76ea1027bbd0aad99bb2f330ea6858294c57b8e32b19f10722",
}


def _selftest():
    import hashlib
    import glob
    import os
    global client
    fails = []

    def chk(name, ok, detail=""):
        print("  [%s] %s%s" % ("PASS" if ok else "FAIL", name, ("  " + str(detail)) if detail else ""))
        if not ok:
            fails.append(name)

    sha = lambda t: hashlib.sha256(t.encode("utf-8")).hexdigest()   # noqa: E731
    chk("live system prompt unchanged (frozen SHA-256)", sha(SYSTEM_PROMPT) == FROZEN_SYSTEM_SHA["live"])
    chk("P4B1 system prompt as pre-registered (frozen SHA-256)",
        sha(SYSTEM_PROMPT_P4B1) == FROZEN_SYSTEM_SHA["P4B1"], sha(SYSTEM_PROMPT_P4B1)[:12])
    chk("the era stamp selects the live prompt", build_system_prompt("A-S1D2-B1-E1") == SYSTEM_PROMPT)
    chk("P4B1 selects the 4b prompt", build_system_prompt("P4B1") == SYSTEM_PROMPT_P4B1)

    class _T:                       # a text block
        type = "text"

        def __init__(self, t):
            self.text = t

    class _K:                       # a thinking block: no .text
        type = "thinking"
        thinking = "..."

    class _U:
        input_tokens = 10
        output_tokens = 20

    class _R:
        def __init__(self, blocks, stop="end_turn"):
            self.content, self.usage, self.stop_reason = blocks, _U(), stop

    class _Stub:
        def __init__(self, reply):
            self.calls, outer, self._reply = [], self, reply

            class _M:
                def create(self, **kw):
                    outer.calls.append(kw)
                    return outer._reply
            self.messages = _M()

    ok_json = '{"ticker": "TST", "signal": "BUY", "confidence": 71, "data_quality": "HIGH"}'
    import input_capture as ic
    q, pos, hist, prior = ic._FIX_QUOTE, ic._FIX_POS_ONE, ic._FIX_HIST, ic._FIX_PRIOR
    heads, ctx = ic._FIX_HEADS, ic._FIX_CTX
    real = client
    try:
        # live: the prompt, the model and the budget are exactly as before
        stub = _Stub(_R([_T(ok_json)]))
        client = stub
        sig = get_signal("SPCX", q, position=pos, headlines=heads, price_history=hist,
                         prior_signals=prior, prompt_variant="A-S1D2-B1-E1", extra_context=ctx)
        kw = stub.calls[-1]
        legacy = ic.rebuild_user_prompt(q, pos, heads, hist, prior, ctx)
        chk("live user prompt == input_capture's legacy assembly, byte for byte",
            kw["messages"][0]["content"] == legacy)
        chk("live call: claude-sonnet-4-6, max_tokens 800, the live system prompt",
            kw["model"] == "claude-sonnet-4-6" and kw["max_tokens"] == 800 and kw["system"] == SYSTEM_PROMPT)
        chk("live signal parsed; no P4B1-only fields added",
            sig.get("signal") == "BUY" and "stop_reason" not in sig and sig.get("model") == "claude-sonnet-4-6")

        # P4B1: the 4b generator and prompt
        vh = [{"date": f"2026-11-{d:02d}", "volume": 1000 + 100 * i} for i, d in enumerate(range(17, 28))]
        ev = {"date": "2026-12-17", "hour": "amc", "sessions_ahead": 7}
        ctx4 = ctx + "  Total liabilities          $277.9M  YoY +626.5%\n  Revenue  $1.0B  YoY +12.5%\n"
        stub = _Stub(_R([_K(), _T(ok_json)]))
        client = stub
        sig4 = get_signal("SPCX", q, position=pos, headlines=heads, price_history=hist,
                          prior_signals=prior, prompt_variant="P4B1", extra_context=ctx4,
                          volume_history=vh, event=ev, as_of_et="10:38")
        kw4 = stub.calls[-1]
        up = kw4["messages"][0]["content"]
        chk("P4B1 call: claude-opus-5-5, max_tokens 16000, the 4b system prompt",
            kw4["model"] == "claude-opus-5-5" and kw4["max_tokens"] == 16000 and kw4["system"] == SYSTEM_PROMPT_P4B1)
        chk("thinking block first -> the text block is parsed (BUY 71)",
            sig4.get("signal") == "BUY" and sig4.get("confidence") == 71, sig4.get("error"))
        try:
            _R([_K(), _T(ok_json)]).content[0].text
            neg = False
        except AttributeError:
            neg = True
        chk("NEGATIVE CONTROL: the old content[0].text fails on a thinking reply", neg)
        chk("P4B1: the old one-line volume is gone", "\nVolume: " not in "\n" + up)
        chk("P4B1: two volume lines on one consolidated basis",
            "Volume today so far: 24,912,345 as of 10:38 ET - consolidated" in up
            and "Volume, last completed session (2026-11-27): 2,000 - 10-session average of completed sessions: 1,550 (ratio 1.3x)" in up)
        chk("P4B1: event line after the position block",
            up.index("Next scheduled earnings report: 2026-12-17 (amc) - 7 trading sessions from today")
            > up.index("POSITION CONTEXT"))
        chk("P4B1: +626.5% guarded, +12.5% kept", "YoY n/m (small base)" in up and "YoY +12.5%" in up
            and "+626.5%" not in up and sig4.get("yoy_guarded") == 1)
        chk("P4B1: stop_reason recorded", sig4.get("stop_reason") == "end_turn")

        # truncated reply
        stub = _Stub(_R([_K(), _T('{"ticker": "TS')], stop="max_tokens"))
        client = stub
        sigt = get_signal("SPCX", q, prompt_variant="P4B1", volume_history=vh)
        chk("max_tokens -> flagged 'truncated', never parsed as a signal",
            "truncated" in sigt.get("risk_flags", []) and sigt.get("confidence") == 0)
    finally:
        client = real

    # F-31 (DP-V41): the P4B1 parser, and the live path unchanged
    pr, note = parse_reply_p4b1(ok_json)
    chk("F-31: a clean reply parses with no note", pr.get("signal") == "BUY" and note is None)
    pr, note = parse_reply_p4b1(ok_json + "\n\nNote: confidence held flat.")
    chk("F-31: one object + trailing text -> recovered, note counts the text",
        pr.get("confidence") == 71 and note.startswith("recovered") and "27 char" in note, note)
    pr, note = parse_reply_p4b1("Here is the signal:\n```json\n" + ok_json + "\n```")
    chk("F-31: leading prose and fences -> recovered", pr.get("ticker") == "TST" and note.startswith("recovered"))
    nested = '{"ticker": "TST", "signal": "HOLD", "confidence": 50, "data_quality": "HIGH", "x": {"a": {"b": 1}}} ok'
    pr, note = parse_reply_p4b1(nested)
    chk("F-31: a nested object is one object, not three", pr.get("x") == {"a": {"b": 1}} and note.startswith("recovered"))
    for bad, want in ((ok_json + "\n" + ok_json.replace("71", "73"), "ambiguous: 2"),
                      ("no json here at all", "Expecting value"),
                      ('{"ticker": "TST", "signal": "BU', "Unterminated")):
        try:
            parse_reply_p4b1(bad)
            chk("F-31: %r is an error" % want, False)
        except json.JSONDecodeError as e:
            chk("F-31: %s -> an error (%s)" % (want.split(":")[0], e.msg[:40]), want in e.msg, e.msg)
    real2 = client
    try:
        client = _Stub(_R([_K(), _T(ok_json + " trailing words")]))
        live_sig = get_signal("TST", q, prompt_variant="A-S1D2-B1-E1")
        chk("F-31: the LIVE variant is unchanged - trailing text is still a parse error there",
            "parse_error" in live_sig.get("risk_flags", []) and "raw_reply" not in live_sig)
        client = _Stub(_R([_K(), _T(ok_json + " trailing words")]))
        p_sig = get_signal("TST", q, prompt_variant="P4B1", volume_history=vh)
        chk("F-31: P4B1 recovers it and records the note", p_sig.get("signal") == "BUY"
            and (p_sig.get("parse_note") or "").startswith("recovered"))
        client = _Stub(_R([_K(), _T(ok_json + ok_json)]))
        p_bad = get_signal("TST", q, prompt_variant="P4B1", volume_history=vh)
        chk("F-31: P4B1 two objects -> parse error with the raw reply kept",
            "parse_error" in p_bad.get("risk_flags", []) and p_bad.get("raw_reply", "").startswith('{"ticker"'))
    finally:
        client = real2

    # F-33 (DP-V44): an object closed early, its other fields after the brace
    early = ('{"ticker":"TST","signal":"BUY","confidence":60,"time_horizon":"MEDIUM",'
             '"reasoning":"Thesis holds; confidence reset."},"bull_case":"Re-rating.",'
             '"bear_case":"Cost trend.","risk_flags":["earnings in window"],'
             '"data_quality":"HIGH","position_note":""}')
    pr, note = parse_reply_p4b1(early)
    chk("F-33: closed early -> repaired: all 10 fields, signal and confidence unchanged",
        len(pr) == 10 and pr.get("signal") == "BUY" and pr.get("confidence") == 60
        and pr.get("data_quality") == "HIGH" and pr.get("risk_flags") == ["earnings in window"]
        and (note or "").startswith("repaired: one stray '}' after the field \"reasoning\""), note)
    pr, note = parse_reply_p4b1(early + "\n\nThat is my answer.")
    chk("F-33: closed early, prose after -> repaired, the prose counted as outside",
        pr.get("data_quality") == "HIGH" and "18 char" in (note or ""), note)
    for bad, label in ((early.replace('"bull_case"', '"signal"', 1), "a key given twice (signal)"),
                       (early.replace('"data_quality":"HIGH"', '"data_quality":"HIGH"}'), "a second stray brace"),
                       (early.replace(',"bull_case":"Re-rating.",', ',bull_case Re-rating,'), "orphan text that is not JSON"),
                       (early + ' {"ticker":"TST","signal":"SELL","confidence":70,"data_quality":"LOW"}',
                        "a second object after it")):
        try:
            got, n2 = parse_reply_p4b1(bad)
            chk("F-33 NEGATIVE: %s -> an error, never the early object" % label, False, (n2, got.get("signal")))
        except json.JSONDecodeError as e:
            chk("F-33 NEGATIVE: %s -> an error (%s)" % (label, e.msg[:42]),
                "truncated" in e.msg or "ambiguous" in e.msg, e.msg)
    pr, note = parse_reply_p4b1(ok_json + "\n\nNote: confidence held flat.")
    chk("F-33: text after the object that does not start with ',' is still 'recovered' (F-31 unchanged)",
        (note or "").startswith("recovered"))
    chk("F-33: the schema check names the missing field",
        schema_errors_p4b1({"signal": "BUY", "confidence": 60}) == ["data_quality"]
        and schema_errors_p4b1({"signal": "STRONG BUY", "confidence": 101, "data_quality": "OK"})
        == ["signal", "confidence", "data_quality"] and schema_errors_p4b1(json.loads(ok_json)) == [])
    real3 = client
    try:
        client = _Stub(_R([_K(), _T(early)]))
        rs = get_signal("TST", q, prompt_variant="P4B1", volume_history=vh)
        chk("F-33: live P4B1 uses the repaired reply (BUY 60, data quality HIGH, note kept)",
            rs.get("signal") == "BUY" and rs.get("confidence") == 60 and rs.get("data_quality") == "HIGH"
            and (rs.get("parse_note") or "").startswith("repaired") and not rs.get("error"), rs.get("error"))
        client = _Stub(_R([_K(), _T('{"ticker": "TST", "signal": "BUY", "confidence": 60} extra')]))
        rs = get_signal("TST", q, prompt_variant="P4B1", volume_history=vh)
        chk("F-33: live P4B1 out of schema (no data_quality) -> HOLD 0, error named, raw kept",
            rs.get("signal") == "HOLD" and rs.get("confidence") == 0 and rs.get("error") == "schema: data_quality"
            and "schema_error" in rs.get("risk_flags", []) and rs.get("raw_reply", "").startswith('{"ticker"'), rs)
        client = _Stub(_R([_K(), _T('{"ticker": "TST", "signal": "BUY", "confidence": 60}')]))
        lv = get_signal("TST", q, prompt_variant="A-S1D2-B1-E1")
        chk("F-33: the LIVE variant is unchanged - no schema check, no new fields",
            lv.get("signal") == "BUY" and "error" not in lv and "parse_note" not in lv)
    finally:
        client = real3

    # guard edges
    g, n = guard_low_base_yoy("  A  $1  YoY +299.9%\n  B  $1  YoY +300.0%\n  C  $1  YoY -73.7%\n  D  $1  vs $2.0M prior year")
    chk("guard: +299.9 kept, +300.0 guarded, -73.7 kept, prior-year text untouched",
        n == 1 and "YoY +299.9%" in g and "B  $1  YoY n/m (small base)" in g and "YoY -73.7%" in g and "prior year" in g)
    # volume line edges
    l1, l2 = _build_volume_lines_p4b1({"totalVolume": 500}, vh[:9], "09:05")
    chk("volume: pre-open wording; fewer than 10 sessions -> unavailable",
        "pre-open" in l1 and "unavailable (9 completed" in l2)
    # event line edges
    chk("event: none scheduled", _build_event_line_p4b1({"date": None, "note": "none scheduled in window"})
        .endswith("none scheduled (none scheduled in window)"))
    chk("event: not tracked", "not tracked" in _build_event_line_p4b1(None))
    chk("event: today", _build_event_line_p4b1({"date": "2026-12-08", "hour": "bmo", "sessions_ahead": 0})
        .endswith("2026-12-08 (bmo) - today"))

    # real captured inputs, if present: the live prompt still replays to its fingerprint
    here = os.path.dirname(os.path.abspath(__file__))
    caps = sorted(glob.glob(os.path.join(here, "logs", "inputs_*.jsonl")))
    if caps:
        import json as _j
        recs = [_j.loads(x) for x in open(caps[-1], encoding="utf-8") if x.strip()]
        v2 = [r for r in recs if r.get("capture_version", 1) >= 2 and not r.get("position_lines_masked")]
        good = sum(1 for r in v2 if ic.rebuild_from_record(r)[1])
        chk("captured %s: %d of %d records replay to their recorded fingerprint"
            % (os.path.basename(caps[-1]), good, len(v2)), good == len(v2) and len(v2) > 0)
    else:
        print("  [SKIP] no logs/inputs_*.jsonl here; the fixture checks above still ran")

    print("  claude_signal selftest: %s" % ("ALL PASS" if not fails else "FAIL " + ", ".join(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    import sys as _sys
    if "--selftest" in _sys.argv:
        _sys.exit(_selftest())
    print("claude_signal.py is a library. Run: python claude_signal.py --selftest")

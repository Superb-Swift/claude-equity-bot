# =============================================================================
# schwab_client.py
# =============================================================================
# PURPOSE:
#   Handles all communication with the Charles Schwab Trader API.
#   Supports multiple accounts with friendly labels.
#
# ANALYST NOTE:
#   This file is the "data layer" of the bot. It knows nothing about Claude
#   or trading decisions — it only knows how to talk to Schwab and return
#   clean data.
#
# DEPENDENCIES:
#   pip install schwab-py python-dotenv
# =============================================================================

import os
import re
import time
import schwab
from datetime import datetime, timezone
from dotenv import load_dotenv

# CLASS-SHARE SYMBOLS (ADDED 2026-11-16). Schwab spells a class share with a
# slash ("BRK/B"). Every log parser in this repo, Finnhub, and the SEC alias in
# edgar_client read the dot form ("BRK.B"), so the repo's ticker is the dot form
# and only Schwab requests see the slash. schwab-py's get_quote() puts the
# symbol in the URL path, where "BRK/B" became /marketdata/v1/BRK/B/quotes and
# 404'd on 2026-11-16; class shares therefore go through get_quotes(), which
# sends the symbol as a query value. Only the one-letter class pattern below is
# translated, so no existing name's request changes.
_CLASS_SHARE_DOT = re.compile(r"^[A-Z]{1,5}\.[A-Z]$")
_CLASS_SHARE_SLASH = re.compile(r"^[A-Z]{1,5}/[A-Z]$")


def schwab_symbol(ticker):
    """Repo ticker -> Schwab symbol ("BRK.B" -> "BRK/B"); anything else unchanged."""
    if isinstance(ticker, str) and _CLASS_SHARE_DOT.match(ticker):
        return ticker.replace(".", "/")
    return ticker


def repo_symbol(symbol):
    """Schwab symbol -> repo ticker ("BRK/B" -> "BRK.B"); anything else unchanged."""
    if isinstance(symbol, str) and _CLASS_SHARE_SLASH.match(symbol):
        return symbol.replace("/", ".")
    return symbol

# H1 WINDOW FIX (proposed 2026-08-26): Schwab stamps daily candles in a
# zone east of this machine. Converting with local-time fromtimestamp()
# dated every candle one day early, which let today's in-progress candle
# through the completed-sessions filter. Both sides of the comparison are
# now explicit: candle dates come from UTC, 'today' comes from Eastern.
try:
    from zoneinfo import ZoneInfo
    _MARKET_TZ = ZoneInfo("America/New_York")
except Exception:                      # pragma: no cover
    _MARKET_TZ = timezone.utc

load_dotenv()

APP_KEY      = os.getenv("SCHWAB_APP_KEY")
APP_SECRET   = os.getenv("SCHWAB_APP_SECRET")
CALLBACK_URL = os.getenv("CALLBACK_URL", "https://1XX.0.0.1:XXXX")
TOKEN_PATH   = os.getenv("TOKEN_PATH", "token.json")


# =============================================================================
# ACCOUNT LABELS
# =============================================================================

# ANALYST NOTE: Account numbers are loaded from .env so they never
# leak into source control. The .env file is gitignored.
ROTH_ACCOUNT       = os.getenv("ROTH_ACCOUNT_NUMBER", "")
INDIVIDUAL_ACCOUNT = os.getenv("INDIVIDUAL_ACCOUNT_NUMBER", "")

ACCOUNT_LABELS = {
    ROTH_ACCOUNT       : "Roth IRA",
    INDIVIDUAL_ACCOUNT : "Individual",
}

# AMENDED 2026-12-09 (DP-V34). Rob, 2026-12-09 19:50 CT (verbatim): "I think now
# is a good time for the experiment to only read the ROTH account, the individual
# should no longer be seen by the bot." The experiment reads the Roth IRA only,
# from the 2026-12-10 run. INDIVIDUAL_ACCOUNT stays in ACCOUNT_LABELS so that old
# logs keep their labels, but it is never fetched: no position, cash balance or
# per-account verdict from it reaches main.py, the risk engine, input_capture or
# portfolio_risk (all of them read get_all_portfolios()).
ACTIVE_ACCOUNTS = [
    ROTH_ACCOUNT,
]

# =============================================================================
# AUTHENTICATION
# =============================================================================

def get_client():
    """Authenticate with Schwab and return an authenticated client object."""
    if not APP_KEY or not APP_SECRET:
        raise ValueError(
            "SCHWAB_APP_KEY and SCHWAB_APP_SECRET must be set in your .env file."
        )

    return schwab.auth.easy_client(
        api_key=APP_KEY,
        app_secret=APP_SECRET,
        callback_url=CALLBACK_URL,
        token_path=TOKEN_PATH
    )


# =============================================================================
# MARKET DATA
# =============================================================================

# ANALYST NOTE: Schwab's assetMainType values that we treat as equities vs ETFs.
# This determines which fundamental fields are trustworthy.
#
# EQUITY              → individual stocks. peRatio, eps, divYield all reliable.
# COLLECTIVE_INVESTMENT → ETFs/mutual funds. peRatio is unreliable per testing
#                        (returns expense ratio or some weighted number, not
#                        the actual underlying-holdings P/E). Suppress these.
#EQUITY_ASSET_TYPES = {"EQUITY"}
#ETF_ASSET_TYPES    = {"COLLECTIVE_INVESTMENT", "ETF", "MUTUAL_FUND"}
# ANALYST NOTE: Schwab classifies ETFs as assetMainType="EQUITY" because they
# trade on exchanges like stocks. The actual fund-vs-stock distinction lives
# in assetSubType. Diagnostic on SPY confirmed:
#   AAPL → assetMainType: EQUITY, assetSubType: COE  (Common Equity)
#   SPY  → assetMainType: EQUITY, assetSubType: ETF
# We use assetSubType to detect ETFs/funds and suppress unreliable P/E values.
ETF_SUB_TYPES = {"ETF", "ETN", "CEF", "MUTUAL_FUND"}

def get_quote(ticker: str) -> dict:
    """
    Fetch a real-time quote for a single ticker symbol.

    ANALYST NOTE:
        Returns a flattened dict with an "is_etf" flag derived from
        Schwab's assetMainType. Downstream code uses this to decide
        which fundamental fields to display to Claude.

        For ETFs we suppress P/E and EPS (Schwab values are unreliable)
        but keep dividend yield since that field IS accurate for ETFs.

    Args:
        ticker (str): Stock symbol e.g. "AAPL"

    Returns:
        dict: Flattened quote data, or empty dict on failure
    """
    try:
        client = get_client()
        sym = schwab_symbol(ticker)
        if sym != ticker:
            # Class share: the multi-symbol endpoint takes the slash as a
            # query value (see CLASS-SHARE SYMBOLS above).
            response = client.get_quotes([sym])
        else:
            response = client.get_quote(ticker)
        data = response.json()

        ticker_block = data.get(sym, {}) or data.get(ticker, {})
        quote        = ticker_block.get("quote", {})
        fundamental  = ticker_block.get("fundamental", {})
        reference    = ticker_block.get("reference", {})

        # ANALYST NOTE: assetMainType lives at the top of the ticker block,
        # not inside any sub-block. Examples: "EQUITY" (AAPL),
        # "COLLECTIVE_INVESTMENT" (SPY), "MUTUAL_FUND" (some funds).
        #asset_main_type = ticker_block.get("assetMainType", "")
        #is_etf = asset_main_type in ETF_ASSET_TYPES

        asset_main_type = ticker_block.get("assetMainType", "")
        asset_sub_type  = ticker_block.get("assetSubType", "")
        is_etf = asset_sub_type in ETF_SUB_TYPES

        # For ETFs, suppress unreliable fundamental fields.
        # We pass None instead of the raw value so downstream code can
        # decide what to display.
        #
        # ANALYST NOTE (2026-08-17): the `, 0` defaults were REMOVED. They made
        #   a MISSING fundamental indistinguishable from a genuine zero, so a
        #   name Schwab reports nothing for was rendered into the prompt as
        #   "EPS: $0" and the model reasoned from it -- CBRS's own signal text
        #   reads "P/E near 480 on near-zero EPS". That is the same
        #   missing-versus-wrong distinction `fin=degraded` exists for on the
        #   EDGAR side (DP-3C-t(b)), arriving in a different file.
        #   Absent now yields None; a genuine 0.0 still yields 0.0.
        #   claude_signal.py L157-163 already renders None as "N/A" for BOTH
        #   fields, so no downstream change is required and none was made.
        #   peRatio is fixed alongside eps because it is the same defect on the
        #   adjacent line and is equally None-safe downstream; leaving it would
        #   half-fix a single fault.
        #   NOT CHANGED: `divYield` carries the same `, 0` default on L154 below
        #   and on L153/L159 of claude_signal.py, but it is formatted with
        #   "{:.2f}%" which raises TypeError on None. Fixing it needs a
        #   formatter change too, so it is recorded rather than half-done.
        #   THIS EDIT CHANGES WHAT THE MODEL RECEIVES and lands mid-E4, so it
        #   needs a dated decision-point entry. quote_dump.py must be re-run to
        #   learn which names actually move: the existing dump was captured
        #   THROUGH the defaulting code and has already lost that information.
        pe_ratio = None if is_etf else fundamental.get("peRatio")
        eps      = None if is_etf else fundamental.get("eps")

        return {
            "ticker"            : ticker,
            "asset_type"        : asset_main_type,
            "asset_sub_type"    : asset_sub_type,
            "is_etf"            : is_etf,
            "companyName"       : reference.get("description", ""),
            "lastPrice"         : quote.get("lastPrice", 0),
            "bidPrice"          : quote.get("bidPrice", 0),
            "askPrice"          : quote.get("askPrice", 0),
            "openPrice"         : quote.get("openPrice", 0),
            "closePrice"        : quote.get("closePrice", 0),
            "highPrice"         : quote.get("highPrice", 0),
            "lowPrice"          : quote.get("lowPrice", 0),
            "netChange"         : quote.get("netChange", 0),
            "netPercentChange"  : quote.get("netPercentChange", 0),
            "fiftyTwoWeekHigh"  : quote.get("52WeekHigh", 0),
            "fiftyTwoWeekLow"   : quote.get("52WeekLow", 0),
            "totalVolume"       : quote.get("totalVolume", 0),
            "avg10DayVolume"    : fundamental.get("avg10DaysVolume", 0),
            "peRatio"           : pe_ratio,    # None for ETFs
            "eps"               : eps,         # None for ETFs
            "divYield"          : fundamental.get("divYield", 0),
            "exchange"          : reference.get("exchangeName", ""),
        }

    except Exception as e:
        print(f"[schwab_client] Error fetching quote for {ticker}: {e}")
        return {}


# =============================================================================
# REGULAR-SESSION CLOSE  (R-3 / DP-V31, ADDED 2026-12-08)
# =============================================================================

def get_regular_closes(tickers) -> dict:
    """{repo ticker: {"price": float, "trade_time_ms": int}} from the quote's
    'regular' block: regularMarketLastPrice and regularMarketTradeTime.

    WHY (F-19, probe Q5 of 2026-12-07): in the evening the daily candle's
    close can still carry after-hours prints, and quote.lastPrice is an
    after-hours print. The 'regular' block holds the regular session's last
    price, stamped at the session close (NVDA 130.87 at 16:00:00 ET on 12-07,
    equal to the official close). It is the second channel R-3 requires.
    One get_quotes() call for every name. Never raises: a failure returns {}
    and the caller treats every name as having no regular close."""
    tickers = [t for t in tickers if t]
    if not tickers:
        return {}
    try:
        data = get_client().get_quotes([schwab_symbol(t) for t in tickers]).json()
    except Exception as e:                                    # noqa: BLE001
        print(f"[schwab_client] regular closes unavailable ({e}); R-3 holds every same-evening entry.")
        return {}
    out = {}
    for t in tickers:
        block = data.get(schwab_symbol(t)) or data.get(t) or {}
        reg = block.get("regular") or {}
        px, ts = reg.get("regularMarketLastPrice"), reg.get("regularMarketTradeTime")
        if isinstance(px, (int, float)) and px > 0 and isinstance(ts, (int, float)) and ts > 0:
            out[t] = {"price": float(px), "trade_time_ms": int(ts)}
    return out


# =============================================================================
# PRICE HISTORY  (H1 — prior-5-day price input)
# =============================================================================

# TRADING-DAY CANDLE GUARD (DP-V28, 2026-12-06). From Sunday 2026-12-06 the
# exchanges trade 23/5: an overnight session 21:00-04:00 ET (20:00-03:00 CT)
# whose trades belong to the NEXT trading day. Whether Schwab's daily candles
# follow that trade-date rule or the calendar is not known [?]. If they follow
# the calendar, the first overnight print creates a candle dated Sunday
# 2026-12-06, and the completed-sessions filter alone (cdate < today) admits
# it as a session -- into H1, the damper's trail5d and the WS1 blends.
# The rule is trading_calendar.is_trading_day(), the project's one session
# calendar. A candle dated on any other day is dropped and printed as a
# FINDING, never silently. On ordinary data nothing is dropped, so the output
# is identical to the pre-DP-V28 code (proved in --selftest).
try:
    import trading_calendar as _TC
except Exception:                      # pragma: no cover
    _TC = None


def is_session_candle(cdate, ticker="?", source="schwab_client") -> bool:
    """True when `cdate` is an NYSE session (DP-V28). Otherwise print a
    FINDING naming the ticker and the date, and return False. Without
    trading_calendar the candle is kept (the pre-DP-V28 behaviour) and that is
    printed too: a guard that cannot run says so."""
    if _TC is None:
        print(f"[{source}] WARNING: trading_calendar not importable -- {ticker} "
              f"candle {cdate} NOT checked against the session calendar "
              f"(DP-V28 guard off).")
        return True
    if _TC.is_trading_day(cdate):
        return True
    print(f"[{source}] FINDING: {ticker} daily candle dated {cdate} "
          f"({cdate:%a}) is not an NYSE session -- dropped (DP-V28; a "
          f"calendar-dated overnight print?)")
    return False


def completed_session_closes(candles, today, ticker="?") -> list:
    """Schwab daily candles -> [{"date", "close"}] for COMPLETED NYSE sessions,
    in feed order. Split out of get_price_history() on 2026-12-06 (DP-V28) so
    the filter can be tested offline; the dating rule is unchanged."""
    closes = []
    for c in candles:
        ts = c.get("datetime")
        close = c.get("close")
        if ts is None or close is None:
            continue
        # Schwab candle 'datetime' is epoch milliseconds, stamped in a
        # market-side zone. Date it in UTC and compare against the
        # market's own 'today' -- never the machine's local date.
        cdate = datetime.fromtimestamp(ts / 1000, tz=timezone.utc).date()
        if cdate < today and is_session_candle(cdate, ticker):   # completed sessions only
            closes.append({"date": cdate.isoformat(), "close": close})
    return closes


PRICE_HISTORY_RETRY_WAIT_S = 2     # ADDED 2026-12-10: one retry on a failed fetch


def get_price_history(ticker: str, days: int = 5) -> list:
    """
    Fetch the prior `days` COMPLETED daily closes for a ticker.

    ANALYST NOTE (H1):
        Phase 2's strongest finding was a 3-5 day confidence update lag —
        the model's confidence trailed price moves by several sessions
        (the WMT trace: held 62% through three ~-11% losses, then caught
        up only as the losses shrank). H1 feeds the recent closing path
        into the prompt so the model can react to the move now, not later.

        Returns the most recent `days` sessions that have ALREADY closed
        (today's in-progress candle is excluded), oldest-first:
            [{"date": "2026-06-05", "close": 211.97}, ...]
        Returns [] on failure; the prompt builder degrades gracefully.
    """
    try:
        client = get_client()
        # schwab-py daily-candle convenience method (returns ~1y of candles).
        # AMENDED 2026-12-10: one retry. On 12-10 SPCX's fetch died once on a
        # connection reset ("WinError 10054"), so SPCX ran with no H1 trace and
        # no damper. A transient network error now gets a second attempt after
        # PRICE_HISTORY_RETRY_WAIT_S; a second failure falls through to the
        # existing error line and [] exactly as before.
        try:
            response = client.get_price_history_every_day(schwab_symbol(ticker))
            candles = response.json().get("candles", [])
        except Exception as first:                                # noqa: BLE001
            print(f"[schwab_client] price history for {ticker} failed ({first}); "
                  f"retrying once in {PRICE_HISTORY_RETRY_WAIT_S}s")
            time.sleep(PRICE_HISTORY_RETRY_WAIT_S)
            response = get_client().get_price_history_every_day(schwab_symbol(ticker))
            candles = response.json().get("candles", [])
            print(f"[schwab_client] price history for {ticker}: retry succeeded")

        today = datetime.now(_MARKET_TZ).date()
        closes = completed_session_closes(candles, today, ticker)

        # The docstring promises the in-progress candle is excluded. Say so
        # out loud rather than trusting it: this is the exact condition that
        # silently held from at least 2026-08-13 to 2026-08-26.
        if closes and closes[-1]["date"] >= today.isoformat():
            print(f"[schwab_client] WARNING: newest candle for {ticker} is "
                  f"{closes[-1]['date']} against market today {today} -- "
                  f"an in-progress session reached the H1 window.")

        return closes[-days:]

    except Exception as e:
        print(f"[schwab_client] Error fetching price history for {ticker}: {e}")
        return []


# =============================================================================
# ACCOUNT DATA
# =============================================================================

def get_account_numbers() -> list:
    """Retrieve all account numbers linked to the authenticated user."""
    try:
        client = get_client()
        response = client.get_account_numbers()
        return response.json()
    except Exception as e:
        print(f"[schwab_client] Error fetching account numbers: {e}")
        return []


def get_positions(account_hash: str) -> dict:
    """Fetch current positions and balances for a given account hash."""
    try:
        client = get_client()
        response = client.get_account(
            account_hash,
            fields=client.Account.Fields.POSITIONS
        )
        return response.json()
    except Exception as e:
        print(f"[schwab_client] Error fetching positions: {e}")
        return {}


# =============================================================================
# PORTFOLIO HELPERS
# =============================================================================

def extract_held_tickers(positions: list) -> list:
    """
    Extract a clean list of ticker symbols from a Schwab positions list.

    ANALYST NOTE:
        Filters out cash equivalents and money market funds since those
        don't behave like equities and shouldn't be analyzed by Claude.
    """
    CASH_EQUIVALENTS = {
        "SWVXX", "SNAXX", "SNSXX", "SWGXX", "MMDA1",
    }

    tickers = []
    for position in positions:
        instrument = position.get("instrument", {})
        symbol     = instrument.get("symbol", "")
        asset_type = instrument.get("assetType", "")

        if not symbol:
            continue
        if symbol in CASH_EQUIVALENTS:
            continue
        # ANALYST NOTE: At this layer we accept both equities AND ETFs/funds.
        # The is_etf flag is set later in get_quote() and used to suppress
        # P/E in the Claude prompt — not to filter what gets analyzed.
        if asset_type not in ("EQUITY", "COLLECTIVE_INVESTMENT", "ETF"):
            continue

        tickers.append(symbol)

    return tickers


def get_position_detail(positions: list, ticker: str) -> dict:
    """Return the position detail for a specific ticker if held.

    AMENDED 2026-12-10 (F-28 / DP-V36): current_day_pnl is the quote-based
    figure annotate_day_pnl() put on the position ("dayProfitLoss"), or None
    when that was not available; Schwab's own field rides along as
    schwab_day_pnl and is never sent to the model. main.py fills a None from
    the ticker's own quote before the prompt is built."""
    for position in positions:
        instrument = position.get("instrument", {})
        if instrument.get("symbol") == ticker:
            return {
                "is_held"            : True,
                "quantity"           : position.get("longQuantity", 0),
                "average_price"      : position.get("averagePrice", 0),
                "market_value"       : position.get("marketValue", 0),
                "current_day_pnl"    : position.get("dayProfitLoss"),
                "current_day_pnl_pct": position.get("currentDayProfitLossPercentage", 0),
                "schwab_day_pnl"     : position.get("currentDayProfitLoss", 0),
                "long_open_pnl"      : position.get("longOpenProfitLoss", 0),
            }

    return {"is_held": False}


# =============================================================================
# DAY P&L FROM THE QUOTE  (F-28 / DP-V36, ADDED 2026-12-10)
# =============================================================================
# WHY: from 2026-12-07, Schwab's position field currentDayProfitLoss reads the
# day's change MINUS the position's whole cost basis for every lot bought
# before 12-07 (SCHD on 12-10: true -12.50, cost 614.63, field -627.13). It was
# right on 277 of 277 held rows from 11-02 to 12-04. The bot printed it in the
# overview and the [HELD] line and sent it to the model as "Day P&L"; nothing
# else reads it. The figure is now longQuantity x the quote's netChange (last
# minus previous close), from one get_quotes() call at portfolio load, the same
# moment Schwab's marketValue comes from. Schwab's field stays on the position
# and a disagreement prints a FINDING; the run never stops on one. A share
# bought TODAY legitimately differs (Schwab counts it from the purchase price,
# this from the previous close), so the FINDING names what was used.
DAY_PNL_TOL_ABS = 1.00         # dollars
DAY_PNL_TOL_FRAC = 0.005       # of market value
_QUOTED_ASSET_TYPES = ("EQUITY", "COLLECTIVE_INVESTMENT", "ETF")


def day_pnl_from_quote(quantity, quote_block):
    """quantity x (last - previous close) from a Schwab quote block (the
    'quote' sub-dict of get_quotes, or get_quote()'s flat dict). Uses netChange
    when present, else lastPrice - closePrice. None when unusable."""
    if not isinstance(quantity, (int, float)) or not quote_block:
        return None
    nc = quote_block.get("netChange")
    if not isinstance(nc, (int, float)):
        last, prev = quote_block.get("lastPrice"), quote_block.get("closePrice")
        if not (isinstance(last, (int, float)) and isinstance(prev, (int, float))
                and last > 0 and prev > 0):
            return None
        nc = last - prev
    return round(float(quantity) * float(nc), 2)


def day_pnl_finding(ticker, schwab_value, quote_value, market_value, label="?"):
    """The FINDING text when Schwab's field and the quote-based figure
    disagree beyond max(DAY_PNL_TOL_ABS, DAY_PNL_TOL_FRAC x market value);
    None when they agree or either is missing."""
    if not isinstance(schwab_value, (int, float)) or not isinstance(quote_value, (int, float)):
        return None
    tol = max(DAY_PNL_TOL_ABS, DAY_PNL_TOL_FRAC * abs(market_value or 0))
    if abs(schwab_value - quote_value) <= tol:
        return None
    return (f"[schwab_client] FINDING: {ticker} ({label}) Schwab currentDayProfitLoss "
            f"{schwab_value:,.2f} vs quote-based {quote_value:,.2f} "
            f"({schwab_value - quote_value:+,.2f}); the run uses the quote-based figure "
            f"(F-28 / DP-V36)")


def annotate_day_pnl(positions, label="?", quotes=None):
    """Set position['dayProfitLoss'] on every position: the quote-based figure
    for an equity or ETF, None for anything unquoted (a CD, a bond, cash).
    One get_quotes() call for the account unless `quotes` (a get_quotes JSON
    dict) is passed. Never raises. Returns the FINDING lines it printed."""
    syms = []
    for p in positions:
        ins = p.get("instrument") or {}
        p["dayProfitLoss"] = None
        if ins.get("symbol") and ins.get("assetType") in _QUOTED_ASSET_TYPES:
            syms.append(ins.get("schwab_symbol") or ins["symbol"])
    if not syms:
        return []
    if quotes is None:
        try:
            quotes = get_client().get_quotes(syms).json()
        except Exception as e:                                    # noqa: BLE001
            print(f"[schwab_client] day P&L quotes unavailable ({e}); main.py fills "
                  f"each held name's figure from its own quote (DP-V36).")
            return []
    findings = []
    for p in positions:
        ins = p.get("instrument") or {}
        if ins.get("assetType") not in _QUOTED_ASSET_TYPES or not ins.get("symbol"):
            continue
        block = (quotes.get(ins.get("schwab_symbol") or ins["symbol"])
                 or quotes.get(ins["symbol"]) or {})
        val = day_pnl_from_quote(p.get("longQuantity"), block.get("quote") or {})
        p["dayProfitLoss"] = val
        f = day_pnl_finding(ins["symbol"], p.get("currentDayProfitLoss"), val,
                            p.get("marketValue"), label)
        if f:
            print(f)
            findings.append(f)
    return findings


def get_account_portfolio(account_number: str, account_hash: str) -> dict:
    """Get a single account's portfolio summary including label."""
    account_data = get_positions(account_hash)
    label = ACCOUNT_LABELS.get(account_number, f"Account {account_number}")

    try:
        balances  = account_data["securitiesAccount"]["currentBalances"]
        positions = account_data["securitiesAccount"].get("positions", [])

        # Class shares arrive as "BRK/B"; every consumer (main.py, risk_engine,
        # extract_held_tickers, get_position_detail) compares against the repo
        # ticker "BRK.B". Rewrite once here and keep Schwab's spelling beside it.
        for p in positions:
            ins = p.get("instrument") or {}
            s = ins.get("symbol")
            if s and repo_symbol(s) != s:
                ins["schwab_symbol"] = s
                ins["symbol"] = repo_symbol(s)

        # F-28 / DP-V36 (2026-12-10): the day's P&L from the quote, not from
        # Schwab's currentDayProfitLoss (wrong from 12-07; see annotate_day_pnl).
        annotate_day_pnl(positions, label)

        return {
            "account_number"  : account_number,
            "account_label"   : label,
            "account_hash"    : account_hash,
            "cash_available"  : balances.get("cashAvailableForTrading",
                                     balances.get("cashBalance", 0)),
            "portfolio_value" : balances.get("liquidationValue", 0),
            "positions"       : positions,
            "held_tickers"    : extract_held_tickers(positions),
        }

    except KeyError as e:
        print(f"[schwab_client] Unexpected account data structure for "
              f"{label}: {e}")
        return {}


def get_all_portfolios() -> list:
    """Fetch portfolio summaries for the accounts in scope (ACTIVE_ACCOUNTS)."""
    # AMENDED 2026-12-09 (DP-V34): with an unset ROTH_ACCOUNT_NUMBER the list is
    # [""], which matches no account, so the run would silently see nothing. Say
    # so and return [] - main.py then stops ("No active portfolios found").
    if not any(ACTIVE_ACCOUNTS):
        print("[schwab_client] ERROR: ROTH_ACCOUNT_NUMBER is not set in .env, so no "
              "account is in scope (DP-V34: Roth IRA only). No positions were read.")
        return []
    accounts = get_account_numbers()
    if not accounts:
        print("[schwab_client] No accounts found.")
        return []

    portfolios = []
    for account in accounts:
        account_number = account.get("accountNumber", "")
        account_hash   = account.get("hashValue", "")

        if ACTIVE_ACCOUNTS and account_number not in ACTIVE_ACCOUNTS:
            continue

        portfolio = get_account_portfolio(account_number, account_hash)
        if portfolio:
            portfolios.append(portfolio)

    return portfolios


# =============================================================================
# SELFTEST (ADDED 2026-12-06, DP-V28) -- offline: a stub client, no network,
# no token. Run: python schwab_client.py --selftest
# =============================================================================

def _selftest() -> int:
    import contextlib
    import datetime as _dt
    import io
    global get_client, _TC

    try:
        from zoneinfo import ZoneInfo
        ct = ZoneInfo("America/Chicago")
    except Exception:                  # pragma: no cover
        print("  selftest needs zoneinfo/tzdata"); return 1

    def candle(d, close):
        # Schwab stamps a daily candle at midnight US/Central (2026-09-16 note).
        ts = _dt.datetime(d.year, d.month, d.day, tzinfo=ct).timestamp() * 1000
        return {"datetime": int(ts), "close": close}

    def old_filter(candles, today):
        # The pre-DP-V28 rule, verbatim in effect: completed by date only.
        out = []
        for c in candles:
            if c.get("datetime") is None or c.get("close") is None:
                continue
            cd = datetime.fromtimestamp(c["datetime"] / 1000, tz=timezone.utc).date()
            if cd < today:
                out.append({"date": cd.isoformat(), "close": c["close"]})
        return out

    def run(fn, *a):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            got = fn(*a)
        return got, buf.getvalue()

    D = _dt.date
    fails = []
    if _TC is None:
        print("  [FAIL] trading_calendar is not importable from here; run from the project root "
              "(selftest.bat does). The guard itself degrades to a printed WARNING.")
        return 1

    def chk(name, cond, detail=""):
        print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name, ("  " + detail) if detail else ""))
        if not cond:
            fails.append(name)

    week = [D(2026, 11, 30), D(2026, 12, 1), D(2026, 12, 2), D(2026, 12, 3), D(2026, 12, 4)]
    mon = D(2026, 12, 7)
    clean = [candle(d, 100.0 + i) for i, d in enumerate(week)] + [candle(mon, 999.0)]

    # 1. Ordinary data: identical to the old rule (the prompt does not change).
    got, out = run(completed_session_closes, clean, mon, "TST")
    chk("clean week: identical to the pre-DP-V28 filter", got == old_filter(clean, mon) and len(got) == 5)
    chk("clean week: nothing printed", out == "", repr(out[:80]))
    chk("in-progress Monday candle still excluded", all(r["date"] != "2026-12-07" for r in got))

    # 2. A Sunday-dated candle (a calendar-dated 23/5 overnight print).
    sun = clean[:5] + [candle(D(2026, 12, 6), 555.0)] + clean[5:]
    chk("NEGATIVE CONTROL: the old rule admits the Sunday candle",
        any(r["date"] == "2026-12-06" for r in old_filter(sun, mon)))
    got, out = run(completed_session_closes, sun, mon, "TST")
    chk("Sunday candle dropped", all(r["date"] != "2026-12-06" for r in got) and len(got) == 5)
    chk("Sunday drop printed as a FINDING", "FINDING: TST daily candle dated 2026-12-06 (Sun)" in out, repr(out[:100]))
    chk("H1 window after the drop ends on Friday 12-04", got[-1]["date"] == "2026-12-04")

    # 3. A holiday-dated candle (Thanksgiving 2026-11-26) is dropped as well.
    hol = [candle(D(2026, 11, 25), 90.0), candle(D(2026, 11, 26), 91.0), candle(D(2026, 11, 27), 92.0)]
    got, out = run(completed_session_closes, hol, D(2026, 11, 30), "TST")
    chk("holiday candle dropped, both neighbours kept",
        [r["date"] for r in got] == ["2026-11-25", "2026-11-27"] and "FINDING" in out)

    # 4. End to end through get_price_history(), with a stub client, against
    #    the real market 'today' (the function reads the clock itself).
    real_today = datetime.now(_MARKET_TZ).date()
    sess, d = [], real_today
    while len(sess) < 6:
        d = _TC.prior_session(d)
        sess.append(d)
    sess.reverse()
    wknd = sess[-1] + _dt.timedelta(days=1)
    while wknd.weekday() < 5 and wknd < real_today:
        wknd += _dt.timedelta(days=1)
    feed = [candle(x, 50.0 + i) for i, x in enumerate(sess)]
    if wknd < real_today and wknd.weekday() >= 5:
        feed.append(candle(wknd, 77.0))
    feed.append(candle(real_today, 88.0))

    class _Resp:
        def json(self):
            return {"candles": feed}

    class _Client:
        def get_price_history_every_day(self, sym, **kw):
            return _Resp()

    real_get_client = get_client
    get_client = lambda: _Client()                    # noqa: E731
    try:
        got, out = run(get_price_history, "TST", 5)
    finally:
        get_client = real_get_client
    chk("get_price_history: the last 5 sessions, oldest first",
        [r["date"] for r in got] == [x.isoformat() for x in sess[-5:]], str([r["date"] for r in got]))
    chk("get_price_history: today's candle never reaches H1", all(r["date"] < real_today.isoformat() for r in got))

    # 5. Degrade: without trading_calendar the candle is kept AND that is said.
    real_tc = _TC
    _TC = None
    try:
        got, out = run(completed_session_closes, sun, mon, "TST")
    finally:
        _TC = real_tc
    chk("no calendar: old behaviour, with a printed WARNING",
        got == old_filter(sun, mon) and "DP-V28 guard off" in out)

    # 6. ADDED 2026-12-09 (DP-V34): account scope is the Roth IRA only.
    global ACTIVE_ACCOUNTS, get_account_numbers, get_account_portfolio
    real = (ACTIVE_ACCOUNTS, get_account_numbers, get_account_portfolio)
    try:
        ACTIVE_ACCOUNTS = ["11111111"]                 # the Roth's number, from .env
        get_account_numbers = lambda: [                # noqa: E731
            {"accountNumber": "11111111", "hashValue": "H-ROTH"},
            {"accountNumber": "22222222", "hashValue": "H-INDIV"}]
        get_account_portfolio = lambda n, h: {"account_number": n, "account_hash": h}  # noqa: E731
        got = get_all_portfolios()
        chk("scope: only the Roth account is fetched (DP-V34)",
            [p["account_hash"] for p in got] == ["H-ROTH"], str(got))
        ACTIVE_ACCOUNTS = [""]                         # ROTH_ACCOUNT_NUMBER unset
        got, out = run(get_all_portfolios)
        chk("scope: an unset Roth number reads nothing and says so",
            got == [] and "ROTH_ACCOUNT_NUMBER is not set" in out, out.strip()[:80])
    finally:
        ACTIVE_ACCOUNTS, get_account_numbers, get_account_portfolio = real
    chk("scope: the module constant lists the Roth account alone",
        ACTIVE_ACCOUNTS == [ROTH_ACCOUNT], str(len(ACTIVE_ACCOUNTS)))

    # 7. ADDED 2026-12-10 (F-28 / DP-V36): the day's P&L comes from the quote.
    #    The fixture is the 12-10 Roth as Schwab returned it: SCHD and SPYM with
    #    the cost-shifted currentDayProfitLoss, a CD, and a class share whose
    #    field happens to be right.
    chk("day P&L: quantity x netChange (SCHD 20 x -0.625)",
        day_pnl_from_quote(20, {"netChange": -0.625}) == -12.50)
    chk("day P&L: last - close when netChange is absent",
        day_pnl_from_quote(14, {"lastPrice": 83.98, "closePrice": 85.29}) == -18.34)
    chk("day P&L: None without a usable quote",
        day_pnl_from_quote(10, {}) is None and day_pnl_from_quote(10, {"lastPrice": 5.0}) is None)
    pos = [
        {"instrument": {"symbol": "SCHD", "assetType": "COLLECTIVE_INVESTMENT"},
         "longQuantity": 20, "marketValue": 691.10, "currentDayProfitLoss": -627.13},
        {"instrument": {"symbol": "SPYM", "assetType": "COLLECTIVE_INVESTMENT"},
         "longQuantity": 14, "marketValue": 1175.72, "currentDayProfitLoss": -1202.64},
        {"instrument": {"symbol": "254673Q90", "assetType": "FIXED_INCOME"},
         "longQuantity": 15, "marketValue": 14869.22, "currentDayProfitLoss": -14875.74},
        {"instrument": {"symbol": "BRK.B", "schwab_symbol": "BRK/B", "assetType": "EQUITY"},
         "longQuantity": 2, "marketValue": 1135.53, "currentDayProfitLoss": -7.40},
    ]
    qjson = {"SCHD": {"quote": {"netChange": -0.625}},
             "SPYM": {"quote": {"netChange": -1.31}},
             "BRK/B": {"quote": {"netChange": -3.70}}}
    found, out = run(annotate_day_pnl, pos, "Roth IRA", qjson)
    chk("annotate: SCHD -12.50, SPYM -18.34, BRK.B -7.40 (via BRK/B), CD None",
        [p["dayProfitLoss"] for p in pos] == [-12.50, -18.34, None, -7.40],
        str([p["dayProfitLoss"] for p in pos]))
    chk("annotate: a FINDING for SCHD and SPYM only, naming the figure used",
        len(found) == 2 and "SCHD (Roth IRA)" in found[0] and "SPYM" in found[1]
        and "uses the quote-based figure" in out and "BRK.B" not in out and "254673Q90" not in out,
        out.strip()[:120])
    pdet = get_position_detail(pos, "SCHD")
    chk("position detail: the prompt figure is quote-based; Schwab's rides along unused",
        pdet["current_day_pnl"] == -12.50 and pdet["schwab_day_pnl"] == -627.13, str(pdet))

    class _QFail:
        def get_quotes(self, syms):
            raise ConnectionResetError("10054")
    real_get_client = get_client
    get_client = lambda: _QFail()                    # noqa: E731
    try:
        pos2 = [dict(p, instrument=dict(p["instrument"])) for p in pos[:2]]
        found, out = run(annotate_day_pnl, pos2, "Roth IRA")
    finally:
        get_client = real_get_client
    chk("annotate: a quote failure leaves None (main.py fills it) and says so, never raises",
        found == [] and all(p["dayProfitLoss"] is None for p in pos2) and "unavailable" in out,
        out.strip()[:100])

    # 8. ADDED 2026-12-10: one retry on a failed price-history fetch (SPCX, 12-10).
    global PRICE_HISTORY_RETRY_WAIT_S
    calls = {"n": 0}

    class _Flaky:
        def __init__(self, fails):
            self.fails = fails

        def get_price_history_every_day(self, sym, **kw):
            calls["n"] += 1
            if calls["n"] <= self.fails:
                raise ConnectionResetError("[WinError 10054] connection forcibly closed")
            return _Resp()

    real = (get_client, PRICE_HISTORY_RETRY_WAIT_S)
    PRICE_HISTORY_RETRY_WAIT_S = 0
    try:
        flaky = _Flaky(1)
        get_client = lambda: flaky                   # noqa: E731
        got, out = run(get_price_history, "TST", 5)
        chk("retry: one reset, then the same 5 sessions as a clean fetch",
            [r["date"] for r in got] == [x.isoformat() for x in sess[-5:]]
            and calls["n"] == 2 and "retry succeeded" in out, out.strip()[:100])
        calls["n"] = 0
        dead = _Flaky(9)
        get_client = lambda: dead                    # noqa: E731
        got, out = run(get_price_history, "TST", 5)
        chk("retry: two failures -> [] and the old error line, two calls only",
            got == [] and calls["n"] == 2 and "Error fetching price history for TST" in out,
            out.strip()[:100])
    finally:
        get_client, PRICE_HISTORY_RETRY_WAIT_S = real

    print("  schwab_client selftest: %s" % ("ALL PASS" if not fails else "FAIL " + ", ".join(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    import sys as _sys
    if "--selftest" in _sys.argv:
        _sys.exit(_selftest())
    print("schwab_client.py is a library. Run: python schwab_client.py --selftest")

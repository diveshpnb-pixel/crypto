#!/usr/bin/env python3
"""
Combined VWAP + 9/21 EMA + 14-RSI + 14-ADX Scalping Terminal + Trade Dojo AI & Binance Demo API (`render_bot.py`)
------------------------------------------------------------------------------------------------
- Starts with 3 Core Coins (BTC, ETH, SOL) + Custom Search & Type Coin Manager
- Strict 15m Pullback + Closed-Candle Momentum / Rejection Confirmation
- Trade Dojo Style 24/7 AI Paper Trading Simulator (Auto Buy/Sell, Custom Margin & Leverage,
  Auto TP/SL/Liquidation, Live Unrealized & Realized PnL, Win Rate & Trade History)
- High-Contrast Transformers-Style Live Wave Background + Transparent Rows/Columns
- Interactive Wave Density & Ribbon Light Toggles + AI Voice Alert + 24/7 TG Alerts
"""

import os
import re
import sys
import io
import csv
import json
import time
import hmac
import math
import hashlib
import secrets
import threading
from decimal import Decimal, ROUND_DOWN
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, urlencode
from datetime import datetime, timezone, timedelta
import requests

# =============================================================================
# 1. CONFIGURATION (Environment Variables)
# =============================================================================
TG_BOT_TOKEN = os.getenv("TG_BOT_TOKEN", "").strip()
TG_CHAT_ID = os.getenv("TG_CHAT_ID", "").strip()
TG_BOT_TOKEN_2 = os.getenv("TG_BOT_TOKEN_2", "").strip()
TG_CHAT_ID_2 = os.getenv("TG_CHAT_ID_2", "").strip()

CONFIG = {
    "timeframe": os.getenv("TIMEFRAME", "15m").strip() or "15m",
    "long_th": float(os.getenv("LONG_RSI_TH", "30")),
    "short_th": float(os.getenv("SHORT_RSI_TH", "70")),
    "pullback_pct": float(os.getenv("PULLBACK_PCT", "0.25")),
    "adx_th": float(os.getenv("ADX_TH", "20")),
    "entry_mode": (os.getenv("AI_ENTRY_MODE", "RELAXED").strip().upper() if os.getenv("AI_ENTRY_MODE", "RELAXED").strip().upper() in ("RELAXED", "STRICT") else "RELAXED"),
    "adx_filter": os.getenv("ADX_FILTER_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on"),
    "vwap_filter": os.getenv("VWAP_FILTER_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on"),
    "funding_filter": os.getenv("FUNDING_FILTER_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on"),
    "htf_filter": os.getenv("HTF_FILTER_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on"),
    "scalp_alerts": os.getenv("SCALP_ALERTS_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on"),
    "cooldown_min": int(os.getenv("TG_COOLDOWN_MIN", "15")),
}

BINANCE_DEMO_CONFIG = {
    "api_key": (os.getenv("BINANCE_TESTNET_API_KEY") or os.getenv("BINANCE_DEMO_API_KEY") or "").strip(),
    "api_secret": (os.getenv("BINANCE_TESTNET_API_SECRET") or os.getenv("BINANCE_DEMO_API_SECRET") or "").strip(),
    "base_url": (os.getenv("BINANCE_TESTNET_BASE_URL") or "https://testnet.binancefuture.com").strip().rstrip("/"),
    "from_env": bool((os.getenv("BINANCE_TESTNET_API_KEY") or os.getenv("BINANCE_DEMO_API_KEY") or "").strip()),
}

DEMO_AUTH_CONFIG = {
    "user_id": (os.getenv("DEMO_AUTH_USER") or "admin").strip(),
    "password": (os.getenv("DEMO_AUTH_PASS") or "123456").strip(),
}
DEMO_AUTH_TOKENS: set[str] = set()


def _verify_demo_token(headers, body: dict) -> bool:
    tok = (headers.get("X-Demo-Token") or body.get("demo_token") or "").strip()
    if not tok:
        return False
    with STATE_LOCK:
        return tok in DEMO_AUTH_TOKENS

DEMO_STATUS = {
    "connected": False,
    "usdt_balance": None,
    "usdt_available": None,
    "last_sync": None,
    "last_error": None,
}

SIM_CONFIG = {
    "enabled": os.getenv("SIM_AI_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on"),
    "exec_mode": (os.getenv("SIM_EXEC_MODE", "LOCAL").strip().upper() if os.getenv("SIM_EXEC_MODE", "LOCAL").strip().upper() in ("LOCAL", "BINANCE_DEMO") else "LOCAL"),
    "initial_balance": float(os.getenv("SIM_INITIAL_BALANCE", "1000")),
    "margin": float(os.getenv("SIM_MARGIN", "100")),
    "leverage": float(os.getenv("SIM_LEVERAGE", "5")),
    "tp_pct": float(os.getenv("SIM_TP_PCT", "2.0")),
    "sl_pct": float(os.getenv("SIM_SL_PCT", "1.0")),
    "tsl_enabled": os.getenv("SIM_TSL_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on"),
    "tsl_activation_pct": float(os.getenv("SIM_TSL_ACTIVATION_PCT", "1.0")),
    "tsl_trail_pct": float(os.getenv("SIM_TSL_TRAIL_PCT", "0.8")),
    "partial_tp_enabled": os.getenv("SIM_PARTIAL_TP_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on"),
    "partial_tp_pct": float(os.getenv("SIM_PARTIAL_TP_PCT", "1.0")),
    "partial_close_ratio": float(os.getenv("SIM_PARTIAL_CLOSE_RATIO", "50.0")),
    "native_tpsl": os.getenv("SIM_NATIVE_TPSL", "true").strip().lower() in ("1", "true", "yes", "on"),
    "max_positions": int(os.getenv("SIM_MAX_POSITIONS", "3")),
    "max_same_dir": int(os.getenv("SIM_MAX_SAME_DIR", "2")),
    "max_daily_loss_pct": float(os.getenv("SIM_MAX_DAILY_LOSS_PCT", "5.0")),
    "fee_pct": float(os.getenv("SIM_FEE_PCT", "0.05")),
    "trigger_mode": os.getenv("SIM_TRIGGER_MODE", "ALL").strip().upper() or "ALL",
    "one_pos_per_coin": os.getenv("SIM_ONE_POS_PER_COIN", "true").strip().lower() in ("1", "true", "yes", "on"),
    "auto_reverse": os.getenv("SIM_AUTO_REVERSE", "true").strip().lower() in ("1", "true", "yes", "on"),
    "tg_sim_alerts": os.getenv("SIM_TG_ALERTS", "false").strip().lower() in ("1", "true", "yes", "on"),
}

POLL_INTERVAL_SEC = float(os.getenv("POLL_INTERVAL_SEC", "2"))
HISTORY_SYNC_SEC = int(os.getenv("HISTORY_SYNC_SEC", "30"))
SEND_STARTUP_MSG = os.getenv("SEND_STARTUP_MSG", "true").strip().lower() in ("1", "true", "yes", "on")
PORT = int(os.getenv("PORT", "10000"))
STATE_FILE = os.getenv("STATE_FILE", "trade_dojo_state.json").strip() or "trade_dojo_state.json"

# =============================================================================
# 2. DEFAULT 3 FUTURES COINS & CUSTOM COIN CATALOG
# =============================================================================
DEFAULT_COINS = [
    {"coin": "BTC", "pair": "BTCUSDT", "okx": "BTC-USDT-SWAP", "name": "Bitcoin"},
    {"coin": "ETH", "pair": "ETHUSDT", "okx": "ETH-USDT-SWAP", "name": "Ethereum"},
    {"coin": "SOL", "pair": "SOLUSDT", "okx": "SOL-USDT-SWAP", "name": "Solana"},
]

KNOWN_COIN_NAMES = {
    "BTC": "Bitcoin",
    "ETH": "Ethereum",
    "SOL": "Solana",
    "XRP": "XRP",
    "BNB": "BNB",
    "DOGE": "Dogecoin",
    "SUI": "Sui",
    "ADA": "Cardano",
    "AVAX": "Avalanche",
    "LINK": "Chainlink",
    "HYPE": "Hyperliquid",
    "TON": "Toncoin",
    "TRX": "TRON",
    "DOT": "Polkadot",
    "NEAR": "NEAR Protocol",
    "APT": "Aptos",
    "ARB": "Arbitrum",
    "OP": "Optimism",
    "INJ": "Injective",
    "TIA": "Celestia",
    "PEPE": "Pepe",
    "WIF": "dogwifhat",
    "UNI": "Uniswap",
    "LTC": "Litecoin",
    "BCH": "Bitcoin Cash",
    "AAVE": "Aave",
    "FIL": "Filecoin",
    "RENDER": "Render",
    "FET": "Artificial Superintelligence",
    "POL": "Polygon",
}


def normalize_coin_entry(raw_symbol: str, custom_name: str = "") -> dict | None:
    if not raw_symbol:
        return None
    cleaned = re.sub(r"[^A-Za-z0-9\-/]", "", str(raw_symbol)).upper().strip()
    if not cleaned:
        return None

    if cleaned.endswith("-USDT-SWAP"):
        base = cleaned[:-10]
    elif "/" in cleaned:
        base = cleaned.split("/", 1)[0]
    elif cleaned.endswith("USDT") and len(cleaned) > 4:
        base = cleaned[:-4]
    else:
        base = cleaned.replace("-", "")

    base = re.sub(r"[^A-Z0-9]", "", base)
    if not base or len(base) > 15:
        return None

    name = (custom_name or "").strip() or KNOWN_COIN_NAMES.get(base, f"{base} Perpetual")
    return {
        "coin": base,
        "pair": f"{base}USDT",
        "okx": f"{base}-USDT-SWAP",
        "name": name,
    }


def get_active_coins_snapshot() -> list[dict]:
    with STATE_LOCK:
        items = [dict(c) for c in ACTIVE_COINS]
    for idx, item in enumerate(items, start=1):
        item["sr"] = idx
    return items


def build_coin_lookup_maps(coins_list: list[dict]) -> tuple[dict[str, str], dict[str, str]]:
    pair_map = {c["pair"]: c["coin"] for c in coins_list}
    okx_map = {c["okx"]: c["coin"] for c in coins_list}
    return pair_map, okx_map


TF_MS = {"5m": 5 * 60 * 1000, "15m": 15 * 60 * 1000, "1h": 60 * 60 * 1000}
OKX_BAR = {"5m": "5m", "15m": "15m", "1h": "1H"}
RSI_PERIOD = 14
ADX_PERIOD = 14
IST = timezone(timedelta(hours=5, minutes=30))

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "JARVIS-Strict-15m-Bot/3.0-TradeDojo"})

STATE_LOCK = threading.Lock()
RESCAN_EVENT = threading.Event()
FORCE_HISTORY_SYNC = threading.Event()

ACTIVE_COINS: list[dict] = [dict(c) for c in DEFAULT_COINS]

SHARED_STATE = {
    "started_at": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
    "last_scan": "Initializing...",
    "active_feed": "Connecting...",
    "poll_interval_sec": POLL_INTERVAL_SEC,
    "scans_completed": 0,
    "alerts_sent": 0,
    "tg_configured": bool((TG_BOT_TOKEN and TG_CHAT_ID) or (TG_BOT_TOKEN_2 and TG_CHAT_ID_2)),
    "coins": [],
    "alert_history": [],
}

SIM_STATE = {
    "balance": float(SIM_CONFIG["initial_balance"]),
    "peak_equity": float(SIM_CONFIG["initial_balance"]),
    "max_drawdown_pct": 0.0,
    "daily_date": datetime.now(IST).strftime("%Y-%m-%d"),
    "daily_realized_pnl": 0.0,
    "daily_loss_halted": False,
    "realized_pnl": 0.0,
    "gross_profit": 0.0,
    "gross_loss": 0.0,
    "total_fees": 0.0,
    "wins": 0,
    "losses": 0,
    "positions": [],
    "history": [],
    "last_close_ts": {},
    "seq": 0,
    "latest_event": None,
}


def save_persisted_state():
    """Auto-saves CONFIG, SIM_CONFIG, and SIM_STATE to disk so restarts preserve history & stats."""
    try:
        with STATE_LOCK:
            payload = {
                "saved_at": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
                "config": dict(CONFIG),
                "sim_config": dict(SIM_CONFIG),
                "sim_state": {
                    "balance": SIM_STATE["balance"],
                    "peak_equity": SIM_STATE["peak_equity"],
                    "max_drawdown_pct": SIM_STATE["max_drawdown_pct"],
                    "daily_date": SIM_STATE["daily_date"],
                    "daily_realized_pnl": SIM_STATE["daily_realized_pnl"],
                    "daily_loss_halted": SIM_STATE["daily_loss_halted"],
                    "realized_pnl": SIM_STATE["realized_pnl"],
                    "gross_profit": SIM_STATE["gross_profit"],
                    "gross_loss": SIM_STATE["gross_loss"],
                    "total_fees": SIM_STATE["total_fees"],
                    "wins": SIM_STATE["wins"],
                    "losses": SIM_STATE["losses"],
                    "positions": list(SIM_STATE["positions"]),
                    "history": list(SIM_STATE["history"])[:100],
                    "seq": SIM_STATE["seq"],
                },
            }
        tmp_path = STATE_FILE + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        os.replace(tmp_path, STATE_FILE)
    except Exception as exc:
        print(f"[PERSIST SAVE ERR] {exc}")


def load_persisted_state():
    """Restores saved settings & Trade Dojo history on startup if STATE_FILE exists."""
    if not os.path.exists(STATE_FILE):
        return
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        with STATE_LOCK:
            if isinstance(data.get("config"), dict):
                for k in CONFIG:
                    if k in data["config"]:
                        CONFIG[k] = data["config"][k]
            if isinstance(data.get("sim_config"), dict):
                for k in SIM_CONFIG:
                    if k in data["sim_config"]:
                        SIM_CONFIG[k] = data["sim_config"][k]
            st = data.get("sim_state")
            if isinstance(st, dict):
                for k in ("balance", "peak_equity", "max_drawdown_pct", "daily_date", "daily_realized_pnl",
                          "daily_loss_halted", "realized_pnl", "gross_profit", "gross_loss", "total_fees",
                          "wins", "losses", "positions", "history", "seq"):
                    if k in st:
                        SIM_STATE[k] = st[k]
        print(f"[PERSIST] Restored Trade Dojo state from {STATE_FILE} ({len(SIM_STATE['history'])} trades)")
    except Exception as exc:
        print(f"[PERSIST LOAD ERR] {exc}")


# =============================================================================
# 3. FORMATTING & TECHNICAL MATH
# =============================================================================
def fmt_price(v) -> str:
    if v is None or math.isnan(v):
        return "--"
    a = abs(v)
    if a == 0:
        d = 2
    elif a < 0.01:
        d = 6
    elif a < 1:
        d = 4
    elif a < 25:
        d = 3
    else:
        d = 2
    return f"{v:,.{d}f}"


def fmt_pct(v) -> str:
    if v is None or math.isnan(v):
        return "--"
    return f"{'+' if v > 0 else ''}{v:.2f}%"


def fmt_funding(v) -> str:
    if v is None or math.isnan(v):
        return "N/A"
    pct = v * 100.0
    return f"{'+' if pct > 0 else ''}{pct:.4f}%"


def now_ist_str() -> str:
    return datetime.now(IST).strftime("%H:%M:%S IST")


def now_ist_full() -> str:
    return datetime.now(IST).strftime("%d %b %H:%M:%S IST")


def now_ist_date() -> str:
    return datetime.now(IST).strftime("%Y-%m-%d")


def get_utc_day_start_ms(ts_ms: int) -> int:
    dt = datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc)
    day_start = datetime(dt.year, dt.month, dt.day, tzinfo=timezone.utc)
    return int(day_start.timestamp() * 1000)


def compute_ema_series(closes: list[float], period: int) -> list[float]:
    if not closes:
        return []
    if len(closes) < period:
        avg = sum(closes) / len(closes)
        return [avg] * len(closes)
    k = 2.0 / (period + 1)
    out = [sum(closes[:period]) / period]
    for px in closes[period:]:
        out.append(px * k + out[-1] * (1.0 - k))
    return out


def compute_live_ema(base_ema: float, live_price: float, period: int):
    if base_ema is None or live_price is None:
        return base_ema
    k = 2.0 / (period + 1)
    return live_price * k + base_ema * (1.0 - k)


def compute_wilder_base(closes: list[float], period: int = RSI_PERIOD):
    if not closes or len(closes) <= period:
        return None, None
    gains = 0.0
    losses = 0.0
    for i in range(1, period + 1):
        d = closes[i] - closes[i - 1]
        if d >= 0:
            gains += d
        else:
            losses -= d
    avg_gain = gains / period
    avg_loss = losses / period

    for i in range(period + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        avg_gain = (avg_gain * (period - 1) + (d if d > 0 else 0.0)) / period
        avg_loss = (avg_loss * (period - 1) + (-d if d < 0 else 0.0)) / period

    return avg_gain, avg_loss


def compute_live_rsi(base_gain: float, base_loss: float, prev_close: float, live_price: float, period: int = RSI_PERIOD):
    if base_gain is None or base_loss is None or prev_close is None or live_price is None:
        return None
    d = live_price - prev_close
    ag = (base_gain * (period - 1) + (d if d > 0 else 0.0)) / period
    al = (base_loss * (period - 1) + (-d if d < 0 else 0.0)) / period
    if al == 0:
        return 100.0
    rs = ag / al
    return round(100.0 - (100.0 / (1.0 + rs)), 2)


def compute_adx_base(closed_candles: list[dict], period: int = ADX_PERIOD) -> dict | None:
    """Computes Wilder-smoothed TR, +DM, -DM, and ADX state from closed candles."""
    if not closed_candles or len(closed_candles) < (period * 2 + 1):
        return None

    trs, plus_dms, minus_dms = [], [], []
    for i in range(1, len(closed_candles)):
        h, l = closed_candles[i]["h"], closed_candles[i]["l"]
        ph, pl, pc = closed_candles[i - 1]["h"], closed_candles[i - 1]["l"], closed_candles[i - 1]["c"]
        tr = max(h - l, abs(h - pc), abs(l - pc))
        up_move = h - ph
        down_move = pl - l
        pdm = up_move if (up_move > down_move and up_move > 0) else 0.0
        mdm = down_move if (down_move > up_move and down_move > 0) else 0.0
        trs.append(tr)
        plus_dms.append(pdm)
        minus_dms.append(mdm)

    if len(trs) < period * 2:
        return None

    sm_tr = sum(trs[:period])
    sm_pdm = sum(plus_dms[:period])
    sm_mdm = sum(minus_dms[:period])

    dxs = []
    for i in range(period, len(trs)):
        sm_tr = sm_tr - (sm_tr / period) + trs[i]
        sm_pdm = sm_pdm - (sm_pdm / period) + plus_dms[i]
        sm_mdm = sm_mdm - (sm_mdm / period) + minus_dms[i]
        pdi = (100.0 * sm_pdm / sm_tr) if sm_tr > 0 else 0.0
        mdi = (100.0 * sm_mdm / sm_tr) if sm_tr > 0 else 0.0
        denom = pdi + mdi
        dx = (100.0 * abs(pdi - mdi) / denom) if denom > 0 else 0.0
        dxs.append(dx)

    if len(dxs) < period:
        return None

    adx = sum(dxs[:period]) / period
    for dx in dxs[period:]:
        adx = ((adx * (period - 1)) + dx) / period

    last = closed_candles[-1]
    return {
        "sm_tr": sm_tr,
        "sm_pdm": sm_pdm,
        "sm_mdm": sm_mdm,
        "adx": adx,
        "prev_h": last["h"],
        "prev_l": last["l"],
        "prev_c": last["c"],
    }


def compute_live_adx(adx_base: dict | None, cur_h: float, cur_l: float, live_price: float, period: int = ADX_PERIOD):
    """Updates Wilder's ADX, +DI, -DI with the live developing candle."""
    if not adx_base or live_price is None:
        return None, None, None
    h = max(cur_h, live_price) if cur_h is not None else live_price
    l = min(cur_l, live_price) if cur_l is not None else live_price
    ph, pl, pc = adx_base["prev_h"], adx_base["prev_l"], adx_base["prev_c"]

    tr = max(h - l, abs(h - pc), abs(l - pc))
    up_move = h - ph
    down_move = pl - l
    pdm = up_move if (up_move > down_move and up_move > 0) else 0.0
    mdm = down_move if (down_move > up_move and down_move > 0) else 0.0

    sm_tr = adx_base["sm_tr"] - (adx_base["sm_tr"] / period) + tr
    sm_pdm = adx_base["sm_pdm"] - (adx_base["sm_pdm"] / period) + pdm
    sm_mdm = adx_base["sm_mdm"] - (adx_base["sm_mdm"] / period) + mdm

    pdi = (100.0 * sm_pdm / sm_tr) if sm_tr > 0 else 0.0
    mdi = (100.0 * sm_mdm / sm_tr) if sm_tr > 0 else 0.0
    denom = pdi + mdi
    dx = (100.0 * abs(pdi - mdi) / denom) if denom > 0 else 0.0
    live_adx = ((adx_base["adx"] * (period - 1)) + dx) / period

    return round(live_adx, 2), round(pdi, 2), round(mdi, 2)


def compute_vwap_base(closed_candles: list[dict], day_start_ms: int):
    pv = 0.0
    vol = 0.0
    for k in closed_candles:
        if k["t"] >= day_start_ms and k["v"] > 0:
            tp = (k["h"] + k["l"] + k["c"]) / 3.0
            pv += tp * k["v"]
            vol += k["v"]
    return pv, vol


def compute_live_vwap(cache_entry: dict, live_price: float):
    if live_price is None:
        return None, None
    cur_h = cache_entry.get("cur_high")
    cur_l = cache_entry.get("cur_low")
    cur_v = cache_entry.get("cur_vol", 0.0)

    h = max(cur_h, live_price) if cur_h is not None else live_price
    l = min(cur_l, live_price) if cur_l is not None else live_price
    cache_entry["cur_high"] = h
    cache_entry["cur_low"] = l

    cur_tp = (h + l + live_price) / 3.0
    total_pv = cache_entry.get("vwap_base_pv", 0.0) + cur_tp * cur_v
    total_vol = cache_entry.get("vwap_base_vol", 0.0) + cur_v

    if total_vol > 0:
        vwap = total_pv / total_vol
        diff_pct = ((live_price - vwap) / vwap) * 100.0
        return vwap, diff_pct
    return live_price, 0.0


def evaluate_closed_candle_confirmation(last_closed: dict, prev_closed: dict, last_ema21: float) -> dict:
    if not last_closed or not last_ema21 or last_ema21 <= 0:
        return {"bull_confirmed": False, "bear_confirmed": False, "note": "No candle"}

    o = last_closed["c"] if "o" not in last_closed else last_closed["o"]
    h, l, c = last_closed["h"], last_closed["l"], last_closed["c"]
    rng = max(h - l, 1e-9)
    lower_wick_ratio = (min(o, c) - l) / rng
    upper_wick_ratio = (h - max(o, c)) / rng

    touched_ema21_low = (abs(l - last_ema21) / last_ema21 <= 0.0025) or (l <= last_ema21)
    touched_ema21_high = (abs(h - last_ema21) / last_ema21 <= 0.0025) or (h >= last_ema21)

    bull_ok = touched_ema21_low and (c >= o) and (lower_wick_ratio >= 0.25)
    bear_ok = touched_ema21_high and (c <= o) and (upper_wick_ratio >= 0.25)

    if bull_ok and bear_ok:
        note = "Bull+Bear Wick OK"
    elif bull_ok:
        note = "Bull Wick OK"
    elif bear_ok:
        note = "Bear Wick OK"
    else:
        note = "Awaiting Wick/Close"
    return {
        "bull_confirmed": bull_ok,
        "bear_confirmed": bear_ok,
        "note": note,
    }


# =============================================================================
# 3B. BINANCE FUTURES TESTNET (DEMO) API CLIENT
# =============================================================================
DEMO_STEP_CACHE: dict[str, str] = {}
DEMO_TICK_CACHE: dict[str, str] = {}
DEMO_SESSION = requests.Session()
DEMO_SESSION.headers.update({"User-Agent": "JARVIS-TradeDojo-BinanceDemo/9.0"})


def _mask_api_key(key: str) -> str:
    k = (key or "").strip()
    if not k:
        return ""
    if len(k) <= 8:
        return "*" * len(k)
    return f"{k[:4]}...{k[-4:]}"


def _demo_get_creds() -> tuple[str, str, str]:
    with STATE_LOCK:
        key = BINANCE_DEMO_CONFIG["api_key"].strip()
        sec = BINANCE_DEMO_CONFIG["api_secret"].strip()
        base = BINANCE_DEMO_CONFIG["base_url"].strip().rstrip("/") or "https://testnet.binancefuture.com"
    return key, sec, base


def _demo_signed_request(method: str, path: str, params: dict | None = None, timeout: float = 7.0) -> tuple[bool, dict | list | None, str]:
    key, sec, base = _demo_get_creds()
    if not key or not sec:
        return False, None, "Binance Testnet API Key & Secret not configured"

    q = dict(params or {})
    q["recvWindow"] = 5000
    q["timestamp"] = int(time.time() * 1000)
    query_str = urlencode(q)
    sig = hmac.new(sec.encode("utf-8"), query_str.encode("utf-8"), hashlib.sha256).hexdigest()
    full_url = f"{base}{path}?{query_str}&signature={sig}"
    headers = {"X-MBX-APIKEY": key}

    try:
        r = DEMO_SESSION.request(method.upper(), full_url, headers=headers, timeout=timeout)
        try:
            data = r.json()
        except Exception:
            data = None
        if r.status_code == 451:
            return False, data, "HTTP 451 Geo-Blocked (Move Render region to Singapore or Frankfurt)"
        if not r.ok:
            msg = (data.get("msg") if isinstance(data, dict) else None) or f"HTTP {r.status_code}"
            code = data.get("code") if isinstance(data, dict) else r.status_code
            return False, data, f"Binance [{code}]: {msg}"
        return True, data, "OK"
    except Exception as exc:
        return False, None, f"Network error: {exc}"


def demo_load_step_sizes(force: bool = False) -> None:
    if DEMO_STEP_CACHE and not force:
        return
    _, _, base = _demo_get_creds()
    try:
        r = DEMO_SESSION.get(f"{base}/fapi/v1/exchangeInfo", timeout=6.0)
        if not r.ok:
            return
        info = r.json()
        for sym_obj in info.get("symbols", []):
            sym = sym_obj.get("symbol")
            if not sym:
                continue
            for flt in sym_obj.get("filters", []):
                ftype = flt.get("filterType")
                if ftype == "LOT_SIZE" and flt.get("stepSize"):
                    DEMO_STEP_CACHE[sym] = str(flt["stepSize"])
                elif ftype == "PRICE_FILTER" and flt.get("tickSize"):
                    DEMO_TICK_CACHE[sym] = str(flt["tickSize"])
    except Exception:
        pass


def demo_format_qty(symbol: str, raw_qty: float, price: float) -> str:
    demo_load_step_sizes()
    step = DEMO_STEP_CACHE.get(symbol)
    if not step:
        # Sensible fallback precision based on price scale
        if price >= 10000:
            step = "0.001"
        elif price >= 100:
            step = "0.01"
        elif price >= 1:
            step = "0.1"
        else:
            step = "1"
    try:
        d_qty = Decimal(str(raw_qty))
        d_step = Decimal(str(step)).normalize()
        rounded = (d_qty / d_step).to_integral_value(rounding=ROUND_DOWN) * d_step
        if rounded <= 0:
            rounded = d_step
        return format(rounded.normalize(), "f")
    except Exception:
        return f"{max(raw_qty, 0.001):.3f}"


def demo_test_connection() -> tuple[bool, dict, str]:
    ok, data, err = _demo_signed_request("GET", "/fapi/v2/balance")
    now_str = now_ist_str()
    if not ok or not isinstance(data, list):
        with STATE_LOCK:
            DEMO_STATUS["connected"] = False
            DEMO_STATUS["last_error"] = err
            DEMO_STATUS["last_sync"] = now_str
        return False, dict(DEMO_STATUS), err

    usdt_bal = 0.0
    usdt_avail = 0.0
    for row in data:
        if row.get("asset") == "USDT":
            usdt_bal = float(row.get("balance", 0.0))
            usdt_avail = float(row.get("availableBalance", 0.0))
            break

    demo_load_step_sizes()
    with STATE_LOCK:
        DEMO_STATUS["connected"] = True
        DEMO_STATUS["usdt_balance"] = round(usdt_bal, 2)
        DEMO_STATUS["usdt_available"] = round(usdt_avail, 2)
        DEMO_STATUS["last_error"] = None
        DEMO_STATUS["last_sync"] = now_str
        snap = dict(DEMO_STATUS)
    return True, snap, "Connected to Binance Futures Testnet"


def demo_place_market_order(symbol: str, side: str, raw_qty: float, price: float, leverage: int = None, reduce_only: bool = False) -> tuple[bool, dict | None, str]:
    if leverage and not reduce_only:
        _demo_signed_request("POST", "/fapi/v1/leverage", {"symbol": symbol, "leverage": max(1, min(100, int(leverage)))})

    qty_str = demo_format_qty(symbol, raw_qty, price)
    params = {
        "symbol": symbol,
        "side": side.upper(),
        "type": "MARKET",
        "quantity": qty_str,
    }
    if reduce_only:
        params["reduceOnly"] = "true"

    ok, data, err = _demo_signed_request("POST", "/fapi/v1/order", params)
    if not ok or not isinstance(data, dict):
        with STATE_LOCK:
            DEMO_STATUS["last_error"] = err
            DEMO_STATUS["last_sync"] = now_ist_str()
        return False, None, err

    # Refresh balance asynchronously or inline (fast)
    avg_px = float(data.get("avgPrice") or 0.0)
    exec_qty = float(data.get("executedQty") or 0.0)
    if exec_qty <= 0:
        exec_qty = float(qty_str)
    result = {
        "order_id": str(data.get("orderId", "")),
        "avg_price": avg_px if avg_px > 0 else price,
        "exec_qty": exec_qty,
        "status": data.get("status", "FILLED"),
    }
    with STATE_LOCK:
        DEMO_STATUS["connected"] = True
        DEMO_STATUS["last_error"] = None
        DEMO_STATUS["last_sync"] = now_ist_str()
    return True, result, "OK"


def demo_format_price(symbol: str, raw_price: float) -> str:
    demo_load_step_sizes()
    tick = DEMO_TICK_CACHE.get(symbol)
    if not tick:
        if raw_price >= 1000:
            tick = "0.1"
        elif raw_price >= 10:
            tick = "0.01"
        elif raw_price >= 1:
            tick = "0.001"
        else:
            tick = "0.0001"
    try:
        d_px = Decimal(str(raw_price))
        d_tick = Decimal(str(tick)).normalize()
        rounded = (d_px / d_tick).to_integral_value(rounding=ROUND_DOWN) * d_tick
        return format(rounded.normalize(), "f")
    except Exception:
        return f"{raw_price:.2f}"


def demo_place_tpsl_order(symbol: str, close_side: str, order_type: str, stop_price: float) -> tuple[bool, str | None, str]:
    """Places native TAKE_PROFIT_MARKET or STOP_MARKET order on Binance Futures Testnet."""
    if not stop_price or stop_price <= 0:
        return False, None, "Invalid stop price"
    sp_str = demo_format_price(symbol, stop_price)
    params = {
        "symbol": symbol,
        "side": close_side.upper(),
        "type": order_type.upper(),
        "stopPrice": sp_str,
        "closePosition": "true",
        "workingType": "MARK_PRICE",
    }
    ok, data, err = _demo_signed_request("POST", "/fapi/v1/order", params)
    if not ok or not isinstance(data, dict):
        return False, None, err
    return True, str(data.get("orderId", "")), "OK"


def demo_cancel_order(symbol: str, order_id: str | None) -> bool:
    if not order_id:
        return False
    ok, _, _ = _demo_signed_request("DELETE", "/fapi/v1/order", {"symbol": symbol, "orderId": str(order_id)})
    return ok


def demo_sync_positions():
    """Checks Binance Futures Testnet open positions; if closed externally on Binance, syncs dashboard."""
    with STATE_LOCK:
        if SIM_CONFIG.get("exec_mode") != "BINANCE_DEMO":
            return
        demo_positions = [dict(p) for p in SIM_STATE["positions"] if p.get("exec_mode") == "BINANCE_DEMO"]
    if not demo_positions:
        return

    ok, data, err = _demo_signed_request("GET", "/fapi/v2/positionRisk")
    if not ok or not isinstance(data, list):
        return

    live_amt_map = {}
    live_mark_map = {}
    for row in data:
        sym = row.get("symbol")
        if sym:
            live_amt_map[sym] = abs(float(row.get("positionAmt") or 0.0))
            mp = float(row.get("markPrice") or 0.0)
            if mp > 0:
                live_mark_map[sym] = mp

    for p in demo_positions:
        sym = p["pair"]
        if sym in live_amt_map and live_amt_map[sym] == 0.0:
            # Position was closed on Binance (native TP/SL or manual on Binance app)
            exit_px = live_mark_map.get(sym) or p.get("mark") or p["entry"]
            close_sim_position(p["id"], exit_price=exit_px, reason="BINANCE SYNC", skip_binance_order=True)


# =============================================================================
# 4. TRADE DOJO AI AUTO-TRADING SIMULATOR ENGINE
# =============================================================================
def _calc_pos_pnl(pos: dict, mark_price: float) -> tuple[float, float]:
    qty = pos["qty"]
    entry = pos["entry"]
    if pos["side"] == "LONG":
        gross = (mark_price - entry) * qty
    else:
        gross = (entry - mark_price) * qty
    roi = (gross / pos["margin"]) * 100.0 if pos["margin"] > 0 else 0.0
    return gross, roi


def _record_sim_event_locked(action: str, pair: str, side: str, price: float, pnl: float = None, reason: str = ""):
    SIM_STATE["seq"] += 1
    SIM_STATE["latest_event"] = {
        "seq": SIM_STATE["seq"],
        "action": action,
        "pair": pair,
        "side": side,
        "price": price,
        "pnl": pnl,
        "reason": reason,
        "time": now_ist_str(),
    }


def _update_drawdown_locked():
    unrealized = sum(p.get("unrealized_pnl", 0.0) for p in SIM_STATE["positions"])
    locked_margin = sum(p.get("margin", 0.0) for p in SIM_STATE["positions"])
    equity = SIM_STATE["balance"] + locked_margin + unrealized
    if equity > SIM_STATE["peak_equity"]:
        SIM_STATE["peak_equity"] = equity
    peak = SIM_STATE["peak_equity"]
    if peak > 0:
        dd = max(0.0, ((peak - equity) / peak) * 100.0)
        if dd > SIM_STATE["max_drawdown_pct"]:
            SIM_STATE["max_drawdown_pct"] = dd


def _sync_daily_guard_locked() -> str | None:
    """Resets daily PnL at midnight IST and checks Max Daily Loss Limit."""
    today = now_ist_date()
    if SIM_STATE.get("daily_date") != today:
        SIM_STATE["daily_date"] = today
        SIM_STATE["daily_realized_pnl"] = 0.0
        SIM_STATE["daily_loss_halted"] = False

    max_dl_pct = float(SIM_CONFIG.get("max_daily_loss_pct", 0.0))
    if max_dl_pct <= 0:
        SIM_STATE["daily_loss_halted"] = False
        return None

    init_bal = float(SIM_CONFIG.get("initial_balance", 1000.0)) or 1000.0
    limit_usd = init_bal * (max_dl_pct / 100.0)
    unrealized = sum(p.get("unrealized_pnl", 0.0) for p in SIM_STATE["positions"])
    daily_total = SIM_STATE["daily_realized_pnl"] + unrealized

    if daily_total <= -limit_usd and not SIM_STATE["daily_loss_halted"]:
        SIM_STATE["daily_loss_halted"] = True
        _record_sim_event_locked(
            "HALT", "DAILY GUARD", "HALT", 0.0,
            pnl=round(daily_total, 2),
            reason=f"Max Daily Loss -{max_dl_pct:g}% (-${limit_usd:.2f}) reached"
        )
        if SIM_CONFIG.get("tg_sim_alerts"):
            return (
                f"🛑 <b>[SIM DAILY LOSS GUARD TRIGGERED]</b>\n"
                f"📉 Today PnL: <b>-${abs(daily_total):.2f}</b> (Limit: -${limit_usd:.2f} / -{max_dl_pct:g}%)\n"
                f"⏸️ AI Auto-Trading paused until next IST day (or manual Resume).\n⏰ {now_ist_str()}"
            )
    return None


def open_sim_position(
    coin: str,
    pair: str,
    side: str,
    entry_price: float,
    source: str = "AI",
    reason: str = "",
    custom_margin: float = None,
    custom_leverage: float = None,
    custom_tp_pct: float = None,
    custom_sl_pct: float = None,
    custom_tp_price: float = None,
    custom_sl_price: float = None,
) -> tuple[bool, str, dict | None]:
    if not entry_price or entry_price <= 0:
        return False, "Invalid live price", None

    side = side.upper()
    if side not in ("LONG", "SHORT"):
        return False, "Side must be LONG or SHORT", None

    tg_msg = None
    with STATE_LOCK:
        scfg = dict(SIM_CONFIG)
        margin = float(custom_margin if custom_margin is not None else scfg["margin"])
        leverage = float(custom_leverage if custom_leverage is not None else scfg["leverage"])
        tp_pct = float(custom_tp_pct if custom_tp_pct is not None else scfg["tp_pct"])
        sl_pct = float(custom_sl_pct if custom_sl_pct is not None else scfg["sl_pct"])
        fee_pct = float(scfg["fee_pct"])

        if margin <= 0 or leverage < 1:
            return False, "Invalid margin or leverage", None

        # Avoid duplicate same-side position (or ANY position on the same coin when 1 Pos/Coin is ON)
        if scfg.get("one_pos_per_coin", True):
            existing_any = next((p for p in SIM_STATE["positions"] if p["coin"] == coin), None)
            if existing_any and source == "AI":
                return False, f"1 Pos/Coin active: {coin} already has an open {existing_any['side']} position", None
        else:
            existing_same = next((p for p in SIM_STATE["positions"] if p["coin"] == coin and p["side"] == side), None)
            if existing_same and source == "AI":
                return False, "Position already open", None

        _sync_daily_guard_locked()
        if source == "AI" and SIM_STATE.get("daily_loss_halted"):
            return False, "Daily Loss Limit reached — AI paused for today", None

        if len(SIM_STATE["positions"]) >= int(scfg["max_positions"]):
            return False, f"Max open positions ({scfg['max_positions']}) reached", None

        max_same_dir = int(scfg.get("max_same_dir", 0))
        if max_same_dir > 0:
            same_dir_cnt = sum(1 for p in SIM_STATE["positions"] if p["side"] == side)
            if same_dir_cnt >= max_same_dir:
                return False, f"Max {side} limit ({max_same_dir}/side) reached", None

        exec_mode = scfg.get("exec_mode", "LOCAL")
        notional = margin * leverage
        entry_fee = notional * (fee_pct / 100.0)
        required = margin + entry_fee

        if exec_mode == "LOCAL" and SIM_STATE["balance"] < required:
            return False, f"Insufficient balance (Need ${required:.2f}, Have ${SIM_STATE['balance']:.2f})", None

        qty = notional / entry_price
        demo_order_id = None

    if exec_mode == "BINANCE_DEMO":
        order_side = "BUY" if side == "LONG" else "SELL"
        ok_dm, dm_res, dm_err = demo_place_market_order(pair, order_side, qty, entry_price, leverage=int(round(leverage)), reduce_only=False)
        if not ok_dm:
            return False, f"Binance Demo Order Failed: {dm_err}", None
        entry_price = dm_res["avg_price"]
        qty = dm_res["exec_qty"]
        demo_order_id = dm_res["order_id"]
        notional = qty * entry_price
        entry_fee = notional * (fee_pct / 100.0)
        required = margin + entry_fee

    with STATE_LOCK:
        tpsl_manual = False
        if side == "LONG":
            tp_price = entry_price * (1.0 + tp_pct / 100.0) if tp_pct > 0 else None
            sl_price = entry_price * (1.0 - sl_pct / 100.0) if sl_pct > 0 else None
            liq_price = entry_price * max(0.0001, 1.0 - (0.90 / leverage))
        else:
            tp_price = entry_price * (1.0 - tp_pct / 100.0) if tp_pct > 0 else None
            sl_price = entry_price * (1.0 + sl_pct / 100.0) if sl_pct > 0 else None
            liq_price = entry_price * (1.0 + (0.90 / leverage))

        if custom_tp_price is not None:
            tpsl_manual = True
            if custom_tp_price == 0:
                tp_price = None
                tp_pct = 0.0
            else:
                if side == "LONG" and custom_tp_price <= entry_price:
                    return False, f"LONG TP (${fmt_price(custom_tp_price)}) must be above Entry (${fmt_price(entry_price)})", None
                if side == "SHORT" and custom_tp_price >= entry_price:
                    return False, f"SHORT TP (${fmt_price(custom_tp_price)}) must be below Entry (${fmt_price(entry_price)})", None
                tp_price = float(custom_tp_price)
                tp_pct = round(abs(tp_price - entry_price) / entry_price * 100.0, 2)

        if custom_sl_price is not None:
            tpsl_manual = True
            if custom_sl_price == 0:
                sl_price = None
                sl_pct = 0.0
            else:
                if side == "LONG" and custom_sl_price >= entry_price:
                    return False, f"LONG SL (${fmt_price(custom_sl_price)}) must be below Entry (${fmt_price(entry_price)})", None
                if side == "SHORT" and custom_sl_price <= entry_price:
                    return False, f"SHORT SL (${fmt_price(custom_sl_price)}) must be above Entry (${fmt_price(entry_price)})", None
                sl_price = float(custom_sl_price)
                sl_pct = round(abs(sl_price - entry_price) / entry_price * 100.0, 2)

        SIM_STATE["balance"] = max(0.0, SIM_STATE["balance"] - required)
        SIM_STATE["total_fees"] += entry_fee
        SIM_STATE["seq"] += 1

        pos = {
            "id": f"sim_{int(time.time() * 1000)}_{SIM_STATE['seq']}",
            "coin": coin,
            "pair": pair,
            "side": side,
            "source": source,
            "exec_mode": exec_mode,
            "demo_order_id": demo_order_id,
            "demo_tp_order_id": None,
            "demo_sl_order_id": None,
            "partial_booked": False,
            "tsl_last_sync_ts": 0.0,
            "reason": reason or ("AI Auto Signal" if source == "AI" else "Manual Entry"),
            "entry": entry_price,
            "mark": entry_price,
            "margin": round(margin, 2),
            "leverage": round(leverage, 2),
            "notional": round(notional, 2),
            "qty": qty,
            "entry_fee": round(entry_fee, 4),
            "tp_pct": tp_pct,
            "sl_pct": sl_pct,
            "tp_price": tp_price,
            "sl_price": sl_price,
            "tpsl_manual": tpsl_manual,
            "tsl_active": False,
            "tsl_peak_price": entry_price,
            "liq_price": liq_price,
            "unrealized_pnl": 0.0,
            "roi_pct": 0.0,
            "opened_at": now_ist_full(),
            "opened_ts": time.time(),
        }
        SIM_STATE["positions"].insert(0, pos)
        _record_sim_event_locked("OPEN", pair, side, entry_price, reason=pos["reason"])

        if scfg.get("tg_sim_alerts"):
            icon = "🟢" if side == "LONG" else "🔴"
            tg_msg = (
                f"🤖 <b>[{'DEMO API' if exec_mode == 'BINANCE_DEMO' else 'SIM'} {source}] {icon} OPEN {side} {pair}</b>\n"
                f"💵 Entry: ${fmt_price(entry_price)} | Margin: ${margin:.2f} ({leverage:g}x)\n"
                f"🎯 TP: {('$' + fmt_price(tp_price)) if tp_price else 'OFF'} | 🛑 SL: {('$' + fmt_price(sl_price)) if sl_price else 'OFF'}\n"
                f"⚡ Reason: {pos['reason']}\n⏰ {now_ist_str()}"
            )

    if exec_mode == "BINANCE_DEMO":
        if scfg.get("native_tpsl", True):
            close_side = "SELL" if side == "LONG" else "BUY"
            tp_oid, sl_oid = None, None
            if tp_price:
                ok_tp, oid_tp, _ = demo_place_tpsl_order(pair, close_side, "TAKE_PROFIT_MARKET", tp_price)
                if ok_tp:
                    tp_oid = oid_tp
            if sl_price:
                ok_sl, oid_sl, _ = demo_place_tpsl_order(pair, close_side, "STOP_MARKET", sl_price)
                if ok_sl:
                    sl_oid = oid_sl
            with STATE_LOCK:
                for p_ref in SIM_STATE["positions"]:
                    if p_ref["id"] == pos["id"]:
                        p_ref["demo_tp_order_id"] = tp_oid
                        p_ref["demo_sl_order_id"] = sl_oid
                        pos["demo_tp_order_id"] = tp_oid
                        pos["demo_sl_order_id"] = sl_oid
                        break
        threading.Thread(target=demo_test_connection, daemon=True).start()
    save_persisted_state()
    if tg_msg:
        send_telegram(tg_msg)
    return True, "Opened", pos


def update_sim_position_tpsl(pos_id: str, tp_price=None, sl_price=None) -> tuple[bool, str, dict | None]:
    """Manually update or clear TP / SL price on an open simulated position."""
    with STATE_LOCK:
        pos = next((p for p in SIM_STATE["positions"] if p["id"] == pos_id), None)
        if pos is None:
            return False, "Position not found", None

        mark = float(pos.get("mark") or pos["entry"])
        entry = float(pos["entry"])
        side = pos["side"]

        new_tp = pos.get("tp_price")
        new_sl = pos.get("sl_price")

        if tp_price is not None:
            if tp_price == "" or float(tp_price) <= 0:
                new_tp = None
            else:
                val = float(tp_price)
                if side == "LONG" and val <= mark:
                    return False, f"LONG TP (${fmt_price(val)}) must be above Mark Price (${fmt_price(mark)})", None
                if side == "SHORT" and val >= mark:
                    return False, f"SHORT TP (${fmt_price(val)}) must be below Mark Price (${fmt_price(mark)})", None
                new_tp = val

        if sl_price is not None:
            if sl_price == "" or float(sl_price) <= 0:
                new_sl = None
            else:
                val = float(sl_price)
                if side == "LONG" and val >= mark:
                    return False, f"LONG SL (${fmt_price(val)}) must be below Mark Price (${fmt_price(mark)})", None
                if side == "SHORT" and val <= mark:
                    return False, f"SHORT SL (${fmt_price(val)}) must be above Mark Price (${fmt_price(mark)})", None
                new_sl = val

        pos["tp_price"] = new_tp
        pos["sl_price"] = new_sl
        pos["tp_pct"] = round(((new_tp - entry) / entry * 100.0) if side == "LONG" else ((entry - new_tp) / entry * 100.0), 2) if new_tp else 0.0
        pos["sl_pct"] = round(((entry - new_sl) / entry * 100.0) if side == "LONG" else ((new_sl - entry) / entry * 100.0), 2) if new_sl else 0.0
        pos["tpsl_manual"] = True
        updated = dict(pos)

    if updated.get("exec_mode") == "BINANCE_DEMO" and SIM_CONFIG.get("native_tpsl", True):
        close_side = "SELL" if updated["side"] == "LONG" else "BUY"
        if updated.get("demo_tp_order_id"):
            demo_cancel_order(updated["pair"], updated["demo_tp_order_id"])
        if updated.get("demo_sl_order_id"):
            demo_cancel_order(updated["pair"], updated["demo_sl_order_id"])
        new_tp_oid, new_sl_oid = None, None
        if updated.get("tp_price"):
            ok_tp, oid_tp, _ = demo_place_tpsl_order(updated["pair"], close_side, "TAKE_PROFIT_MARKET", updated["tp_price"])
            if ok_tp:
                new_tp_oid = oid_tp
        if updated.get("sl_price"):
            ok_sl, oid_sl, _ = demo_place_tpsl_order(updated["pair"], close_side, "STOP_MARKET", updated["sl_price"])
            if ok_sl:
                new_sl_oid = oid_sl
        with STATE_LOCK:
            for p_ref in SIM_STATE["positions"]:
                if p_ref["id"] == pos_id:
                    p_ref["demo_tp_order_id"] = new_tp_oid
                    p_ref["demo_sl_order_id"] = new_sl_oid
                    updated["demo_tp_order_id"] = new_tp_oid
                    updated["demo_sl_order_id"] = new_sl_oid
                    break
    save_persisted_state()
    return True, "TP/SL updated", updated


def close_sim_position(pos_id: str, exit_price: float = None, reason: str = "MANUAL", skip_binance_order: bool = False) -> tuple[bool, str, dict | None]:
    tg_msg = None
    with STATE_LOCK:
        idx = next((i for i, p in enumerate(SIM_STATE["positions"]) if p["id"] == pos_id), None)
        if idx is None:
            return False, "Position not found", None
        pos_peek = dict(SIM_STATE["positions"][idx])

    px_override = exit_price
    if pos_peek.get("exec_mode") == "BINANCE_DEMO":
        # Cancel any native TP/SL orders on Binance
        if pos_peek.get("demo_tp_order_id"):
            demo_cancel_order(pos_peek["pair"], pos_peek["demo_tp_order_id"])
        if pos_peek.get("demo_sl_order_id"):
            demo_cancel_order(pos_peek["pair"], pos_peek["demo_sl_order_id"])
    if pos_peek.get("exec_mode") == "BINANCE_DEMO" and not skip_binance_order:
        close_side = "SELL" if pos_peek["side"] == "LONG" else "BUY"
        ok_dm, dm_res, dm_err = demo_place_market_order(
            pos_peek["pair"], close_side, float(pos_peek["qty"]),
            float(exit_price or pos_peek["mark"]), reduce_only=True
        )
        if ok_dm and dm_res:
            px_override = dm_res["avg_price"]
        else:
            print(f"[{now_ist_str()}] [DEMO CLOSE WARN] {pos_peek['pair']}: {dm_err}")

    with STATE_LOCK:
        idx = next((i for i, p in enumerate(SIM_STATE["positions"]) if p["id"] == pos_id), None)
        if idx is None:
            return False, "Position already closed", None

        pos = SIM_STATE["positions"].pop(idx)
        px = float(px_override) if (px_override is not None and px_override > 0) else float(pos["mark"])
        scfg = dict(SIM_CONFIG)
        fee_pct = float(scfg["fee_pct"])

        gross_pnl, _ = _calc_pos_pnl(pos, px)
        exit_fee = (pos["qty"] * px) * (fee_pct / 100.0)

        if reason == "LIQUIDATED":
            gross_pnl = max(-pos["margin"], gross_pnl)
            return_amt = 0.0
            net_pnl = -pos["margin"] - pos["entry_fee"]
        else:
            return_amt = max(0.0, pos["margin"] + gross_pnl - exit_fee)
            net_pnl = gross_pnl - pos["entry_fee"] - exit_fee

        net_roi = (net_pnl / pos["margin"]) * 100.0 if pos["margin"] > 0 else 0.0

        if SIM_STATE.get("daily_date") != now_ist_date():
            SIM_STATE["daily_date"] = now_ist_date()
            SIM_STATE["daily_realized_pnl"] = 0.0
            SIM_STATE["daily_loss_halted"] = False
        SIM_STATE["balance"] += return_amt
        SIM_STATE["realized_pnl"] += net_pnl
        SIM_STATE["daily_realized_pnl"] += net_pnl
        _update_drawdown_locked()
        halt_tg_msg = _sync_daily_guard_locked()
        SIM_STATE["total_fees"] += exit_fee
        if net_pnl >= 0:
            SIM_STATE["wins"] += 1
            SIM_STATE["gross_profit"] += net_pnl
        else:
            SIM_STATE["losses"] += 1
            SIM_STATE["gross_loss"] += abs(net_pnl)
        SIM_STATE["last_close_ts"][pos["coin"]] = time.time()

        closed_rec = {
            "id": pos["id"],
            "coin": pos["coin"],
            "pair": pos["pair"],
            "side": pos["side"],
            "source": pos["source"],
            "exec_mode": pos.get("exec_mode", "LOCAL"),
            "entry": pos["entry"],
            "exit": px,
            "margin": pos["margin"],
            "leverage": pos["leverage"],
            "notional": pos["notional"],
            "gross_pnl": round(gross_pnl, 4),
            "fees": round(pos["entry_fee"] + exit_fee, 4),
            "net_pnl": round(net_pnl, 4),
            "roi_pct": round(net_roi, 2),
            "reason": reason,
            "opened_at": pos["opened_at"],
            "closed_at": now_ist_full(),
        }
        SIM_STATE["history"].insert(0, closed_rec)
        SIM_STATE["history"] = SIM_STATE["history"][:100]
        _record_sim_event_locked("CLOSE", pos["pair"], pos["side"], px, pnl=round(net_pnl, 2), reason=reason)

        if scfg.get("tg_sim_alerts"):
            icon = "✅" if net_pnl >= 0 else "❌"
            tg_msg = (
                f"🤖 <b>[SIM CLOSE] {icon} {pos['side']} {pos['pair']} ({reason})</b>\n"
                f"💵 Entry: ${fmt_price(pos['entry'])} → Exit: ${fmt_price(px)}\n"
                f"💰 Net PnL: <b>{'+' if net_pnl >= 0 else ''}${net_pnl:.2f} ({'+' if net_roi >= 0 else ''}{net_roi:.2f}%)</b>\n"
                f"🏦 Balance: ${SIM_STATE['balance']:.2f}\n⏰ {now_ist_str()}"
            )

    if tg_msg:
        send_telegram(tg_msg)
    if pos_peek.get("exec_mode") == "BINANCE_DEMO":
        threading.Thread(target=demo_test_connection, daemon=True).start()
    save_persisted_state()
    if halt_tg_msg:
        send_telegram(halt_tg_msg)
    return True, "Closed", closed_rec



def book_partial_profit(pos_id: str, mark_price: float, ratio_pct: float = 50.0) -> bool:
    """Books partial profit (e.g. 50% qty) and shifts remaining position SL to Breakeven (Entry)."""
    ratio = max(0.1, min(0.9, float(ratio_pct) / 100.0))
    with STATE_LOCK:
        pos = next((p for p in SIM_STATE["positions"] if p["id"] == pos_id), None)
        if not pos or pos.get("partial_booked"):
            return False
        pos_peek = dict(pos)

    part_qty = pos_peek["qty"] * ratio
    px_used = float(mark_price)
    if pos_peek.get("exec_mode") == "BINANCE_DEMO":
        close_side = "SELL" if pos_peek["side"] == "LONG" else "BUY"
        ok_dm, dm_res, _ = demo_place_market_order(pos_peek["pair"], close_side, part_qty, px_used, reduce_only=True)
        if ok_dm and dm_res:
            px_used = dm_res["avg_price"]
            part_qty = min(pos_peek["qty"] * 0.9, dm_res["exec_qty"])

    tg_msg = None
    with STATE_LOCK:
        pos = next((p for p in SIM_STATE["positions"] if p["id"] == pos_id), None)
        if not pos or pos.get("partial_booked"):
            return False
        fee_pct = float(SIM_CONFIG["fee_pct"])
        part_margin = pos["margin"] * ratio
        part_entry_fee = pos["entry_fee"] * ratio
        gross = ((px_used - pos["entry"]) * part_qty) if pos["side"] == "LONG" else ((pos["entry"] - px_used) * part_qty)
        exit_fee = (part_qty * px_used) * (fee_pct / 100.0)
        net_pnl = gross - part_entry_fee - exit_fee
        net_roi = (net_pnl / part_margin * 100.0) if part_margin > 0 else 0.0

        # Reduce remaining position
        pos["qty"] = max(0.0, pos["qty"] - part_qty)
        pos["margin"] = round(max(0.0, pos["margin"] - part_margin), 2)
        pos["notional"] = round(pos["qty"] * pos["entry"], 2)
        pos["entry_fee"] = round(max(0.0, pos["entry_fee"] - part_entry_fee), 4)
        pos["partial_booked"] = True

        # Auto-Breakeven SL (move SL to entry price if better than current SL)
        if pos["side"] == "LONG":
            if pos.get("sl_price") is None or pos["entry"] > float(pos["sl_price"]):
                pos["sl_price"] = pos["entry"]
                pos["sl_pct"] = 0.0
        else:
            if pos.get("sl_price") is None or pos["entry"] < float(pos["sl_price"]):
                pos["sl_price"] = pos["entry"]
                pos["sl_pct"] = 0.0

        # Credit wallet & stats
        SIM_STATE["balance"] += max(0.0, part_margin + gross - exit_fee)
        SIM_STATE["realized_pnl"] += net_pnl
        SIM_STATE["daily_realized_pnl"] += net_pnl
        SIM_STATE["total_fees"] += exit_fee
        if net_pnl >= 0:
            SIM_STATE["gross_profit"] += net_pnl
        else:
            SIM_STATE["gross_loss"] += abs(net_pnl)

        rec = {
            "id": pos["id"] + "_part",
            "coin": pos["coin"],
            "pair": pos["pair"],
            "side": pos["side"],
            "source": pos["source"],
            "exec_mode": pos.get("exec_mode", "LOCAL"),
            "entry": pos["entry"],
            "exit": px_used,
            "margin": round(part_margin, 2),
            "leverage": pos["leverage"],
            "notional": round(part_qty * pos["entry"], 2),
            "gross_pnl": round(gross, 4),
            "fees": round(part_entry_fee + exit_fee, 4),
            "net_pnl": round(net_pnl, 4),
            "roi_pct": round(net_roi, 2),
            "reason": f"PARTIAL {int(round(ratio_pct))}% + BE",
            "opened_at": pos["opened_at"],
            "closed_at": now_ist_full(),
        }
        SIM_STATE["history"].insert(0, rec)
        SIM_STATE["history"] = SIM_STATE["history"][:100]
        _record_sim_event_locked("PARTIAL", pos["pair"], pos["side"], px_used, pnl=round(net_pnl, 2), reason=rec["reason"])
        updated_sl = pos["sl_price"]
        old_sl_oid = pos.get("demo_sl_order_id")
        if SIM_CONFIG.get("tg_sim_alerts"):
            tg_msg = (
                f"✂️ <b>[PARTIAL {int(round(ratio_pct))}% BOOKED] {pos['side']} {pos['pair']}</b>\n"
                f"💰 Booked: <b>{'+' if net_pnl >= 0 else ''}${net_pnl:.2f}</b> @ ${fmt_price(px_used)}\n"
                f"🛡️ Remaining SL moved to <b>Breakeven (${fmt_price(updated_sl)})</b>\n⏰ {now_ist_str()}"
            )

    # Update Binance native SL to Breakeven
    if pos_peek.get("exec_mode") == "BINANCE_DEMO" and SIM_CONFIG.get("native_tpsl", True) and updated_sl:
        close_side = "SELL" if pos_peek["side"] == "LONG" else "BUY"
        if old_sl_oid:
            demo_cancel_order(pos_peek["pair"], old_sl_oid)
        ok_sl, new_sl_oid, _ = demo_place_tpsl_order(pos_peek["pair"], close_side, "STOP_MARKET", updated_sl)
        if ok_sl:
            with STATE_LOCK:
                for p_ref in SIM_STATE["positions"]:
                    if p_ref["id"] == pos_id:
                        p_ref["demo_sl_order_id"] = new_sl_oid
                        break
    save_persisted_state()
    if tg_msg:
        send_telegram(tg_msg)
    return True


def process_sim_tick(scanned_rows: list[dict]):
    price_map = {r["coin"]: r["price"] for r in scanned_rows if r.get("price") is not None}
    to_close = []
    to_partial = []
    tsl_sl_updates = []

    with STATE_LOCK:
        scfg = dict(SIM_CONFIG)
        for pos in SIM_STATE["positions"]:
            px = price_map.get(pos["coin"])
            if px is None or px <= 0:
                continue
            pos["mark"] = px
            gross, roi = _calc_pos_pnl(pos, px)
            pos["unrealized_pnl"] = round(gross, 4)
            pos["roi_pct"] = round(roi, 2)

            # Auto Trailing Stop Loss (TSL) engine
            entry_px = pos["entry"]
            if pos["side"] == "LONG":
                peak_px = max(float(pos.get("tsl_peak_price") or entry_px), px)
                pos["tsl_peak_price"] = peak_px
                if scfg.get("tsl_enabled") and float(scfg.get("tsl_trail_pct", 0.0)) > 0:
                    move_pct = ((peak_px - entry_px) / entry_px) * 100.0 if entry_px > 0 else 0.0
                    act_pct = float(scfg.get("tsl_activation_pct", 1.0))
                    trail_pct = float(scfg.get("tsl_trail_pct", 0.8))
                    if move_pct >= act_pct:
                        pos["tsl_active"] = True
                        cand_sl = peak_px * (1.0 - trail_pct / 100.0)
                        if pos.get("sl_price") is None or cand_sl > float(pos["sl_price"]):
                            prev_sl = float(pos.get("sl_price") or 0.0)
                            pos["sl_price"] = cand_sl
                            pos["sl_pct"] = round(((entry_px - cand_sl) / entry_px) * 100.0, 2)
                            if pos.get("exec_mode") == "BINANCE_DEMO" and scfg.get("native_tpsl", True) and (time.time() - float(pos.get("tsl_last_sync_ts") or 0.0) >= 15.0) and abs(cand_sl - prev_sl) / entry_px >= 0.001:
                                pos["tsl_last_sync_ts"] = time.time()
                                tsl_sl_updates.append((pos["id"], pos["pair"], "SELL", cand_sl, pos.get("demo_sl_order_id")))
            else:
                trough_px = min(float(pos.get("tsl_peak_price") or entry_px), px)
                pos["tsl_peak_price"] = trough_px
                if scfg.get("tsl_enabled") and float(scfg.get("tsl_trail_pct", 0.0)) > 0:
                    move_pct = ((entry_px - trough_px) / entry_px) * 100.0 if entry_px > 0 else 0.0
                    act_pct = float(scfg.get("tsl_activation_pct", 1.0))
                    trail_pct = float(scfg.get("tsl_trail_pct", 0.8))
                    if move_pct >= act_pct:
                        pos["tsl_active"] = True
                        cand_sl = trough_px * (1.0 + trail_pct / 100.0)
                        if pos.get("sl_price") is None or cand_sl < float(pos["sl_price"]):
                            prev_sl = float(pos.get("sl_price") or 0.0)
                            pos["sl_price"] = cand_sl
                            pos["sl_pct"] = round(((cand_sl - entry_px) / entry_px) * 100.0, 2)
                            if pos.get("exec_mode") == "BINANCE_DEMO" and scfg.get("native_tpsl", True) and (time.time() - float(pos.get("tsl_last_sync_ts") or 0.0) >= 15.0) and abs(cand_sl - prev_sl) / entry_px >= 0.001:
                                pos["tsl_last_sync_ts"] = time.time()
                                tsl_sl_updates.append((pos["id"], pos["pair"], "BUY", cand_sl, pos.get("demo_sl_order_id")))

            # Partial Profit Booking check (e.g., 50% @ +1.0% + Auto-Breakeven)
            if scfg.get("partial_tp_enabled") and not pos.get("partial_booked") and float(scfg.get("partial_tp_pct", 1.0)) > 0:
                fav_move = (((px - entry_px) / entry_px) * 100.0) if pos["side"] == "LONG" else (((entry_px - px) / entry_px) * 100.0)
                if fav_move >= float(scfg.get("partial_tp_pct", 1.0)):
                    to_partial.append((pos["id"], px, float(scfg.get("partial_close_ratio", 50.0))))

            tp_px = pos.get("tp_price")
            sl_px = pos.get("sl_price")
            sl_reason = "TSL HIT" if pos.get("tsl_active") else "SL HIT"
            if pos["side"] == "LONG":
                if px <= pos["liq_price"]:
                    to_close.append((pos["id"], px, "LIQUIDATED"))
                elif tp_px is not None and px >= tp_px:
                    to_close.append((pos["id"], px, "TP HIT"))
                elif sl_px is not None and px <= sl_px:
                    to_close.append((pos["id"], px, sl_reason))
            else:
                if px >= pos["liq_price"]:
                    to_close.append((pos["id"], px, "LIQUIDATED"))
                elif tp_px is not None and px <= tp_px:
                    to_close.append((pos["id"], px, "TP HIT"))
                elif sl_px is not None and px >= sl_px:
                    to_close.append((pos["id"], px, sl_reason))
        _update_drawdown_locked()
        halt_msg = _sync_daily_guard_locked()
        is_halted = bool(SIM_STATE.get("daily_loss_halted"))

    if halt_msg:
        send_telegram(halt_msg)

    for pid, px, ratio_pct in to_partial:
        if not any(c_id == pid for c_id, _, _ in to_close):
            book_partial_profit(pid, px, ratio_pct)

    for pid, pair_s, c_side, new_sl, old_oid in tsl_sl_updates:
        if not any(c_id == pid for c_id, _, _ in to_close):
            if old_oid:
                demo_cancel_order(pair_s, old_oid)
            ok_sl, new_oid, _ = demo_place_tpsl_order(pair_s, c_side, "STOP_MARKET", new_sl)
            if ok_sl:
                with STATE_LOCK:
                    for p_ref in SIM_STATE["positions"]:
                        if p_ref["id"] == pid:
                            p_ref["demo_sl_order_id"] = new_oid
                            break

    for pid, px, reason in to_close:
        close_sim_position(pid, px, reason)

    if not scfg.get("enabled") or is_halted:
        return

    trigger_mode = scfg.get("trigger_mode", "ALL")
    auto_reverse = bool(scfg.get("auto_reverse", True))
    now_ts = time.time()

    for row in scanned_rows:
        px = row.get("price")
        if px is None or px <= 0:
            continue

        sig = row.get("signal")
        scalp_code = row.get("scalpCode")
        ai_side = None
        ai_reason = ""

        if trigger_mode in ("ALL", "SCALP_ONLY"):
            if scalp_code == "SCALP_LONG":
                ai_side, ai_reason = "LONG", "AI Strict Scalp Long"
            elif scalp_code == "SCALP_SHORT":
                ai_side, ai_reason = "SHORT", "AI Strict Scalp Short"

        if ai_side is None and trigger_mode in ("ALL", "RSI_ONLY"):
            if sig == "LONG":
                ai_side, ai_reason = "LONG", f"AI RSI Long ({row.get('rsi')})"
            elif sig == "SHORT":
                ai_side, ai_reason = "SHORT", f"AI RSI Short ({row.get('rsi')})"

        if not ai_side:
            continue

        coin = row["coin"]
        pair = row["pair"]
        opp_ids = []
        already_same = False
        in_cooldown = False

        one_pos_per_coin = bool(scfg.get("one_pos_per_coin", True))
        with STATE_LOCK:
            for p in SIM_STATE["positions"]:
                if p["coin"] == coin:
                    if p["side"] == ai_side:
                        already_same = True
                    elif auto_reverse:
                        opp_ids.append(p["id"])
                    elif one_pos_per_coin:
                        already_same = True  # Block opposite-side hedge on same coin
            last_closed = SIM_STATE["last_close_ts"].get(coin, 0.0)
            if now_ts - last_closed < 60.0 and not opp_ids:
                in_cooldown = True

        if already_same or in_cooldown:
            continue

        for oid in opp_ids:
            close_sim_position(oid, px, "AI REVERSE")

        open_sim_position(coin, pair, ai_side, px, source="AI", reason=ai_reason)


def get_sim_snapshot() -> dict:
    with STATE_LOCK:
        scfg = dict(SIM_CONFIG)
        positions = [dict(p) for p in SIM_STATE["positions"]]
        history = [dict(h) for h in SIM_STATE["history"]]
        balance = SIM_STATE["balance"]
        unrealized = sum(p.get("unrealized_pnl", 0.0) for p in positions)
        locked_margin = sum(p.get("margin", 0.0) for p in positions)
        equity = balance + locked_margin + unrealized
        init_bal = float(scfg["initial_balance"]) or 1000.0
        total_roi_pct = ((equity - init_bal) / init_bal) * 100.0
        if equity > SIM_STATE["peak_equity"]:
            SIM_STATE["peak_equity"] = equity
        peak = SIM_STATE["peak_equity"] or init_bal
        cur_dd_pct = max(0.0, ((peak - equity) / peak) * 100.0) if peak > 0 else 0.0
        if cur_dd_pct > SIM_STATE["max_drawdown_pct"]:
            SIM_STATE["max_drawdown_pct"] = cur_dd_pct

        gp = SIM_STATE["gross_profit"]
        gl = SIM_STATE["gross_loss"]
        if gl > 0:
            profit_factor = round(gp / gl, 2)
        elif gp > 0:
            profit_factor = 99.99
        else:
            profit_factor = 0.0

        wins = SIM_STATE["wins"]
        losses = SIM_STATE["losses"]
        total_closed = wins + losses
        win_rate = (wins / total_closed * 100.0) if total_closed > 0 else 0.0
        max_dd = round(SIM_STATE["max_drawdown_pct"], 2)

        if total_closed < 10:
            readiness = "TESTING"
        elif profit_factor >= 1.3 and max_dd <= 15.0 and SIM_STATE["realized_pnl"] > 0:
            readiness = "READY"
        else:
            readiness = "TUNE"

        _sync_daily_guard_locked()
        daily_realized = SIM_STATE["daily_realized_pnl"]
        daily_total = daily_realized + unrealized
        max_dl_pct = float(scfg.get("max_daily_loss_pct", 0.0))
        daily_limit_usd = round(init_bal * (max_dl_pct / 100.0), 2) if max_dl_pct > 0 else 0.0
        open_longs = sum(1 for p in positions if p["side"] == "LONG")
        open_shorts = sum(1 for p in positions if p["side"] == "SHORT")

        return {
            "config": scfg,
            "balance": round(balance, 2),
            "daily_date": SIM_STATE["daily_date"],
            "daily_realized_pnl": round(daily_realized, 2),
            "daily_total_pnl": round(daily_total, 2),
            "daily_loss_limit_usd": daily_limit_usd,
            "daily_loss_halted": bool(SIM_STATE["daily_loss_halted"]),
            "open_longs": open_longs,
            "open_shorts": open_shorts,
            "locked_margin": round(locked_margin, 2),
            "unrealized_pnl": round(unrealized, 2),
            "realized_pnl": round(SIM_STATE["realized_pnl"], 2),
            "gross_profit": round(gp, 2),
            "gross_loss": round(gl, 2),
            "profit_factor": profit_factor,
            "max_drawdown_pct": max_dd,
            "current_drawdown_pct": round(cur_dd_pct, 2),
            "peak_equity": round(peak, 2),
            "readiness": readiness,
            "total_fees": round(SIM_STATE["total_fees"], 2),
            "equity": round(equity, 2),
            "total_roi_pct": round(total_roi_pct, 2),
            "wins": wins,
            "losses": losses,
            "total_trades": total_closed,
            "win_rate": round(win_rate, 1),
            "positions": positions,
            "history": history,
            "latest_event": dict(SIM_STATE["latest_event"]) if SIM_STATE["latest_event"] else None,
            "demo": {
                "configured": bool(BINANCE_DEMO_CONFIG["api_key"] and BINANCE_DEMO_CONFIG["api_secret"]),
                "from_env": bool(BINANCE_DEMO_CONFIG["from_env"]),
                "masked_key": _mask_api_key(BINANCE_DEMO_CONFIG["api_key"]),
                "base_url": BINANCE_DEMO_CONFIG["base_url"],
                "connected": bool(DEMO_STATUS["connected"]),
                "usdt_balance": DEMO_STATUS["usdt_balance"],
                "usdt_available": DEMO_STATUS["usdt_available"],
                "last_sync": DEMO_STATUS["last_sync"],
                "last_error": DEMO_STATUS["last_error"],
            },
        }


# =============================================================================
# 5. MULTI-SOURCE CANDLE & 2-SECOND BATCH TICKER FETCHERS
# =============================================================================
def candle_limit(tf: str) -> int:
    return 300 if tf == "5m" else 120


def fetch_funding_map() -> dict[str, float]:
    funding = {}
    try:
        r = SESSION.get("https://fapi.binance.com/fapi/v1/premiumIndex", timeout=4)
        r.raise_for_status()
        for row in r.json():
            sym = row.get("symbol", "")
            if sym.endswith("USDT") and row.get("lastFundingRate") is not None:
                funding[sym[:-4]] = float(row["lastFundingRate"])
        if funding:
            return funding
    except Exception:
        pass

    try:
        r = SESSION.post(
            "https://api.hyperliquid.xyz/info",
            json={"type": "metaAndAssetCtxs"},
            timeout=4,
        )
        r.raise_for_status()
        meta, ctxs = r.json()
        for idx, u in enumerate(meta.get("universe", [])):
            if idx < len(ctxs) and ctxs[idx].get("funding") is not None:
                funding[u["name"]] = float(ctxs[idx]["funding"]) * 8.0
    except Exception:
        pass

    return funding


def fetch_binance(item: dict, tf: str, is_futures: bool = False):
    base = (
        "https://fapi.binance.com/fapi/v1/klines"
        if is_futures
        else "https://data-api.binance.vision/api/v3/klines"
    )
    r = SESSION.get(
        base,
        params={"symbol": item["pair"], "interval": tf, "limit": candle_limit(tf)},
        timeout=5,
    )
    r.raise_for_status()
    raw = r.json()
    if not isinstance(raw, list) or len(raw) <= RSI_PERIOD + 1:
        raise ValueError("Insufficient Binance candles")
    return [
        {"t": int(k[0]), "o": float(k[1]), "h": float(k[2]), "l": float(k[3]), "c": float(k[4]), "v": float(k[5])}
        for k in raw
    ]


def fetch_hyperliquid(item: dict, tf: str):
    end_ms = int(time.time() * 1000)
    start_ms = end_ms - TF_MS[tf] * candle_limit(tf)
    r = SESSION.post(
        "https://api.hyperliquid.xyz/info",
        json={
            "type": "candleSnapshot",
            "req": {"coin": item["coin"], "interval": tf, "startTime": start_ms, "endTime": end_ms},
        },
        timeout=5,
    )
    r.raise_for_status()
    raw = r.json()
    if not isinstance(raw, list) or len(raw) <= RSI_PERIOD + 1:
        raise ValueError("Insufficient Hyperliquid candles")
    return [
        {"t": int(k["t"]), "o": float(k["o"]), "h": float(k["h"]), "l": float(k["l"]), "c": float(k["c"]), "v": float(k["v"])}
        for k in raw
    ]


def fetch_okx(item: dict, tf: str):
    r = SESSION.get(
        "https://www.okx.com/api/v5/market/candles",
        params={"instId": item["okx"], "bar": OKX_BAR[tf], "limit": candle_limit(tf)},
        timeout=5,
    )
    r.raise_for_status()
    data = r.json().get("data", [])
    if not isinstance(data, list) or len(data) <= RSI_PERIOD + 1:
        raise ValueError("Insufficient OKX candles")
    data.reverse()
    return [
        {"t": int(k[0]), "o": float(k[1]), "h": float(k[2]), "l": float(k[3]), "c": float(k[4]), "v": float(k[5])}
        for k in data
    ]


PROVIDERS = [
    ("Binance Vision",  lambda item, tf: fetch_binance(item, tf, is_futures=False)),
    ("Hyperliquid",     fetch_hyperliquid),
    ("OKX Perps",       fetch_okx),
    ("Binance Futures", lambda item, tf: fetch_binance(item, tf, is_futures=True)),
]


def fetch_candles_with_failover(item: dict, tf: str):
    last_err = None
    for name, fn in PROVIDERS:
        try:
            return name, fn(item, tf)
        except Exception as exc:
            last_err = f"{name}: {exc}"
    raise RuntimeError(f"All providers failed for {item['pair']} ({last_err})")


def fetch_live_prices_batch(coins_list: list[dict]) -> tuple[str, dict[str, float]]:
    if not coins_list:
        return "Idle", {}
    pair_to_coin, okx_to_coin = build_coin_lookup_maps(coins_list)
    min_hits = 1 if len(coins_list) <= 2 else max(2, len(coins_list) // 2)

    try:
        symbols_param = json.dumps([c["pair"] for c in coins_list], separators=(",", ":"))
        r = SESSION.get(
            "https://data-api.binance.vision/api/v3/ticker/price",
            params={"symbols": symbols_param},
            timeout=2.5,
        )
        r.raise_for_status()
        rows = r.json()
        if isinstance(rows, dict):
            rows = [rows]
        prices = {}
        for row in rows:
            ck = pair_to_coin.get(row.get("symbol"))
            if ck and row.get("price") is not None:
                prices[ck] = float(row["price"])
        if len(prices) >= min_hits:
            return "Binance Vision (2s Live)", prices
    except Exception:
        pass

    try:
        r = SESSION.post(
            "https://api.hyperliquid.xyz/info",
            json={"type": "allMids"},
            timeout=2.5,
        )
        r.raise_for_status()
        mids = r.json()
        prices = {}
        for item in coins_list:
            if item["coin"] in mids:
                prices[item["coin"]] = float(mids[item["coin"]])
        if len(prices) >= min_hits:
            return "Hyperliquid Perps (2s Live)", prices
    except Exception:
        pass

    try:
        r = SESSION.get(
            "https://www.okx.com/api/v5/market/tickers",
            params={"instType": "SWAP"},
            timeout=2.5,
        )
        r.raise_for_status()
        prices = {}
        for row in r.json().get("data", []):
            ck = okx_to_coin.get(row.get("instId"))
            if ck and row.get("last") is not None:
                prices[ck] = float(row["last"])
        if len(prices) >= min_hits:
            return "OKX Perps (2s Live)", prices
    except Exception:
        pass

    try:
        r = SESSION.get("https://fapi.binance.com/fapi/v1/premiumIndex", timeout=2.5)
        r.raise_for_status()
        prices = {}
        for row in r.json():
            ck = pair_to_coin.get(row.get("symbol"))
            if ck and row.get("markPrice") is not None:
                prices[ck] = float(row["markPrice"])
        if len(prices) >= min_hits:
            return "Binance Futures (2s Live)", prices
    except Exception:
        pass

    return "", {}


# =============================================================================
# 6. STRICT SIGNAL ENGINE & DUAL TELEGRAM SENDER
# =============================================================================
def evaluate_signal(price: float, rsi: float, vwap: float, funding, cfg: dict, adx: float = None, plus_di: float = None, minus_di: float = None, htf_trend: str = None) -> str:
    if rsi is None or price is None:
        return "WAIT"
    above_vwap = (not cfg["vwap_filter"]) or (vwap is not None and price >= vwap)
    below_vwap = (not cfg["vwap_filter"]) or (vwap is not None and price <= vwap)

    long_funding_ok = (not cfg["funding_filter"]) or (funding is None) or (funding <= 0.0001)
    short_funding_ok = (not cfg["funding_filter"]) or (funding is None) or (funding >= 0.0)

    adx_th = float(cfg.get("adx_th", 20.0))
    adx_on = bool(cfg.get("adx_filter", True))
    adx_long_ok = (not adx_on) or (adx is None) or (adx >= adx_th and (plus_di is None or minus_di is None or plus_di >= minus_di))
    adx_short_ok = (not adx_on) or (adx is None) or (adx >= adx_th and (plus_di is None or minus_di is None or minus_di >= plus_di))

    htf_on = bool(cfg.get("htf_filter", True))
    htf_long_ok = (not htf_on) or (htf_trend in (None, "BULL"))
    htf_short_ok = (not htf_on) or (htf_trend in (None, "BEAR"))

    if rsi < cfg["long_th"] and above_vwap and long_funding_ok and adx_long_ok and htf_long_ok:
        return "LONG"
    if rsi > cfg["short_th"] and below_vwap and short_funding_ok and adx_short_ok and htf_short_ok:
        return "SHORT"
    return "WAIT"


def evaluate_scalp_setup(price: float, rsi: float, vwap: float, ema9: float, ema21: float, candle_conf: dict, cfg: dict, adx: float = None, plus_di: float = None, minus_di: float = None, htf_trend: str = None) -> dict:
    if None in (price, rsi, vwap, ema9, ema21) or price <= 0 or ema21 <= 0:
        return {"code": "WAIT", "label": "SYNCING...", "trend": "NEUTRAL"}

    pb_zone = float(cfg.get("pullback_pct", 0.15))
    ema_spread_pct = abs(ema9 - ema21) / ema21 * 100.0
    not_flat = ema_spread_pct >= 0.03

    bull_trend = (price > vwap) and (ema9 > ema21) and not_flat
    bear_trend = (price < vwap) and (ema9 < ema21) and not_flat

    dist_ema21_pct = abs(price - ema21) / price * 100.0
    dist_vwap_pct = abs(price - vwap) / price * 100.0
    near_zone = (dist_ema21_pct <= pb_zone) or (dist_vwap_pct <= pb_zone)

    adx_th = float(cfg.get("adx_th", 20.0))
    adx_on = bool(cfg.get("adx_filter", True))
    adx_bull_ok = (not adx_on) or (adx is None) or (adx >= adx_th and (plus_di is None or minus_di is None or plus_di >= minus_di))
    adx_bear_ok = (not adx_on) or (adx is None) or (adx >= adx_th and (plus_di is None or minus_di is None or minus_di >= plus_di))

    htf_on = bool(cfg.get("htf_filter", True))
    htf_bull_ok = (not htf_on) or (htf_trend in (None, "BULL"))
    htf_bear_ok = (not htf_on) or (htf_trend in (None, "BEAR"))

    entry_mode = str(cfg.get("entry_mode", "RELAXED")).upper()
    if entry_mode == "RELAXED":
        bull_ok = bull_trend and near_zone and (45.0 <= rsi <= 68.0) and adx_bull_ok and htf_bull_ok
        bear_ok = bear_trend and near_zone and (32.0 <= rsi <= 55.0) and adx_bear_ok and htf_bear_ok
        lbl_tag = "RELAXED PULLBACK"
    else:
        bull_ok = bull_trend and near_zone and (48.0 <= rsi <= 62.0) and bool(candle_conf.get("bull_confirmed")) and adx_bull_ok and htf_bull_ok
        bear_ok = bear_trend and near_zone and (38.0 <= rsi <= 52.0) and bool(candle_conf.get("bear_confirmed")) and adx_bear_ok and htf_bear_ok
        lbl_tag = "STRICT PULLBACK"

    if bull_ok:
        return {"code": "SCALP_LONG", "label": f"LONG • {lbl_tag}", "trend": "BULL"}
    if bear_ok:
        return {"code": "SCALP_SHORT", "label": f"SHORT • {lbl_tag}", "trend": "BEAR"}
    if bull_trend and near_zone:
        return {"code": "WATCH_LONG", "label": "WATCH LONG (WICK/RSI)", "trend": "BULL"}
    if bear_trend and near_zone:
        return {"code": "WATCH_SHORT", "label": "WATCH SHORT (WICK/RSI)", "trend": "BEAR"}
    if bull_trend:
        return {"code": "BULL_TREND", "label": "BULL TREND", "trend": "BULL"}
    if bear_trend:
        return {"code": "BEAR_TREND", "label": "BEAR TREND", "trend": "BEAR"}
    return {"code": "CHOP", "label": "VWAP CHOP", "trend": "CHOP"}


def _post_tg_single(tk: str, cid: str, html_text: str):
    url = f"https://api.telegram.org/bot{tk}/sendMessage"
    try:
        r = SESSION.post(
            url,
            data={"chat_id": cid, "text": html_text, "parse_mode": "HTML"},
            timeout=6,
        )
        data = r.json()
        if not r.ok or not data.get("ok"):
            err = data.get("description", f"HTTP {r.status_code}")
            print(f"[TG ERROR] ({cid}): {err}")
            return False, err
        return True, "OK"
    except Exception as exc:
        print(f"[TG ERROR] ({cid}): {exc}")
        return False, str(exc)


def send_telegram(html_text: str, token: str = None, chat_id: str = None):
    targets = []
    tk1 = (token or TG_BOT_TOKEN).strip()
    cid1 = (chat_id or TG_CHAT_ID).strip()
    if tk1 and cid1:
        targets.append((tk1, cid1))

    tk2 = TG_BOT_TOKEN_2.strip() or tk1
    cid2 = TG_CHAT_ID_2.strip()
    if tk2 and cid2 and (tk2, cid2) not in targets:
        targets.append((tk2, cid2))

    if not targets:
        return False, "Missing TG_BOT_TOKEN / TG_CHAT_ID in Environment"

    any_ok = False
    errors = []
    for tk, cid in targets:
        ok, err = _post_tg_single(tk, cid, html_text)
        if ok:
            any_ok = True
        else:
            errors.append(f"{cid}: {err}")

    if any_ok:
        return True, "OK"
    return False, " | ".join(errors)


def format_signal_msg(item: dict, side: str, price: float, rsi: float, vwap: float, vwap_diff: float, ema9: float, ema21: float, scalp_lbl: str, funding, source: str, cfg: dict, adx: float = None, plus_di: float = None, minus_di: float = None) -> str:
    is_long = "LONG" in side
    icon = "🟢" if is_long else "🔴"
    tp = price * 1.0628 if is_long else price * 0.9372
    avg = price * 0.9686 if is_long else price * 1.0314
    hard_sl = price * 0.98 if is_long else price * 1.02
    split_sl = price * 0.952 if is_long else price * 1.048

    vwap_pos = "ABOVE" if vwap_diff >= 0 else "BELOW"
    active_filters = []
    if cfg["vwap_filter"]:
        active_filters.append("VWAP")
    if cfg["funding_filter"]:
        active_filters.append("Funding")
    if cfg.get("adx_filter"):
        active_filters.append(f"ADX>={cfg.get('adx_th', 20):g}")
    adx_str = f"{adx:.1f} (+DI {plus_di:.1f} / -DI {minus_di:.1f})" if (adx is not None and plus_di is not None and minus_di is not None) else "N/A"
    filter_tag = f" [{'+'.join(active_filters)} ON]" if active_filters else ""

    return (
        f"{icon} <b>{side}: {item['pair']}</b> ({cfg['timeframe'].upper()}){filter_tag}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"⚡ <b>Setup:</b> {scalp_lbl} (±{cfg['pullback_pct']:.2f}%)\n"
        f"📊 <b>RSI (14):</b> {rsi:.2f}\n"
        f"💵 <b>Mark Price:</b> ${fmt_price(price)}\n"
        f"📈 <b>Daily VWAP:</b> ${fmt_price(vwap)} ({vwap_pos} {fmt_pct(vwap_diff)})\n"
        f"〰️ <b>9 / 21 EMA:</b> ${fmt_price(ema9)} / ${fmt_price(ema21)}\n"
        f"📐 <b>ADX (14):</b> {adx_str}\n"
        f"💰 <b>8h Funding:</b> {fmt_funding(funding)}\n"
        f"🎯 <b>Target (±6.28%):</b> ${fmt_price(tp)}\n"
        f"🔁 <b>Next Avg (±3.14%):</b> ${fmt_price(avg)}\n"
        f"🛑 <b>Hard SL (±2.0%):</b> ${fmt_price(hard_sl)} | <b>Split (±4.8%):</b> ${fmt_price(split_sl)}\n"
        f"📡 <b>Feed:</b> {source}\n"
        f"⏰ <b>Time:</b> {now_ist_str()}"
    )


# =============================================================================
# 7. 2-SECOND 24/7 BACKGROUND SCANNER THREAD
# =============================================================================
def seed_initial_snapshot(coins_list: list[dict] | None = None):
    active = coins_list if coins_list is not None else get_active_coins_snapshot()
    feed, prices = fetch_live_prices_batch(active)
    if not prices:
        return
    rows = []
    for item in active:
        ck = item["coin"]
        px = prices.get(ck)
        if px is None:
            continue
        rows.append({
            "sr": item["sr"],
            "coin": ck,
            "pair": item["pair"],
            "name": item["name"],
            "price": px,
            "prevClose": px,
            "changePct": 0.0,
            "vwap": px,
            "vwapDiffPct": 0.0,
            "ema9": px,
            "ema21": px,
            "emaTrend": "NEUTRAL",
            "scalpCode": "WAIT",
            "scalpLabel": "SYNCING...",
            "candleNote": "Syncing...",
            "funding": None,
            "rsi": None,
            "adx": None,
            "plusDi": None,
            "minusDi": None,
            "rsiRank": None,
            "signal": "LOAD",
            "source": feed or "Live",
        })
    if rows:
        with STATE_LOCK:
            SHARED_STATE["coins"] = rows
            SHARED_STATE["last_scan"] = now_ist_str()
            SHARED_STATE["active_feed"] = feed or "Live"


def sync_all_candle_histories(tf: str, coin_cache: dict, coins_list: list[dict]):
    active_symbols = {c["coin"] for c in coins_list}
    for ck in list(coin_cache.keys()):
        if ck not in active_symbols:
            del coin_cache[ck]

    funding_map = fetch_funding_map()

    def load_one(item):
        source, candles = fetch_candles_with_failover(item, tf)
        closed = candles[:-1]
        cur = candles[-1]
        closed_closes = [k["c"] for k in closed]
        prev_close = closed_closes[-1]
        base_gain, base_loss = compute_wilder_base(closed_closes, RSI_PERIOD)
        adx_base = compute_adx_base(closed, ADX_PERIOD)
        ema9_series = compute_ema_series(closed_closes, 9)
        ema21_series = compute_ema_series(closed_closes, 21)
        last_ema9 = ema9_series[-1] if ema9_series else prev_close
        last_ema21 = ema21_series[-1] if ema21_series else prev_close
        last_closed_candle = closed[-1] if closed else None
        prev_closed_candle = closed[-2] if len(closed) >= 2 else None
        candle_conf = evaluate_closed_candle_confirmation(last_closed_candle, prev_closed_candle, last_ema21)

        # Compute 1H Higher-Timeframe Trend (EMA 9 vs EMA 21 + Price vs EMA 21)
        htf_trend = "NEUTRAL"
        try:
            if tf == "1h":
                h_closes = closed_closes
            else:
                _, h_candles = fetch_candles_with_failover(item, "1h")
                h_closes = [k["c"] for k in h_candles[:-1]]
            if len(h_closes) >= 21:
                h_ema9 = compute_ema_series(h_closes, 9)[-1]
                h_ema21 = compute_ema_series(h_closes, 21)[-1]
                h_last = h_closes[-1]
                if h_ema9 > h_ema21 and h_last >= h_ema21:
                    htf_trend = "BULL"
                elif h_ema9 < h_ema21 and h_last <= h_ema21:
                    htf_trend = "BEAR"
        except Exception:
            htf_trend = "NEUTRAL"

        day_start = get_utc_day_start_ms(cur["t"])
        vwap_base_pv, vwap_base_vol = compute_vwap_base(closed, day_start)
        return item["coin"], {
            "htf_trend": htf_trend,
            "loaded": True,
            "source": source,
            "prev_close": prev_close,
            "base_gain": base_gain,
            "base_loss": base_loss,
            "adx_base": adx_base,
            "base_ema9": last_ema9,
            "base_ema21": last_ema21,
            "candle_conf": candle_conf,
            "vwap_day_start": day_start,
            "vwap_base_pv": vwap_base_pv,
            "vwap_base_vol": vwap_base_vol,
            "cur_high": cur["h"],
            "cur_low": cur["l"],
            "cur_vol": cur["v"],
            "last_price": cur["c"],
            "funding": funding_map.get(item["coin"]),
        }

    with ThreadPoolExecutor(max_workers=max(4, min(16, len(coins_list) or 3))) as pool:
        futures = [pool.submit(load_one, item) for item in coins_list]
        for fut in futures:
            try:
                ck, data = fut.result()
                coin_cache[ck] = data
            except Exception as exc:
                print(f"[{now_ist_str()}] [SYNC ERR] {exc}")


def scanner_worker():
    seed_initial_snapshot()

    last_sent = {}
    coin_cache = {}
    last_history_sync = 0.0
    last_demo_pos_sync = 0.0
    last_synced_tf = None
    last_candle_bucket = 0
    last_coin_set = tuple(c["coin"] for c in get_active_coins_snapshot())

    while True:
        cycle_start = time.time()
        with STATE_LOCK:
            cfg = dict(CONFIG)

        coins_list = get_active_coins_snapshot()
        cur_coin_set = tuple(c["coin"] for c in coins_list)
        coins_changed = cur_coin_set != last_coin_set
        last_coin_set = cur_coin_set

        tf = cfg["timeframe"]
        cooldown_sec = max(1, cfg["cooldown_min"]) * 60
        now_ms = int(time.time() * 1000)
        cur_bucket = now_ms // TF_MS[tf]

        missing_cache = any(c["coin"] not in coin_cache for c in coins_list)

        need_sync = (
            FORCE_HISTORY_SYNC.is_set()
            or coins_changed
            or missing_cache
            or (tf != last_synced_tf)
            or (cur_bucket > last_candle_bucket)
            or (time.time() - last_history_sync >= HISTORY_SYNC_SEC)
        )

        if need_sync:
            FORCE_HISTORY_SYNC.clear()
            sync_all_candle_histories(tf, coin_cache, coins_list)
            last_history_sync = time.time()
            last_synced_tf = tf
            last_candle_bucket = cur_bucket

        batch_feed, live_prices = fetch_live_prices_batch(coins_list)

        scanned_rows = []
        for item in coins_list:
            ck = item["coin"]
            c = coin_cache.get(ck)
            if not c or not c.get("loaded"):
                scanned_rows.append({
                    "sr": item["sr"],
                    "coin": ck,
                    "pair": item["pair"],
                    "name": item["name"],
                    "price": live_prices.get(ck),
                    "prevClose": None,
                    "changePct": 0.0,
                    "vwap": None,
                    "vwapDiffPct": 0.0,
                    "ema9": None,
                    "ema21": None,
                    "emaTrend": "NEUTRAL",
                    "scalpCode": "WAIT",
                    "scalpLabel": "SYNCING...",
                    "candleNote": "Syncing...",
                    "funding": None,
                    "rsi": None,
                    "adx": None,
                    "plusDi": None,
                    "minusDi": None,
                    "signal": "LOAD",
                    "source": batch_feed or "Syncing",
                })
                continue

            price = live_prices.get(ck, c.get("last_price"))
            if price is None:
                continue
            c["last_price"] = price

            prev_close = c["prev_close"]
            change_pct = ((price - prev_close) / prev_close) * 100.0 if prev_close else 0.0
            rsi = compute_live_rsi(c["base_gain"], c["base_loss"], prev_close, price, RSI_PERIOD)
            vwap, vwap_diff = compute_live_vwap(c, price)
            adx, plus_di, minus_di = compute_live_adx(c.get("adx_base"), c.get("cur_high"), c.get("cur_low"), price, ADX_PERIOD)
            ema9 = compute_live_ema(c.get("base_ema9"), price, 9)
            ema21 = compute_live_ema(c.get("base_ema21"), price, 21)
            candle_conf = c.get("candle_conf") or {}
            funding = c.get("funding")

            htf_trend = c.get("htf_trend")
            sig = evaluate_signal(price, rsi, vwap, funding, cfg, adx=adx, plus_di=plus_di, minus_di=minus_di, htf_trend=htf_trend)
            scalp = evaluate_scalp_setup(price, rsi, vwap, ema9, ema21, candle_conf, cfg, adx=adx, plus_di=plus_di, minus_di=minus_di, htf_trend=htf_trend)
            feed_name = batch_feed or c.get("source", "Live")

            scanned_rows.append({
                "sr": item["sr"],
                "coin": ck,
                "pair": item["pair"],
                "name": item["name"],
                "price": price,
                "prevClose": prev_close,
                "changePct": change_pct,
                "vwap": vwap,
                "vwapDiffPct": vwap_diff,
                "ema9": ema9,
                "ema21": ema21,
                "emaTrend": scalp["trend"],
                "scalpCode": scalp["code"],
                "scalpLabel": scalp["label"],
                "candleNote": candle_conf.get("note", ""),
                "htfTrend": htf_trend or "NEUTRAL",
                "funding": funding,
                "rsi": rsi,
                "adx": adx,
                "plusDi": plus_di,
                "minusDi": minus_di,
                "signal": sig,
                "source": feed_name,
            })

            alert_side = None
            if sig in ("LONG", "SHORT"):
                alert_side = f"{sig} SIGNAL"
            elif cfg.get("scalp_alerts") and scalp["code"] in ("SCALP_LONG", "SCALP_SHORT"):
                alert_side = "SCALP LONG" if scalp["code"] == "SCALP_LONG" else "SCALP SHORT"

            if alert_side:
                key = (ck, alert_side, tf)
                now_ts = time.time()
                if now_ts - last_sent.get(key, 0) >= cooldown_sec:
                    msg = format_signal_msg(
                        item, alert_side, price, rsi, vwap, vwap_diff,
                        ema9, ema21, scalp["label"], funding, feed_name, cfg,
                        adx=adx, plus_di=plus_di, minus_di=minus_di
                    )
                    ok, _ = send_telegram(msg)
                    if ok:
                        last_sent[key] = now_ts
                        with STATE_LOCK:
                            SHARED_STATE["alerts_sent"] += 1
                            SHARED_STATE["alert_history"].insert(0, {
                                "time": now_ist_full(),
                                "pair": item["pair"],
                                "side": alert_side,
                                "tf": tf.upper(),
                                "price": price,
                                "rsi": rsi,
                                "vwap": vwap,
                                "ema9": ema9,
                                "ema21": ema21,
                                "funding": funding,
                            })
                            SHARED_STATE["alert_history"] = SHARED_STATE["alert_history"][:30]
                        print(f"[{now_ist_str()}] >>> 2s ALERT SENT: {alert_side} {item['pair']} (RSI {rsi:.2f})")

        valid_sorted = sorted([r for r in scanned_rows if r["rsi"] is not None], key=lambda x: x["rsi"])
        rank_map = {r["coin"]: idx + 1 for idx, r in enumerate(valid_sorted)}
        for r in scanned_rows:
            r["rsiRank"] = rank_map.get(r["coin"])

        if scanned_rows:
            with STATE_LOCK:
                SHARED_STATE["coins"] = scanned_rows
                SHARED_STATE["scans_completed"] += 1
                SHARED_STATE["last_scan"] = now_ist_str()
                SHARED_STATE["active_feed"] = batch_feed or "Render 2s Live"
            # Sync Binance Demo positions every 12s (detects manual/native TP-SL closes on Binance)
            if time.time() - last_demo_pos_sync >= 12.0:
                last_demo_pos_sync = time.time()
                demo_sync_positions()
            # Run Trade Dojo AI Auto-Simulation Engine on live prices & signals
            process_sim_tick(scanned_rows)

        sys.stdout.flush()
        elapsed = time.time() - cycle_start
        wait_sec = max(0.2, POLL_INTERVAL_SEC - elapsed)
        RESCAN_EVENT.wait(timeout=wait_sec)
        RESCAN_EVENT.clear()


# =============================================================================
# 8. EMBEDDED HTML DASHBOARD (SCREENER + TRADE DOJO AI AUTO-SIMULATOR)
# =============================================================================
DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Strict 15m Terminal + Trade Dojo AI Simulator — J.A.R.V.I.S.</title>
  <style>
    :root {
      --bg-main: #020712; --border: rgba(56, 189, 248, 0.24); --border-light: rgba(103, 232, 249, 0.38);
      --text-main: #f8fafc; --text-muted: #cbd5e1; --text-dim: #94a3b8;
      --green: #10b981; --green-bg: rgba(16, 185, 129, 0.16); --green-border: rgba(16, 185, 129, 0.45);
      --red: #f43f5e; --red-bg: rgba(244, 63, 94, 0.16); --red-border: rgba(244, 63, 94, 0.45);
      --amber: #f59e0b; --amber-bg: rgba(245, 158, 11, 0.16); --amber-border: rgba(245, 158, 11, 0.42);
      --cyan: #06b6d4; --cyan-light: #67e8f9; --cyan-bg: rgba(6, 182, 212, 0.16); --cyan-border: rgba(6, 182, 212, 0.42);
      --purple-light: #d8b4fe; --purple-bg: rgba(168, 85, 247, 0.16); --purple-border: rgba(168, 85, 247, 0.42);
      --radius: 10px;
      --font-sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, Helvetica, Arial, sans-serif;
      --font-mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", "Courier New", monospace;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    html, body {
      background-color: transparent;
      color: var(--text-main); font-family: var(--font-sans); font-size: 14px; line-height: 1.45; min-height: 100vh;
    }
    #waveBgCanvas {
      position: fixed; inset: 0; width: 100vw; height: 100vh; z-index: 0; pointer-events: none;
    }
    .header, .main, .toast-wrap { position: relative; z-index: 2; background: transparent; }
    .mono { font-family: var(--font-mono); font-variant-numeric: tabular-nums; text-shadow: 0 1px 6px rgba(0, 0, 0, 0.85); }
    .text-green { color: var(--green); } .text-red { color: var(--red); } .text-amber { color: var(--amber); }
    .text-cyan { color: var(--cyan-light); } .text-purple { color: var(--purple-light); } .text-muted { color: var(--text-muted); } .text-dim { color: var(--text-dim); }
    .text-right { text-align: right; } .text-center { text-align: center; }
    @keyframes pulseDot { 0%, 100% { opacity: 1; } 50% { opacity: 0.4; } }
    .pulse-dot { animation: pulseDot 1.4s infinite ease-in-out; }
    .header { position: sticky; top: 0; z-index: 40; background: rgba(4, 12, 24, 0.42); border-bottom: 1px solid var(--border); backdrop-filter: blur(6px); }
    .card, .kpi-card, .control-group, .live-bar { background: rgba(6, 15, 30, 0.22); border-color: var(--border); }
    .container { max-width: 1780px; margin: 0 auto; padding: 0 16px; }
    .header-inner { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; padding: 12px 0; }
    .brand { display: flex; align-items: center; gap: 10px; }
    .brand-icon { width: 38px; height: 38px; border-radius: 10px; display: flex; align-items: center; justify-content: center; background: rgba(6, 182, 212, 0.18); border: 1px solid #67e8f9; font-weight: 800; color: #67e8f9; }
    .brand-title { font-size: 16px; font-weight: 700; display: flex; align-items: center; flex-wrap: wrap; gap: 6px; text-shadow: 0 1px 8px rgba(0, 0, 0, 0.9); }
    .brand-sub { font-size: 11px; color: var(--text-muted); margin-top: 1px; text-shadow: 0 1px 6px rgba(0, 0, 0, 0.9); }
    .pill { display: inline-flex; align-items: center; gap: 6px; padding: 2px 8px; border-radius: 6px; font-size: 11px; font-weight: 700; border: 1px solid var(--border); }
    .pill-tf { background: rgba(6, 182, 212, 0.14); color: var(--cyan-light); border-color: var(--cyan-border); }
    .pill-cloud { background: rgba(16, 185, 129, 0.14); color: #6ee7b7; border-color: var(--green-border); font-size: 10px; }
    .pill-dojo { background: rgba(168, 85, 247, 0.18); color: var(--purple-light); border-color: var(--purple-border); font-size: 10px; }
    .live-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; border: 1px solid var(--border); border-radius: 999px; padding: 5px 12px; font-size: 12px; }
    .status-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--green); }
    .live-sep { color: var(--border-light); }
    .controls-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 10px 0; border-top: 1px solid rgba(56, 189, 248, 0.16); }
    .control-group { display: inline-flex; align-items: center; gap: 6px; border: 1px solid var(--border); border-radius: 8px; padding: 4px 8px; font-size: 12px; }
    input[type="number"], select.sim-select {
      background: rgba(4, 12, 24, 0.52); color: var(--text-main); border: 1px solid var(--border-light);
      border-radius: 6px; padding: 3px 6px; font-weight: 700; font-size: 12px; outline: none;
    }
    input[type="number"] { width: 62px; text-align: center; }
    .coin-search-wrap { position: relative; display: inline-flex; align-items: center; gap: 6px; }
    .coin-search-input {
      background: rgba(4, 12, 24, 0.55); color: var(--text-main); border: 1px solid var(--cyan-border);
      border-radius: 6px; padding: 4px 8px; width: 175px; font-size: 12px; font-weight: 600; outline: none;
    }
    .coin-search-input::placeholder { color: var(--text-dim); font-weight: 400; }
    .coin-suggestions {
      display: none; position: absolute; top: calc(100% + 6px); left: 0; min-width: 245px; max-height: 240px;
      overflow-y: auto; z-index: 80; background: rgba(4, 14, 28, 0.96); border: 1px solid var(--border-light);
      border-radius: 8px; box-shadow: 0 12px 28px rgba(0, 0, 0, 0.75); backdrop-filter: blur(8px);
    }
    .coin-suggestions.open { display: block; }
    .coin-sugg-item { display: flex; align-items: center; justify-content: space-between; padding: 7px 10px; font-size: 12px; cursor: pointer; border-bottom: 1px solid rgba(56, 189, 248, 0.12); }
    .coin-sugg-item:hover { background: rgba(6, 182, 212, 0.18); }
    .btn { display: inline-flex; align-items: center; justify-content: center; gap: 6px; padding: 6px 12px; border-radius: 8px; font-size: 12px; font-weight: 600; cursor: pointer; border: 1px solid var(--border-light); background: rgba(6, 15, 30, 0.3); color: var(--text-main); text-decoration: none; transition: 0.15s; }
    .btn:hover { filter: brightness(1.15); }
    .btn-add-coin { padding: 4px 10px; font-size: 11px; background: rgba(6, 182, 212, 0.2); color: var(--cyan-light); border-color: var(--cyan-border); border-radius: 6px; }
    .btn-del-coin { padding: 2px 6px; font-size: 11px; margin-left: 6px; background: rgba(244, 63, 94, 0.14); color: #fda4af; border-color: rgba(244, 63, 94, 0.35); border-radius: 5px; }
    .btn-tf { padding: 5px 10px; border: 1px solid transparent; background: transparent; color: var(--text-muted); border-radius: 6px; }
    .btn-tf.active { background: rgba(16, 185, 129, 0.18); color: #34d399; border-color: var(--green-border); }
    .btn-vwap.active { background: rgba(245, 158, 11, 0.16); color: #fcd34d; border-color: var(--amber-border); }
    .btn-funding.active { background: rgba(168, 85, 247, 0.16); color: var(--purple-light); border-color: var(--purple-border); }
    .btn-scalp.active { background: rgba(16, 185, 129, 0.16); color: #6ee7b7; border-color: var(--green-border); }
    .btn-voice.active { background: rgba(6, 182, 212, 0.16); color: var(--cyan-light); border-color: var(--cyan-border); }
    .btn-wave { background: rgba(56, 189, 248, 0.14); color: #bae6fd; border-color: rgba(125, 211, 252, 0.45); }
    .btn-light { background: rgba(250, 204, 21, 0.14); color: #fef08a; border-color: rgba(253, 224, 71, 0.45); }
    .btn-tg.active { background: rgba(6, 182, 212, 0.16); color: var(--cyan-light); border-color: var(--cyan-border); }
    .btn-long { padding: 4px 8px; font-size: 11px; background: rgba(16, 185, 129, 0.18); color: #34d399; border-color: var(--green-border); border-radius: 6px; }
    .btn-short { padding: 4px 8px; font-size: 11px; background: rgba(244, 63, 94, 0.18); color: #fb7185; border-color: var(--red-border); border-radius: 6px; }
    .btn-sim-on { background: rgba(16, 185, 129, 0.22); color: #6ee7b7; border-color: var(--green-border); }
    .btn-sim-off { background: rgba(244, 63, 94, 0.18); color: #fda4af; border-color: var(--red-border); }
    .btn-danger { background: rgba(244, 63, 94, 0.16); color: #fda4af; border-color: var(--red-border); }
    .btn-tab { padding: 7px 14px; border-radius: 8px; font-size: 12px; font-weight: 700; cursor: pointer; border: 1px solid var(--border); background: rgba(4, 12, 24, 0.35); color: var(--text-muted); }
    .btn-tab.active { background: rgba(168, 85, 247, 0.22); color: var(--purple-light); border-color: var(--purple-border); }
    .main { padding: 16px 0 42px; }
    .kpi-grid { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 12px; margin-bottom: 16px; }
    .sim-kpi-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin-bottom: 14px; }
    @media (max-width: 1320px) { .kpi-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); } .sim-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
    @media (max-width: 680px) { .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } .sim-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
    .kpi-card { border: 1px solid var(--border); border-radius: var(--radius); padding: 13px 14px; display: flex; flex-direction: column; justify-content: space-between; }
    .kpi-top { display: flex; align-items: center; justify-content: space-between; font-size: 11px; font-weight: 600; text-transform: uppercase; color: var(--text-muted); text-shadow: 0 1px 6px rgba(0, 0, 0, 0.85); }
    .kpi-val { font-size: 20px; font-weight: 700; margin-top: 6px; display: flex; align-items: baseline; justify-content: space-between; }
    .kpi-sub { font-size: 11px; color: var(--text-muted); margin-top: 4px; text-shadow: 0 1px 6px rgba(0, 0, 0, 0.85); }
    .card { border: 1px solid var(--border); border-radius: var(--radius); overflow: hidden; margin-bottom: 18px; }
    .sim-section {
      margin-top: 22px; border: 1px solid var(--purple-border); border-radius: 12px;
      padding: 16px; background: rgba(8, 12, 28, 0.36); backdrop-filter: blur(4px);
    }
    .sim-header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 14px; }
    .sim-title { font-size: 16px; font-weight: 800; display: flex; align-items: center; gap: 8px; color: var(--purple-light); text-shadow: 0 1px 8px rgba(0,0,0,0.9); }
    .sim-controls { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 14px; padding: 10px; border-radius: 10px; border: 1px solid rgba(168, 85, 247, 0.25); background: rgba(4, 10, 24, 0.35); }
    .sim-tabs { display: flex; align-items: center; gap: 8px; margin-bottom: 10px; }
    .table-wrap { overflow-x: auto; width: 100%; background: transparent; }
    table { width: 100%; border-collapse: collapse; white-space: nowrap; font-size: 13px; background: transparent; }
    thead, thead tr, thead th {
      background: transparent !important; border-bottom: 1px solid rgba(103, 232, 249, 0.28);
      color: #a5f3fc; text-shadow: 0 1px 8px rgba(0, 0, 0, 0.95);
    }
    thead th { padding: 11px 12px; font-size: 11px; font-weight: 700; text-transform: uppercase; }
    tbody, tbody tr, tbody td { background: transparent !important; }
    tbody tr { border-bottom: 1px solid rgba(103, 232, 249, 0.14); }
    tbody td { padding: 10px 12px; vertical-align: middle; text-shadow: 0 1px 7px rgba(0, 0, 0, 0.9); }
    .badge { display: inline-block; padding: 3px 8px; border-radius: 6px; font-size: 11px; font-weight: 700; border: 1px solid transparent; }
    .badge-long { background: rgba(16, 185, 129, 0.16); color: #34d399; border-color: var(--green-border); }
    .badge-short { background: rgba(244, 63, 94, 0.16); color: #fb7185; border-color: var(--red-border); }
    .badge-wait { background: rgba(245, 158, 11, 0.16); color: #fcd34d; border-color: var(--amber-border); }
    .badge-cyan { background: rgba(6, 182, 212, 0.16); color: var(--cyan-light); border-color: var(--cyan-border); }
    .badge-purple { background: rgba(168, 85, 247, 0.18); color: var(--purple-light); border-color: var(--purple-border); }
    .badge-neutral { background: rgba(15, 23, 42, 0.25); color: #e2e8f0; border-color: rgba(148, 163, 184, 0.35); }
    .toast-wrap { position: fixed; bottom: 16px; right: 16px; z-index: 60; display: flex; flex-direction: column; gap: 8px; }
    .toast { padding: 10px 14px; border-radius: 10px; font-size: 12px; font-weight: 600; background: rgba(6, 15, 30, 0.88); border: 1px solid var(--border-light); color: var(--text-main); }
    .modal-backdrop {
      display: none; position: fixed; inset: 0; z-index: 90; background: rgba(2, 7, 18, 0.78);
      backdrop-filter: blur(6px); align-items: center; justify-content: center; padding: 16px;
    }
    .modal-backdrop.open { display: flex; }
    .modal-card {
      width: 100%; max-width: 460px; background: rgba(6, 16, 34, 0.96); border: 1px solid var(--purple-border);
      border-radius: 14px; padding: 18px; box-shadow: 0 20px 50px rgba(0, 0, 0, 0.85);
    }
    .modal-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 12px; }
    .modal-title { font-size: 15px; font-weight: 800; color: var(--purple-light); }
    .modal-meta { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; padding: 8px 10px; border-radius: 8px; background: rgba(4, 12, 24, 0.65); border: 1px solid var(--border); margin-bottom: 14px; font-size: 12px; }
    .modal-field { margin-bottom: 12px; }
    .modal-field label { display: flex; justify-content: space-between; font-size: 12px; font-weight: 700; margin-bottom: 5px; }
    .modal-input {
      width: 100% !important; text-align: left !important; padding: 8px 10px !important; font-size: 14px !important;
      background: rgba(4, 12, 24, 0.75); color: var(--text-main); border: 1px solid var(--border-light); border-radius: 8px;
    }
    .preset-row { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
    .btn-preset { padding: 3px 8px; font-size: 11px; border-radius: 6px; background: rgba(15, 23, 42, 0.65); border: 1px solid var(--border); color: var(--text-muted); cursor: pointer; }
    .btn-preset:hover { border-color: var(--cyan-light); color: var(--cyan-light); }
    .modal-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 16px; }
    .btn-tpsl { padding: 4px 8px; font-size: 11px; background: rgba(168, 85, 247, 0.18); color: var(--purple-light); border-color: var(--purple-border); border-radius: 6px; }
    .manual-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
  </style>
</head>
<body>
  <canvas id="waveBgCanvas"></canvas>
  <header class="header">
    <div class="container">
      <div class="header-inner">
        <div class="brand">
          <div class="brand-icon mono">J.A</div>
          <div>
            <div class="brand-title">
              <span>Strict 15m VWAP + 9/21 EMA + 14-RSI + 14-ADX Terminal</span>
              <span id="headerTfBadge" class="pill pill-tf mono">15M</span>
              <span id="headerCoinCountBadge" class="pill pill-cloud mono">3 COINS • CUSTOM SEARCH</span>
              <span id="headerDojoBadge" class="pill pill-dojo mono">🤖 TRADE DOJO SIM: ON</span>
            </div>
            <div class="brand-sub">Session VWAP (UTC) + 9/21 EMA + Wilder's 14-RSI + 24/7 AI Auto-Trading Simulator & Live PnL</div>
          </div>
        </div>
        <div class="live-bar">
          <span class="status-dot pulse-dot"></span>
          <strong id="liveFeedName" class="mono">CONNECTING...</strong>
          <span class="live-sep">|</span>
          <span class="text-muted">Scans: <strong id="liveScanCount" class="mono text-cyan">0</strong></span>
          <span class="live-sep">|</span>
          <span id="liveTimestamp" class="mono text-muted">--:--:-- IST</span>
        </div>
      </div>
      <div class="controls-bar">
        <div class="control-group" style="padding: 2px;">
          <button type="button" data-tf="5m" class="btn btn-tf">5m</button>
          <button type="button" data-tf="15m" class="btn btn-tf active">15m</button>
          <button type="button" data-tf="1h" class="btn btn-tf">1h</button>
        </div>
        <div class="control-group">
          <div class="coin-search-wrap">
            <input id="coinSearchInput" type="text" class="coin-search-input mono" placeholder="Search or type coin (e.g. XRP)..." autocomplete="off" />
            <button id="addCoinBtn" type="button" class="btn btn-add-coin mono">+ Add</button>
            <div id="coinSuggestions" class="coin-suggestions"></div>
          </div>
        </div>
        <div class="control-group"><label for="longThInput" class="text-green">Long RSI &lt;</label><input id="longThInput" type="number" min="10" max="55" value="30" class="mono text-green" /></div>
        <div class="control-group"><label for="shortThInput" class="text-red">Short RSI &gt;</label><input id="shortThInput" type="number" min="45" max="90" value="70" class="mono text-red" /></div>
        <div class="control-group"><label for="pullbackInput" class="text-cyan">Pullback ±%</label><input id="pullbackInput" type="number" step="0.05" min="0.05" max="2.0" value="0.15" class="mono text-cyan" /></div>
        <div class="control-group"><label for="adxThInput" class="text-amber">ADX &gt;=</label><input id="adxThInput" type="number" step="1" min="5" max="60" value="20" class="mono text-amber" /></div>
        <button id="adxFilterToggleBtn" type="button" class="btn btn-vwap active"><span id="adxFilterLabel">📐 ADX Filter: ON</span></button>
        <button id="vwapFilterToggleBtn" type="button" class="btn btn-vwap active"><span id="vwapFilterLabel">⚡ VWAP Filter: ON</span></button>
        <button id="fundingFilterToggleBtn" type="button" class="btn btn-funding active"><span id="fundingFilterLabel">💰 Funding Filter: ON</span></button>
        <button id="htfFilterToggleBtn" type="button" class="btn btn-funding active"><span id="htfFilterLabel">🧭 1H Trend: ON</span></button>
        <button id="entryModeToggleBtn" type="button" class="btn btn-sim-on" title="RELAXED: No wick wait (RSI 45-68 L / 32-55 S) | STRICT: Closed wick required"><span id="entryModeLabel">⚡ Entry: RELAXED</span></button>
        <button id="scalpAlertToggleBtn" type="button" class="btn btn-scalp active"><span id="scalpAlertLabel">🎯 Strict TG: ON</span></button>
        <button id="waveDensityBtn" type="button" class="btn btn-wave"><span id="waveDensityLabel">🌊 Density: HIGH</span></button>
        <button id="ribbonLightBtn" type="button" class="btn btn-light"><span id="ribbonLightLabel">💡 Ribbon Light: HIGH</span></button>
        <button id="voiceToggleBtn" type="button" class="btn btn-voice active"><span id="voiceLabel">🔊 AI Voice: ON</span></button>
        <button id="tgTestBtn" type="button" class="btn btn-tg active"><span>✈️ Test TG</span></button>
      </div>
    </div>
  </header>

  <main class="main container">
    <!-- SCREENER KPI ROW -->
    <section class="kpi-grid">
      <div class="kpi-card"><div class="kpi-top"><span>Live Sync</span><span id="kpiTfTag" class="mono text-cyan">15m</span></div><div id="kpiSyncTime" class="kpi-val mono" style="font-size: 16px;">--:--:-- IST</div><div id="kpiFeedDetail" class="kpi-sub">Loading...</div></div>
      <div class="kpi-card"><div class="kpi-top"><span>Strict Pullbacks</span><span id="kpiPbTag" class="text-cyan mono">±0.15%</span></div><div class="kpi-val mono"><span id="kpiScalpCount" class="text-cyan">0</span><span id="kpiScalpTotal" class="text-dim" style="font-size: 12px;">/ 3</span></div><div id="kpiScalpSub" class="kpi-sub">RSI 48–62 L / 38–52 S + Wick</div></div>
      <div class="kpi-card"><div class="kpi-top"><span>RSI Long Signals</span><span class="text-green">LIVE</span></div><div class="kpi-val mono"><span id="kpiLongCount" class="text-green">0</span><span id="kpiLongTotal" class="text-dim" style="font-size: 12px;">/ 3</span></div><div class="kpi-sub">Oversold + VWAP + Funding + ADX</div></div>
      <div class="kpi-card"><div class="kpi-top"><span>RSI Short Signals</span><span class="text-red">LIVE</span></div><div class="kpi-val mono"><span id="kpiShortCount" class="text-red">0</span><span id="kpiShortTotal" class="text-dim" style="font-size: 12px;">/ 3</span></div><div class="kpi-sub">Overbought + VWAP + Funding + ADX</div></div>
      <div class="kpi-card"><div class="kpi-top"><span>Most Oversold</span><span class="text-green mono">Lowest RSI</span></div><div class="kpi-val"><span id="kpiOversoldCoin" style="font-size: 16px;">--</span><span id="kpiOversoldRsi" class="mono text-green">--</span></div><div id="kpiOversoldPrice" class="kpi-sub mono">Mark: --</div></div>
      <div class="kpi-card"><div class="kpi-top"><span>Most Overbought</span><span class="text-red mono">Highest RSI</span></div><div class="kpi-val"><span id="kpiOverboughtCoin" style="font-size: 16px;">--</span><span id="kpiOverboughtRsi" class="mono text-red">--</span></div><div id="kpiOverboughtPrice" class="kpi-sub mono">Mark: --</div></div>
    </section>

    <!-- LIVE SCREENER TABLE -->
    <div class="card">
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Rank</th><th>Pair</th><th class="text-right">Mark Price</th><th class="text-right">Session VWAP (UTC)</th>
              <th class="text-right">9 / 21 EMA</th><th class="text-right">14-RSI</th><th class="text-right">14-ADX (+DI/-DI)</th><th class="text-center">Strict Scalp Setup</th>
              <th class="text-center">Candle Check</th><th class="text-center">RSI Signal</th><th class="text-right">Target ±6.28%</th>
              <th class="text-right">Hard SL ±2.0%</th><th class="text-center">Sim Trade (Manual)</th>
            </tr>
          </thead>
          <tbody id="screenerTbody">
            <tr><td colspan="13" style="padding:28px;text-align:center;">Connecting to live feed...</td></tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- =================================================================== -->
    <!-- TRADE DOJO AI AUTO-TRADING SIMULATOR SECTION                        -->
    <!-- =================================================================== -->
    <section class="sim-section">
      <div class="sim-header">
        <div class="sim-title">
          <span>🥋 TRADE DOJO — AI AUTO-TRADING SIMULATOR &amp; LIVE PNL ENGINE</span>
          <span id="simStatusPill" class="pill pill-cloud mono">AI AUTO: ACTIVE</span>
          <span id="simReadinessPill" class="pill badge-wait mono">⏳ TESTING (0/10 TRADES)</span>
          <span id="simDailyGuardPill" class="pill pill-cloud mono">🛡️ DAILY GUARD: OK</span>
          <span id="simExecModePill" class="pill pill-tf mono">💻 MODE: LOCAL SIM</span>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <button id="simResumeDailyBtn" type="button" class="btn btn-vwap active" style="display:none;">▶ Resume AI Today</button>
          <button id="simModeSwitchBtn" type="button" class="btn btn-wave">🔄 Switch to Binance Demo</button>
          <button id="simDemoKeyBtn" type="button" class="btn btn-light">🔑 Demo API</button>
          <button id="simManualOrderBtn" type="button" class="btn btn-sim-on">🎯 Manual Order (SL/TP)</button>
          <button id="simCloseAllBtn" type="button" class="btn btn-danger">✖ Close All Positions</button>
          <a href="/api/sim/export-csv" class="btn btn-wave" download="trade_dojo_history.csv">📥 Export CSV</a>
          <button id="simResetBtn" type="button" class="btn">🔄 Reset Wallet</button>
        </div>
      </div>

      <!-- SIMULATOR KPI CARDS (8 METRICS: INCL. PROFIT FACTOR & MAX DRAWDOWN) -->
      <div class="sim-kpi-grid">
        <div class="kpi-card">
          <div class="kpi-top"><span>Available Balance</span><span class="text-cyan mono">FREE</span></div>
          <div id="simAvailBal" class="kpi-val mono">$1,000.00</div>
          <div id="simLockedMargin" class="kpi-sub mono">In Margin: $0.00</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top"><span>Total Equity</span><span id="simTotalRoi" class="mono text-green">+0.00%</span></div>
          <div id="simEquity" class="kpi-val mono text-cyan">$1,000.00</div>
          <div id="simInitBalSub" class="kpi-sub mono">Start: $1,000.00</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top"><span>Unrealized PnL</span><span class="text-purple mono">LIVE</span></div>
          <div id="simUnrealizedPnl" class="kpi-val mono">$0.00</div>
          <div class="kpi-sub">Open positions mark-to-market</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top"><span>Realized PnL</span><span class="text-amber mono">NET</span></div>
          <div id="simRealizedPnl" class="kpi-val mono">$0.00</div>
          <div id="simFeesSub" class="kpi-sub mono">Total Fees: $0.00</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top"><span>Win Rate</span><span class="text-green mono">STATS</span></div>
          <div id="simWinRate" class="kpi-val mono text-green">0.0%</div>
          <div id="simWinLossSub" class="kpi-sub mono">0W / 0L (0 Trades)</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top"><span>Profit Factor</span><span id="simPfBadge" class="text-amber mono">TARGET &ge;1.3</span></div>
          <div id="simProfitFactor" class="kpi-val mono text-cyan">0.00</div>
          <div id="simGpGlSub" class="kpi-sub mono">GP: $0.00 / GL: $0.00</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top"><span>Max Drawdown</span><span id="simDdBadge" class="text-green mono">SAFE &le;15%</span></div>
          <div id="simMaxDd" class="kpi-val mono text-green">0.00%</div>
          <div id="simCurDdSub" class="kpi-sub mono">Current DD: 0.00%</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top"><span>Open Positions</span><span class="text-cyan mono">ACTIVE</span></div>
          <div class="kpi-val mono"><span id="simOpenCount" class="text-purple">0</span><span id="simMaxPosSub" class="text-dim" style="font-size:12px;">/ 3</span></div>
          <div id="simActiveLevSub" class="kpi-sub mono">Margin: $100 • 5x</div>
        </div>
      </div>

      <!-- SIMULATOR USER CONTROLS (MARGIN, LEVERAGE, TP/SL, AI MODE) -->
      <div class="sim-controls">
        <button id="simAiToggleBtn" type="button" class="btn btn-sim-on"><span id="simAiToggleLabel">🤖 AI Auto-Trade: ON</span></button>
        <div class="control-group"><label for="simMarginInput" class="text-cyan">Margin ($)</label><input id="simMarginInput" type="number" min="5" max="100000" step="5" value="100" class="mono text-cyan" /></div>
        <div class="control-group"><label for="simLevInput" class="text-amber">Leverage (x)</label><input id="simLevInput" type="number" min="1" max="100" step="1" value="5" class="mono text-amber" /></div>
        <div class="control-group"><label for="simTpInput" class="text-green">TP (%)</label><input id="simTpInput" type="number" min="0.2" max="50" step="0.1" value="2.0" class="mono text-green" /></div>
        <div class="control-group"><label for="simSlInput" class="text-red">SL (%)</label><input id="simSlInput" type="number" min="0.2" max="50" step="0.1" value="1.0" class="mono text-red" /></div>
        <button id="simTslToggleBtn" type="button" class="btn btn-sim-on" title="Auto Trailing Stop Loss"><span id="simTslToggleLabel">📈 TSL: ON</span></button>
        <div class="control-group" title="Profit % required before Trailing SL activates"><label for="simTslActInput" class="text-cyan">TSL Act%</label><input id="simTslActInput" type="number" min="0" max="50" step="0.1" value="1.0" class="mono text-cyan" style="width:52px;" /></div>
        <div class="control-group" title="Trailing distance % behind peak price"><label for="simTslTrailInput" class="text-amber">Trail%</label><input id="simTslTrailInput" type="number" min="0.1" max="25" step="0.1" value="0.8" class="mono text-amber" style="width:52px;" /></div>
        <button id="simPartialToggleBtn" type="button" class="btn btn-sim-on" title="Book 50% profit & move SL to Breakeven"><span id="simPartialToggleLabel">✂️ Partial 50%: ON</span></button>
        <div class="control-group" title="Profit % to trigger 50% Partial Booking + Breakeven SL"><label for="simPartialPctInput" class="text-green">Part%</label><input id="simPartialPctInput" type="number" min="0.2" max="50" step="0.1" value="1.0" class="mono text-green" style="width:50px;" /></div>
        <div class="control-group"><label for="simMaxPosInput" class="text-purple">Max Pos</label><input id="simMaxPosInput" type="number" min="1" max="15" step="1" value="3" class="mono text-purple" style="width:48px;" /></div>
        <div class="control-group" title="Max open positions in same direction (0 = unlimited)"><label for="simMaxSameDirInput" class="text-cyan">Max/Side</label><input id="simMaxSameDirInput" type="number" min="0" max="15" step="1" value="2" class="mono text-cyan" style="width:48px;" /></div>
        <div class="control-group" title="Auto-pause AI for the day if daily loss hits this % of Start Balance (0 = OFF)"><label for="simMaxDailyLossInput" class="text-red">Daily Loss %</label><input id="simMaxDailyLossInput" type="number" min="0" max="100" step="0.5" value="5.0" class="mono text-red" style="width:54px;" /></div>
        <div class="control-group"><label for="simInitBalInput" class="text-muted">Start Bal ($)</label><input id="simInitBalInput" type="number" min="100" max="1000000" step="100" value="1000" class="mono" style="width:78px;" /></div>
        <div class="control-group">
          <label for="simTriggerSelect" class="text-cyan">AI Trigger</label>
          <select id="simTriggerSelect" class="sim-select mono">
            <option value="ALL">ALL (RSI + Scalp)</option>
            <option value="SCALP_ONLY">Strict Scalp Only</option>
            <option value="RSI_ONLY">RSI Signals Only</option>
          </select>
        </div>
        <button id="simOnePosCoinBtn" type="button" class="btn btn-sim-on" title="Lock AI to max 1 position per coin (blocks hedging LONG+SHORT together)"><span id="simOnePosCoinLabel">🔒 1 Pos/Coin: ON</span></button>
        <button id="simReverseBtn" type="button" class="btn btn-funding active"><span id="simReverseLabel">🔄 Auto-Reverse: ON</span></button>
        <button id="simTgAlertBtn" type="button" class="btn"><span id="simTgAlertLabel">✈️ Sim TG: OFF</span></button>
      </div>

      <!-- TABS: OPEN POSITIONS / CLOSED HISTORY -->
      <div class="sim-tabs">
        <button id="tabOpenPosBtn" type="button" class="btn-tab active">📊 Open Positions (<span id="tabOpenBadge">0</span>)</button>
        <button id="tabHistoryBtn" type="button" class="btn-tab">📜 Trade History &amp; PnL (<span id="tabHistBadge">0</span>)</button>
      </div>

      <!-- OPEN POSITIONS TABLE -->
      <div id="simOpenWrap" class="card" style="margin-bottom:0;">
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Pair</th><th class="text-center">Side</th><th class="text-center">Source</th>
                <th class="text-right">Entry Price</th><th class="text-right">Mark Price</th><th class="text-right">Liq. Price</th>
                <th class="text-right">Margin / Lev</th><th class="text-right">Size (USDT)</th>
                <th class="text-right">TP / SL</th><th class="text-right">Unrealized PnL (ROI)</th>
                <th class="text-center">Action</th>
              </tr>
            </thead>
            <tbody id="simOpenTbody">
              <tr><td colspan="11" style="padding:22px;text-align:center;" class="text-muted">No open positions yet — AI will auto-open on next valid signal, or click + Long / + Short above.</td></tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- CLOSED TRADE HISTORY TABLE -->
      <div id="simHistWrap" class="card" style="margin-bottom:0;display:none;">
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Closed Time</th><th>Pair</th><th class="text-center">Side</th><th class="text-center">Source</th>
                <th class="text-right">Entry → Exit</th><th class="text-right">Margin / Lev</th>
                <th class="text-center">Exit Reason</th><th class="text-right">Fees</th>
                <th class="text-right">Net Realized PnL (ROI)</th>
              </tr>
            </thead>
            <tbody id="simHistTbody">
              <tr><td colspan="9" style="padding:22px;text-align:center;" class="text-muted">No closed simulated trades yet.</td></tr>
            </tbody>
          </table>
        </div>
      </div>
    </section>
  </main>

  <!-- EDIT MANUAL TP / SL MODAL -->
  <div id="tpslModal" class="modal-backdrop">
    <div class="modal-card">
      <div class="modal-head">
        <div class="modal-title mono">✏️ Manual TP / SL — <span id="tpslPairLabel">--</span></div>
        <button id="tpslCloseX" type="button" class="btn" style="padding:3px 8px;">✕</button>
      </div>
      <div class="modal-meta mono">
        <div><div class="text-dim" style="font-size:10px;">SIDE / ENTRY</div><div id="tpslEntryMeta">--</div></div>
        <div><div class="text-dim" style="font-size:10px;">MARK PRICE</div><div id="tpslMarkMeta" class="text-cyan">--</div></div>
        <div><div class="text-dim" style="font-size:10px;">LIQ PRICE</div><div id="tpslLiqMeta" class="text-amber">--</div></div>
      </div>
      <div class="modal-field">
        <label class="text-green"><span>🎯 Take Profit Price ($)</span><span id="tpslEstProfit" class="mono">--</span></label>
        <input id="tpslTpInput" type="number" step="any" class="modal-input mono" placeholder="Leave blank or 0 to disable TP" />
        <div class="preset-row">
          <button type="button" class="btn-preset mono" data-tp-pct="1">+1%</button>
          <button type="button" class="btn-preset mono" data-tp-pct="2">+2%</button>
          <button type="button" class="btn-preset mono" data-tp-pct="3">+3%</button>
          <button type="button" class="btn-preset mono" data-tp-pct="5">+5%</button>
          <button type="button" class="btn-preset mono" data-tp-pct="0">Clear TP</button>
        </div>
      </div>
      <div class="modal-field">
        <label class="text-red"><span>🛑 Stop Loss Price ($)</span><span id="tpslEstLoss" class="mono">--</span></label>
        <input id="tpslSlInput" type="number" step="any" class="modal-input mono" placeholder="Leave blank or 0 to disable SL" />
        <div class="preset-row">
          <button type="button" class="btn-preset mono" data-sl-preset="BE">Breakeven</button>
          <button type="button" class="btn-preset mono" data-sl-pct="0.5">-0.5%</button>
          <button type="button" class="btn-preset mono" data-sl-pct="1">-1%</button>
          <button type="button" class="btn-preset mono" data-sl-pct="2">-2%</button>
          <button type="button" class="btn-preset mono" data-sl-pct="0">Clear SL</button>
        </div>
      </div>
      <div class="modal-actions">
        <button id="tpslCancelBtn" type="button" class="btn">Cancel</button>
        <button id="tpslSaveBtn" type="button" class="btn btn-sim-on">💾 Save Manual TP / SL</button>
      </div>
    </div>
  </div>

  <!-- MANUAL ORDER WITH EXACT SL & TP MODAL -->
  <div id="manualOrderModal" class="modal-backdrop">
    <div class="modal-card">
      <div class="modal-head">
        <div class="modal-title mono">🎯 Manual Order (Exact SL &amp; TP)</div>
        <button id="moCloseX" type="button" class="btn" style="padding:3px 8px;">✕</button>
      </div>
      <div class="manual-grid">
        <div class="modal-field">
          <label class="text-cyan">Coin</label>
          <select id="moCoinSelect" class="modal-input mono"></select>
        </div>
        <div class="modal-field">
          <label class="text-amber">Side</label>
          <select id="moSideSelect" class="modal-input mono">
            <option value="LONG">🟢 LONG (Buy)</option>
            <option value="SHORT">🔴 SHORT (Sell)</option>
          </select>
        </div>
      </div>
      <div class="modal-meta mono" style="grid-template-columns: 1fr 1fr;">
        <div><div class="text-dim" style="font-size:10px;">LIVE MARK PRICE</div><div id="moLivePrice" class="text-cyan">--</div></div>
        <div><div class="text-dim" style="font-size:10px;">EST. NOTIONAL SIZE</div><div id="moNotional" class="text-amber">--</div></div>
      </div>
      <div class="manual-grid">
        <div class="modal-field">
          <label class="text-cyan">Margin ($)</label>
          <input id="moMarginInput" type="number" step="5" min="5" class="modal-input mono" />
        </div>
        <div class="modal-field">
          <label class="text-amber">Leverage (x)</label>
          <input id="moLevInput" type="number" step="1" min="1" max="100" class="modal-input mono" />
        </div>
      </div>
      <div class="manual-grid">
        <div class="modal-field">
          <label class="text-green">🎯 Manual TP Price ($)</label>
          <input id="moTpPriceInput" type="number" step="any" class="modal-input mono" placeholder="Auto if blank" />
        </div>
        <div class="modal-field">
          <label class="text-red">🛑 Manual SL Price ($)</label>
          <input id="moSlPriceInput" type="number" step="any" class="modal-input mono" placeholder="Auto if blank" />
        </div>
      </div>
      <div class="modal-actions">
        <button id="moCancelBtn" type="button" class="btn">Cancel</button>
        <button id="moSubmitBtn" type="button" class="btn btn-sim-on">🚀 Place Manual Trade</button>
      </div>
    </div>
  </div>

  <!-- BINANCE FUTURES DEMO (TESTNET) API MODAL -->
  <div id="demoApiModal" class="modal-backdrop">
    <div class="modal-card">
      <div class="modal-head">
        <div class="modal-title mono">🔑 Binance Futures Demo (Testnet) API</div>
        <button id="demoCloseX" type="button" class="btn" style="padding:3px 8px;">✕</button>
      </div>
      <div class="modal-meta mono" style="grid-template-columns: 1fr 1fr;">
        <div><div class="text-dim" style="font-size:10px;">API STATUS</div><div id="demoModalStatus" class="text-amber">Not Configured</div></div>
        <div><div class="text-dim" style="font-size:10px;">TESTNET USDT BAL</div><div id="demoModalBal" class="text-cyan">--</div></div>
      </div>
      <div id="demoModalErr" class="text-red mono" style="font-size:11px;margin-bottom:10px;display:none;"></div>
      <div class="modal-field">
        <label class="text-cyan"><span>Testnet Base URL</span><span class="text-dim" style="font-size:10px;">Demo Endpoint</span></label>
        <input id="demoBaseUrlInput" type="text" class="modal-input mono" value="https://testnet.binancefuture.com" />
      </div>
      <div class="modal-field">
        <label class="text-amber"><span>Binance Testnet API Key</span><span id="demoKeyHint" class="text-dim mono" style="font-size:10px;"></span></label>
        <input id="demoApiKeyInput" type="text" class="modal-input mono" placeholder="Paste Binance Futures Testnet API Key..." autocomplete="off" />
      </div>
      <div class="modal-field">
        <label class="text-red"><span>Binance Testnet Secret Key</span><span class="text-dim" style="font-size:10px;">HMAC-SHA256</span></label>
        <input id="demoApiSecretInput" type="password" class="modal-input mono" placeholder="Paste Binance Futures Testnet Secret Key..." autocomplete="off" />
      </div>
      <div class="text-muted" style="font-size:11px;line-height:1.4;margin-bottom:8px;">
        💡 Tip: Permanent setup ke liye Render Environment Variables me <code>BINANCE_TESTNET_API_KEY</code> aur <code>BINANCE_TESTNET_API_SECRET</code> save karein. Real account keys mat daalein — sirf Testnet/Demo keys use karein.
      </div>
      <div class="modal-actions" style="justify-content:space-between;">
        <div style="display:flex;gap:6px;">
          <button id="demoClearBtn" type="button" class="btn btn-danger">🗑 Clear</button>
          <button id="demoLockBtn" type="button" class="btn">🔒 Lock</button>
        </div>
        <div style="display:flex;gap:8px;">
          <button id="demoTestBtn" type="button" class="btn btn-wave">🔌 Test</button>
          <button id="demoSaveBtn" type="button" class="btn btn-sim-on">💾 Save &amp; Use Demo</button>
        </div>
      </div>
    </div>
  </div>

  <!-- BINANCE DEMO LOGIN MODAL (USER ID & PASSWORD) -->
  <div id="demoLoginModal" class="modal-backdrop">
    <div class="modal-card" style="max-width:400px;">
      <div class="modal-head">
        <div class="modal-title mono">🔒 Binance Demo Login</div>
        <button id="demoLoginCloseX" type="button" class="btn" style="padding:3px 8px;">✕</button>
      </div>
      <div class="text-muted" style="font-size:12px;margin-bottom:12px;">
        Binance Demo API kholne ya switch karne ke liye apna <strong>User ID</strong> aur <strong>Password</strong> enter karein.
      </div>
      <div id="demoLoginErr" class="text-red mono" style="font-size:11px;margin-bottom:10px;display:none;"></div>
      <div class="modal-field">
        <label class="text-cyan">User ID</label>
        <input id="demoLoginUser" type="text" class="modal-input mono" placeholder="Enter User ID..." autocomplete="username" />
      </div>
      <div class="modal-field">
        <label class="text-amber">Password</label>
        <input id="demoLoginPass" type="password" class="modal-input mono" placeholder="Enter Password..." autocomplete="current-password" />
      </div>
      <div class="modal-actions">
        <button id="demoLoginCancelBtn" type="button" class="btn">Cancel</button>
        <button id="demoLoginSubmitBtn" type="button" class="btn btn-sim-on">🔓 Unlock Demo</button>
      </div>
    </div>
  </div>

  <div id="toastWrap" class="toast-wrap"></div>

  <script>
    (() => {
      'use strict';
      const COIN_CATALOG = [
        { coin: 'BTC', name: 'Bitcoin' }, { coin: 'ETH', name: 'Ethereum' }, { coin: 'SOL', name: 'Solana' },
        { coin: 'XRP', name: 'XRP' }, { coin: 'BNB', name: 'BNB' }, { coin: 'DOGE', name: 'Dogecoin' },
        { coin: 'SUI', name: 'Sui' }, { coin: 'ADA', name: 'Cardano' }, { coin: 'AVAX', name: 'Avalanche' },
        { coin: 'LINK', name: 'Chainlink' }, { coin: 'HYPE', name: 'Hyperliquid' }, { coin: 'TON', name: 'Toncoin' },
        { coin: 'TRX', name: 'TRON' }, { coin: 'DOT', name: 'Polkadot' }, { coin: 'NEAR', name: 'NEAR Protocol' },
        { coin: 'APT', name: 'Aptos' }, { coin: 'ARB', name: 'Arbitrum' }, { coin: 'OP', name: 'Optimism' },
        { coin: 'INJ', name: 'Injective' }, { coin: 'TIA', name: 'Celestia' }, { coin: 'PEPE', name: 'Pepe' },
        { coin: 'WIF', name: 'dogwifhat' }, { coin: 'UNI', name: 'Uniswap' }, { coin: 'LTC', name: 'Litecoin' },
        { coin: 'BCH', name: 'Bitcoin Cash' }, { coin: 'AAVE', name: 'Aave' }, { coin: 'FIL', name: 'Filecoin' },
        { coin: 'RENDER', name: 'Render' }, { coin: 'FET', name: 'ASI Alliance' }, { coin: 'POL', name: 'Polygon' }
      ];
      const DEFAULT_SYMS = new Set(['BTC', 'ETH', 'SOL']);
      const WAVE_MODES = ['HIGH', 'MED', 'LOW'];
      const LIGHT_MODES = ['HIGH', 'MED', 'LOW'];

      let cfg = { timeframe: '15m', long_th: 30, short_th: 70, pullback_pct: 0.25, adx_th: 20, entry_mode: 'RELAXED', adx_filter: true, vwap_filter: true, funding_filter: true, htf_filter: true, scalp_alerts: true };
      let simDemoInfo = {};
      let simCfg = { enabled: true, exec_mode: 'LOCAL', initial_balance: 1000, margin: 100, leverage: 5, tp_pct: 2.0, sl_pct: 1.0, tsl_enabled: true, tsl_activation_pct: 1.0, tsl_trail_pct: 0.8, max_positions: 3, max_same_dir: 2, max_daily_loss_pct: 5.0, trigger_mode: 'ALL', one_pos_per_coin: true, auto_reverse: true, tg_sim_alerts: false };
      let coins = [];
      let simPositionsCache = [];
      let editingPosId = null;
      let activeCoinSymbols = ['BTC', 'ETH', 'SOL'];
      let voiceEnabled = true;
      let userUnlockedAudio = false;
      let waveDensityIdx = 0;
      let ribbonLightIdx = 0;
      let lastSimEventSeq = 0;
      const announcedAlertKeys = new Set();

      const fmtP = v => v == null ? '--' : Number(v).toLocaleString('en-US', { minimumFractionDigits: Math.abs(v) < 1 ? 4 : 2, maximumFractionDigits: Math.abs(v) < 1 ? 4 : 2 });
      const fmtMoney = v => (v < 0 ? '-$' : '$') + Math.abs(Number(v || 0)).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
      const fmtSignedMoney = v => (v > 0 ? '+$' : v < 0 ? '-$' : '$') + Math.abs(Number(v || 0)).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
      const fmtPct = v => v == null ? '--' : (v > 0 ? '+' : '') + Number(v).toFixed(2) + '%';

      function speakAiAlert(text) {
        if (!voiceEnabled || !userUnlockedAudio) return;
        try {
          if (!('speechSynthesis' in window)) return;
          window.speechSynthesis.cancel();
          const utter = new SpeechSynthesisUtterance(text);
          const voices = window.speechSynthesis.getVoices() || [];
          const preferred = voices.find(v => /en-IN|hi-IN|en-GB|Google/i.test(v.lang + ' ' + v.name));
          if (preferred) utter.voice = preferred;
          utter.rate = 1.02;
          utter.pitch = 1.05;
          utter.volume = 1.0;
          window.speechSynthesis.speak(utter);
        } catch {}
      }

      function toast(m, speakText = null) {
        const w = document.getElementById('toastWrap');
        const e = document.createElement('div');
        e.className = 'toast';
        e.textContent = m;
        w.appendChild(e);
        setTimeout(() => e.remove(), 3800);
        if (speakText) speakAiAlert(speakText);
      }

      document.addEventListener('pointerdown', () => {
        userUnlockedAudio = true;
        if ('speechSynthesis' in window) window.speechSynthesis.getVoices();
      }, { passive: true });

      // Tabs for Open Positions vs Closed History
      const tabOpenBtn = document.getElementById('tabOpenPosBtn');
      const tabHistBtn = document.getElementById('tabHistoryBtn');
      const simOpenWrap = document.getElementById('simOpenWrap');
      const simHistWrap = document.getElementById('simHistWrap');
      tabOpenBtn.addEventListener('click', () => {
        tabOpenBtn.classList.add('active'); tabHistBtn.classList.remove('active');
        simOpenWrap.style.display = ''; simHistWrap.style.display = 'none';
      });
      tabHistBtn.addEventListener('click', () => {
        tabHistBtn.classList.add('active'); tabOpenBtn.classList.remove('active');
        simHistWrap.style.display = ''; simOpenWrap.style.display = 'none';
      });

      // Coin Search & Suggestions
      const searchInput = document.getElementById('coinSearchInput');
      const suggBox = document.getElementById('coinSuggestions');

      function renderSuggestions(query) {
        const q = String(query || '').trim().toUpperCase().replace(/USDT$|-USDT-SWAP$|\/USDT$/i, '');
        const activeSet = new Set(activeCoinSymbols);
        const matches = COIN_CATALOG.filter(item => {
          if (!q) return !activeSet.has(item.coin);
          return (item.coin.includes(q) || item.name.toUpperCase().includes(q));
        }).slice(0, 8);

        let html = '';
        if (q && !COIN_CATALOG.some(x => x.coin === q)) {
          const already = activeSet.has(q);
          html += `<div class="coin-sugg-item" data-pick-coin="${q}">
            <span><strong class="mono text-cyan">${q}USDT</strong> <span class="text-muted">Custom Ticker</span></span>
            <span class="mono ${already ? 'text-dim' : 'text-green'}">${already ? 'ACTIVE' : '+ ADD'}</span>
          </div>`;
        }
        html += matches.map(item => {
          const already = activeSet.has(item.coin);
          return `<div class="coin-sugg-item" data-pick-coin="${item.coin}" data-pick-name="${item.name}">
            <span><strong class="mono">${item.coin}USDT</strong> <span class="text-muted">${item.name}</span></span>
            <span class="mono ${already ? 'text-dim' : 'text-cyan'}">${already ? 'ACTIVE' : '+ ADD'}</span>
          </div>`;
        }).join('');

        if (!html) html = `<div class="coin-sugg-item"><span class="text-muted">Type any coin symbol and press Enter</span></div>`;
        suggBox.innerHTML = html;
        suggBox.classList.add('open');
      }

      async function addCustomCoin(rawVal, customName = '') {
        const cleaned = String(rawVal || '').trim().toUpperCase().replace(/[^A-Z0-9\-/]/g, '');
        if (!cleaned) { toast('Type a coin symbol first (e.g. XRP or DOGE)'); return; }
        try {
          const r = await fetch('/api/coins', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action: 'add', symbol: cleaned, name: customName })
          });
          const d = await r.json();
          if (d.ok) { searchInput.value = ''; suggBox.classList.remove('open'); toast(`Added ${d.added?.pair || cleaned}`); await poll(); }
          else toast(d.error || 'Could not add coin');
        } catch { toast('Network error adding coin'); }
      }

      async function removeCustomCoin(sym) {
        try {
          const r = await fetch('/api/coins', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action: 'remove', symbol: sym })
          });
          const d = await r.json();
          if (d.ok) { toast(`Removed ${sym}USDT`); await poll(); }
          else toast(d.error || 'Cannot remove coin');
        } catch {}
      }

      searchInput.addEventListener('focus', () => renderSuggestions(searchInput.value));
      searchInput.addEventListener('input', () => renderSuggestions(searchInput.value));
      searchInput.addEventListener('keydown', e => {
        if (e.key === 'Enter') { e.preventDefault(); addCustomCoin(searchInput.value); }
        else if (e.key === 'Escape') suggBox.classList.remove('open');
      });
      document.getElementById('addCoinBtn').addEventListener('click', () => addCustomCoin(searchInput.value));
      suggBox.addEventListener('click', e => {
        const row = e.target.closest('[data-pick-coin]');
        if (row) addCustomCoin(row.dataset.pickCoin, row.dataset.pickName || '');
      });
      document.addEventListener('click', e => {
        if (!e.target.closest('.coin-search-wrap')) suggBox.classList.remove('open');
      });

      function renderSimulator(sim) {
        if (!sim) return;
        if (sim.config) {
          simCfg = sim.config;
          const aiOn = !!simCfg.enabled;
          document.getElementById('headerDojoBadge').textContent = `🤖 TRADE DOJO SIM: ${aiOn ? 'ON' : 'OFF'}`;
          document.getElementById('simStatusPill').textContent = aiOn ? 'AI AUTO: ACTIVE' : 'AI AUTO: PAUSED';
          document.getElementById('simStatusPill').className = `pill mono ${aiOn ? 'pill-cloud' : 'badge-short'}`;
          const aiBtn = document.getElementById('simAiToggleBtn');
          aiBtn.className = `btn ${aiOn ? 'btn-sim-on' : 'btn-sim-off'}`;
          document.getElementById('simAiToggleLabel').textContent = `🤖 AI Auto-Trade: ${aiOn ? 'ON' : 'OFF'}`;

          const setVal = (id, val) => { const el = document.getElementById(id); if (el && document.activeElement !== el) el.value = val; };
          setVal('simMarginInput', simCfg.margin);
          setVal('simLevInput', simCfg.leverage);
          setVal('simTpInput', simCfg.tp_pct);
          setVal('simSlInput', simCfg.sl_pct);
          setVal('simTslActInput', simCfg.tsl_activation_pct ?? 1.0);
          setVal('simTslTrailInput', simCfg.tsl_trail_pct ?? 0.8);
          const tslOn = !!simCfg.tsl_enabled;
          const tslBtn = document.getElementById('simTslToggleBtn');
          tslBtn.className = `btn ${tslOn ? 'btn-sim-on' : 'btn-sim-off'}`;
          document.getElementById('simTslToggleLabel').textContent = `📈 TSL: ${tslOn ? 'ON' : 'OFF'}`;
          const partOn = !!simCfg.partial_tp_enabled;
          const partBtn = document.getElementById('simPartialToggleBtn');
          partBtn.className = `btn ${partOn ? 'btn-sim-on' : 'btn-sim-off'}`;
          document.getElementById('simPartialToggleLabel').textContent = `✂️ Partial 50%: ${partOn ? 'ON' : 'OFF'}`;
          setVal('simPartialPctInput', simCfg.partial_tp_pct ?? 1.0);
          setVal('simMaxPosInput', simCfg.max_positions);
          setVal('simMaxSameDirInput', simCfg.max_same_dir ?? 2);
          setVal('simMaxDailyLossInput', simCfg.max_daily_loss_pct ?? 5.0);
          setVal('simInitBalInput', simCfg.initial_balance);
          setVal('simTriggerSelect', simCfg.trigger_mode);

          const onePosOn = simCfg.one_pos_per_coin !== false;
          const onePosBtn = document.getElementById('simOnePosCoinBtn');
          onePosBtn.className = `btn ${onePosOn ? 'btn-sim-on' : 'btn-sim-off'}`;
          document.getElementById('simOnePosCoinLabel').textContent = `🔒 1 Pos/Coin: ${onePosOn ? 'ON' : 'OFF'}`;
          document.getElementById('simReverseLabel').textContent = `🔄 Auto-Reverse: ${simCfg.auto_reverse ? 'ON' : 'OFF'}`;
          document.getElementById('simReverseBtn').classList.toggle('active', !!simCfg.auto_reverse);
          document.getElementById('simTgAlertLabel').textContent = `✈️ Sim TG: ${simCfg.tg_sim_alerts ? 'ON' : 'OFF'}`;
          document.getElementById('simTgAlertBtn').classList.toggle('btn-tg', !!simCfg.tg_sim_alerts);
          document.getElementById('simTgAlertBtn').classList.toggle('active', !!simCfg.tg_sim_alerts);

          document.getElementById('simMaxPosSub').textContent = `/ ${simCfg.max_positions}`;
          const dirTxt = (simCfg.max_same_dir ?? 0) > 0 ? `Max ${simCfg.max_same_dir}/side` : 'No side cap';
          document.getElementById('simActiveLevSub').textContent = `L:${sim.open_longs ?? 0} S:${sim.open_shorts ?? 0} • ${dirTxt} • ${simCfg.leverage}x`;
          document.getElementById('simInitBalSub').textContent = `Start: ${fmtMoney(simCfg.initial_balance)}`;
        }

        const demoInfo = sim.demo || {};
        simDemoInfo = demoInfo;
        const isDemoMode = (simCfg.exec_mode === 'BINANCE_DEMO');
        const modePill = document.getElementById('simExecModePill');
        const switchBtn = document.getElementById('simModeSwitchBtn');
        if (isDemoMode) {
          modePill.textContent = demoInfo.connected ? '🟡 MODE: BINANCE DEMO (LIVE)' : '🟡 MODE: BINANCE DEMO';
          modePill.className = 'pill badge-wait mono';
          switchBtn.textContent = '💻 Switch to Local Sim';
        } else {
          modePill.textContent = '💻 MODE: LOCAL SIM';
          modePill.className = 'pill pill-tf mono';
          switchBtn.textContent = '🟡 Switch to Binance Demo';
        }
        document.getElementById('simDemoKeyBtn').textContent = demoInfo.configured ? (demoInfo.connected ? '🔑 Demo API: OK' : '🔑 Demo API: SET') : '🔑 Demo API';

        if (isDemoMode && demoInfo.usdt_available != null) {
          document.getElementById('simAvailBal').textContent = fmtMoney(demoInfo.usdt_available);
          document.getElementById('simLockedMargin').textContent = `Testnet Bal: ${fmtMoney(demoInfo.usdt_balance)} | Margin: ${fmtMoney(sim.locked_margin)}`;
        } else {
          document.getElementById('simAvailBal').textContent = fmtMoney(sim.balance);
          document.getElementById('simLockedMargin').textContent = `In Margin: ${fmtMoney(sim.locked_margin)}`;
        }
        document.getElementById('simEquity').textContent = fmtMoney(sim.equity);

        const roiEl = document.getElementById('simTotalRoi');
        roiEl.textContent = fmtPct(sim.total_roi_pct);
        roiEl.className = `mono ${sim.total_roi_pct >= 0 ? 'text-green' : 'text-red'}`;

        const unEl = document.getElementById('simUnrealizedPnl');
        unEl.textContent = fmtSignedMoney(sim.unrealized_pnl);
        unEl.className = `kpi-val mono ${sim.unrealized_pnl >= 0 ? 'text-green' : 'text-red'}`;

        const reEl = document.getElementById('simRealizedPnl');
        reEl.textContent = fmtSignedMoney(sim.realized_pnl);
        reEl.className = `kpi-val mono ${sim.realized_pnl >= 0 ? 'text-green' : 'text-red'}`;
        const dlLimTxt = sim.daily_loss_limit_usd > 0 ? ` / Lim -${fmtMoney(sim.daily_loss_limit_usd)}` : '';
        document.getElementById('simFeesSub').textContent = `Today: ${fmtSignedMoney(sim.daily_total_pnl)}${dlLimTxt} | Fees: ${fmtMoney(sim.total_fees)}`;

        // Daily Loss Guard Pill & Resume Button
        const gPill = document.getElementById('simDailyGuardPill');
        const resBtn = document.getElementById('simResumeDailyBtn');
        if (sim.daily_loss_halted) {
          gPill.textContent = `🛑 DAILY LOSS HALT (${fmtSignedMoney(sim.daily_total_pnl)})`;
          gPill.className = 'pill badge-short mono';
          resBtn.style.display = '';
        } else if (sim.daily_loss_limit_usd > 0) {
          gPill.textContent = `🛡️ DAILY GUARD: ${fmtSignedMoney(sim.daily_total_pnl)} / -${fmtMoney(sim.daily_loss_limit_usd)}`;
          gPill.className = 'pill pill-cloud mono';
          resBtn.style.display = 'none';
        } else {
          gPill.textContent = '🛡️ DAILY GUARD: OFF';
          gPill.className = 'pill badge-neutral mono';
          resBtn.style.display = 'none';
        }

        document.getElementById('simWinRate').textContent = `${Number(sim.win_rate || 0).toFixed(1)}%`;
        document.getElementById('simWinLossSub').textContent = `${sim.wins}W / ${sim.losses}L (${sim.total_trades} Trades)`;

        // Profit Factor
        const pf = Number(sim.profit_factor || 0);
        const pfEl = document.getElementById('simProfitFactor');
        pfEl.textContent = pf >= 99.99 ? '∞' : pf.toFixed(2);
        pfEl.className = `kpi-val mono ${pf >= 1.3 ? 'text-green' : pf >= 1.0 ? 'text-amber' : 'text-red'}`;
        document.getElementById('simGpGlSub').textContent = `GP: ${fmtMoney(sim.gross_profit)} / GL: ${fmtMoney(sim.gross_loss)}`;

        // Max Drawdown
        const maxDd = Number(sim.max_drawdown_pct || 0);
        const curDd = Number(sim.current_drawdown_pct || 0);
        const ddEl = document.getElementById('simMaxDd');
        ddEl.textContent = `${maxDd.toFixed(2)}%`;
        ddEl.className = `kpi-val mono ${maxDd <= 10 ? 'text-green' : maxDd <= 15 ? 'text-amber' : 'text-red'}`;
        document.getElementById('simCurDdSub').textContent = `Current DD: ${curDd.toFixed(2)}% | Peak: ${fmtMoney(sim.peak_equity)}`;

        // Strategy Readiness Pill
        const rPill = document.getElementById('simReadinessPill');
        if (sim.readiness === 'READY') {
          rPill.textContent = '✅ REAL-MONEY READY';
          rPill.className = 'pill badge-long mono';
        } else if (sim.readiness === 'TUNE') {
          rPill.textContent = '⚠️ NEEDS TUNING';
          rPill.className = 'pill badge-short mono';
        } else {
          rPill.textContent = `⏳ TESTING (${sim.total_trades}/10 TRADES)`;
          rPill.className = 'pill badge-wait mono';
        }

        const positions = sim.positions || [];
        simPositionsCache = positions;
        const history = sim.history || [];
        document.getElementById('simOpenCount').textContent = positions.length;
        document.getElementById('tabOpenBadge').textContent = positions.length;
        document.getElementById('tabHistBadge').textContent = history.length;

        // Open Positions Table
        const openTbody = document.getElementById('simOpenTbody');
        if (!positions.length) {
          openTbody.innerHTML = `<tr><td colspan="11" style="padding:22px;text-align:center;" class="text-muted">No open positions yet — AI will auto-open on next valid signal, or click + Long / + Short above.</td></tr>`;
        } else {
          openTbody.innerHTML = positions.map(p => {
            const pnlCls = p.unrealized_pnl >= 0 ? 'text-green' : 'text-red';
            const sideCls = p.side === 'LONG' ? 'badge-long' : 'badge-short';
            const srcCls = p.source === 'AI' ? 'badge-purple' : 'badge-cyan';
            return `<tr>
              <td><strong class="mono">${p.pair}</strong><div class="text-dim" style="font-size:10px;">${p.opened_at}</div></td>
              <td class="text-center"><span class="badge ${sideCls}">${p.side}</span></td>
              <td class="text-center"><span class="badge ${srcCls}">${p.source === 'AI' ? '🤖 AI' : '👤 MANUAL'}${p.exec_mode === 'BINANCE_DEMO' ? ' • 🟡DEMO' : ''}</span><div class="text-dim" style="font-size:10px;">${p.reason || ''}</div></td>
              <td class="text-right mono">$${fmtP(p.entry)}</td>
              <td class="text-right mono" style="font-weight:700;">$${fmtP(p.mark)}</td>
              <td class="text-right mono text-amber">$${fmtP(p.liq_price)}</td>
              <td class="text-right mono">$${Number(p.margin).toFixed(0)} <span class="text-amber">×${p.leverage}</span></td>
              <td class="text-right mono text-muted">$${Number(p.notional).toLocaleString('en-US', {maximumFractionDigits:0})}</td>
              <td class="text-right mono" style="font-size:11px;">
                <div class="text-green">TP: ${p.tp_price != null ? '$' + fmtP(p.tp_price) : '<span class="text-dim">OFF</span>'}</div>
                <div class="text-red">SL: ${p.sl_price != null ? '$' + fmtP(p.sl_price) : '<span class="text-dim">OFF</span>'}</div>
                ${p.tsl_active ? '<div class="text-cyan" style="font-size:9px;font-weight:700;">📈 TSL ACTIVE</div>' : (simCfg.tsl_enabled ? `<div class="text-dim" style="font-size:9px;">TSL @ +${simCfg.tsl_activation_pct}%</div>` : '')}
                ${p.partial_booked ? '<div class="text-green" style="font-size:9px;font-weight:700;">✂️ 50% BOOKED • BE</div>' : ''}
                ${p.tpsl_manual ? '<div class="text-purple" style="font-size:9px;">MANUAL</div>' : ''}
              </td>
              <td class="text-right mono ${pnlCls}" style="font-weight:800;">
                <div>${fmtSignedMoney(p.unrealized_pnl)}</div>
                <div style="font-size:11px;">(${fmtPct(p.roi_pct)})</div>
              </td>
              <td class="text-center">
                <button type="button" class="btn btn-tpsl" data-sim-tpsl="${p.id}">✏️ TP/SL</button>
                <button type="button" class="btn btn-short" data-sim-close="${p.id}">Close</button>
              </td>
            </tr>`;
          }).join('');
        }

        // Closed Trade History Table
        const histTbody = document.getElementById('simHistTbody');
        if (!history.length) {
          histTbody.innerHTML = `<tr><td colspan="9" style="padding:22px;text-align:center;" class="text-muted">No closed simulated trades yet.</td></tr>`;
        } else {
          histTbody.innerHTML = history.map(h => {
            const pnlCls = h.net_pnl >= 0 ? 'text-green' : 'text-red';
            const sideCls = h.side === 'LONG' ? 'badge-long' : 'badge-short';
            const rsnCls = (h.reason === 'TP HIT' || (h.reason === 'TSL HIT' && h.net_pnl >= 0)) ? 'badge-long' : (h.reason === 'SL HIT' || h.reason === 'LIQUIDATED' || h.reason === 'TSL HIT') ? 'badge-short' : 'badge-wait';
            return `<tr>
              <td class="mono text-muted" style="font-size:11px;">${h.closed_at}</td>
              <td><strong class="mono">${h.pair}</strong></td>
              <td class="text-center"><span class="badge ${sideCls}">${h.side}</span></td>
              <td class="text-center"><span class="badge ${h.source === 'AI' ? 'badge-purple' : 'badge-cyan'}">${h.source === 'AI' ? '🤖 AI' : '👤 MAN'}${h.exec_mode === 'BINANCE_DEMO' ? ' • 🟡' : ''}</span></td>
              <td class="text-right mono">$${fmtP(h.entry)} → $${fmtP(h.exit)}</td>
              <td class="text-right mono">$${Number(h.margin).toFixed(0)} ×${h.leverage}</td>
              <td class="text-center"><span class="badge ${rsnCls}">${h.reason}</span></td>
              <td class="text-right mono text-dim">$${Number(h.fees).toFixed(2)}</td>
              <td class="text-right mono ${pnlCls}" style="font-weight:800;">${fmtSignedMoney(h.net_pnl)} (${fmtPct(h.roi_pct)})</td>
            </tr>`;
          }).join('');
        }

        // Announce new AI Sim Events
        if (sim.latest_event && sim.latest_event.seq > lastSimEventSeq) {
          const isInitial = lastSimEventSeq === 0;
          lastSimEventSeq = sim.latest_event.seq;
          if (!isInitial) {
            const ev = sim.latest_event;
            const cleanCoin = String(ev.pair || '').replace('USDT', '');
            if (ev.action === 'OPEN') {
              toast(`🤖 SIM OPEN: ${ev.side} ${ev.pair} @ $${fmtP(ev.price)} (${ev.reason})`, `Simulator opened ${ev.side} on ${cleanCoin}`);
            } else if (ev.action === 'CLOSE') {
              const pTxt = fmtSignedMoney(ev.pnl);
              toast(`🏁 SIM CLOSE: ${ev.side} ${ev.pair} (${ev.reason}) | PnL ${pTxt}`, `Simulator closed ${cleanCoin} with ${ev.pnl >= 0 ? 'profit' : 'loss'} ${Math.abs(ev.pnl)} dollars`);
            } else if (ev.action === 'PARTIAL') {
              toast(`✂️ ${ev.reason} on ${ev.pair} | Booked ${fmtSignedMoney(ev.pnl)}`, `Partial profit booked on ${cleanCoin}, stop loss moved to breakeven`);
            } else if (ev.action === 'HALT') {
              toast(`🛑 ${ev.reason}`, 'Daily loss limit reached. AI trading paused for today.');
            }
          }
        }
      }

      async function poll() {
        try {
          const r = await fetch('/api/state', { cache: 'no-store' });
          const d = await r.json();
          document.getElementById('liveFeedName').textContent = d.active_feed || 'LIVE';
          document.getElementById('liveScanCount').textContent = (d.scans_completed || 0).toLocaleString();
          document.getElementById('liveTimestamp').textContent = d.last_scan || '--';
          document.getElementById('kpiSyncTime').textContent = d.last_scan || '--';
          document.getElementById('kpiFeedDetail').textContent = d.active_feed || 'Connected';
          if (Array.isArray(d.active_coins)) {
            activeCoinSymbols = d.active_coins.map(x => x.coin);
            const cnt = activeCoinSymbols.length;
            document.getElementById('headerCoinCountBadge').textContent = `${cnt} ${cnt === 1 ? 'COIN' : 'COINS'} • CUSTOM SEARCH`;
            document.getElementById('kpiScalpTotal').textContent = `/ ${cnt}`;
            document.getElementById('kpiLongTotal').textContent = `/ ${cnt}`;
            document.getElementById('kpiShortTotal').textContent = `/ ${cnt}`;
          }
          if (d.config) {
            cfg = d.config;
            const pb = Number(cfg.pullback_pct ?? 0.15);
            document.getElementById('headerTfBadge').textContent = cfg.timeframe.toUpperCase();
            document.getElementById('kpiTfTag').textContent = cfg.timeframe;
            document.getElementById('kpiPbTag').textContent = `±${pb.toFixed(2)}%`;
            if (document.activeElement !== document.getElementById('pullbackInput')) document.getElementById('pullbackInput').value = pb.toFixed(2);
            if (document.activeElement !== document.getElementById('longThInput')) document.getElementById('longThInput').value = cfg.long_th;
            if (document.activeElement !== document.getElementById('shortThInput')) document.getElementById('shortThInput').value = cfg.short_th;
            if (document.activeElement !== document.getElementById('adxThInput')) document.getElementById('adxThInput').value = cfg.adx_th ?? 20;
            document.getElementById('adxFilterLabel').textContent = `📐 ADX Filter: ${cfg.adx_filter ? 'ON' : 'OFF'}`;
            document.getElementById('adxFilterToggleBtn').classList.toggle('active', !!cfg.adx_filter);
            document.querySelectorAll('.btn-tf').forEach(b => b.classList.toggle('active', b.dataset.tf === cfg.timeframe));
            document.getElementById('vwapFilterLabel').textContent = `⚡ VWAP Filter: ${cfg.vwap_filter ? 'ON' : 'OFF'}`;
            document.getElementById('fundingFilterLabel').textContent = `💰 Funding Filter: ${cfg.funding_filter ? 'ON' : 'OFF'}`;
            document.getElementById('htfFilterLabel').textContent = `🧭 1H Trend: ${cfg.htf_filter ? 'ON' : 'OFF'}`;
            document.getElementById('htfFilterToggleBtn').classList.toggle('active', !!cfg.htf_filter);
            const em = (cfg.entry_mode || 'RELAXED').toUpperCase();
            const emBtn = document.getElementById('entryModeToggleBtn');
            emBtn.className = `btn ${em === 'RELAXED' ? 'btn-sim-on' : 'btn-vwap active'}`;
            document.getElementById('entryModeLabel').textContent = em === 'RELAXED' ? '⚡ Entry: RELAXED' : '🔒 Entry: STRICT';
            document.getElementById('scalpAlertLabel').textContent = `🎯 Strict TG: ${cfg.scalp_alerts ? 'ON' : 'OFF'}`;
          }
          if (d.sim) renderSimulator(d.sim);

          if (Array.isArray(d.alert_history) && d.alert_history.length > 0) {
            const latest = d.alert_history[0];
            const alertKey = `${latest.time}|${latest.pair}|${latest.side}|${latest.tf}`;
            if (!announcedAlertKeys.has(alertKey)) {
              const isFirstLoad = announcedAlertKeys.size === 0 && (d.scans_completed || 0) <= 2;
              announcedAlertKeys.add(alertKey);
              if (!isFirstLoad) {
                const cleanPair = String(latest.pair || '').replace('USDT', '');
                toast(`🔔 ${latest.side}: ${latest.pair} ($${fmtP(latest.price)})`, `Alert! ${latest.side} on ${cleanPair}`);
              }
            }
          }
          if (Array.isArray(d.coins)) {
            coins = d.coins;
            const valid = coins.filter(c => c.rsi != null);
            const scalpHits = valid.filter(c => c.scalpCode === 'SCALP_LONG' || c.scalpCode === 'SCALP_SHORT');
            document.getElementById('kpiScalpCount').textContent = scalpHits.length;
            document.getElementById('kpiScalpSub').textContent = scalpHits.length
              ? scalpHits.map(x => `${x.coin} (${x.scalpCode === 'SCALP_LONG' ? 'LONG' : 'SHORT'})`).join(', ')
              : `RSI 48–62 L / 38–52 S (±${Number(cfg.pullback_pct ?? 0.15).toFixed(2)}%)`;
            document.getElementById('kpiLongCount').textContent = valid.filter(c => c.signal === 'LONG').length;
            document.getElementById('kpiShortCount').textContent = valid.filter(c => c.signal === 'SHORT').length;
            if (valid.length) {
              const s = valid.slice().sort((a, b) => a.rsi - b.rsi);
              document.getElementById('kpiOversoldCoin').textContent = s[0].pair;
              document.getElementById('kpiOversoldRsi').textContent = s[0].rsi.toFixed(2);
              document.getElementById('kpiOversoldPrice').textContent = 'Mark: $' + fmtP(s[0].price);
              const h = s[s.length - 1];
              document.getElementById('kpiOverboughtCoin').textContent = h.pair;
              document.getElementById('kpiOverboughtRsi').textContent = h.rsi.toFixed(2);
              document.getElementById('kpiOverboughtPrice').textContent = 'Mark: $' + fmtP(h.price);
            }
            const priority = { SCALP_LONG: 0, SCALP_SHORT: 0, LONG: 1, SHORT: 1, WATCH_LONG: 2, WATCH_SHORT: 2, BULL_TREND: 3, BEAR_TREND: 3, CHOP: 4, WAIT: 5 };
            const sorted = coins.slice().sort((a, b) => {
              const pa = priority[a.scalpCode] ?? 5;
              const pb = priority[b.scalpCode] ?? 5;
              if (pa !== pb) return pa - pb;
              return (a.rsi ?? 999) - (b.rsi ?? 999);
            });
            document.getElementById('screenerTbody').innerHTML = sorted.map(c => {
              const isShort = c.signal === 'SHORT' || c.scalpCode === 'SCALP_SHORT';
              const tp = c.price ? (isShort ? c.price * 0.9372 : c.price * 1.0628) : null;
              const sl = c.price ? (isShort ? c.price * 1.02 : c.price * 0.98) : null;
              const cls = c.signal === 'LONG' ? 'badge-long' : c.signal === 'SHORT' ? 'badge-short' : 'badge-wait';
              const scalpCls = c.scalpCode === 'SCALP_LONG' ? 'badge-long'
                : c.scalpCode === 'SCALP_SHORT' ? 'badge-short'
                : (c.scalpCode === 'WATCH_LONG' || c.scalpCode === 'WATCH_SHORT') ? 'badge-wait'
                : (c.scalpCode === 'BULL_TREND' || c.scalpCode === 'BEAR_TREND') ? 'badge-cyan'
                : 'badge-neutral';
              const emaBull = c.ema9 != null && c.ema21 != null && c.ema9 >= c.ema21;
              const canDelete = !DEFAULT_SYMS.has(c.coin) && coins.length > 1;
              const delBtn = canDelete ? `<button type="button" class="btn btn-del-coin" data-del-c="${c.coin}" title="Remove coin">×</button>` : '';
              return `<tr>
                <td class="mono text-dim">#${c.sr}</td>
                <td><strong class="mono">${c.pair}</strong>${delBtn}<div class="text-muted" style="font-size:11px;">${c.name}</div></td>
                <td class="text-right mono" style="font-weight:700;">$${fmtP(c.price)}</td>
                <td class="text-right mono ${c.vwapDiffPct >= 0 ? 'text-green' : 'text-red'}">$${fmtP(c.vwap)} (${fmtPct(c.vwapDiffPct)})</td>
                <td class="text-right mono">
                  <span class="${emaBull ? 'text-green' : 'text-red'}">$${fmtP(c.ema9)}</span>
                  <span class="text-dim"> / </span>
                  <span class="text-amber">$${fmtP(c.ema21)}</span>
                </td>
                <td class="text-right mono" style="font-weight:700;">${c.rsi != null ? c.rsi.toFixed(2) : '--'}</td>
                <td class="text-right mono">
                  <span class="${c.adx != null && c.adx >= (cfg.adx_th ?? 20) ? 'text-cyan' : 'text-dim'}" style="font-weight:700;">${c.adx != null ? c.adx.toFixed(1) : '--'}</span>
                  <div style="font-size:10px;">
                    <span class="text-green">+${c.plusDi != null ? c.plusDi.toFixed(0) : '-'}</span>
                    <span class="text-dim">/</span>
                    <span class="text-red">-${c.minusDi != null ? c.minusDi.toFixed(0) : '-'}</span>
                  </div>
                </td>
                <td class="text-center"><span class="badge ${scalpCls}">${c.scalpLabel || 'WAIT'}</span></td>
                <td class="text-center text-muted" style="font-size:11px;">${c.candleNote || '--'}</td>
                <td class="text-center"><span class="badge ${cls}">${c.signal}</span></td>
                <td class="text-right mono text-green">$${fmtP(tp)}</td>
                <td class="text-right mono text-red">$${fmtP(sl)}</td>
                <td class="text-center"><button type="button" class="btn btn-long" data-sim-open="${c.coin}" data-sim-side="LONG">+ Long</button> <button type="button" class="btn btn-short" data-sim-open="${c.coin}" data-sim-side="SHORT">+ Short</button></td>
              </tr>`;
            }).join('');
          }
        } catch {}
      }

      async function pushCfg(patch) {
        await fetch('/api/config', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...patch, rescan: true, force_history: true }) });
        poll();
      }
      async function pushSimCfg(patch) {
        const r = await fetch('/api/sim/config', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(patch) });
        const d = await r.json();
        if (d.ok) toast('Simulator settings updated');
        poll();
      }

      // Screener controls
      document.querySelectorAll('.btn-tf').forEach(b => b.addEventListener('click', () => pushCfg({ timeframe: b.dataset.tf })));
      document.getElementById('longThInput').addEventListener('change', e => pushCfg({ long_th: parseFloat(e.target.value) }));
      document.getElementById('shortThInput').addEventListener('change', e => pushCfg({ short_th: parseFloat(e.target.value) }));
      document.getElementById('pullbackInput').addEventListener('change', e => {
        const v = parseFloat(e.target.value);
        if (!isNaN(v) && v >= 0.05 && v <= 2.0) pushCfg({ pullback_pct: v });
      });
      document.getElementById('adxThInput').addEventListener('change', e => {
        const v = parseFloat(e.target.value);
        if (!isNaN(v) && v >= 5 && v <= 60) pushCfg({ adx_th: v });
      });
      document.getElementById('adxFilterToggleBtn').addEventListener('click', () => pushCfg({ adx_filter: !cfg.adx_filter }));
      document.getElementById('vwapFilterToggleBtn').addEventListener('click', () => pushCfg({ vwap_filter: !cfg.vwap_filter }));
      document.getElementById('fundingFilterToggleBtn').addEventListener('click', () => pushCfg({ funding_filter: !cfg.funding_filter }));
      document.getElementById('htfFilterToggleBtn').addEventListener('click', () => pushCfg({ htf_filter: !cfg.htf_filter }));
      document.getElementById('entryModeToggleBtn').addEventListener('click', () => pushCfg({ entry_mode: (cfg.entry_mode === 'STRICT' ? 'RELAXED' : 'STRICT') }));
      document.getElementById('scalpAlertToggleBtn').addEventListener('click', () => pushCfg({ scalp_alerts: !cfg.scalp_alerts }));

      // Simulator controls
      document.getElementById('simAiToggleBtn').addEventListener('click', () => pushSimCfg({ enabled: !simCfg.enabled }));
      document.getElementById('simMarginInput').addEventListener('change', e => pushSimCfg({ margin: parseFloat(e.target.value) }));
      document.getElementById('simLevInput').addEventListener('change', e => pushSimCfg({ leverage: parseFloat(e.target.value) }));
      document.getElementById('simTpInput').addEventListener('change', e => pushSimCfg({ tp_pct: parseFloat(e.target.value) }));
      document.getElementById('simSlInput').addEventListener('change', e => pushSimCfg({ sl_pct: parseFloat(e.target.value) }));
      document.getElementById('simTslToggleBtn').addEventListener('click', () => pushSimCfg({ tsl_enabled: !simCfg.tsl_enabled }));
      document.getElementById('simTslActInput').addEventListener('change', e => pushSimCfg({ tsl_activation_pct: parseFloat(e.target.value) }));
      document.getElementById('simTslTrailInput').addEventListener('change', e => pushSimCfg({ tsl_trail_pct: parseFloat(e.target.value) }));
      document.getElementById('simPartialToggleBtn').addEventListener('click', () => pushSimCfg({ partial_tp_enabled: !simCfg.partial_tp_enabled }));
      document.getElementById('simPartialPctInput').addEventListener('change', e => pushSimCfg({ partial_tp_pct: parseFloat(e.target.value) }));
      document.getElementById('simMaxPosInput').addEventListener('change', e => pushSimCfg({ max_positions: parseInt(e.target.value, 10) }));
      document.getElementById('simMaxSameDirInput').addEventListener('change', e => pushSimCfg({ max_same_dir: parseInt(e.target.value, 10) }));
      document.getElementById('simMaxDailyLossInput').addEventListener('change', e => pushSimCfg({ max_daily_loss_pct: parseFloat(e.target.value) }));
      document.getElementById('simResumeDailyBtn').addEventListener('click', async () => {
        const r = await fetch('/api/sim/resume-daily', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
        const d = await r.json();
        if (d.ok) toast('▶ Daily Loss Guard cleared — AI resumed for today');
        poll();
      });
      document.getElementById('simInitBalInput').addEventListener('change', e => pushSimCfg({ initial_balance: parseFloat(e.target.value) }));
      document.getElementById('simTriggerSelect').addEventListener('change', e => pushSimCfg({ trigger_mode: e.target.value }));
      document.getElementById('simOnePosCoinBtn').addEventListener('click', () => pushSimCfg({ one_pos_per_coin: !(simCfg.one_pos_per_coin !== false) }));
      document.getElementById('simReverseBtn').addEventListener('click', () => pushSimCfg({ auto_reverse: !simCfg.auto_reverse }));
      document.getElementById('simTgAlertBtn').addEventListener('click', () => pushSimCfg({ tg_sim_alerts: !simCfg.tg_sim_alerts }));

      document.getElementById('simCloseAllBtn').addEventListener('click', async () => {
        const r = await fetch('/api/sim/close', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: 'ALL' }) });
        const d = await r.json();
        toast(d.ok ? `Closed ${d.closed_count || 0} positions` : (d.error || 'Error'));
        poll();
      });

      document.getElementById('simResetBtn').addEventListener('click', async () => {
        const initBal = parseFloat(document.getElementById('simInitBalInput').value) || 1000;
        const r = await fetch('/api/sim/reset', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ initial_balance: initBal }) });
        const d = await r.json();
        if (d.ok) toast(`Simulator Wallet reset to ${fmtMoney(initBal)}`);
        poll();
      });

      // Visual & Voice controls
      document.getElementById('waveDensityBtn').addEventListener('click', () => {
        userUnlockedAudio = true;
        waveDensityIdx = (waveDensityIdx + 1) % WAVE_MODES.length;
        document.getElementById('waveDensityLabel').textContent = `🌊 Density: ${WAVE_MODES[waveDensityIdx]}`;
      });
      document.getElementById('ribbonLightBtn').addEventListener('click', () => {
        userUnlockedAudio = true;
        ribbonLightIdx = (ribbonLightIdx + 1) % LIGHT_MODES.length;
        document.getElementById('ribbonLightLabel').textContent = `💡 Ribbon Light: ${LIGHT_MODES[ribbonLightIdx]}`;
      });
      const voiceBtn = document.getElementById('voiceToggleBtn');
      voiceBtn.addEventListener('click', () => {
        userUnlockedAudio = true;
        voiceEnabled = !voiceEnabled;
        voiceBtn.classList.toggle('active', voiceEnabled);
        document.getElementById('voiceLabel').textContent = `🔊 AI Voice: ${voiceEnabled ? 'ON' : 'OFF'}`;
        if (voiceEnabled) speakAiAlert('AI voice alert system online');
      });
      document.getElementById('tgTestBtn').addEventListener('click', async () => {
        userUnlockedAudio = true;
        const r = await fetch('/api/test-tg', { method: 'POST' });
        const d = await r.json();
        toast(d.ok ? 'Test sent to TG Bots!' : 'Error: ' + d.error, 'Telegram alert test completed');
      });

      // --- MANUAL TP / SL EDIT MODAL LOGIC ---
      const tpslModal = document.getElementById('tpslModal');
      const tpslTpInput = document.getElementById('tpslTpInput');
      const tpslSlInput = document.getElementById('tpslSlInput');

      function updateTpslEstimate() {
        const p = simPositionsCache.find(x => x.id === editingPosId);
        if (!p) return;
        const tp = parseFloat(tpslTpInput.value);
        const sl = parseFloat(tpslSlInput.value);
        const estPnl = (targetPx) => {
          if (isNaN(targetPx) || targetPx <= 0) return null;
          const gross = p.side === 'LONG' ? (targetPx - p.entry) * p.qty : (p.entry - targetPx) * p.qty;
          const roi = p.margin > 0 ? (gross / p.margin) * 100 : 0;
          return `${fmtSignedMoney(gross)} (${fmtPct(roi)})`;
        };
        document.getElementById('tpslEstProfit').textContent = estPnl(tp) || 'OFF';
        document.getElementById('tpslEstLoss').textContent = estPnl(sl) || 'OFF';
      }

      function openTpslModal(posId) {
        const p = simPositionsCache.find(x => x.id === posId);
        if (!p) return;
        editingPosId = posId;
        document.getElementById('tpslPairLabel').textContent = `${p.pair} (${p.side})`;
        document.getElementById('tpslEntryMeta').innerHTML = `<span class="${p.side === 'LONG' ? 'text-green' : 'text-red'}">${p.side}</span> $${fmtP(p.entry)}`;
        document.getElementById('tpslMarkMeta').textContent = '$' + fmtP(p.mark);
        document.getElementById('tpslLiqMeta').textContent = '$' + fmtP(p.liq_price);
        tpslTpInput.value = p.tp_price != null ? Number(p.tp_price.toFixed(p.entry < 1 ? 5 : 2)) : '';
        tpslSlInput.value = p.sl_price != null ? Number(p.sl_price.toFixed(p.entry < 1 ? 5 : 2)) : '';
        updateTpslEstimate();
        tpslModal.classList.add('open');
      }

      function closeTpslModal() { tpslModal.classList.remove('open'); editingPosId = null; }
      document.getElementById('tpslCloseX').addEventListener('click', closeTpslModal);
      document.getElementById('tpslCancelBtn').addEventListener('click', closeTpslModal);
      tpslTpInput.addEventListener('input', updateTpslEstimate);
      tpslSlInput.addEventListener('input', updateTpslEstimate);

      tpslModal.addEventListener('click', e => {
        if (e.target === tpslModal) { closeTpslModal(); return; }
        const p = simPositionsCache.find(x => x.id === editingPosId);
        if (!p) return;
        const dec = p.entry < 1 ? 5 : 2;
        const tpBtn = e.target.closest('[data-tp-pct]');
        if (tpBtn) {
          const pct = parseFloat(tpBtn.dataset.tpPct);
          if (pct === 0) tpslTpInput.value = '';
          else {
            const px = p.side === 'LONG' ? p.entry * (1 + pct / 100) : p.entry * (1 - pct / 100);
            tpslTpInput.value = px.toFixed(dec);
          }
          updateTpslEstimate();
        }
        const slBtn = e.target.closest('[data-sl-pct]');
        if (slBtn) {
          const pct = parseFloat(slBtn.dataset.slPct);
          if (pct === 0) tpslSlInput.value = '';
          else {
            const px = p.side === 'LONG' ? p.entry * (1 - pct / 100) : p.entry * (1 + pct / 100);
            tpslSlInput.value = px.toFixed(dec);
          }
          updateTpslEstimate();
        }
        const beBtn = e.target.closest('[data-sl-preset="BE"]');
        if (beBtn) {
          tpslSlInput.value = p.entry.toFixed(dec);
          updateTpslEstimate();
        }
      });

      document.getElementById('tpslSaveBtn').addEventListener('click', async () => {
        if (!editingPosId) return;
        const tpVal = tpslTpInput.value.trim() === '' ? 0 : parseFloat(tpslTpInput.value);
        const slVal = tpslSlInput.value.trim() === '' ? 0 : parseFloat(tpslSlInput.value);
        const r = await fetch('/api/sim/tpsl', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ id: editingPosId, tp_price: tpVal, sl_price: slVal })
        });
        const d = await r.json();
        if (d.ok) { toast('✅ Manual TP / SL updated!'); closeTpslModal(); poll(); }
        else toast('❌ ' + (d.error || 'Invalid TP / SL'));
      });

      // --- MANUAL ORDER (EXACT SL & TP) MODAL LOGIC ---
      const moModal = document.getElementById('manualOrderModal');
      const moCoinSel = document.getElementById('moCoinSelect');
      const moSideSel = document.getElementById('moSideSelect');
      const moMarginIn = document.getElementById('moMarginInput');
      const moLevIn = document.getElementById('moLevInput');
      const moTpIn = document.getElementById('moTpPriceInput');
      const moSlIn = document.getElementById('moSlPriceInput');

      function refreshMoPreview() {
        const c = coins.find(x => x.coin === moCoinSel.value);
        document.getElementById('moLivePrice').textContent = c && c.price ? '$' + fmtP(c.price) : '--';
        const m = parseFloat(moMarginIn.value) || 0;
        const l = parseFloat(moLevIn.value) || 1;
        document.getElementById('moNotional').textContent = fmtMoney(m * l);
      }

      document.getElementById('simManualOrderBtn').addEventListener('click', () => {
        moCoinSel.innerHTML = coins.map(c => `<option value="${c.coin}">${c.pair}</option>`).join('');
        moMarginIn.value = simCfg.margin || 100;
        moLevIn.value = simCfg.leverage || 5;
        moTpIn.value = '';
        moSlIn.value = '';
        refreshMoPreview();
        moModal.classList.add('open');
      });
      function closeMoModal() { moModal.classList.remove('open'); }
      document.getElementById('moCloseX').addEventListener('click', closeMoModal);
      document.getElementById('moCancelBtn').addEventListener('click', closeMoModal);
      moModal.addEventListener('click', e => { if (e.target === moModal) closeMoModal(); });
      moCoinSel.addEventListener('change', refreshMoPreview);
      moMarginIn.addEventListener('input', refreshMoPreview);
      moLevIn.addEventListener('input', refreshMoPreview);

      document.getElementById('moSubmitBtn').addEventListener('click', async () => {
        const payload = {
          coin: moCoinSel.value,
          side: moSideSel.value,
          margin: parseFloat(moMarginIn.value) || simCfg.margin,
          leverage: parseFloat(moLevIn.value) || simCfg.leverage,
          tp_price: moTpIn.value.trim() !== '' ? parseFloat(moTpIn.value) : null,
          sl_price: moSlIn.value.trim() !== '' ? parseFloat(moSlIn.value) : null,
        };
        const r = await fetch('/api/sim/open', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload)
        });
        const d = await r.json();
        if (d.ok) { toast(`🚀 Opened ${payload.side} ${payload.coin}USDT`); closeMoModal(); poll(); }
        else toast('❌ ' + (d.error || 'Could not open order'));
      });

      // --- BINANCE DEMO LOGIN GATE + API MODAL & MODE SWITCH ---
      const DEMO_TOK_KEY = 'jarvis_binance_demo_token';
      let demoAuthToken = sessionStorage.getItem(DEMO_TOK_KEY) || '';
      let pendingDemoAction = null;

      const demoLoginModal = document.getElementById('demoLoginModal');
      const demoLoginUser = document.getElementById('demoLoginUser');
      const demoLoginPass = document.getElementById('demoLoginPass');
      const demoLoginErr = document.getElementById('demoLoginErr');

      const demoModal = document.getElementById('demoApiModal');
      const demoBaseIn = document.getElementById('demoBaseUrlInput');
      const demoKeyIn = document.getElementById('demoApiKeyInput');
      const demoSecIn = document.getElementById('demoApiSecretInput');

      function demoHeaders() {
        const h = { 'Content-Type': 'application/json' };
        if (demoAuthToken) h['X-Demo-Token'] = demoAuthToken;
        return h;
      }

      function clearDemoAuth() {
        demoAuthToken = '';
        sessionStorage.removeItem(DEMO_TOK_KEY);
      }

      function requireDemoAuth(actionFn) {
        if (demoAuthToken) { actionFn(); return; }
        pendingDemoAction = actionFn;
        demoLoginErr.style.display = 'none';
        demoLoginUser.value = '';
        demoLoginPass.value = '';
        demoLoginModal.classList.add('open');
        setTimeout(() => demoLoginUser.focus(), 50);
      }

      function closeLoginModal() { demoLoginModal.classList.remove('open'); pendingDemoAction = null; }
      document.getElementById('demoLoginCloseX').addEventListener('click', closeLoginModal);
      document.getElementById('demoLoginCancelBtn').addEventListener('click', closeLoginModal);
      demoLoginModal.addEventListener('click', e => { if (e.target === demoLoginModal) closeLoginModal(); });

      async function submitDemoLogin() {
        const user_id = demoLoginUser.value.trim();
        const password = demoLoginPass.value.trim();
        if (!user_id || !password) {
          demoLoginErr.textContent = 'User ID aur Password dono enter karein';
          demoLoginErr.style.display = '';
          return;
        }
        const r = await fetch('/api/sim/demo-auth', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ user_id, password })
        });
        const d = await r.json();
        if (d.ok && d.token) {
          demoAuthToken = d.token;
          sessionStorage.setItem(DEMO_TOK_KEY, demoAuthToken);
          const nextFn = pendingDemoAction;
          closeLoginModal();
          toast('🔓 Binance Demo Unlocked!');
          if (typeof nextFn === 'function') nextFn();
        } else {
          demoLoginErr.textContent = '❌ ' + (d.error || 'Invalid User ID or Password');
          demoLoginErr.style.display = '';
        }
      }
      document.getElementById('demoLoginSubmitBtn').addEventListener('click', submitDemoLogin);
      demoLoginPass.addEventListener('keydown', e => { if (e.key === 'Enter') submitDemoLogin(); });
      demoLoginUser.addEventListener('keydown', e => { if (e.key === 'Enter') demoLoginPass.focus(); });

      function refreshDemoModalUi() {
        const d = simDemoInfo || {};
        demoBaseIn.value = d.base_url || 'https://testnet.binancefuture.com';
        document.getElementById('demoKeyHint').textContent = d.configured ? `Saved: ${d.masked_key}${d.from_env ? ' (ENV)' : ''}` : 'Not set';
        const stEl = document.getElementById('demoModalStatus');
        if (d.connected) { stEl.textContent = '✅ Connected'; stEl.className = 'text-green'; }
        else if (d.configured) { stEl.textContent = '⚠️ Key Saved (Untested/Err)'; stEl.className = 'text-amber'; }
        else { stEl.textContent = 'Not Configured'; stEl.className = 'text-dim'; }
        document.getElementById('demoModalBal').textContent = d.usdt_balance != null ? `${fmtMoney(d.usdt_balance)} (Avail ${fmtMoney(d.usdt_available)})` : '--';
        const errEl = document.getElementById('demoModalErr');
        if (d.last_error) { errEl.textContent = 'Last error: ' + d.last_error; errEl.style.display = ''; }
        else { errEl.style.display = 'none'; }
      }

      function openDemoApiModal() {
        demoKeyIn.value = '';
        demoSecIn.value = '';
        refreshDemoModalUi();
        demoModal.classList.add('open');
      }

      document.getElementById('simDemoKeyBtn').addEventListener('click', () => {
        requireDemoAuth(openDemoApiModal);
      });
      function closeDemoModal() { demoModal.classList.remove('open'); }
      document.getElementById('demoCloseX').addEventListener('click', closeDemoModal);
      demoModal.addEventListener('click', e => { if (e.target === demoModal) closeDemoModal(); });

      async function doSwitchMode(target) {
        if (target === 'BINANCE_DEMO' && !(simDemoInfo && simDemoInfo.configured)) {
          openDemoApiModal();
          toast('Pehle Binance Testnet API Key & Secret enter karein');
          return;
        }
        const r = await fetch('/api/sim/config', {
          method: 'POST', headers: demoHeaders(),
          body: JSON.stringify({ exec_mode: target })
        });
        const d = await r.json();
        if (r.status === 401 || d.auth_required) {
          clearDemoAuth();
          requireDemoAuth(() => doSwitchMode(target));
          return;
        }
        if (d.ok) toast(target === 'BINANCE_DEMO' ? '🟡 Switched to BINANCE DEMO API mode!' : '💻 Switched to LOCAL SIM mode');
        else toast('❌ ' + (d.error || 'Could not switch mode'));
        poll();
      }

      document.getElementById('simModeSwitchBtn').addEventListener('click', () => {
        const target = simCfg.exec_mode === 'BINANCE_DEMO' ? 'LOCAL' : 'BINANCE_DEMO';
        if (target === 'BINANCE_DEMO') requireDemoAuth(() => doSwitchMode(target));
        else doSwitchMode(target);
      });

      document.getElementById('demoSaveBtn').addEventListener('click', async () => {
        const payload = {
          base_url: demoBaseIn.value.trim(),
          api_key: demoKeyIn.value.trim(),
          api_secret: demoSecIn.value.trim(),
          activate: true
        };
        const r = await fetch('/api/sim/demo-config', {
          method: 'POST', headers: demoHeaders(),
          body: JSON.stringify(payload)
        });
        const d = await r.json();
        if (r.status === 401 || d.auth_required) {
          closeDemoModal(); clearDemoAuth(); requireDemoAuth(openDemoApiModal); return;
        }
        if (d.sim && d.sim.demo) simDemoInfo = d.sim.demo;
        refreshDemoModalUi();
        if (d.connected) { toast('✅ Binance Demo API Connected & Activated!'); closeDemoModal(); }
        else toast('⚠️ Saved, but connection check: ' + (d.message || 'Check keys/region'));
        poll();
      });

      document.getElementById('demoTestBtn').addEventListener('click', async () => {
        const r = await fetch('/api/sim/demo-test', { method: 'POST', headers: demoHeaders(), body: '{}' });
        const d = await r.json();
        if (r.status === 401 || d.auth_required) {
          closeDemoModal(); clearDemoAuth(); requireDemoAuth(openDemoApiModal); return;
        }
        if (d.sim && d.sim.demo) simDemoInfo = d.sim.demo;
        refreshDemoModalUi();
        toast(d.ok ? '✅ ' + d.message : '❌ ' + (d.message || 'Connection failed'));
        poll();
      });

      document.getElementById('demoClearBtn').addEventListener('click', async () => {
        const r = await fetch('/api/sim/demo-config', {
          method: 'POST', headers: demoHeaders(),
          body: JSON.stringify({ clear_keys: true })
        });
        const d = await r.json();
        if (r.status === 401 || d.auth_required) {
          closeDemoModal(); clearDemoAuth(); requireDemoAuth(openDemoApiModal); return;
        }
        if (d.sim && d.sim.demo) simDemoInfo = d.sim.demo;
        refreshDemoModalUi();
        toast('🗑 Demo API keys cleared — switched to Local Sim');
        poll();
      });

      document.getElementById('demoLockBtn').addEventListener('click', async () => {
        await fetch('/api/sim/demo-logout', { method: 'POST', headers: demoHeaders(), body: '{}' });
        clearDemoAuth();
        closeDemoModal();
        toast('🔒 Binance Demo locked');
      });

      // Delegated clicks for Coin Delete, Manual Sim Open, Edit TP/SL, Sim Close
      document.addEventListener('click', async e => {
        const delBtn = e.target.closest('[data-del-c]');
        if (delBtn) { removeCustomCoin(delBtn.dataset.delC); return; }

        const openBtn = e.target.closest('[data-sim-open]');
        if (openBtn) {
          userUnlockedAudio = true;
          const coin = openBtn.dataset.simOpen;
          const side = openBtn.dataset.simSide;
          const r = await fetch('/api/sim/open', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ coin, side })
          });
          const d = await r.json();
          if (d.ok) toast(`Opened ${side} ${coin}USDT ($${simCfg.margin} • ${simCfg.leverage}x)`);
          else toast(d.error || 'Could not open position');
          poll();
          return;
        }

        const tpslBtn = e.target.closest('[data-sim-tpsl]');
        if (tpslBtn) { openTpslModal(tpslBtn.dataset.simTpsl); return; }

        const closeBtn = e.target.closest('[data-sim-close]');
        if (closeBtn) {
          const r = await fetch('/api/sim/close', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id: closeBtn.dataset.simClose })
          });
          const d = await r.json();
          if (!d.ok) toast(d.error || 'Close failed');
          poll();
        }
      });

      // Transformers Live Wave Background
      (function initTransformersWaveBg() {
        const canvas = document.getElementById('waveBgCanvas');
        if (!canvas) return;
        const ctx = canvas.getContext('2d');
        let w = 0, h = 0, dpr = Math.min(window.devicePixelRatio || 1, 2), t = 0;

        function resize() {
          w = window.innerWidth; h = window.innerHeight;
          canvas.width = Math.max(1, w) * dpr; canvas.height = Math.max(1, h) * dpr;
          ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        }
        function getDensitySettings() {
          const mode = WAVE_MODES[waveDensityIdx] || 'HIGH';
          if (mode === 'LOW') return { ribbonCount: 2, gridStep: 112, sparkCount: 4, ampScale: 0.72 };
          if (mode === 'MED') return { ribbonCount: 4, gridStep: 84, sparkCount: 7, ampScale: 0.90 };
          return { ribbonCount: 6, gridStep: 60, sparkCount: 12, ampScale: 1.12 };
        }
        function getLightSettings() {
          const mode = LIGHT_MODES[ribbonLightIdx] || 'HIGH';
          if (mode === 'LOW') return { alphaScale: 0.35, widthScale: 0.75, glowScale: 0.35 };
          if (mode === 'MED') return { alphaScale: 0.68, widthScale: 0.92, glowScale: 0.70 };
          return { alphaScale: 1.0, widthScale: 1.15, glowScale: 1.25 };
        }
        function rgbaWithScale(rgb, baseAlpha, scale) {
          return `rgba(${rgb}, ${Math.max(0.03, Math.min(1, baseAlpha * scale)).toFixed(3)})`;
        }
        function drawWaveRibbon(baseY, amp, freq, speed, phase, rgb, baseAlpha, lineW, glowBlur, light) {
          ctx.save(); ctx.beginPath();
          for (let x = 0; x <= w + 4; x += 4) {
            const normX = x / Math.max(1, w);
            const env = Math.pow(Math.sin(normX * Math.PI), 0.52);
            const surge = 1 + 0.42 * Math.sin(normX * 8 - t * speed * 1.7);
            const y = baseY + Math.sin(x * freq + t * speed + phase) * amp * env * surge + Math.cos(x * freq * 2.2 - t * speed * 1.4 + phase) * (amp * 0.42) * env;
            if (x === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
          }
          const strokeCol = rgbaWithScale(rgb, baseAlpha, light.alphaScale);
          ctx.strokeStyle = strokeCol; ctx.lineWidth = Math.max(1, lineW * light.widthScale);
          if (glowBlur > 0 && light.glowScale > 0.05) { ctx.shadowColor = strokeCol; ctx.shadowBlur = glowBlur * light.glowScale; }
          ctx.stroke(); ctx.restore();
        }
        resize(); window.addEventListener('resize', resize);
        function frame() {
          t += 0.028; ctx.clearRect(0, 0, w, h);
          const density = getDensitySettings(), light = getLightSettings();
          const bgGrad = ctx.createLinearGradient(0, 0, 0, h);
          bgGrad.addColorStop(0, '#020712'); bgGrad.addColorStop(0.5, '#04142b'); bgGrad.addColorStop(1, '#020610');
          ctx.fillStyle = bgGrad; ctx.fillRect(0, 0, w, h);
          ctx.strokeStyle = rgbaWithScale('103, 232, 249', 0.08, light.alphaScale); ctx.lineWidth = 1; ctx.beginPath();
          for (let gx = 0; gx < w; gx += density.gridStep) { ctx.moveTo(gx, 0); ctx.lineTo(gx, h); }
          for (let gy = 0; gy < h; gy += density.gridStep) { ctx.moveTo(0, gy); ctx.lineTo(w, gy); }
          ctx.stroke();
          const midY = h * 0.54;
          const ribbons = [
            { y: midY, amp: 118 * density.ampScale, freq: 0.0110, spd: 3.0, ph: 2.2, rgb: '125, 211, 252', a: 0.96, lw: 3.4, gl: 28 },
            { y: midY + 55, amp: 88 * density.ampScale, freq: 0.0095, spd: -2.2, ph: 3.3, rgb: '52, 211, 153', a: 0.80, lw: 2.8, gl: 22 },
            { y: midY - 55, amp: 88 * density.ampScale, freq: 0.0090, spd: 2.4, ph: 1.1, rgb: '103, 232, 249', a: 0.80, lw: 2.8, gl: 22 },
            { y: midY + 110, amp: 64 * density.ampScale, freq: 0.0075, spd: -1.7, ph: 4.4, rgb: '192, 132, 252', a: 0.62, lw: 2.2, gl: 16 },
            { y: midY - 110, amp: 62 * density.ampScale, freq: 0.0070, spd: 1.9, ph: 0.0, rgb: '34, 211, 238', a: 0.60, lw: 2.2, gl: 16 },
            { y: midY + 155, amp: 46 * density.ampScale, freq: 0.0062, spd: 1.4, ph: 5.1, rgb: '56, 189, 248', a: 0.48, lw: 1.8, gl: 12 },
          ];
          for (let i = 0; i < Math.min(density.ribbonCount, ribbons.length); i++) {
            const rb = ribbons[i]; drawWaveRibbon(rb.y, rb.amp, rb.freq, rb.spd, rb.ph, rb.rgb, rb.a, rb.lw, rb.gl, light);
          }
          requestAnimationFrame(frame);
        }
        requestAnimationFrame(frame);
      })();

      poll();
      setInterval(poll, 1500);
    })();
  </script>
</body>
</html>
"""


# =============================================================================
# 9. HTTP SERVER ROUTES
# =============================================================================
class WebTerminalHandler(BaseHTTPRequestHandler):
    def _send_json(self, payload: dict, status: int = 200):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, html_str: str):
        html_bytes = html_str.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(html_bytes)))
        self.end_headers()
        self.wfile.write(html_bytes)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/health":
            with STATE_LOCK:
                txt = f"OK | Scans: {SHARED_STATE['scans_completed']} | Alerts: {SHARED_STATE['alerts_sent']} | SimPos: {len(SIM_STATE['positions'])}\n".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(txt)))
            self.end_headers()
            self.wfile.write(txt)
            return
        if path == "/api/sim/export-csv":
            with STATE_LOCK:
                hist = list(SIM_STATE["history"])
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(["Closed Time", "Pair", "Side", "Source", "Exec Mode", "Entry", "Exit", "Margin ($)", "Leverage", "Notional ($)", "Fees ($)", "Net PnL ($)", "ROI (%)", "Exit Reason"])
            for h in hist:
                writer.writerow([
                    h.get("closed_at", ""), h.get("pair", ""), h.get("side", ""), h.get("source", ""),
                    h.get("exec_mode", "LOCAL"), h.get("entry", ""), h.get("exit", ""), h.get("margin", ""),
                    h.get("leverage", ""), h.get("notional", ""), h.get("fees", ""), h.get("net_pnl", ""),
                    h.get("roi_pct", ""), h.get("reason", ""),
                ])
            csv_bytes = buf.getvalue().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="trade_dojo_history.csv"')
            self.send_header("Content-Length", str(len(csv_bytes)))
            self.end_headers()
            self.wfile.write(csv_bytes)
            return
        if path == "/api/state":
            active_list = get_active_coins_snapshot()
            sim_snap = get_sim_snapshot()
            with STATE_LOCK:
                snapshot = {
                    "started_at": SHARED_STATE["started_at"],
                    "last_scan": SHARED_STATE["last_scan"],
                    "active_feed": SHARED_STATE["active_feed"],
                    "poll_interval_sec": POLL_INTERVAL_SEC,
                    "scans_completed": SHARED_STATE["scans_completed"],
                    "alerts_sent": SHARED_STATE["alerts_sent"],
                    "tg_configured": SHARED_STATE["tg_configured"],
                    "config": dict(CONFIG),
                    "active_coins": active_list,
                    "coins": list(SHARED_STATE["coins"]),
                    "alert_history": list(SHARED_STATE["alert_history"]),
                    "sim": sim_snap,
                }
            self._send_json(snapshot)
            return
        self._send_html(DASHBOARD_HTML)

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def do_POST(self):
        path = urlparse(self.path).path
        content_len = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(content_len) if content_len > 0 else b"{}"
        try:
            body = json.loads(raw_body.decode("utf-8"))
        except Exception:
            body = {}

        if path == "/api/coins":
            action = str(body.get("action", "add")).strip().lower()
            if action == "remove":
                target_sym = re.sub(r"[^A-Za-z0-9]", "", str(body.get("symbol", ""))).upper()
                with STATE_LOCK:
                    if len(ACTIVE_COINS) <= 1:
                        self._send_json({"ok": False, "error": "At least 1 coin must stay active"}, status=400)
                        return
                    before = len(ACTIVE_COINS)
                    ACTIVE_COINS[:] = [c for c in ACTIVE_COINS if c["coin"] != target_sym]
                    if len(ACTIVE_COINS) == before:
                        self._send_json({"ok": False, "error": f"{target_sym} not found"}, status=404)
                        return
                    SHARED_STATE["coins"] = [r for r in SHARED_STATE["coins"] if r.get("coin") != target_sym]
                FORCE_HISTORY_SYNC.set()
                RESCAN_EVENT.set()
                self._send_json({"ok": True, "active_coins": get_active_coins_snapshot()})
                return

            entry = normalize_coin_entry(body.get("symbol", ""), body.get("name", ""))
            if not entry:
                self._send_json({"ok": False, "error": "Enter a valid coin symbol (e.g. XRP, DOGE, SUI)"}, status=400)
                return

            with STATE_LOCK:
                existing = next((c for c in ACTIVE_COINS if c["coin"] == entry["coin"]), None)
                if not existing:
                    ACTIVE_COINS.append(entry)

            FORCE_HISTORY_SYNC.set()
            RESCAN_EVENT.set()
            self._send_json({"ok": True, "added": entry, "active_coins": get_active_coins_snapshot()})
            return

        if path == "/api/config":
            with STATE_LOCK:
                if body.get("timeframe") in TF_MS:
                    CONFIG["timeframe"] = body["timeframe"]
                if "long_th" in body:
                    v = float(body["long_th"])
                    if 10 <= v <= 55:
                        CONFIG["long_th"] = v
                if "short_th" in body:
                    v = float(body["short_th"])
                    if 45 <= v <= 90:
                        CONFIG["short_th"] = v
                if "pullback_pct" in body:
                    v = float(body["pullback_pct"])
                    if 0.05 <= v <= 2.0:
                        CONFIG["pullback_pct"] = round(v, 3)
                if "adx_th" in body:
                    v = float(body["adx_th"])
                    if 5.0 <= v <= 60.0:
                        CONFIG["adx_th"] = round(v, 1)
                if "adx_filter" in body:
                    CONFIG["adx_filter"] = bool(body["adx_filter"])
                if "vwap_filter" in body:
                    CONFIG["vwap_filter"] = bool(body["vwap_filter"])
                if "funding_filter" in body:
                    CONFIG["funding_filter"] = bool(body["funding_filter"])
                if "htf_filter" in body:
                    CONFIG["htf_filter"] = bool(body["htf_filter"])
                if body.get("entry_mode") in ("RELAXED", "STRICT"):
                    CONFIG["entry_mode"] = body["entry_mode"]
                if "scalp_alerts" in body:
                    CONFIG["scalp_alerts"] = bool(body["scalp_alerts"])
                cfg_copy = dict(CONFIG)

            if body.get("force_history"):
                FORCE_HISTORY_SYNC.set()
            if body.get("rescan"):
                RESCAN_EVENT.set()
            self._send_json({"ok": True, "config": cfg_copy})
            return

        if path == "/api/sim/config":
            with STATE_LOCK:
                if "enabled" in body:
                    SIM_CONFIG["enabled"] = bool(body["enabled"])
                if body.get("exec_mode") in ("LOCAL", "BINANCE_DEMO"):
                    if body["exec_mode"] == "BINANCE_DEMO":
                        tok = (self.headers.get("X-Demo-Token") or body.get("demo_token") or "").strip()
                        if tok not in DEMO_AUTH_TOKENS:
                            self._send_json({"ok": False, "auth_required": True, "error": "Binance Demo login required"}, status=401)
                            return
                        if not (BINANCE_DEMO_CONFIG["api_key"] and BINANCE_DEMO_CONFIG["api_secret"]):
                            self._send_json({"ok": False, "error": "Add Binance Testnet API Key & Secret first"}, status=400)
                            return
                    SIM_CONFIG["exec_mode"] = body["exec_mode"]
                if "margin" in body:
                    v = float(body["margin"])
                    if 1.0 <= v <= 1_000_000.0:
                        SIM_CONFIG["margin"] = round(v, 2)
                if "leverage" in body:
                    v = float(body["leverage"])
                    if 1.0 <= v <= 100.0:
                        SIM_CONFIG["leverage"] = round(v, 2)
                if "tp_pct" in body:
                    v = float(body["tp_pct"])
                    if 0.1 <= v <= 200.0:
                        SIM_CONFIG["tp_pct"] = round(v, 2)
                if "sl_pct" in body:
                    v = float(body["sl_pct"])
                    if 0.1 <= v <= 95.0:
                        SIM_CONFIG["sl_pct"] = round(v, 2)
                if "tsl_enabled" in body:
                    SIM_CONFIG["tsl_enabled"] = bool(body["tsl_enabled"])
                if "tsl_activation_pct" in body:
                    v = float(body["tsl_activation_pct"])
                    if 0.0 <= v <= 100.0:
                        SIM_CONFIG["tsl_activation_pct"] = round(v, 2)
                if "tsl_trail_pct" in body:
                    v = float(body["tsl_trail_pct"])
                    if 0.1 <= v <= 50.0:
                        SIM_CONFIG["tsl_trail_pct"] = round(v, 2)
                if "partial_tp_enabled" in body:
                    SIM_CONFIG["partial_tp_enabled"] = bool(body["partial_tp_enabled"])
                if "partial_tp_pct" in body:
                    v = float(body["partial_tp_pct"])
                    if 0.2 <= v <= 50.0:
                        SIM_CONFIG["partial_tp_pct"] = round(v, 2)
                if "native_tpsl" in body:
                    SIM_CONFIG["native_tpsl"] = bool(body["native_tpsl"])
                if "max_positions" in body:
                    v = int(body["max_positions"])
                    if 1 <= v <= 20:
                        SIM_CONFIG["max_positions"] = v
                if "max_same_dir" in body:
                    v = int(body["max_same_dir"])
                    if 0 <= v <= 20:
                        SIM_CONFIG["max_same_dir"] = v
                if "max_daily_loss_pct" in body:
                    v = float(body["max_daily_loss_pct"])
                    if 0.0 <= v <= 100.0:
                        SIM_CONFIG["max_daily_loss_pct"] = round(v, 2)
                        if v == 0.0:
                            SIM_STATE["daily_loss_halted"] = False
                if "initial_balance" in body:
                    v = float(body["initial_balance"])
                    if 10.0 <= v <= 10_000_000.0:
                        SIM_CONFIG["initial_balance"] = round(v, 2)
                if body.get("trigger_mode") in ("ALL", "SCALP_ONLY", "RSI_ONLY"):
                    SIM_CONFIG["trigger_mode"] = body["trigger_mode"]
                if "one_pos_per_coin" in body:
                    SIM_CONFIG["one_pos_per_coin"] = bool(body["one_pos_per_coin"])
                if "auto_reverse" in body:
                    SIM_CONFIG["auto_reverse"] = bool(body["auto_reverse"])
                if "tg_sim_alerts" in body:
                    SIM_CONFIG["tg_sim_alerts"] = bool(body["tg_sim_alerts"])
                scfg_copy = dict(SIM_CONFIG)
            save_persisted_state()
            self._send_json({"ok": True, "config": scfg_copy})
            return

        if path == "/api/sim/open":
            coin = str(body.get("coin", "")).upper().strip()
            side = str(body.get("side", "LONG")).upper().strip()
            with STATE_LOCK:
                row = next((r for r in SHARED_STATE["coins"] if r.get("coin") == coin), None)
            if not row or not row.get("price"):
                self._send_json({"ok": False, "error": f"Live price not ready for {coin}"}, status=400)
                return
            ok, msg, pos = open_sim_position(
                coin=row["coin"],
                pair=row["pair"],
                side=side,
                entry_price=float(row["price"]),
                source="MANUAL",
                reason="Manual Dojo Trade",
                custom_margin=body.get("margin"),
                custom_leverage=body.get("leverage"),
                custom_tp_pct=body.get("tp_pct"),
                custom_sl_pct=body.get("sl_pct"),
                custom_tp_price=float(body["tp_price"]) if body.get("tp_price") not in (None, "") else None,
                custom_sl_price=float(body["sl_price"]) if body.get("sl_price") not in (None, "") else None,
            )
            self._send_json({"ok": ok, "error": None if ok else msg, "position": pos}, status=200 if ok else 400)
            return

        if path == "/api/sim/tpsl":
            pid = str(body.get("id", "")).strip()
            tp_val = body.get("tp_price", None)
            sl_val = body.get("sl_price", None)
            ok, msg, pos = update_sim_position_tpsl(pid, tp_price=tp_val, sl_price=sl_val)
            self._send_json({"ok": ok, "error": None if ok else msg, "position": pos}, status=200 if ok else 400)
            return

        if path == "/api/sim/close":
            pid = str(body.get("id", "")).strip()
            if pid == "ALL":
                with STATE_LOCK:
                    all_ids = [p["id"] for p in SIM_STATE["positions"]]
                closed = 0
                for item_id in all_ids:
                    ok, _, _ = close_sim_position(item_id, reason="MANUAL CLOSE ALL")
                    if ok:
                        closed += 1
                self._send_json({"ok": True, "closed_count": closed})
                return
            ok, msg, rec = close_sim_position(pid, reason="MANUAL")
            self._send_json({"ok": ok, "error": None if ok else msg, "closed": rec}, status=200 if ok else 404)
            return

        if path == "/api/sim/reset":
            with STATE_LOCK:
                init_bal = float(body.get("initial_balance", SIM_CONFIG["initial_balance"]))
                if init_bal < 10.0:
                    init_bal = 1000.0
                SIM_CONFIG["initial_balance"] = round(init_bal, 2)
                SIM_STATE["balance"] = round(init_bal, 2)
                SIM_STATE["peak_equity"] = round(init_bal, 2)
                SIM_STATE["max_drawdown_pct"] = 0.0
                SIM_STATE["daily_date"] = now_ist_date()
                SIM_STATE["daily_realized_pnl"] = 0.0
                SIM_STATE["daily_loss_halted"] = False
                SIM_STATE["realized_pnl"] = 0.0
                SIM_STATE["gross_profit"] = 0.0
                SIM_STATE["gross_loss"] = 0.0
                SIM_STATE["total_fees"] = 0.0
                SIM_STATE["wins"] = 0
                SIM_STATE["losses"] = 0
                SIM_STATE["positions"] = []
                SIM_STATE["history"] = []
                SIM_STATE["last_close_ts"] = {}
                SIM_STATE["latest_event"] = None
            save_persisted_state()
            self._send_json({"ok": True, "sim": get_sim_snapshot()})
            return

        if path == "/api/sim/demo-auth":
            uid = str(body.get("user_id", "")).strip()
            pwd = str(body.get("password", "")).strip()
            valid_u = hmac.compare_digest(uid, DEMO_AUTH_CONFIG["user_id"])
            valid_p = hmac.compare_digest(pwd, DEMO_AUTH_CONFIG["password"])
            if not (valid_u and valid_p):
                self._send_json({"ok": False, "error": "Invalid User ID or Password"}, status=401)
                return
            tok = secrets.token_hex(24)
            with STATE_LOCK:
                DEMO_AUTH_TOKENS.add(tok)
                if len(DEMO_AUTH_TOKENS) > 50:
                    DEMO_AUTH_TOKENS.pop()
            self._send_json({"ok": True, "token": tok, "message": "Unlocked Binance Demo"})
            return

        if path == "/api/sim/demo-logout":
            tok = (self.headers.get("X-Demo-Token") or body.get("demo_token") or "").strip()
            if tok:
                with STATE_LOCK:
                    DEMO_AUTH_TOKENS.discard(tok)
            self._send_json({"ok": True})
            return

        if path == "/api/sim/demo-config":
            if not _verify_demo_token(self.headers, body):
                self._send_json({"ok": False, "auth_required": True, "error": "Login required for Binance Demo"}, status=401)
                return
            with STATE_LOCK:
                if "api_key" in body and str(body["api_key"]).strip():
                    BINANCE_DEMO_CONFIG["api_key"] = str(body["api_key"]).strip()
                    BINANCE_DEMO_CONFIG["from_env"] = False
                if "api_secret" in body and str(body["api_secret"]).strip():
                    BINANCE_DEMO_CONFIG["api_secret"] = str(body["api_secret"]).strip()
                    BINANCE_DEMO_CONFIG["from_env"] = False
                if "base_url" in body and str(body["base_url"]).strip():
                    url_val = str(body["base_url"]).strip().rstrip("/")
                    if url_val.startswith("https://"):
                        BINANCE_DEMO_CONFIG["base_url"] = url_val
                        DEMO_STEP_CACHE.clear()
                if body.get("clear_keys"):
                    BINANCE_DEMO_CONFIG["api_key"] = ""
                    BINANCE_DEMO_CONFIG["api_secret"] = ""
                    BINANCE_DEMO_CONFIG["from_env"] = False
                    DEMO_STATUS["connected"] = False
                    DEMO_STATUS["usdt_balance"] = None
                    DEMO_STATUS["usdt_available"] = None
                    SIM_CONFIG["exec_mode"] = "LOCAL"
                elif body.get("activate"):
                    if BINANCE_DEMO_CONFIG["api_key"] and BINANCE_DEMO_CONFIG["api_secret"]:
                        SIM_CONFIG["exec_mode"] = "BINANCE_DEMO"
            ok_conn, st_snap, msg_conn = (False, {}, "Keys cleared")
            if BINANCE_DEMO_CONFIG["api_key"] and BINANCE_DEMO_CONFIG["api_secret"]:
                ok_conn, st_snap, msg_conn = demo_test_connection()
            self._send_json({"ok": True, "connected": ok_conn, "message": msg_conn, "demo": st_snap, "sim": get_sim_snapshot()})
            return

        if path == "/api/sim/demo-test":
            if not _verify_demo_token(self.headers, body):
                self._send_json({"ok": False, "auth_required": True, "error": "Login required for Binance Demo"}, status=401)
                return
            ok_conn, st_snap, msg_conn = demo_test_connection()
            self._send_json({"ok": ok_conn, "message": msg_conn, "demo": st_snap, "sim": get_sim_snapshot()}, status=200 if ok_conn else 400)
            return

        if path == "/api/sim/resume-daily":
            with STATE_LOCK:
                SIM_STATE["daily_loss_halted"] = False
                SIM_STATE["daily_realized_pnl"] = 0.0
                SIM_STATE["daily_date"] = now_ist_date()
            self._send_json({"ok": True, "sim": get_sim_snapshot()})
            return

        if path == "/api/test-tg":
            with STATE_LOCK:
                cfg = dict(CONFIG)
            ok, err = send_telegram(
                f"✅ <b>Strict 15m Terminal + Trade Dojo Sim Test OK!</b>\n"
                f"TF: <b>{cfg['timeframe'].upper()}</b> | Pullback: <b>±{cfg['pullback_pct']:.2f}%</b>\n"
                f"⏰ {now_ist_str()}"
            )
            self._send_json({"ok": ok, "error": None if ok else err})
            return

        self._send_json({"ok": False, "error": "Not found"}, status=404)

    def log_message(self, format, *args):
        return


def main():
    load_persisted_state()
    if CONFIG["timeframe"] not in TF_MS:
        print(f"[ERROR] Unsupported TIMEFRAME: {CONFIG['timeframe']}")
        sys.exit(1)

    t = threading.Thread(target=scanner_worker, daemon=True)
    t.start()

    if SEND_STARTUP_MSG:
        send_telegram(
            f"✅ <b>Strict 15m Terminal + Trade Dojo AI Simulator Started!</b>\n"
            f"TF: <b>{CONFIG['timeframe'].upper()}</b> | Margin: <b>${SIM_CONFIG['margin']}</b> ({SIM_CONFIG['leverage']}x)\n"
            f"⏰ {now_ist_str()}"
        )

    server = ThreadingHTTPServer(("0.0.0.0", PORT), WebTerminalHandler)
    print(f"[{now_ist_str()}] Strict 15m + Trade Dojo render_bot.py listening on port {PORT}")
    server.serve_forever()


if __name__ == "__main__":
    main()

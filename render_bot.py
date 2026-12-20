#!/usr/bin/env python3
"""
Combined VWAP + 9/21 EMA + 14-RSI + Traditional Pivot Scalping Terminal (`render_bot.py`)
------------------------------------------------------------------------------------
- Starts with 3 Core Coins (BTC, ETH, SOL) + Custom Search & Type Coin Manager
- Click any coin row to open a live TradingView Chart Modal + Pivot/EMA/RSI strip
- Strict 15m Pullback + Closed-Candle Momentum / Rejection Confirmation
- Traditional (Floor) Pivot Points (P, R1-R3, S1-S3) from Previous UTC Day
- High-Contrast Transformers-Style Live Wave Background + Transparent Rows/Columns
- Interactive Wave Density & Ribbon Light Toggles + AI Voice Alert + 24/7 TG Alerts
"""

import os
import re
import sys
import json
import time
import math
import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse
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
    "pullback_pct": float(os.getenv("PULLBACK_PCT", "0.15")),
    "vwap_filter": os.getenv("VWAP_FILTER_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on"),
    "funding_filter": os.getenv("FUNDING_FILTER_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on"),
    "pivot_filter": os.getenv("PIVOT_FILTER_ENABLED", "false").strip().lower() in ("1", "true", "yes", "on"),
    "scalp_alerts": os.getenv("SCALP_ALERTS_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on"),
    "cooldown_min": int(os.getenv("TG_COOLDOWN_MIN", "15")),
}

POLL_INTERVAL_SEC = float(os.getenv("POLL_INTERVAL_SEC", "2"))
HISTORY_SYNC_SEC = int(os.getenv("HISTORY_SYNC_SEC", "30"))
SEND_STARTUP_MSG = os.getenv("SEND_STARTUP_MSG", "true").strip().lower() in ("1", "true", "yes", "on")
PORT = int(os.getenv("PORT", "10000"))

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
IST = timezone(timedelta(hours=5, minutes=30))

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "JARVIS-Strict-15m-Bot/2.6"})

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


# =============================================================================
# 3. FORMATTING & TECHNICAL MATH (INCLUDING TRADITIONAL PIVOT POINTS)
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


def get_utc_day_start_ms(ts_ms: int) -> int:
    dt = datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc)
    day_start = datetime(dt.year, dt.month, dt.day, tzinfo=timezone.utc)
    return int(day_start.timestamp() * 1000)


def compute_traditional_pivots(high: float, low: float, close: float) -> dict | None:
    if None in (high, low, close):
        return None
    p = (high + low + close) / 3.0
    r1 = (2.0 * p) - low
    s1 = (2.0 * p) - high
    r2 = p + (high - low)
    s2 = p - (high - low)
    r3 = high + 2.0 * (p - low)
    s3 = low - 2.0 * (high - p)
    return {
        "p": p,
        "r1": r1,
        "r2": r2,
        "r3": r3,
        "s1": s1,
        "s2": s2,
        "s3": s3,
    }


def classify_pivot_zone(price: float, pivots: dict | None) -> str:
    if price is None or not pivots:
        return "N/A"
    p, r1, r2, r3, s1, s2, s3 = (
        pivots["p"], pivots["r1"], pivots["r2"], pivots["r3"],
        pivots["s1"], pivots["s2"], pivots["s3"],
    )
    tol = max(p * 0.0015, 1e-9)
    if abs(price - p) <= tol:
        return "AT P"
    if price >= r3:
        return "ABOVE R3"
    if price >= r2:
        return "R2-R3"
    if price >= r1:
        return "R1-R2"
    if price > p:
        return "P-R1"
    if price <= s3:
        return "BELOW S3"
    if price <= s2:
        return "S3-S2"
    if price <= s1:
        return "S2-S1"
    return "S1-P"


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

    return {
        "bull_confirmed": bull_ok,
        "bear_confirmed": bear_ok,
        "note": "Wick+Close OK" if (bull_ok or bear_ok) else "Awaiting Wick/Close",
    }


# =============================================================================
# 4. MULTI-SOURCE CANDLE, DAILY PIVOT & 2-SECOND BATCH TICKER FETCHERS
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


def fetch_binance(item: dict, tf: str, is_futures: bool = False, limit: int | None = None):
    base = (
        "https://fapi.binance.com/fapi/v1/klines"
        if is_futures
        else "https://data-api.binance.vision/api/v3/klines"
    )
    r = SESSION.get(
        base,
        params={"symbol": item["pair"], "interval": tf, "limit": limit or candle_limit(tf)},
        timeout=5,
    )
    r.raise_for_status()
    raw = r.json()
    if not isinstance(raw, list) or (limit is None and len(raw) <= RSI_PERIOD + 1):
        raise ValueError("Insufficient Binance candles")
    return [
        {"t": int(k[0]), "o": float(k[1]), "h": float(k[2]), "l": float(k[3]), "c": float(k[4]), "v": float(k[5])}
        for k in raw
    ]


def fetch_hyperliquid(item: dict, tf: str, limit: int | None = None):
    tf_ms = TF_MS.get(tf, 86400 * 1000)
    cnt = limit or candle_limit(tf)
    end_ms = int(time.time() * 1000)
    start_ms = end_ms - tf_ms * cnt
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
    if not isinstance(raw, list) or (limit is None and len(raw) <= RSI_PERIOD + 1):
        raise ValueError("Insufficient Hyperliquid candles")
    return [
        {"t": int(k["t"]), "o": float(k["o"]), "h": float(k["h"]), "l": float(k["l"]), "c": float(k["c"]), "v": float(k["v"])}
        for k in raw
    ]


def fetch_okx(item: dict, tf: str, limit: int | None = None):
    bar = OKX_BAR.get(tf, "1D")
    r = SESSION.get(
        "https://www.okx.com/api/v5/market/candles",
        params={"instId": item["okx"], "bar": bar, "limit": limit or candle_limit(tf)},
        timeout=5,
    )
    r.raise_for_status()
    data = r.json().get("data", [])
    if not isinstance(data, list) or (limit is None and len(data) <= RSI_PERIOD + 1):
        raise ValueError("Insufficient OKX candles")
    data.reverse()
    return [
        {"t": int(k[0]), "o": float(k[1]), "h": float(k[2]), "l": float(k[3]), "c": float(k[4]), "v": float(k[5])}
        for k in data
    ]


PROVIDERS = [
    ("Binance Vision",  lambda item, tf: fetch_binance(item, tf, is_futures=False)),
    ("Hyperliquid",     lambda item, tf: fetch_hyperliquid(item, tf)),
    ("OKX Perps",       lambda item, tf: fetch_okx(item, tf)),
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


def fetch_daily_pivots_with_failover(item: dict) -> dict | None:
    daily_providers = [
        lambda it: fetch_binance(it, "1d", is_futures=False, limit=3),
        lambda it: fetch_hyperliquid(it, "1d", limit=3),
        lambda it: fetch_okx(it, "1D", limit=3),
        lambda it: fetch_binance(it, "1d", is_futures=True, limit=3),
    ]
    for fn in daily_providers:
        try:
            candles = fn(item)
            if len(candles) >= 2:
                prev_day = candles[-2]
                piv = compute_traditional_pivots(prev_day["h"], prev_day["l"], prev_day["c"])
                if piv:
                    piv["prev_high"] = prev_day["h"]
                    piv["prev_low"] = prev_day["l"]
                    piv["prev_close"] = prev_day["c"]
                    return piv
        except Exception:
            continue
    return None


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
# 5. STRICT SIGNAL ENGINE & DUAL TELEGRAM SENDER
# =============================================================================
def evaluate_signal(price: float, rsi: float, vwap: float, funding, pivots: dict | None, cfg: dict) -> str:
    if rsi is None or price is None:
        return "WAIT"
    above_vwap = (not cfg["vwap_filter"]) or (vwap is not None and price >= vwap)
    below_vwap = (not cfg["vwap_filter"]) or (vwap is not None and price <= vwap)

    long_funding_ok = (not cfg["funding_filter"]) or (funding is None) or (funding <= 0.0001)
    short_funding_ok = (not cfg["funding_filter"]) or (funding is None) or (funding >= 0.0)

    pivot_long_ok = True
    pivot_short_ok = True
    if cfg.get("pivot_filter") and pivots:
        p, r1, s1 = pivots["p"], pivots["r1"], pivots["s1"]
        near_s1 = abs(price - s1) / max(s1, 1e-9) <= 0.004
        near_p = abs(price - p) / max(p, 1e-9) <= 0.003
        near_r1 = abs(price - r1) / max(r1, 1e-9) <= 0.004
        pivot_long_ok = (price >= p) or near_s1 or near_p
        pivot_short_ok = (price <= p) or near_r1 or near_p

    if rsi < cfg["long_th"] and above_vwap and long_funding_ok and pivot_long_ok:
        return "LONG"
    if rsi > cfg["short_th"] and below_vwap and short_funding_ok and pivot_short_ok:
        return "SHORT"
    return "WAIT"


def evaluate_scalp_setup(price: float, rsi: float, vwap: float, ema9: float, ema21: float, candle_conf: dict, cfg: dict) -> dict:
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

    bull_ok = bull_trend and near_zone and (48.0 <= rsi <= 62.0) and bool(candle_conf.get("bull_confirmed"))
    bear_ok = bear_trend and near_zone and (38.0 <= rsi <= 52.0) and bool(candle_conf.get("bear_confirmed"))

    if bull_ok:
        return {"code": "SCALP_LONG", "label": "LONG • STRICT PULLBACK", "trend": "BULL"}
    if bear_ok:
        return {"code": "SCALP_SHORT", "label": "SHORT • STRICT PULLBACK", "trend": "BEAR"}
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


def format_signal_msg(item: dict, side: str, price: float, rsi: float, vwap: float, vwap_diff: float, ema9: float, ema21: float, scalp_lbl: str, funding, pivots: dict | None, source: str, cfg: dict) -> str:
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
    if cfg.get("pivot_filter"):
        active_filters.append("Pivot")
    filter_tag = f" [{'+'.join(active_filters)} ON]" if active_filters else ""

    pivot_line = ""
    if pivots:
        zone = classify_pivot_zone(price, pivots)
        pivot_line = (
            f"📍 <b>Floor Pivots ({zone}):</b> P ${fmt_price(pivots['p'])} | "
            f"R1 ${fmt_price(pivots['r1'])} | S1 ${fmt_price(pivots['s1'])}\n"
        )

    return (
        f"{icon} <b>{side}: {item['pair']}</b> ({cfg['timeframe'].upper()}){filter_tag}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"⚡ <b>Setup:</b> {scalp_lbl} (±{cfg['pullback_pct']:.2f}%)\n"
        f"📊 <b>RSI (14):</b> {rsi:.2f}\n"
        f"💵 <b>Mark Price:</b> ${fmt_price(price)}\n"
        f"📈 <b>Daily VWAP:</b> ${fmt_price(vwap)} ({vwap_pos} {fmt_pct(vwap_diff)})\n"
        f"{pivot_line}"
        f"〰️ <b>9 / 21 EMA:</b> ${fmt_price(ema9)} / ${fmt_price(ema21)}\n"
        f"💰 <b>8h Funding:</b> {fmt_funding(funding)}\n"
        f"🎯 <b>Target (±6.28%):</b> ${fmt_price(tp)}\n"
        f"🔁 <b>Next Avg (±3.14%):</b> ${fmt_price(avg)}\n"
        f"🛑 <b>Hard SL (±2.0%):</b> ${fmt_price(hard_sl)} | <b>Split (±4.8%):</b> ${fmt_price(split_sl)}\n"
        f"📡 <b>Feed:</b> {source}\n"
        f"⏰ <b>Time:</b> {now_ist_str()}"
    )


# =============================================================================
# 6. 2-SECOND 24/7 BACKGROUND SCANNER THREAD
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
            "pivots": None,
            "pivotZone": "N/A",
            "ema9": px,
            "ema21": px,
            "emaTrend": "NEUTRAL",
            "scalpCode": "WAIT",
            "scalpLabel": "SYNCING...",
            "candleNote": "Syncing...",
            "funding": None,
            "rsi": None,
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
        pivots = fetch_daily_pivots_with_failover(item)
        closed = candles[:-1]
        cur = candles[-1]
        closed_closes = [k["c"] for k in closed]
        prev_close = closed_closes[-1]
        base_gain, base_loss = compute_wilder_base(closed_closes, RSI_PERIOD)
        ema9_series = compute_ema_series(closed_closes, 9)
        ema21_series = compute_ema_series(closed_closes, 21)
        last_ema9 = ema9_series[-1] if ema9_series else prev_close
        last_ema21 = ema21_series[-1] if ema21_series else prev_close
        last_closed_candle = closed[-1] if closed else None
        prev_closed_candle = closed[-2] if len(closed) >= 2 else None
        candle_conf = evaluate_closed_candle_confirmation(last_closed_candle, prev_closed_candle, last_ema21)

        day_start = get_utc_day_start_ms(cur["t"])
        vwap_base_pv, vwap_base_vol = compute_vwap_base(closed, day_start)
        return item["coin"], {
            "loaded": True,
            "source": source,
            "prev_close": prev_close,
            "base_gain": base_gain,
            "base_loss": base_loss,
            "base_ema9": last_ema9,
            "base_ema21": last_ema21,
            "candle_conf": candle_conf,
            "pivots": pivots,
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
                    "pivots": None,
                    "pivotZone": "N/A",
                    "ema9": None,
                    "ema21": None,
                    "emaTrend": "NEUTRAL",
                    "scalpCode": "WAIT",
                    "scalpLabel": "SYNCING...",
                    "candleNote": "Syncing...",
                    "funding": None,
                    "rsi": None,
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
            pivots = c.get("pivots")
            pivot_zone = classify_pivot_zone(price, pivots)
            ema9 = compute_live_ema(c.get("base_ema9"), price, 9)
            ema21 = compute_live_ema(c.get("base_ema21"), price, 21)
            candle_conf = c.get("candle_conf") or {}
            funding = c.get("funding")

            sig = evaluate_signal(price, rsi, vwap, funding, pivots, cfg)
            scalp = evaluate_scalp_setup(price, rsi, vwap, ema9, ema21, candle_conf, cfg)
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
                "pivots": pivots,
                "pivotZone": pivot_zone,
                "ema9": ema9,
                "ema21": ema21,
                "emaTrend": scalp["trend"],
                "scalpCode": scalp["code"],
                "scalpLabel": scalp["label"],
                "candleNote": candle_conf.get("note", ""),
                "funding": funding,
                "rsi": rsi,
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
                        ema9, ema21, scalp["label"], funding, pivots, feed_name, cfg
                    )
                    ok, _ = send_telegram(msg)
                    if ok:
                        last_sent[key] = now_ts
                        with STATE_LOCK:
                            SHARED_STATE["alerts_sent"] += 1
                            SHARED_STATE["alert_history"].insert(0, {
                                "time": datetime.now(IST).strftime("%d %b %H:%M:%S IST"),
                                "pair": item["pair"],
                                "side": alert_side,
                                "tf": tf.upper(),
                                "price": price,
                                "rsi": rsi,
                                "vwap": vwap,
                                "pivots": pivots,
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

        sys.stdout.flush()
        elapsed = time.time() - cycle_start
        wait_sec = max(0.2, POLL_INTERVAL_SEC - elapsed)
        RESCAN_EVENT.wait(timeout=wait_sec)
        RESCAN_EVENT.clear()


# =============================================================================
# 7. EMBEDDED HTML DASHBOARD (CLICK COIN FOR LIVE CHART MODAL)
# =============================================================================
DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Strict 15m VWAP + Pivots + 9/21 EMA + 14-RSI Terminal — J.A.R.V.I.S.</title>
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
    #waveBgCanvas { position: fixed; inset: 0; width: 100vw; height: 100vh; z-index: 0; pointer-events: none; }
    .header, .main, .toast-wrap { position: relative; z-index: 2; background: transparent; }
    .mono { font-family: var(--font-mono); font-variant-numeric: tabular-nums; text-shadow: 0 1px 6px rgba(0, 0, 0, 0.85); }
    .text-green { color: var(--green); } .text-red { color: var(--red); } .text-amber { color: var(--amber); }
    .text-cyan { color: var(--cyan-light); } .text-purple { color: var(--purple-light); } .text-muted { color: var(--text-muted); } .text-dim { color: var(--text-dim); }
    .text-right { text-align: right; } .text-center { text-align: center; }
    @keyframes pulseDot { 0%, 100% { opacity: 1; } 50% { opacity: 0.4; } }
    .pulse-dot { animation: pulseDot 1.4s infinite ease-in-out; }
    .header { position: sticky; top: 0; z-index: 40; background: rgba(4, 12, 24, 0.35); border-bottom: 1px solid var(--border); backdrop-filter: blur(4px); }
    .card, .kpi-card, .control-group, .live-bar { background: rgba(6, 15, 30, 0.14); border-color: var(--border); }
    .container { max-width: 1860px; margin: 0 auto; padding: 0 16px; }
    .header-inner { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; padding: 12px 0; }
    .brand { display: flex; align-items: center; gap: 10px; }
    .brand-icon { width: 38px; height: 38px; border-radius: 10px; display: flex; align-items: center; justify-content: center; background: rgba(6, 182, 212, 0.18); border: 1px solid #67e8f9; font-weight: 800; color: #67e8f9; }
    .brand-title { font-size: 16px; font-weight: 700; display: flex; align-items: center; flex-wrap: wrap; gap: 6px; text-shadow: 0 1px 8px rgba(0, 0, 0, 0.9); }
    .brand-sub { font-size: 11px; color: var(--text-muted); margin-top: 1px; text-shadow: 0 1px 6px rgba(0, 0, 0, 0.9); }
    .pill { display: inline-flex; align-items: center; gap: 6px; padding: 2px 8px; border-radius: 6px; font-size: 11px; font-weight: 700; border: 1px solid var(--border); }
    .pill-tf { background: rgba(6, 182, 212, 0.14); color: var(--cyan-light); border-color: var(--cyan-border); }
    .pill-cloud { background: rgba(16, 185, 129, 0.14); color: #6ee7b7; border-color: var(--green-border); font-size: 10px; }
    .live-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; border: 1px solid var(--border); border-radius: 999px; padding: 5px 12px; font-size: 12px; }
    .status-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--green); }
    .live-sep { color: var(--border-light); }
    .controls-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 10px 0; border-top: 1px solid rgba(56, 189, 248, 0.16); }
    .control-group { display: inline-flex; align-items: center; gap: 6px; border: 1px solid var(--border); border-radius: 8px; padding: 4px 8px; font-size: 12px; }
    input[type="number"] { background: rgba(4, 12, 24, 0.38); color: var(--text-main); border: 1px solid var(--border-light); border-radius: 6px; padding: 3px 4px; width: 54px; text-align: center; font-weight: 700; }
    .coin-search-wrap { position: relative; display: inline-flex; align-items: center; gap: 6px; }
    .coin-search-input { background: rgba(4, 12, 24, 0.55); color: var(--text-main); border: 1px solid var(--cyan-border); border-radius: 6px; padding: 4px 8px; width: 175px; font-size: 12px; font-weight: 600; outline: none; }
    .coin-suggestions { display: none; position: absolute; top: calc(100% + 6px); left: 0; min-width: 245px; max-height: 240px; overflow-y: auto; z-index: 80; background: rgba(4, 14, 28, 0.96); border: 1px solid var(--border-light); border-radius: 8px; }
    .coin-suggestions.open { display: block; }
    .coin-sugg-item { display: flex; align-items: center; justify-content: space-between; padding: 7px 10px; font-size: 12px; cursor: pointer; border-bottom: 1px solid rgba(56, 189, 248, 0.12); }
    .coin-sugg-item:hover { background: rgba(6, 182, 212, 0.18); }
    .btn { display: inline-flex; align-items: center; justify-content: center; gap: 6px; padding: 6px 12px; border-radius: 8px; font-size: 12px; font-weight: 600; cursor: pointer; border: 1px solid var(--border-light); background: rgba(6, 15, 30, 0.25); color: var(--text-main); text-decoration: none; }
    .btn-add-coin { padding: 4px 10px; font-size: 11px; background: rgba(6, 182, 212, 0.2); color: var(--cyan-light); border-color: var(--cyan-border); border-radius: 6px; }
    .btn-del-coin { padding: 2px 6px; font-size: 11px; margin-left: 6px; background: rgba(244, 63, 94, 0.14); color: #fda4af; border-color: rgba(244, 63, 94, 0.35); border-radius: 5px; }
    .btn-tf { padding: 5px 10px; border: 1px solid transparent; background: transparent; color: var(--text-muted); border-radius: 6px; }
    .btn-tf.active { background: rgba(16, 185, 129, 0.18); color: #34d399; border-color: var(--green-border); }
    .btn-vwap.active { background: rgba(245, 158, 11, 0.16); color: #fcd34d; border-color: var(--amber-border); }
    .btn-funding.active { background: rgba(168, 85, 247, 0.16); color: var(--purple-light); border-color: var(--purple-border); }
    .btn-pivot.active { background: rgba(56, 189, 248, 0.22); color: #7dd3fc; border-color: rgba(125, 211, 252, 0.55); }
    .btn-scalp.active { background: rgba(16, 185, 129, 0.16); color: #6ee7b7; border-color: var(--green-border); }
    .btn-voice.active { background: rgba(6, 182, 212, 0.16); color: var(--cyan-light); border-color: var(--cyan-border); }
    .btn-wave { background: rgba(56, 189, 248, 0.14); color: #bae6fd; border-color: rgba(125, 211, 252, 0.45); }
    .btn-light { background: rgba(250, 204, 21, 0.14); color: #fef08a; border-color: rgba(253, 224, 71, 0.45); }
    .btn-tg.active { background: rgba(6, 182, 212, 0.16); color: var(--cyan-light); border-color: var(--cyan-border); }
    .btn-long { padding: 4px 8px; font-size: 11px; background: rgba(16, 185, 129, 0.15); color: #34d399; border-color: var(--green-border); border-radius: 6px; }
    .btn-short { padding: 4px 8px; font-size: 11px; background: rgba(244, 63, 94, 0.15); color: #fb7185; border-color: var(--red-border); border-radius: 6px; }
    .main { padding: 16px 0 36px; }
    .kpi-grid { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 12px; margin-bottom: 16px; }
    @media (max-width: 1320px) { .kpi-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
    @media (max-width: 680px) { .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
    .kpi-card { border: 1px solid var(--border); border-radius: var(--radius); padding: 13px 14px; display: flex; flex-direction: column; justify-content: space-between; }
    .kpi-top { display: flex; align-items: center; justify-content: space-between; font-size: 11px; font-weight: 600; text-transform: uppercase; color: var(--text-muted); }
    .kpi-val { font-size: 20px; font-weight: 700; margin-top: 6px; display: flex; align-items: baseline; justify-content: space-between; }
    .kpi-sub { font-size: 11px; color: var(--text-muted); margin-top: 4px; }
    .card { border: 1px solid var(--border); border-radius: var(--radius); overflow: hidden; }
    .table-wrap { overflow-x: auto; width: 100%; background: transparent; }
    table { width: 100%; border-collapse: collapse; white-space: nowrap; font-size: 13px; background: transparent; }
    thead, thead tr, thead th { background: transparent !important; border-bottom: 1px solid rgba(103, 232, 249, 0.28); color: #a5f3fc; }
    thead th { padding: 11px 12px; font-size: 11px; font-weight: 700; text-transform: uppercase; }
    tbody, tbody tr, tbody td { background: transparent !important; }
    tbody tr { border-bottom: 1px solid rgba(103, 232, 249, 0.14); cursor: pointer; transition: background 0.15s ease; }
    tbody tr:hover, tbody tr:hover td { background: rgba(6, 182, 212, 0.14) !important; }
    tbody td { padding: 10px 12px; vertical-align: middle; text-shadow: 0 1px 7px rgba(0, 0, 0, 0.9); }
    .coin-link { color: var(--cyan-light); text-decoration: underline; text-decoration-style: dotted; text-underline-offset: 3px; }
    .badge { display: inline-block; padding: 3px 8px; border-radius: 6px; font-size: 11px; font-weight: 700; border: 1px solid transparent; background: transparent; }
    .badge-long { background: rgba(16, 185, 129, 0.14); color: #34d399; border-color: var(--green-border); }
    .badge-short { background: rgba(244, 63, 94, 0.14); color: #fb7185; border-color: var(--red-border); }
    .badge-wait { background: rgba(245, 158, 11, 0.14); color: #fcd34d; border-color: var(--amber-border); }
    .badge-cyan { background: rgba(6, 182, 212, 0.14); color: var(--cyan-light); border-color: var(--cyan-border); }
    .badge-neutral { background: rgba(15, 23, 42, 0.2); color: #e2e8f0; border-color: rgba(148, 163, 184, 0.35); }
    .modal-backdrop { display: none; position: fixed; inset: 0; z-index: 120; background: rgba(2, 7, 18, 0.82); backdrop-filter: blur(6px); align-items: center; justify-content: center; padding: 16px; }
    .modal-backdrop.open { display: flex; }
    .modal-box { width: 100%; max-width: 1280px; background: rgba(4, 14, 28, 0.97); border: 1px solid var(--border-light); border-radius: 14px; overflow: hidden; box-shadow: 0 24px 64px rgba(0, 0, 0, 0.85); }
    .modal-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; padding: 12px 16px; border-bottom: 1px solid var(--border); }
    .modal-stats { display: flex; flex-wrap: wrap; gap: 8px; padding: 10px 16px; border-bottom: 1px solid rgba(56, 189, 248, 0.16); font-size: 12px; }
    .stat-chip { padding: 4px 9px; border-radius: 7px; border: 1px solid var(--border); background: rgba(6, 18, 36, 0.72); }
    .modal-chart-wrap { width: 100%; height: 68vh; min-height: 420px; background: #020712; }
    .modal-chart-wrap iframe { width: 100%; height: 100%; border: 0; display: block; }
    .toast-wrap { position: fixed; bottom: 16px; right: 16px; z-index: 60; display: flex; flex-direction: column; gap: 8px; }
    .toast { padding: 10px 14px; border-radius: 10px; font-size: 12px; font-weight: 600; background: rgba(6, 15, 30, 0.78); border: 1px solid var(--border-light); color: var(--text-main); }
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
              <span>Strict 15m VWAP + Pivots + 9/21 EMA + 14-RSI Terminal</span>
              <span id="headerTfBadge" class="pill pill-tf mono">15M</span>
              <span id="headerCoinCountBadge" class="pill pill-cloud mono">3 COINS • CLICK FOR CHART</span>
            </div>
            <div class="brand-sub">Click any coin row for Live Chart • Session VWAP (UTC) + Traditional Pivots + 9/21 EMA + Wilder's 14-RSI</div>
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
        <div class="control-group"><label for="longThInput" class="text-green">Long RSI &lt;</label><input id="longThInput" type="number" min="10" max="55" value="35" class="mono text-green" /></div>
        <div class="control-group"><label for="shortThInput" class="text-red">Short RSI &gt;</label><input id="shortThInput" type="number" min="45" max="90" value="70" class="mono text-red" /></div>
        <div class="control-group"><label for="pullbackInput" class="text-cyan">Pullback ± %</label><input id="pullbackInput" type="number" step="0.05" min="0.05" max="2.0" value="0.15" class="mono text-cyan" /></div>
        <button id="vwapFilterToggleBtn" type="button" class="btn btn-vwap active"><span id="vwapFilterLabel">⚡ VWAP Filter: ON</span></button>
        <button id="fundingFilterToggleBtn" type="button" class="btn btn-funding active"><span id="fundingFilterLabel">💰 Funding Filter: ON</span></button>
        <button id="pivotFilterToggleBtn" type="button" class="btn btn-pivot"><span id="pivotFilterLabel">📍 Pivot Filter: OFF</span></button>
        <button id="scalpAlertToggleBtn" type="button" class="btn btn-scalp active"><span id="scalpAlertLabel">🎯 Strict TG: ON</span></button>
        <button id="waveDensityBtn" type="button" class="btn btn-wave"><span id="waveDensityLabel">🌊 Density: HIGH</span></button>
        <button id="ribbonLightBtn" type="button" class="btn btn-light"><span id="ribbonLightLabel">💡 Ribbon Light: HIGH</span></button>
        <button id="voiceToggleBtn" type="button" class="btn btn-voice active"><span id="voiceLabel">🔊 AI Voice: ON</span></button>
        <button id="tgTestBtn" type="button" class="btn btn-tg active"><span>✈️ Test TG</span></button>
      </div>
    </div>
  </header>
  <main class="main container">
    <section class="kpi-grid">
      <div class="kpi-card"><div class="kpi-top"><span>Live Sync</span><span id="kpiTfTag" class="mono text-cyan">15m</span></div><div id="kpiSyncTime" class="kpi-val mono" style="font-size: 16px;">--:--:-- IST</div><div id="kpiFeedDetail" class="kpi-sub">Loading...</div></div>
      <div class="kpi-card"><div class="kpi-top"><span>Strict Pullbacks</span><span id="kpiPbTag" class="text-cyan mono">±0.15%</span></div><div class="kpi-val mono"><span id="kpiScalpCount" class="text-cyan">0</span><span id="kpiScalpTotal" class="text-dim" style="font-size: 12px;">/ 3</span></div><div id="kpiScalpSub" class="kpi-sub">RSI 48–62 L / 38–52 S + Wick</div></div>
      <div class="kpi-card"><div class="kpi-top"><span>RSI Long Signals</span><span class="text-green">LIVE</span></div><div class="kpi-val mono"><span id="kpiLongCount" class="text-green">0</span><span id="kpiLongTotal" class="text-dim" style="font-size: 12px;">/ 3</span></div><div class="kpi-sub">Oversold + VWAP + Funding</div></div>
      <div class="kpi-card"><div class="kpi-top"><span>RSI Short Signals</span><span class="text-red">LIVE</span></div><div class="kpi-val mono"><span id="kpiShortCount" class="text-red">0</span><span id="kpiShortTotal" class="text-dim" style="font-size: 12px;">/ 3</span></div><div class="kpi-sub">Overbought + VWAP + Funding</div></div>
      <div class="kpi-card"><div class="kpi-top"><span>Most Oversold</span><span class="text-green mono">Lowest RSI</span></div><div class="kpi-val"><span id="kpiOversoldCoin" style="font-size: 16px;">--</span><span id="kpiOversoldRsi" class="mono text-green">--</span></div><div id="kpiOversoldPrice" class="kpi-sub mono">Mark: --</div></div>
      <div class="kpi-card"><div class="kpi-top"><span>Most Overbought</span><span class="text-red mono">Highest RSI</span></div><div class="kpi-val"><span id="kpiOverboughtCoin" style="font-size: 16px;">--</span><span id="kpiOverboughtRsi" class="mono text-red">--</span></div><div id="kpiOverboughtPrice" class="kpi-sub mono">Mark: --</div></div>
    </section>
    <div class="card"><div class="table-wrap"><table><thead><tr><th>Rank</th><th>Pair</th><th class="text-right">Mark Price</th><th class="text-right">Session VWAP (UTC)</th><th class="text-right">Pivot (P / R1 / S1)</th><th class="text-right">9 / 21 EMA</th><th class="text-right">14-RSI</th><th class="text-center">Strict Scalp Setup</th><th class="text-center">Candle Check</th><th class="text-center">RSI Signal</th><th class="text-right">Target ±6.28%</th><th class="text-right">Hard SL ±2.0%</th><th class="text-center">Trade Log</th></tr></thead><tbody id="screenerTbody"><tr><td colspan="13" style="padding:28px;text-align:center;">Connecting to live feed...</td></tr></tbody></table></div></div>
  </main>

  <div id="chartModal" class="modal-backdrop" role="dialog" aria-modal="true">
    <div class="modal-box">
      <div class="modal-head">
        <div>
          <strong id="chartModalTitle" class="mono text-cyan" style="font-size:16px;">BTCUSDT</strong>
          <span id="chartModalSub" class="text-muted" style="margin-left:8px;font-size:12px;">Live Chart</span>
        </div>
        <div style="display:flex;gap:8px;align-items:center;">
          <a id="chartExternalLink" href="#" target="_blank" rel="noopener" class="btn">TradingView ↗</a>
          <button id="closeChartModalBtn" type="button" class="btn btn-short">✕ Close</button>
        </div>
      </div>
      <div id="chartModalStats" class="modal-stats mono"></div>
      <div class="modal-chart-wrap">
        <iframe id="chartIframe" title="TradingView Chart" allowfullscreen></iframe>
      </div>
    </div>
  </div>

  <div id="toastWrap" class="toast-wrap"></div>
  <script>
    (() => {
      'use strict';
      const STORAGE_TRADES = 'top3_futures_rsi_v4_trades';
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
      const TV_INTERVAL = { '5m': '5', '15m': '15', '1h': '60' };
      let cfg = { timeframe: '15m', long_th: 35, short_th: 70, pullback_pct: 0.15, vwap_filter: true, funding_filter: true, pivot_filter: false, scalp_alerts: true };
      let coins = [];
      let activeCoinSymbols = ['BTC', 'ETH', 'SOL'];
      let modalCoinSym = null;
      let voiceEnabled = true;
      let userUnlockedAudio = false;
      let waveDensityIdx = 0;
      let ribbonLightIdx = 0;
      const announcedAlertKeys = new Set();

      const fmtP = v => v == null ? '--' : v.toLocaleString('en-US', { minimumFractionDigits: Math.abs(v) < 1 ? 4 : 2, maximumFractionDigits: Math.abs(v) < 1 ? 4 : 2 });
      const fmtPct = v => v == null ? '--' : (v > 0 ? '+' : '') + v.toFixed(2) + '%';

      function renderChartStats(c) {
        const piv = c.pivots || {};
        document.getElementById('chartModalStats').innerHTML = `
          <span class="stat-chip">Mark: <strong class="text-cyan">$${fmtP(c.price)}</strong></span>
          <span class="stat-chip">VWAP: <strong class="${c.vwapDiffPct >= 0 ? 'text-green' : 'text-red'}">$${fmtP(c.vwap)} (${fmtPct(c.vwapDiffPct)})</strong></span>
          <span class="stat-chip">EMA 9/21: <strong>$${fmtP(c.ema9)} / $${fmtP(c.ema21)}</strong></span>
          <span class="stat-chip">RSI(14): <strong>${c.rsi != null ? c.rsi.toFixed(2) : '--'}</strong></span>
          <span class="stat-chip">P: <strong class="text-cyan">$${fmtP(piv.p)}</strong></span>
          <span class="stat-chip">R1/R2/R3: <strong class="text-red">$${fmtP(piv.r1)} / $${fmtP(piv.r2)} / $${fmtP(piv.r3)}</strong></span>
          <span class="stat-chip">S1/S2/S3: <strong class="text-green">$${fmtP(piv.s1)} / $${fmtP(piv.s2)} / $${fmtP(piv.s3)}</strong></span>
        `;
      }

      function openCoinChart(sym) {
        const c = coins.find(x => x.coin === sym);
        if (!c) return;
        modalCoinSym = sym;
        const interval = TV_INTERVAL[cfg.timeframe] || '15';
        const tvSym = `BINANCE:${c.pair}`;
        document.getElementById('chartModalTitle').textContent = `${c.pair} (${cfg.timeframe.toUpperCase()})`;
        document.getElementById('chartModalSub').textContent = `${c.name} • Zone: ${c.pivotZone || 'N/A'}`;
        document.getElementById('chartExternalLink').href = `https://www.tradingview.com/chart/?symbol=${encodeURIComponent(tvSym)}&interval=${interval}`;
        renderChartStats(c);

        const embedCfg = encodeURIComponent(JSON.stringify({
          autosize: true,
          symbol: tvSym,
          interval,
          timezone: 'Asia/Kolkata',
          theme: 'dark',
          style: '1',
          locale: 'en',
          enable_publishing: false,
          hide_side_toolbar: false,
          allow_symbol_change: true,
          studies: ['VWAP@tv-basicstudies', 'MASimple@tv-basicstudies', 'RSI@tv-basicstudies'],
          backgroundColor: 'rgba(2, 7, 18, 1)',
          gridColor: 'rgba(56, 189, 248, 0.08)',
        }));
        document.getElementById('chartIframe').src = `https://s.tradingview.com/widgetembed/?frameElementId=tv_modal&symbol=${encodeURIComponent(tvSym)}&interval=${interval}&hidesidetoolbar=0&symboledit=1&saveimage=0&toolbarbg=040e1c&theme=dark&style=1&timezone=Asia%2FKolkata&studies_overrides=%7B%7D&utm_source=render_bot&utm_medium=widget_new&utm_campaign=chart#${embedCfg}`;
        document.getElementById('chartModal').classList.add('open');
      }

      function closeCoinChart() {
        modalCoinSym = null;
        document.getElementById('chartModal').classList.remove('open');
        document.getElementById('chartIframe').src = 'about:blank';
      }

      document.getElementById('closeChartModalBtn').addEventListener('click', closeCoinChart);
      document.getElementById('chartModal').addEventListener('click', e => { if (e.target.id === 'chartModal') closeCoinChart(); });
      document.addEventListener('keydown', e => { if (e.key === 'Escape' && modalCoinSym) closeCoinChart(); });

      function speakAiAlert(text) {
        if (!voiceEnabled || !userUnlockedAudio) return;
        try {
          if (!('speechSynthesis' in window)) return;
          window.speechSynthesis.cancel();
          const utter = new SpeechSynthesisUtterance(text);
          const voices = window.speechSynthesis.getVoices() || [];
          const preferred = voices.find(v => /en-IN|hi-IN|en-GB|Google/i.test(v.lang + ' ' + v.name));
          if (preferred) utter.voice = preferred;
          utter.rate = 1.02; utter.pitch = 1.05; utter.volume = 1.0;
          window.speechSynthesis.speak(utter);
        } catch {}
      }

      function toast(m, speakText = null) {
        const w = document.getElementById('toastWrap');
        const e = document.createElement('div');
        e.className = 'toast';
        e.textContent = m;
        w.appendChild(e);
        setTimeout(() => e.remove(), 3500);
        if (speakText) speakAiAlert(speakText);
      }

      document.addEventListener('pointerdown', () => {
        userUnlockedAudio = true;
        if ('speechSynthesis' in window) window.speechSynthesis.getVoices();
      }, { passive: true });

      const searchInput = document.getElementById('coinSearchInput');
      const suggBox = document.getElementById('coinSuggestions');

      function renderSuggestions(query) {
        const q = String(query || '').trim().toUpperCase().replace(/USDT$|-USDT-SWAP$|\/USDT$/i, '');
        const activeSet = new Set(activeCoinSymbols);
        const matches = COIN_CATALOG.filter(item => !q ? !activeSet.has(item.coin) : (item.coin.includes(q) || item.name.toUpperCase().includes(q))).slice(0, 8);
        let html = '';
        if (q && !COIN_CATALOG.some(x => x.coin === q)) {
          const already = activeSet.has(q);
          html += `<div class="coin-sugg-item" data-pick-coin="${q}"><span><strong class="mono text-cyan">${q}USDT</strong> <span class="text-muted">Custom Ticker</span></span><span class="mono ${already ? 'text-dim' : 'text-green'}">${already ? 'ACTIVE' : '+ ADD'}</span></div>`;
        }
        html += matches.map(item => {
          const already = activeSet.has(item.coin);
          return `<div class="coin-sugg-item" data-pick-coin="${item.coin}" data-pick-name="${item.name}"><span><strong class="mono">${item.coin}USDT</strong> <span class="text-muted">${item.name}</span></span><span class="mono ${already ? 'text-dim' : 'text-cyan'}">${already ? 'ACTIVE' : '+ ADD'}</span></div>`;
        }).join('');
        suggBox.innerHTML = html || `<div class="coin-sugg-item"><span class="text-muted">Type any coin symbol and press Enter</span></div>`;
        suggBox.classList.add('open');
      }

      async function addCustomCoin(rawVal, customName = '') {
        const cleaned = String(rawVal || '').trim().toUpperCase().replace(/[^A-Z0-9\-/]/g, '');
        if (!cleaned) return toast('Type a coin symbol first (e.g. XRP or DOGE)');
        const r = await fetch('/api/coins', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'add', symbol: cleaned, name: customName }) });
        const d = await r.json();
        if (d.ok) { searchInput.value = ''; suggBox.classList.remove('open'); toast(`Added ${d.added?.pair || cleaned}`); await poll(); }
        else toast(d.error || 'Could not add coin');
      }

      async function removeCustomCoin(sym) {
        const r = await fetch('/api/coins', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'remove', symbol: sym }) });
        const d = await r.json();
        if (d.ok) { if (modalCoinSym === sym) closeCoinChart(); toast(`Removed ${sym}USDT`); await poll(); }
      }

      searchInput.addEventListener('focus', () => renderSuggestions(searchInput.value));
      searchInput.addEventListener('input', () => renderSuggestions(searchInput.value));
      searchInput.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); addCustomCoin(searchInput.value); } else if (e.key === 'Escape') suggBox.classList.remove('open'); });
      document.getElementById('addCoinBtn').addEventListener('click', () => addCustomCoin(searchInput.value));
      suggBox.addEventListener('click', e => { const row = e.target.closest('[data-pick-coin]'); if (row) addCustomCoin(row.dataset.pickCoin, row.dataset.pickName || ''); });
      document.addEventListener('click', e => { if (!e.target.closest('.coin-search-wrap')) suggBox.classList.remove('open'); });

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
            document.getElementById('headerCoinCountBadge').textContent = `${cnt} ${cnt === 1 ? 'COIN' : 'COINS'} • CLICK FOR CHART`;
            document.getElementById('kpiScalpTotal').textContent = `/ ${cnt}`;
            document.getElementById('kpiLongTotal').textContent = `/ ${cnt}`;
            document.getElementById('kpiShortTotal').textContent = `/ ${cnt}`;
          }
          if (d.config) {
            const prevTf = cfg.timeframe;
            cfg = d.config;
            const pb = Number(cfg.pullback_pct ?? 0.15);
            document.getElementById('headerTfBadge').textContent = cfg.timeframe.toUpperCase();
            document.getElementById('kpiTfTag').textContent = cfg.timeframe;
            document.getElementById('kpiPbTag').textContent = `±${pb.toFixed(2)}%`;
            if (document.activeElement !== document.getElementById('pullbackInput')) document.getElementById('pullbackInput').value = pb.toFixed(2);
            document.querySelectorAll('.btn-tf').forEach(b => b.classList.toggle('active', b.dataset.tf === cfg.timeframe));
            document.getElementById('vwapFilterLabel').textContent = `⚡ VWAP Filter: ${cfg.vwap_filter ? 'ON' : 'OFF'}`;
            document.getElementById('fundingFilterLabel').textContent = `💰 Funding Filter: ${cfg.funding_filter ? 'ON' : 'OFF'}`;
            const pivotBtn = document.getElementById('pivotFilterToggleBtn');
            pivotBtn.classList.toggle('active', !!cfg.pivot_filter);
            document.getElementById('pivotFilterLabel').textContent = `📍 Pivot Filter: ${cfg.pivot_filter ? 'ON' : 'OFF'}`;
            document.getElementById('scalpAlertLabel').textContent = `🎯 Strict TG: ${cfg.scalp_alerts ? 'ON' : 'OFF'}`;
            if (modalCoinSym && prevTf !== cfg.timeframe) openCoinChart(modalCoinSym);
          }
          if (Array.isArray(d.alert_history) && d.alert_history.length > 0) {
            const latest = d.alert_history[0];
            const alertKey = `${latest.time}|${latest.pair}|${latest.side}|${latest.tf}`;
            if (!announcedAlertKeys.has(alertKey)) {
              const isFirstLoad = announcedAlertKeys.size === 0 && (d.scans_completed || 0) <= 2;
              announcedAlertKeys.add(alertKey);
              if (!isFirstLoad) {
                const cleanPair = String(latest.pair || '').replace('USDT', '');
                toast(`🔔 ${latest.side}: ${latest.pair} ($${fmtP(latest.price)})`, `Alert! ${latest.side} on ${cleanPair} at price ${fmtP(latest.price)}`);
              }
            }
          }
          if (Array.isArray(d.coins)) {
            coins = d.coins;
            if (modalCoinSym) {
              const activeRow = coins.find(x => x.coin === modalCoinSym);
              if (activeRow) renderChartStats(activeRow);
            }
            const valid = coins.filter(c => c.rsi != null);
            const scalpHits = valid.filter(c => c.scalpCode === 'SCALP_LONG' || c.scalpCode === 'SCALP_SHORT');
            document.getElementById('kpiScalpCount').textContent = scalpHits.length;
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
            const sorted = coins.slice().sort((a, b) => (priority[a.scalpCode] ?? 5) - (priority[b.scalpCode] ?? 5) || ((a.rsi ?? 999) - (b.rsi ?? 999)));
            document.getElementById('screenerTbody').innerHTML = sorted.map(c => {
              const isShort = c.signal === 'SHORT' || c.scalpCode === 'SCALP_SHORT';
              const tp = c.price ? (isShort ? c.price * 0.9372 : c.price * 1.0628) : null;
              const sl = c.price ? (isShort ? c.price * 1.02 : c.price * 0.98) : null;
              const cls = c.signal === 'LONG' ? 'badge-long' : c.signal === 'SHORT' ? 'badge-short' : 'badge-wait';
              const scalpCls = c.scalpCode === 'SCALP_LONG' ? 'badge-long' : c.scalpCode === 'SCALP_SHORT' ? 'badge-short' : (c.scalpCode === 'WATCH_LONG' || c.scalpCode === 'WATCH_SHORT') ? 'badge-wait' : (c.scalpCode === 'BULL_TREND' || c.scalpCode === 'BEAR_TREND') ? 'badge-cyan' : 'badge-neutral';
              const emaBull = c.ema9 != null && c.ema21 != null && c.ema9 >= c.ema21;
              const piv = c.pivots;
              const pivHtml = piv
                ? `<div class="text-cyan">$${fmtP(piv.p)} <span class="badge badge-neutral" style="padding:1px 5px;font-size:10px;">${c.pivotZone || ''}</span></div><div style="font-size:11px;"><span class="text-red">R1 $${fmtP(piv.r1)}</span> <span class="text-dim">/</span> <span class="text-green">S1 $${fmtP(piv.s1)}</span></div>`
                : `<span class="text-dim">--</span>`;
              const delBtn = (!DEFAULT_SYMS.has(c.coin) && coins.length > 1) ? `<button type="button" class="btn btn-del-coin" data-del-c="${c.coin}">×</button>` : '';
              return `<tr data-open-chart="${c.coin}" title="Click to open ${c.pair} live chart">
                <td class="mono text-dim">#${c.sr}</td>
                <td><strong class="mono coin-link">${c.pair}</strong>${delBtn}<div class="text-muted" style="font-size:11px;">${c.name}</div></td>
                <td class="text-right mono" style="font-weight:700;">$${fmtP(c.price)}</td>
                <td class="text-right mono ${c.vwapDiffPct >= 0 ? 'text-green' : 'text-red'}">$${fmtP(c.vwap)} (${fmtPct(c.vwapDiffPct)})</td>
                <td class="text-right mono">${pivHtml}</td>
                <td class="text-right mono"><span class="${emaBull ? 'text-green' : 'text-red'}">$${fmtP(c.ema9)}</span> <span class="text-dim">/</span> <span class="text-amber">$${fmtP(c.ema21)}</span></td>
                <td class="text-right mono" style="font-weight:700;">${c.rsi != null ? c.rsi.toFixed(2) : '--'}</td>
                <td class="text-center"><span class="badge ${scalpCls}">${c.scalpLabel || 'WAIT'}</span></td>
                <td class="text-center text-muted" style="font-size:11px;">${c.candleNote || '--'}</td>
                <td class="text-center"><span class="badge ${cls}">${c.signal}</span></td>
                <td class="text-right mono text-green">$${fmtP(tp)}</td>
                <td class="text-right mono text-red">$${fmtP(sl)}</td>
                <td class="text-center"><button type="button" class="btn btn-long" data-add-c="${c.coin}" data-add-s="LONG">+ Long</button> <button type="button" class="btn btn-short" data-add-c="${c.coin}" data-add-s="SHORT">+ Short</button></td>
              </tr>`;
            }).join('');
          }
        } catch {}
      }

      async function pushCfg(patch) {
        await fetch('/api/config', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...patch, rescan: true, force_history: true }) });
        poll();
      }
      document.querySelectorAll('.btn-tf').forEach(b => b.addEventListener('click', () => pushCfg({ timeframe: b.dataset.tf })));
      document.getElementById('longThInput').addEventListener('change', e => pushCfg({ long_th: parseFloat(e.target.value) }));
      document.getElementById('shortThInput').addEventListener('change', e => pushCfg({ short_th: parseFloat(e.target.value) }));
      document.getElementById('pullbackInput').addEventListener('change', e => { const v = parseFloat(e.target.value); if (!isNaN(v) && v >= 0.05 && v <= 2.0) pushCfg({ pullback_pct: v }); });
      document.getElementById('vwapFilterToggleBtn').addEventListener('click', () => pushCfg({ vwap_filter: !cfg.vwap_filter }));
      document.getElementById('fundingFilterToggleBtn').addEventListener('click', () => pushCfg({ funding_filter: !cfg.funding_filter }));
      document.getElementById('pivotFilterToggleBtn').addEventListener('click', () => pushCfg({ pivot_filter: !cfg.pivot_filter }));
      document.getElementById('scalpAlertToggleBtn').addEventListener('click', () => pushCfg({ scalp_alerts: !cfg.scalp_alerts }));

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
      document.addEventListener('click', e => {
        const delBtn = e.target.closest('[data-del-c]');
        if (delBtn) return removeCustomCoin(delBtn.dataset.delC);
        const b = e.target.closest('[data-add-c]');
        if (b) {
          const c = coins.find(x => x.coin === b.dataset.addC);
          if (!c) return;
          const trades = JSON.parse(localStorage.getItem(STORAGE_TRADES) || '[]');
          trades.push({ id: 'ft_' + Date.now(), coin: c.coin, side: b.dataset.addS, mode: 'single', entry: c.price, margin: 100, lev: 5, rsi: c.rsi });
          localStorage.setItem(STORAGE_TRADES, JSON.stringify(trades));
          toast(`Added ${b.dataset.addS} ${c.pair} ($100 • 5x)`);
          return;
        }
        const row = e.target.closest('tr[data-open-chart]');
        if (row) openCoinChart(row.dataset.openChart);
      });

      (function initTransformersWaveBg() {
        const canvas = document.getElementById('waveBgCanvas');
        if (!canvas) return;
        const ctx = canvas.getContext('2d');
        let w = 0, h = 0, dpr = Math.min(window.devicePixelRatio || 1, 2), t = 0;
        function resize() { w = window.innerWidth; h = window.innerHeight; canvas.width = Math.max(1, w) * dpr; canvas.height = Math.max(1, h) * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0); }
        resize();
        window.addEventListener('resize', resize);
        function frame() {
          t += 0.028;
          ctx.clearRect(0, 0, w, h);
          const bg = ctx.createLinearGradient(0, 0, 0, h);
          bg.addColorStop(0, '#020712'); bg.addColorStop(0.5, '#04142b'); bg.addColorStop(1, '#020610');
          ctx.fillStyle = bg; ctx.fillRect(0, 0, w, h);
          const midY = h * 0.54;
          const amp = (WAVE_MODES[waveDensityIdx] === 'LOW' ? 84 : WAVE_MODES[waveDensityIdx] === 'MED' ? 105 : 128);
          const alpha = (LIGHT_MODES[ribbonLightIdx] === 'LOW' ? 0.35 : LIGHT_MODES[ribbonLightIdx] === 'MED' ? 0.68 : 0.96);
          ctx.save();
          ctx.beginPath();
          for (let x = 0; x <= w + 4; x += 4) {
            const env = Math.pow(Math.sin((x / Math.max(1, w)) * Math.PI), 0.52);
            const y = midY + Math.sin(x * 0.011 + t * 3.0 + 2.2) * amp * env;
            if (x === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
          }
          ctx.strokeStyle = `rgba(125, 211, 252, ${alpha})`;
          ctx.lineWidth = 3.2;
          ctx.stroke();
          ctx.restore();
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
# 8. HTTP SERVER ROUTES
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
                txt = f"OK | Scans: {SHARED_STATE['scans_completed']} | Alerts: {SHARED_STATE['alerts_sent']}\n".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(txt)))
            self.end_headers()
            self.wfile.write(txt)
            return
        if path == "/api/state":
            active_list = get_active_coins_snapshot()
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
                if "vwap_filter" in body:
                    CONFIG["vwap_filter"] = bool(body["vwap_filter"])
                if "funding_filter" in body:
                    CONFIG["funding_filter"] = bool(body["funding_filter"])
                if "pivot_filter" in body:
                    CONFIG["pivot_filter"] = bool(body["pivot_filter"])
                if "scalp_alerts" in body:
                    CONFIG["scalp_alerts"] = bool(body["scalp_alerts"])
                cfg_copy = dict(CONFIG)

            if body.get("force_history"):
                FORCE_HISTORY_SYNC.set()
            if body.get("rescan"):
                RESCAN_EVENT.set()
            self._send_json({"ok": True, "config": cfg_copy})
            return

        if path == "/api/test-tg":
            with STATE_LOCK:
                cfg = dict(CONFIG)
            ok, err = send_telegram(
                f"✅ <b>Strict 15m VWAP + Pivots + 9/21 EMA + 14-RSI Bot Test OK!</b>\n"
                f"TF: <b>{cfg['timeframe'].upper()}</b> | Pullback: <b>±{cfg['pullback_pct']:.2f}%</b>\n"
                f"⏰ {now_ist_str()}"
            )
            self._send_json({"ok": ok, "error": None if ok else err})
            return

        self._send_json({"ok": False, "error": "Not found"}, status=404)

    def log_message(self, format, *args):
        return


def main():
    if CONFIG["timeframe"] not in TF_MS:
        print(f"[ERROR] Unsupported TIMEFRAME: {CONFIG['timeframe']}")
        sys.exit(1)

    t = threading.Thread(target=scanner_worker, daemon=True)
    t.start()

    if SEND_STARTUP_MSG:
        send_telegram(
            f"✅ <b>Strict 15m Scalping Terminal Started!</b>\n"
            f"TF: <b>{CONFIG['timeframe'].upper()}</b> | Pullback: <b>±{CONFIG['pullback_pct']:.2f}%</b>\n"
            f"⏰ {now_ist_str()}"
        )

    server = ThreadingHTTPServer(("0.0.0.0", PORT), WebTerminalHandler)
    print(f"[{now_ist_str()}] Strict 15m render_bot.py listening on port {PORT}")
    server.serve_forever()


if __name__ == "__main__":
    main()

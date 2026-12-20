with open("render_bot.py", "r", encoding="utf-8") as f:
    src = f.read()

# 1. Update evaluate_signal to include ADX filter (ADX >= adx_th and directional DI check)
old_eval_sig = '''def evaluate_signal(price: float, rsi: float, vwap: float, funding, cfg: dict) -> str:
    if rsi is None or price is None:
        return "WAIT"
    above_vwap = (not cfg["vwap_filter"]) or (vwap is not None and price >= vwap)
    below_vwap = (not cfg["vwap_filter"]) or (vwap is not None and price <= vwap)

    long_funding_ok = (not cfg["funding_filter"]) or (funding is None) or (funding <= 0.0001)
    short_funding_ok = (not cfg["funding_filter"]) or (funding is None) or (funding >= 0.0)

    if rsi < cfg["long_th"] and above_vwap and long_funding_ok:
        return "LONG"
    if rsi > cfg["short_th"] and below_vwap and short_funding_ok:
        return "SHORT"
    return "WAIT"'''

new_eval_sig = '''def evaluate_signal(price: float, rsi: float, vwap: float, funding, cfg: dict, adx: float = None, plus_di: float = None, minus_di: float = None) -> str:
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

    if rsi < cfg["long_th"] and above_vwap and long_funding_ok and adx_long_ok:
        return "LONG"
    if rsi > cfg["short_th"] and below_vwap and short_funding_ok and adx_short_ok:
        return "SHORT"
    return "WAIT"'''

assert old_eval_sig in src, "old_eval_sig not found"
src = src.replace(old_eval_sig, new_eval_sig)

# 2. Update call site in scanner_worker
old_call = "sig = evaluate_signal(price, rsi, vwap, funding, cfg)"
new_call = "sig = evaluate_signal(price, rsi, vwap, funding, cfg, adx=adx, plus_di=plus_di, minus_di=minus_di)"
assert old_call in src, "old_call not found"
src = src.replace(old_call, new_call)

# 3. Update KPI card subtexts in HTML
src = src.replace(
    '<div class="kpi-sub">Oversold + VWAP + Funding</div>',
    '<div class="kpi-sub">Oversold + VWAP + Funding + ADX</div>'
)
src = src.replace(
    '<div class="kpi-sub">Overbought + VWAP + Funding</div>',
    '<div class="kpi-sub">Overbought + VWAP + Funding + ADX</div>'
)

with open("render_bot.py", "w", encoding="utf-8") as f:
    f.write(src)

# Syntax check & unit test
import py_compile, importlib.util
py_compile.compile("render_bot.py", doraise=True)

spec = importlib.util.spec_from_file_location("render_bot_adx_rsi", "render_bot.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

cfg = {"long_th": 30.0, "short_th": 70.0, "vwap_filter": True, "funding_filter": True, "adx_filter": True, "adx_th": 20.0}

# Weak trend (ADX 15 < 20) -> should block LONG and SHORT
assert mod.evaluate_signal(100.0, 25.0, 99.0, 0.0, cfg, adx=15.0, plus_di=22.0, minus_di=10.0) == "WAIT"
assert mod.evaluate_signal(100.0, 75.0, 101.0, 0.0, cfg, adx=15.0, plus_di=10.0, minus_di=22.0) == "WAIT"

# Strong trend (ADX 25 >= 20) with matching DI -> should pass
assert mod.evaluate_signal(100.0, 25.0, 99.0, 0.0, cfg, adx=25.0, plus_di=28.0, minus_di=12.0) == "LONG"
assert mod.evaluate_signal(100.0, 75.0, 101.0, 0.0, cfg, adx=25.0, plus_di=12.0, minus_di=28.0) == "SHORT"

# Strong trend (ADX 25) but opposite DI -> should block
assert mod.evaluate_signal(100.0, 25.0, 99.0, 0.0, cfg, adx=25.0, plus_di=12.0, minus_di=28.0) == "WAIT"
assert mod.evaluate_signal(100.0, 75.0, 101.0, 0.0, cfg, adx=25.0, plus_di=28.0, minus_di=12.0) == "WAIT"

# ADX filter OFF -> weak trend passes
cfg_off = dict(cfg, adx_filter=False)
assert mod.evaluate_signal(100.0, 25.0, 99.0, 0.0, cfg_off, adx=12.0, plus_di=10.0, minus_di=20.0) == "LONG"

print("ALL RSI + ADX FILTER TESTS PASSED!")

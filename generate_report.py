#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
generate_report.py — 综合持仓分析报告（v4 早晚报合并版）
数据源：新浪财经 + 东方财富 + Tushare Pro + NeoData（多源冗余）
包含：技术指标 + K线形态 + 波动特征 + 资金分级流向 + 板块情绪 + 资讯 + 关注重点
"""

import json
import re
import sys
import os
import math
from pathlib import Path
from datetime import datetime, timedelta

# Fix Windows console encoding
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# ============ 配置 ============
PORTFOLIO_FILE = Path(__file__).parent / "portfolio.json"
REPORTS_DIR = Path(__file__).parent / "reports"
REPORTS_DIR.mkdir(exist_ok=True)

PYTHON = r"C:\Users\Administrator\.workbuddy\binaries\python\envs\default"

# 导入数据模块
sys.path.insert(0, str(Path(__file__).parent))
from tushare_data import (
    get_pro, get_latest_trade_date, get_chinese_date,
    fetch_daily, fetch_daily_basic, fetch_realtime_batch, fetch_index_realtime,
    fetch_money_flow, fetch_news_neodata, fetch_news_eastmoney,
    fetch_realtime_sina, fetch_daily_sina, fetch_sector_daily,
)

STOCKS = []
with open(PORTFOLIO_FILE, "r", encoding="utf-8") as f:
    _pf = json.load(f)
    STOCKS = _pf.get("stocks", [])

# 个股所属板块映射（手动维护，用于匹配申万行业）
STOCK_SECTOR = {
    "600900.SH": {"sector": "电力", "sw_keyword": "电力"},
    "603690.SH": {"sector": "半导体设备", "sw_keyword": "电子"},
    "300182.SZ": {"sector": "影视动漫", "sw_keyword": "传媒"},
    "603366.SH": {"sector": "家电", "sw_keyword": "家用电器"},
    "600580.SH": {"sector": "电机", "sw_keyword": "电力设备"},
    "300098.SZ": {"sector": "物联网", "sw_keyword": "通信"},
}

# ============ 技术指标计算 ============

def calc_ma(closes, period):
    if len(closes) < period: return None
    return round(sum(closes[-period:]) / period, 3)

def calc_ema(values, period):
    if len(values) < period: return []
    ema = [sum(values[:period]) / period]
    k = 2 / (period + 1)
    for v in values[period:]:
        ema.append(v * k + ema[-1] * (1 - k))
    return ema

def calc_macd(closes, fast=12, slow=26, signal=9):
    if len(closes) < slow + signal: return {"dif": None, "dea": None, "macd": None, "signal": None}
    ema_fast = calc_ema(closes, fast)
    ema_slow = calc_ema(closes, slow)
    offset = len(ema_fast) - len(ema_slow)
    dif = [f - s for f, s in zip(ema_fast[offset:], ema_slow)]
    dea = calc_ema(dif, signal)
    if not dea: return {"dif": None, "dea": None, "macd": None, "signal": None}
    macd_val = [(d - e) * 2 for d, e in zip(dif[-len(dea):], dea)]

    macd_signal = ""
    if len(dea) >= 2:
        if dif[-1] is not None and dea[-1] is not None:
            cur_dif = dif[-1] if isinstance(dif[-1], float) else dif[-1]
            cur_dea = dea[-1]
            prev_dif = dif[-2] if len(dif) >= 2 else None
            prev_dea = dea[-2] if len(dea) >= 2 else None
            if prev_dif is not None and prev_dea is not None:
                if prev_dif <= prev_dea and cur_dif > cur_dea:
                    macd_signal = "金叉"
                elif prev_dif >= prev_dea and cur_dif < cur_dea:
                    macd_signal = "死叉"
                elif cur_dif > cur_dea:
                    macd_signal = "多头"
                else:
                    macd_signal = "空头"

    return {
        "dif": round(dif[-1], 4) if dif else None,
        "dea": round(dea[-1], 4) if dea else None,
        "macd": round(macd_val[-1], 4) if macd_val else None,
        "signal": macd_signal
    }

def calc_rsi(closes, periods=[6, 12, 24]):
    result = {}
    for p in periods:
        if len(closes) < p + 1:
            result[f"rsi_{p}"] = None
            continue
        gains = losses = 0
        for i in range(-p, 0):
            diff = closes[i] - closes[i-1]
            if diff > 0: gains += diff
            else: losses -= diff
        avg_gain = gains / p
        avg_loss = losses / p if losses > 0 else 0.001
        rsi = 100 - (100 / (1 + avg_gain / avg_loss))
        result[f"rsi_{p}"] = round(rsi, 1)
    return result

def calc_kdj(kline_data, n=9, m1=3, m2=3):
    if len(kline_data) < n: return {"k": None, "d": None, "j": None}
    highs = [d["high"] for d in kline_data]
    lows = [d["low"] for d in kline_data]
    closes = [d["close"] for d in kline_data]

    k_list, d_list = [50], [50]
    for i in range(n - 1, len(highs)):
        hn = max(highs[i-n+1:i+1])
        ln = min(lows[i-n+1:i+1])
        rsv = (closes[i] - ln) / (hn - ln) * 100 if hn != ln else 50
        k = (2/3) * k_list[-1] + (1/3) * rsv
        d = (2/3) * d_list[-1] + (1/3) * k
        k_list.append(k)
        d_list.append(d)

    k_val = round(k_list[-1], 1)
    d_val = round(d_list[-1], 1)
    j_val = round(3 * k_val - 2 * d_val, 1)
    return {"k": k_val, "d": d_val, "j": j_val}

def calc_boll(closes, period=20, nbdev=2):
    if len(closes) < period: return {"upper": None, "mid": None, "lower": None, "position": "数据不足"}
    mid = sum(closes[-period:]) / period
    std = math.sqrt(sum((c - mid) ** 2 for c in closes[-period:]) / period)
    upper = mid + nbdev * std
    lower = mid - nbdev * std
    cur = closes[-1]
    if cur > upper:
        pos = "上轨上方(强势/超买)"
    elif cur > mid + (upper - mid) * 0.5:
        pos = "中上区间(偏强)"
    elif cur > mid - (mid - lower) * 0.5:
        pos = "中下区间(偏弱)"
    elif cur > lower:
        pos = "下轨附近(支撑)"
    else:
        pos = "下轨下方(超卖)"
    return {
        "upper": round(upper, 3),
        "mid": round(mid, 3),
        "lower": round(lower, 3),
        "position": pos,
    }

# ============ 技术指标说明 ============

TECH_INDICATOR_INFO = {
    "MACD": {
        "name": "MACD（指数平滑异同移动平均线）",
        "bull_signals": [
            ("金叉", "DIF上穿DEA，且位于零轴上方，代表中期看涨信号"),
            ("零轴上方多头", "DIF和DEA均在零轴上方，多头趋势强劲"),
            ("底背离", "价格创新低但MACD未创新低，预示底部反转"),
        ],
        "bear_signals": [
            ("死叉", "DIF下穿DEA，且位于零轴下方，代表中期看跌信号"),
            ("零轴下方空头", "DIF和DEA均在零轴下方，空头趋势强劲"),
            ("顶背离", "价格创新高但MACD未创新高，预示顶部反转"),
        ],
        "neutral_signals": [
            ("金叉/死叉需结合位置", "零轴附近的交叉信号较弱"),
        ]
    },
    "RSI": {
        "name": "RSI（相对强弱指数）",
        "bull_signals": [
            ("RSI<20 严重超卖", "极度超卖区域，往往酝酿反弹机会"),
            ("RSI<30 超卖", "超卖区域，可能出现技术性反弹"),
            ("RSI低位回升", "从超卖区向上突破，技术性转强"),
        ],
        "bear_signals": [
            ("RSI>80 严重超买", "极度超买区域，回调风险加大"),
            ("RSI>70 超买", "超买区域，注意短期回调风险"),
            ("RSI高位回落", "从超买区向下突破，技术性转弱"),
        ],
        "neutral_signals": [
            ("RSI 40-60 中性区间", "多空力量相对均衡，方向不明"),
        ]
    },
    "KDJ": {
        "name": "KDJ（随机指标）",
        "bull_signals": [
            ("金叉", "K线上穿D线，买入信号"),
            ("J值<0 超卖", "极度超卖，反弹概率大"),
            ("低位金叉", "20以下金叉可靠性较高"),
        ],
        "bear_signals": [
            ("死叉", "K线下穿D线，卖出信号"),
            ("J值>100 超买", "极度超买，回调风险大"),
            ("高位死叉", "80以上死叉可靠性较高"),
        ],
        "neutral_signals": [
            ("KDJ交叉频繁", "震荡行情中信号频繁，需结合其他指标"),
        ]
    },
    "BOLL": {
        "name": "BOLL（布林带）",
        "bull_signals": [
            ("触及下轨支撑", "价格触及布林下轨，获得支撑反弹概率大"),
            ("下轨下方超卖", "跌破下轨，极度超卖，反弹概率大"),
            ("中轨支撑", "回踩中轨获得支撑"),
        ],
        "bear_signals": [
            ("触及上轨压力", "价格触及布林上轨，注意回调风险"),
            ("上轨上方超买", "突破上轨，极度超买，风险积聚"),
            ("中轨压力", "反弹至中轨受阻"),
        ],
        "neutral_signals": [
            ("中上/中下区间", "价格在中性区间运行，方向待确认"),
        ]
    },
    "均线": {
        "name": "均线系统（MA5/10/20/60）",
        "bull_signals": [
            ("多头排列", "短期>中期>长期均线，强势上涨趋势"),
            ("价格站上均线", "短期均线上穿中期均线"),
        ],
        "bear_signals": [
            ("空头排列", "短期<中期<长期均线，弱势下跌趋势"),
            ("价格跌破均线", "短期均线下穿中期均线"),
        ],
        "neutral_signals": [
            ("交叉整理", "均线纠缠，震荡行情"),
        ]
    }
}

# ============ K线形态识别（带利好/利空标注）============

CANDLESTICK_INFO = {
    "🔴 锤子线": {"meaning": "底部反转信号，下影线较长表明下方支撑强", "type": "bull", "type_label": "利好"},
    "🔺 倒锤子线": {"meaning": "潜在反转信号，上影线较长需次日确认", "type": "bull", "type_label": "中性偏多"},
    "➖ 十字星": {"meaning": "多空分歧剧烈，变盘信号", "type": "neutral", "type_label": "中性"},
    "🟢 大阳线": {"meaning": "强势上涨，多头力量充足", "type": "bull", "type_label": "利好"},
    "🔴 大阴线": {"meaning": "大幅下跌，空头力量强劲", "type": "bear", "type_label": "利空"},
    "🟢 光头光脚阳线": {"meaning": "极强看涨，从头到尾一路上涨", "type": "bull", "type_label": "利好"},
    "🔴 光头光脚阴线": {"meaning": "极强看跌，从头到尾一路下跌", "type": "bear", "type_label": "利空"},
    "🌅 早晨之星": {"meaning": "三连看涨反转组合，底部信号强烈", "type": "bull", "type_label": "利好"},
    "🌇 黄昏之星": {"meaning": "三连看跌反转组合，顶部信号强烈", "type": "bear", "type_label": "利空"},
    "🟢 看涨吞没": {"meaning": "阳线完全包住前阴线，反转信号强烈", "type": "bull", "type_label": "利好"},
    "🔴 看跌吞没": {"meaning": "阴线完全包住前阳线，反转信号强烈", "type": "bear", "type_label": "利空"},
    "🟢 三白兵": {"meaning": "连续三根阳线且创新高，强势上涨趋势", "type": "bull", "type_label": "利好"},
    "🔴 三只乌鸦": {"meaning": "连续三根阴线且创新低，强势下跌趋势", "type": "bear", "type_label": "利空"},
    "🔴 乌云盖顶": {"meaning": "高开低走穿入前阳线中段，看跌信号", "type": "bear", "type_label": "利空"},
    "🟢 刺透形态": {"meaning": "低开高走穿入前阴线中段，看涨信号", "type": "bull", "type_label": "利好"},
    "— 无明显形态": {"meaning": "未识别到明显K线形态", "type": "neutral", "type_label": "中性"},
}

def detect_candlestick_patterns(kline_data):
    if len(kline_data) < 3:
        return []
    patterns = []
    n = len(kline_data)

    def body_size(d):
        return abs(d["close"] - d["open"])

    def upper_shadow(d):
        return d["high"] - max(d["open"], d["close"])

    def lower_shadow(d):
        return min(d["open"], d["close"]) - d["low"]

    def is_bullish(d):
        return d["close"] > d["open"]

    def avg_body(i, length):
        if i < length or i >= n:
            return 0
        return sum(body_size(kline_data[j]) for j in range(i - length, i)) / length

    d0 = kline_data[-1]
    d1 = kline_data[-2] if n >= 2 else None
    d2 = kline_data[-3] if n >= 3 else None

    bs0 = body_size(d0)
    avg_bs = avg_body(n, 10) if n >= 10 else bs0
    if avg_bs == 0:
        avg_bs = 0.01

    if bs0 < avg_bs * 1.2:
        us = upper_shadow(d0)
        ls = lower_shadow(d0)
        if ls > bs0 * 2 and us < bs0 * 0.3:
            patterns.append("🔴 锤子线")
        elif us > bs0 * 2 and ls < bs0 * 0.3:
            patterns.append("🔺 倒锤子线")
        if us < bs0 * 0.1 and ls < bs0 * 0.1 and bs0 > avg_bs * 0.5:
            patterns.append("➖ 十字星")

    if bs0 > avg_bs * 2:
        if is_bullish(d0):
            patterns.append("🟢 大阳线")
        else:
            patterns.append("🔴 大阴线")

    if d0["open"] == d0["low"] and d0["close"] == d0["high"] and is_bullish(d0):
        patterns.append("🟢 光头光脚阳线")
    elif d0["open"] == d0["high"] and d0["close"] == d0["low"] and not is_bullish(d0):
        patterns.append("🔴 光头光脚阴线")

    if d1 is not None and d2 is not None:
        if (not is_bullish(d2) and body_size(d2) > avg_bs and
            body_size(d1) < avg_bs * 0.3 and
            is_bullish(d0) and body_size(d0) > avg_bs):
            patterns.append("🌅 早晨之星")

        if (is_bullish(d2) and body_size(d2) > avg_bs and
            body_size(d1) < avg_bs * 0.3 and
            not is_bullish(d0) and body_size(d0) > avg_bs):
            patterns.append("🌇 黄昏之星")

        if (not is_bullish(d1) and is_bullish(d0) and
            d0["close"] > d1["open"] and d0["open"] < d1["close"] and
            body_size(d0) > body_size(d1) * 1.2):
            patterns.append("🟢 看涨吞没")
        elif (is_bullish(d1) and not is_bullish(d0) and
              d0["close"] < d1["open"] and d0["open"] > d1["close"] and
              body_size(d0) > body_size(d1) * 1.2):
            patterns.append("🔴 看跌吞没")

    if d1 is not None and d2 is not None:
        if (is_bullish(d0) and is_bullish(d1) and is_bullish(d2) and
            d0["close"] > d1["close"] > d2["close"]):
            patterns.append("🟢 三白兵")
        elif (not is_bullish(d0) and not is_bullish(d1) and not is_bullish(d2) and
              d0["close"] < d1["close"] < d2["close"]):
            patterns.append("🔴 三只乌鸦")

    if d1 is not None:
        if (is_bullish(d1) and not is_bullish(d0) and
            d0["open"] > d1["high"] and d0["close"] < (d1["open"] + d1["close"]) / 2):
            patterns.append("🔴 乌云盖顶")
        if (not is_bullish(d1) and is_bullish(d0) and
            d0["open"] < d1["low"] and d0["close"] > (d1["open"] + d1["close"]) / 2):
            patterns.append("🟢 刺透形态")

    if not patterns:
        patterns.append("— 无明显形态")

    return patterns


def describe_macd_form(macd):
    sig = macd.get("signal", "")
    if sig == "金叉":
        return "🟢 金叉", "bull", "【利好】DIF上穿DEA，中期趋势转多"
    elif sig == "死叉":
        return "🔴 死叉", "bear", "【利空】DIF下穿DEA，中期趋势转空"
    elif sig == "多头":
        return "🟡 多头运行", "bull", "【利好】DIF在DEA上方，多头趋势"
    elif sig == "空头":
        return "🟡 空头运行", "bear", "【利空】DIF在DEA下方，空头趋势"
    return "⚪ 数据不足", "neutral", "【中性】信号不足，等待确认"


def describe_kdj_form(kdj, kline_data):
    k, d, j = kdj.get("k"), kdj.get("d"), kdj.get("j")
    if k is None:
        return "⚪ 数据不足", "neutral", "【中性】数据不足"
    if len(kline_data) >= 12:
        kdj_prev = calc_kdj(kline_data[:-1])
        pk, pd = kdj_prev.get("k"), kdj_prev.get("d")
        if pk is not None and pd is not None:
            if pk <= pd and k > d:
                return "🟢 金叉", "bull", "【利好】KDJ低位金叉，买入信号"
            elif pk >= pd and k < d:
                return "🔴 死叉", "bear", "【利空】KDJ高位死叉，卖出信号"
    if j is not None:
        if j < 0:
            return "🟢 超卖区(J<0)", "bull", "【利好】极度超卖，反弹概率大"
        elif j > 100:
            return "🔴 超买区(J>100)", "bear", "【利空】极度超买，注意回调风险"
        elif k < 20 and d < 20:
            return "🟡 低位徘徊", "bull", "【中性偏多】KDJ低位，可能蓄势"
        elif k > 80 and d > 80:
            return "🟡 高位徘徊", "bear", "【中性偏空】KDJ高位，回调风险"
    return "⚪ 中性区间", "neutral", "【中性】KDJ在中性区间"


def describe_boll_form(boll):
    pos = boll.get("position", "数据不足")
    if "上方" in pos and "超买" in pos:
        return "🔴 " + pos, "bear", "【利空】价格触及布林上轨，回调风险"
    elif "偏强" in pos:
        return "🟡 " + pos, "bull", "【中性偏多】价格偏强，但需警惕"
    elif "偏弱" in pos:
        return "🟡 " + pos, "bear", "【中性偏空】价格偏弱，注意支撑"
    elif "支撑" in pos:
        return "🟢 " + pos, "bull", "【利好】价格获布林下轨支撑"
    elif "超卖" in pos:
        return "🟢 " + pos, "bull", "【利好】跌破布林下轨，超卖反弹"
    return "⚪ " + pos, "neutral", "【中性】价格在中性区间"


# ============ 波动特征 & 关注重点（来自晚报）============

def analyze_volatility(kline_data, basic_data, rt_chg_pct=None, rt_price=None, rt_pre_close=None):
    """分析个股当日波动特征（振幅/量比/影线/新高新低）"""
    if not kline_data or len(kline_data) < 2:
        chg = rt_chg_pct or 0
        return {"vol_level": "数据不足", "features": [], "amplitude": 0, "chg_pct": round(chg, 2), "vol_ratio": 0}
    today = kline_data[-1]
    yesterday = kline_data[-2]
    amplitude = (today["high"] - today["low"]) / yesterday["close"] * 100 if yesterday["close"] else 0
    if rt_chg_pct is not None:
        chg_pct = rt_chg_pct
    else:
        chg_pct = (today["close"] - yesterday["close"]) / yesterday["close"] * 100 if yesterday["close"] else 0
    today_vol = today["volume"]
    avg_vol_5 = sum(d["volume"] for d in kline_data[-6:-1]) / 5 if len(kline_data) >= 6 else today_vol
    vol_ratio = today_vol / avg_vol_5 if avg_vol_5 > 0 else 1
    if basic_data:
        if basic_data.get("amplitude") and basic_data["amplitude"] > 0:
            amplitude = basic_data["amplitude"]
        if basic_data.get("volume_ratio") and basic_data["volume_ratio"] > 0:
            vol_ratio = basic_data["volume_ratio"]
    cur_close = rt_price if rt_price and rt_price > 0 else today["close"]
    body = abs(cur_close - today["open"])
    upper_shadow = today["high"] - max(today["open"], cur_close)
    lower_shadow = min(today["open"], cur_close) - today["low"]
    total_range = today["high"] - today["low"] if today["high"] != today["low"] else 0.01
    features = []
    if amplitude > 5:
        features.append(f"振幅{amplitude:.1f}%，大幅波动"); vol_level = "高波动"
    elif amplitude > 3:
        features.append(f"振幅{amplitude:.1f}%，显著波动"); vol_level = "中高波动"
    elif amplitude > 1.5:
        features.append(f"振幅{amplitude:.1f}%，正常波动"); vol_level = "正常"
    else:
        features.append(f"振幅{amplitude:.1f}%，低波动"); vol_level = "低波动"
    if chg_pct > 0 and cur_close > today["open"]:
        features.append("收阳线，买盘积极")
    elif chg_pct < 0 and cur_close < today["open"]:
        features.append("收阴线，卖盘主导")
    if vol_ratio > 2:
        features.append(f"量比{vol_ratio:.1f}，明显放量")
    elif vol_ratio > 1.3:
        features.append(f"量比{vol_ratio:.1f}，温和放量")
    elif vol_ratio < 0.7:
        features.append(f"量比{vol_ratio:.1f}，缩量运行")
    else:
        features.append(f"量比{vol_ratio:.1f}，量能平稳")
    if total_range > 0:
        if upper_shadow / total_range > 0.5:
            features.append("长上影线，上方抛压明显")
        if lower_shadow / total_range > 0.5:
            features.append("长下影线，下方支撑较强")
    if len(kline_data) >= 10:
        high_10 = max(d["high"] for d in kline_data[-11:-1])
        low_10 = min(d["low"] for d in kline_data[-11:-1])
        if today["high"] > high_10: features.append("创10日新高")
        if today["low"] < low_10: features.append("创10日新低")
    if len(kline_data) >= 20:
        high_20 = max(d["high"] for d in kline_data[-21:-1])
        low_20 = min(d["low"] for d in kline_data[-21:-1])
        if today["high"] > high_20: features.append("创20日新高")
        if today["low"] < low_20: features.append("创20日新低")
    if basic_data and basic_data.get("turnover") and basic_data["turnover"] > 0:
        features.append(f"换手率{basic_data['turnover']:.2f}%")
    return {"vol_level": vol_level, "features": features, "amplitude": round(amplitude, 2),
            "chg_pct": round(chg_pct, 2), "vol_ratio": round(vol_ratio, 1)}


def generate_focus_points(stocks_data, sectors):
    """生成下个交易日关注重点"""
    focus_points = []
    for s in stocks_data:
        name = s["name"]
        vol = s.get("volatility", {})
        vol_level = vol.get("vol_level", "")
        chg_pct = s.get("change_pct", 0)
        if vol_level == "高波动":
            if chg_pct < -3:
                focus_points.append(f"🔴 {name}：今日大幅下跌{chg_pct:.1f}%，关注明日是否止跌企稳，留意支撑位得失")
            elif chg_pct > 3:
                focus_points.append(f"🟢 {name}：今日大幅上涨{chg_pct:.1f}%，关注明日能否延续强势，观察量能是否跟上")
            else:
                focus_points.append(f"⚡ {name}：大幅震荡，关注多空博弈结果")
        features = vol.get("features", [])
        for f in features:
            if "长上影线" in f:
                focus_points.append(f"🔺 {name}：上影线较长，关注明日能否突破今日高点")
                break
            if "长下影线" in f:
                focus_points.append(f"🔻 {name}：下影线较长，关注明日是否确认支撑有效")
                break
            if "缩量" in f:
                focus_points.append(f"📊 {name}：缩量运行，关注是否为蓄势整理还是量能不足")
                break
            if "放量" in f and "明显" in f:
                focus_points.append(f"📊 {name}：放量明显，关注资金动向持续性")
                break
        pnl = s.get("pnl_pct")
        if pnl is not None and pnl < -10:
            focus_points.append(f"⚠️ {name}：累计亏损{pnl:.1f}%，密切关注止损位")
        mf = s.get("money_flow")
        if mf:
            mfi = mf.get("main_net_inflow", 0)
            if mfi is not None and abs(mfi) > 5000:
                if mfi < 0:
                    focus_points.append(f"📉 {name}：主力净流出{abs(mfi)/10000:.1f}万，警惕资金撤离")
                else:
                    focus_points.append(f"📈 {name}：主力净流入{mfi/10000:.1f}万，关注是否有持续买入")
    matched_sectors_done = set()
    for s in stocks_data:
        sector_info = STOCK_SECTOR.get(s["code"], {})
        sector_name = sector_info.get("sector", "")
        if sector_name and sectors:
            for sn, sd in sectors.items():
                if sector_name in sn or sn in sector_name or (sector_info.get("sw_keyword", "") in sn):
                    key = sn
                    if key not in matched_sectors_done:
                        matched_sectors_done.add(key)
                        chg = sd.get("change_pct", 0)
                        if chg > 2:
                            focus_points.append(f"📈 板块 [{sn}] 今日强势+{chg:.2f}%，关注{sector_name}板块轮动持续性")
                        elif chg < -2:
                            focus_points.append(f"📉 板块 [{sn}] 今日走弱{chg:.2f}%，注意{sector_name}板块风险传导")
                    break
    if not focus_points:
        focus_points.append("📌 市场整体波动平稳，建议维持现有仓位，关注盘面变化")
    return focus_points


# ============ 综合评分 ============

POSITIVE_KW = ["增长","盈利","超预期","利好","获得","中标","签约","合作","增持","回购","分红","获批","上涨","推荐","上调"]
NEGATIVE_KW = ["下降","亏损","低于预期","利空","风险","处罚","违规","减持","质押","爆雷","下滑","跌","违约","调查","卖出","下调","退市"]

def score_technical(tech, realtime):
    s = 50; sigs = []
    macd_sig = tech.get("macd", {}).get("signal", "")
    if macd_sig == "金叉": s += 18; sigs.append(("MACD 金叉","bull"))
    elif macd_sig == "死叉": s -= 18; sigs.append(("MACD 死叉","bear"))
    elif macd_sig == "多头": s += 8; sigs.append(("MACD 多头","bull"))
    elif macd_sig == "空头": s -= 8; sigs.append(("MACD 空头","bear"))

    rsi6 = tech.get("rsi", {}).get("rsi_6")
    if rsi6 is not None:
        if rsi6 < 20: s += 15; sigs.append((f"RSI 超卖({rsi6:.0f})","bull"))
        elif rsi6 < 30: s += 10; sigs.append((f"RSI 偏低({rsi6:.0f})","bull"))
        elif rsi6 < 55: s += 0; sigs.append((f"RSI 中性({rsi6:.0f})","neutral"))
        elif rsi6 < 70: s -= 4; sigs.append((f"RSI 偏高({rsi6:.0f})","bear"))
        elif rsi6 < 80: s -= 10; sigs.append((f"RSI 超买({rsi6:.0f})","bear"))
        else: s -= 15; sigs.append((f"RSI 严重超买({rsi6:.0f})","bear"))

    ma_status = tech.get("ma_status", "")
    if ma_status == "多头排列": s += 15; sigs.append(("均线多头排列","bull"))
    elif ma_status == "空头排列": s -= 15; sigs.append(("均线空头排列","bear"))

    kdj_j = tech.get("kdj", {}).get("j")
    if kdj_j is not None:
        if kdj_j < 0: s += 8; sigs.append((f"KDJ 超卖(J={kdj_j:.0f})","bull"))
        elif kdj_j > 100: s -= 8; sigs.append((f"KDJ 超买(J={kdj_j:.0f})","bear"))

    chg = realtime.get("change_pct", 0) if realtime else 0
    if chg >= 3: s += 6; sigs.append((f"今日+{chg:.2f}%","bull"))
    elif chg <= -3: s -= 6; sigs.append((f"今日{chg:.2f}%","bear"))

    return max(0, min(100, s)), sigs

def score_sentiment(news_list):
    if not news_list: return 50, [("暂无资讯","neutral")]
    pos = neg = 0
    for n in news_list[:8]:
        t = n.get("title","") + n.get("content","")
        p = sum(1 for kw in POSITIVE_KW if kw in t)
        ng = sum(1 for kw in NEGATIVE_KW if kw in t)
        if p > ng: pos += 1
        elif ng > p: neg += 1
    total = len(news_list[:8])
    s = 50 + (pos - neg) / total * 30 if total else 50
    sig = f"资讯情绪({pos}正/{neg}负/{total-pos-neg}中)"
    typ = "bull" if pos > neg * 2 else ("bear" if neg > pos * 2 else "neutral")
    return max(0, min(100, s)), [(sig, typ)]

def score_fund_flow(kline_data, realtime, money_flow):
    s = 50; sigs = []
    if not kline_data or len(kline_data) < 2: return s, sigs

    today_vol = kline_data[-1]["volume"]
    avg_vol = sum(d["volume"] for d in kline_data[-6:-1]) / 5 if len(kline_data) >= 6 else today_vol
    vr = today_vol / avg_vol if avg_vol > 0 else 1.0
    if vr > 2.0: s += 8; sigs.append((f"量比{vr:.1f} 放量明显","bull"))
    elif vr > 1.2: s += 3; sigs.append((f"量比{vr:.1f} 温和放量","neutral"))
    elif vr < 0.5: s -= 5; sigs.append((f"量比{vr:.1f} 缩量","bear"))

    if money_flow:
        mfi = money_flow.get("main_net_inflow", 0)
        if mfi > 5000: s += 10; sigs.append((f"主力净流入{mfi/10000:.1f}万","bull"))
        elif mfi > 0: s += 5; sigs.append((f"主力小幅流入{mfi/10000:.1f}万","bull"))
        elif mfi < -5000: s -= 10; sigs.append((f"主力净流出{abs(mfi)/10000:.1f}万","bear"))
        elif mfi < 0: s -= 5; sigs.append((f"主力小幅流出{abs(mfi)/10000:.1f}万","bear"))

    if len(kline_data) >= 20:
        high20 = max(d["high"] for d in kline_data[-20:])
        low20 = min(d["low"] for d in kline_data[-20:])
        cur = kline_data[-1]["close"]
        pos_pct = (cur - low20) / (high20 - low20) * 100 if high20 != low20 else 50
        if pos_pct > 80: sigs.append((f"近20日高位({pos_pct:.0f}%)","bear"))
        elif pos_pct < 20: sigs.append((f"近20日低位({pos_pct:.0f}%)","bull"))

    return max(0, min(100, s)), sigs

def advice_from_score(score):
    if score >= 75: return {"label":"强烈买入","color":"#FF4444","icon":"🚀"}
    elif score >= 60: return {"label":"买入","color":"#FF8C00","icon":"📈"}
    elif score >= 40: return {"label":"持有","color":"#FFAA00","icon":"⚖️"}
    elif score >= 25: return {"label":"减仓","color":"#26A69A","icon":"📉"}
    else: return {"label":"清仓","color":"#00CC66","icon":"🔴"}

# ============ 主流程 ============

def main():
    print("=" * 50)
    print("A股持仓追踪 · 综合报告生成 (v4 早晚报合并)")
    print(f"时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 50)

    codes = [s["code"] for s in STOCKS]
    names = {s["code"]: s["name"] for s in STOCKS}
    costs = {s["code"]: s["cost"] for s in STOCKS}
    qtys = {s["code"]: s["quantity"] for s in STOCKS}

    # 1. 获取行情数据（多源冗余：新浪 -> 东方财富）
    print("\n[1/6] 获取行情数据(多源冗余)...")
    trade_date = get_latest_trade_date()
    
    # 数据源1：新浪财经
    realtime_data = fetch_realtime_batch(codes, trade_date)
    if not realtime_data or len(realtime_data) < len(codes) * 0.5:
        print("  [备选] 新浪数据不足，尝试东方财富...")
        realtime_data = fetch_realtime_sina(codes)  # 重试
    
    print(f"  交易日: {trade_date}, 获取到 {len(realtime_data)} 只股票行情")

    # 2. 获取K线 + 计算技术指标
    print("[2/6] 获取K线 & 计算技术指标...")
    all_stocks = []
    for stock in STOCKS:
        code = stock["code"]
        name = stock["name"]
        cost = stock["cost"]
        qty = stock["quantity"]

        print(f"  {name}({code})...")
        rt = realtime_data.get(code, {})
        
        # 多源K线：新浪优先 -> 备用东方财富
        kline = fetch_daily(code, count=120)
        if not kline or len(kline) < 60:
            print(f"    [备选] 新浪K线数据不足({len(kline)}条)，尝试东方财富...")
            kline_sina = fetch_daily_sina(code, count=120)
            if kline_sina and len(kline_sina) > len(kline):
                kline = kline_sina
        
        if not kline:
            all_stocks.append({"code": code, "name": name, "cost": cost, "quantity": qty,
                               "realtime": rt, "tech": {}, "news": [], "errors": ["K线数据获取失败"]})
            continue

        closes = [d["close"] for d in kline]

        # 计算指标
        macd = calc_macd(closes)
        rsi = calc_rsi(closes)
        kdj = calc_kdj(kline)
        boll = calc_boll(closes)
        ma5 = calc_ma(closes, 5)
        ma10 = calc_ma(closes, 10)
        ma20 = calc_ma(closes, 20)
        ma60 = calc_ma(closes, 60)

        if ma5 and ma10 and ma20:
            ma_status = "多头排列" if ma5 > ma10 > ma20 else ("空头排列" if ma5 < ma10 < ma20 else "交叉整理")
        else:
            ma_status = "数据不足"

        tech = {"macd": macd, "rsi": rsi, "kdj": kdj, "boll": boll,
                "ma5": ma5, "ma10": ma10, "ma20": ma20, "ma60": ma60, "ma_status": ma_status}

        # 盈亏计算（提取price用于后续分析）
        price = rt.get("price", rt.get("close", closes[-1] if closes else 0))

        # 获取资金流向（多源）
        money_flow = fetch_money_flow(code, trade_date)

        # 获取每日指标 & 波动分析
        basic = fetch_daily_basic(code, trade_date)
        rt_chg_pct = rt.get("change_pct", 0)
        rt_pre_close = rt.get("pre_close", 0)
        volatility = analyze_volatility(kline, basic, rt_chg_pct=rt_chg_pct, rt_price=price, rt_pre_close=rt_pre_close)

        # 评分
        t_score, t_sigs = score_technical(tech, rt)
        s_score, s_sigs = 50, []
        f_score, f_sigs = score_fund_flow(kline, rt, money_flow)

        # 盈亏
        pnl_pct = (price - cost) / cost * 100 if cost > 0 and price > 0 else None
        pnl_amt = (price - cost) * qty if cost > 0 and price > 0 else None

        # K线形态识别
        kline_patterns = detect_candlestick_patterns(kline)

        all_stocks.append({
            "code": code, "name": name, "cost": cost, "quantity": qty,
            "realtime": rt, "kline_latest": kline[-1] if kline else {},
            "kline_recent": kline[-5:],
            "tech": tech, "price": price,
            "change_pct": rt_chg_pct,
            "pnl_pct": pnl_pct, "pnl_amt": pnl_amt,
            "t_score": t_score, "t_sigs": t_sigs,
            "f_score": f_score, "f_sigs": f_sigs,
            "money_flow": money_flow,
            "volatility": volatility,
            "basic": basic,
            "kline_patterns": kline_patterns,
            "news": [],
            "errors": []
        })

    # 3. 获取新闻（多源：NeoData -> 东方财富）
    print("[3/6] 获取新闻资讯(多源冗余)...")
    for s in all_stocks:
        print(f"  {s['name']}...")
        news = fetch_news_neodata(s["name"], s["code"])
        if not news:
            print(f"    [备选] NeoData无数据，尝试东方财富...")
            news = fetch_news_eastmoney(s["code"])
        s["news"] = news
        s_score, s_sigs = score_sentiment(news)
        s["s_score"] = s_score
        s["s_sigs"] = s_sigs
        pos_count = neg_count = neu_count = 0
        for n_item in (news or [])[:8]:
            t = n_item.get("title", "") + n_item.get("content", "")
            p = sum(1 for kw in POSITIVE_KW if kw in t)
            ng = sum(1 for kw in NEGATIVE_KW if kw in t)
            if p > ng: pos_count += 1
            elif ng > p: neg_count += 1
            else: neu_count += 1
        s["sentiment_detail"] = {"pos": pos_count, "neg": neg_count, "neu": neu_count, "total": len((news or [])[:8])}

    # 3.5 获取板块数据（Tushare 申万行业，来自晚报）
    print("[3.5/6] 获取板块数据(Tushare 申万行业)...")
    sectors = fetch_sector_daily(trade_date)
    print(f"  获取到 {len(sectors)} 个板块数据")
    # 为每只股票匹配板块
    for s in all_stocks:
        sector_info = STOCK_SECTOR.get(s["code"], {})
        s["sector_name"] = sector_info.get("sector", "未配置")
        matched = None
        if sectors:
            keyword = sector_info.get("sw_keyword", s["sector_name"])
            for sn, sd in sectors.items():
                if keyword in sn or sn in keyword:
                    matched = {"name": sn, **sd}
                    break
        s["sector_data"] = matched

    # 4. 综合评分
    print("[4/6] 综合评分 & 生成报告...")
    for s in all_stocks:
        total = s.get("t_score", 50) * 0.40 + s.get("s_score", 50) * 0.30 + s.get("f_score", 50) * 0.30
        s["total_score"] = round(total, 1)
        s["advice"] = advice_from_score(total)

        s["risks"] = []
        if s.get("t_score", 50) < 35: s["risks"].append("技术形态偏弱，注意止损")
        if s.get("s_score", 50) < 35: s["risks"].append("近期利空消息较多，谨慎操作")
        if s.get("pnl_pct") is not None and s["pnl_pct"] < -15: s["risks"].append(f"当前亏损 {s['pnl_pct']:.1f}%，建议评估止损位")

    # 获取市场指数
    print("  获取市场指数...")
    market_indices = fetch_index_realtime(["000001.SH", "399001.SZ", "000300.SH"])

    # 生成关注重点（来自晚报）
    print("  生成下一交易日关注重点...")
    focus_points = generate_focus_points(all_stocks, sectors)

    # 5. 生成HTML
    print("[5/6] 生成HTML报告...")
    html = build_html(all_stocks, market_indices, sectors, focus_points)
    chinese_date = get_chinese_date(trade_date)
    report_filename = f"{chinese_date}交易日综合报告.html"
    report_path = REPORTS_DIR / report_filename
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"\n[OK] 综合报告已生成: {report_path}")
    return str(report_path)


# ============ HTML 生成 ============

def build_html(stocks, market_indices, sectors, focus_points):
    trade_date = get_latest_trade_date()
    chinese_date = get_chinese_date(trade_date)
    fetch_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 市场指数条
    mi_html = ""
    for name, d in market_indices.items():
        pct = d.get("change_pct", 0)
        c = "#FF4444" if pct >= 0 else "#00CC66"
        mi_html += f'<span class="idx-item"><b>{name}</b> <span style="color:{c}">{"+" if pct>=0 else ""}{pct:.2f}%</span></span>'

    # 持仓总览汇总
    total_cost = sum(s["cost"] * s["quantity"] for s in stocks if s.get("cost"))
    total_pnl = sum(s.get("pnl_amt", 0) or 0 for s in stocks)
    pnl_c = "#FF4444" if total_pnl >= 0 else "#00CC66"
    pnl_sign = "+" if total_pnl >= 0 else ""
    
    # 今日盈亏（当日涨跌 × 持仓量）
    day_pnl = 0
    for s in stocks:
        rt = s.get("realtime", {})
        price = s.get("price", 0)
        pre_close = rt.get("pre_close", 0)
        if pre_close and pre_close > 0 and price > 0:
            day_pnl += (price - pre_close) * s["quantity"]
    day_c = "#FF4444" if day_pnl >= 0 else "#00CC66"
    day_sign = "+" if day_pnl >= 0 else ""
    
    # 汇总全市场情绪（各股票加权平均）
    total_pos = sum(s.get("sentiment_detail",{}).get("pos",0) for s in stocks)
    total_neg = sum(s.get("sentiment_detail",{}).get("neg",0) for s in stocks)
    total_neu = sum(s.get("sentiment_detail",{}).get("neu",0) for s in stocks)
    total_sent = total_pos + total_neg + total_neu
    if total_sent > 0:
        pct_pos = total_pos / total_sent * 100
        pct_neg = total_neg / total_sent * 100
        pct_neu = total_neu / total_sent * 100
        overall_sentiment_html = f'''
        <div class="summary-item" style="min-width:200px">
          <div class="summary-label">全市场情绪</div>
          <div class="sentiment-mini">
            <div class="sent-mini-bar">
              <span style="width:{pct_pos}%;background:#FF6B6B;display:inline-block;height:6px;border-radius:3px 0 0 3px"></span>
              <span style="width:{pct_neu}%;background:#8B949E;display:inline-block;height:6px"></span>
              <span style="width:{pct_neg}%;background:#26A69A;display:inline-block;height:6px;border-radius:0 3px 3px 0"></span>
            </div>
            <div class="sent-mini-labels">
              <span style="color:#FF6B6B;font-size:12px">📈利多 {total_pos}条</span>
              <span style="color:#8B949E;font-size:12px">中性 {total_neu}条</span>
              <span style="color:#26A69A;font-size:12px">📉利空 {total_neg}条</span>
            </div>
          </div>
        </div>'''
    else:
        overall_sentiment_html = ''

    # 板块情绪概览HTML
    sector_overview_html = ""
    for s in stocks:
        sd = s.get("sector_data")
        sn = s.get("sector_name", "")
        if sd:
            chg = sd.get("change_pct", 0)
            c = "#FF4444" if chg >= 0 else "#00CC66"
            if chg > 3: sentiment_desc = "🔥 强势领涨"
            elif chg > 1: sentiment_desc = "📈 偏强运行"
            elif chg > -1: sentiment_desc = "⚖️ 跟随大势"
            elif chg > -3: sentiment_desc = "📉 偏弱运行"
            else: sentiment_desc = "❄️ 明显走弱"
            sector_overview_html += f'<div class="sector-card"><div class="sector-name">{s["name"]} → {sn}</div><div class="sector-detail"><span style="color:{c};font-weight:600">{"+" if chg>=0 else ""}{chg:.2f}%</span> <small class="dim">| {sentiment_desc}</small></div></div>'
        else:
            sector_overview_html += f'<div class="sector-card"><div class="sector-name">{s["name"]} → {sn}</div><div class="sector-detail"><small class="dim">板块数据暂无</small></div></div>'

    # ============ 持仓总览（桌面表格 + 移动端卡片）============
    # 表格结构：建议 | 股票 | 持仓 | 成本/现价(上下) | 涨跌+当日盈亏 / 总盈亏 | 主力资金
    rows_html = ""
    mobile_cards_html = ""
    for s in stocks:
        price = s.get("price", 0)
        chg = s.get("realtime", {}).get("change_pct", 0)
        pnl = s.get("pnl_pct")
        pnl_amt = s.get("pnl_amt")
        pc = "#FF4444" if (pnl or 0) >= 0 else "#00CC66"
        ps = "+" if (pnl or 0) >= 0 else ""
        prc_c = "#FF4444" if chg >= 0 else "#00CC66"
        adv = s.get("advice", {})
        
        # 资金流向
        mf = s.get("money_flow", {})
        mfi = mf.get("main_net_inflow", 0) if mf else 0
        mf_c = "#FF4444" if mfi >= 0 else "#00CC66"
        mf_text = f'{"+" if mfi >= 0 else ""}{mfi/10000:.1f}万' if mfi else "—"

        # 建议颜色
        adv_bg = adv.get('color','#888')
        
        # 当日盈亏金额 = 涨跌额 × 持仓量（涨跌额 = 现价 × 涨跌幅 / 100）
        daily_pnl_amt = price * chg / 100 * s["quantity"] if price and chg else 0
        daily_pnl_c = "#FF4444" if daily_pnl_amt >= 0 else "#00CC66"
        daily_pnl_sign = "+" if daily_pnl_amt >= 0 else ""
        chg_display = f'<span style="color:{prc_c}">{"+" if chg>=0 else ""}{chg:.2f}%</span>'
        daily_pnl_display = f'<span class="daily-pnl" style="color:{daily_pnl_c}">({daily_pnl_sign}¥{abs(daily_pnl_amt):,.0f})</span>'
        pnl_display = f'<span style="color:{pc}">{ps}{pnl:.2f}% / {ps}¥{abs(pnl_amt or 0):,.0f}</span>'
        
        # 资讯情绪（个股级别）
        sd = s.get("sentiment_detail", {"pos": 0, "neg": 0, "neu": 0, "total": 0})
        sd_pos = sd.get("pos", 0)
        sd_neg = sd.get("neg", 0)
        sd_total = sd.get("total", 0)
        if sd_total > 0:
            if sd_pos > sd_neg * 1.5:
                sent_tag_html = '<span class="sent-table-tag sent-bull">📈利好</span>'
            elif sd_neg > sd_pos * 1.5:
                sent_tag_html = '<span class="sent-table-tag sent-bear">📉利空</span>'
            else:
                sent_tag_html = '<span class="sent-table-tag sent-neutral">⚖中性</span>'
            sent_detail_html = f'<small class="dim">{sd_pos}正/{sd_neg}负</small>'
        else:
            sent_tag_html = '<span class="sent-table-tag sent-neutral">—</span>'
            sent_detail_html = ''
        
        rows_html += f'''<tr>
          <td class="advice-cell">
            <span class="advice-badge" style="background:{adv_bg}22;color:{adv_bg};border:1px solid {adv_bg}44">
              {adv.get('icon','⚖️')}&nbsp;{adv.get('label','持有')}
            </span>
          </td>
          <td class="stock-cell">
            <strong>{s["name"]}</strong><br>
            <small class="dim">{s["code"]}</small>
          </td>
          <td class="qty-cell">
            <span class="qty-num">{s["quantity"]:,}</span><small class="dim">股</small>
          </td>
          <td class="price-compare">
            <div class="compare-row"><span class="compare-label">成本</span><span class="compare-val">¥{s["cost"]:.3f}</span></div>
            <div class="compare-row"><span class="compare-label">现价</span><span class="compare-val" style="color:{prc_c}">¥{price:.3f}</span></div>
          </td>
          <td class="change-cell">
            <div class="change-row">
              <span class="change-label">涨跌</span><span class="change-val">{chg_display} {daily_pnl_display}</span>
            </div>
            <div class="change-row">
              <span class="change-label">盈亏</span><span class="change-val" style="color:{pc}">{pnl_display}</span>
            </div>
          </td>
          <td class="money-cell" style="color:{mf_c}">{mf_text}</td>
        </tr>'''

        # ============ 移动端总览卡片（与桌面行一一对应）============
        # 盈亏颜色
        pc = "#FF4444" if (pnl or 0) >= 0 else "#00CC66"
        ps = "+" if (pnl or 0) >= 0 else ""
        prc_c = "#FF4444" if chg >= 0 else "#00CC66"
        # 当日盈亏
        daily_pnl_amt = price * chg / 100 * s["quantity"] if price and chg else 0
        daily_pnl_c = "#FF4444" if daily_pnl_amt >= 0 else "#00CC66"
        daily_pnl_sign = "+" if daily_pnl_amt >= 0 else ""
        mf_c_m = "#FF4444" if mfi >= 0 else "#00CC66"

        mobile_cards_html += f'''<div class="mobile-overview-card">
          <div class="moc-header">
            <div class="moc-left">
              <div class="moc-name">{s["name"]}</div>
              <div class="moc-code">{s["code"]}</div>
            </div>
            <div>
              <div class="moc-advice" style="background:{adv_bg}22;color:{adv_bg};border:1px solid {adv_bg}44">{adv.get('icon','⚖️')}&nbsp;{adv.get('label','持有')}</div>
            </div>
            <div class="moc-price-block">
              <div class="moc-price" style="color:{prc_c}">¥{price:.3f}</div>
              <div class="moc-change" style="color:{prc_c}">{"+" if chg>=0 else ""}{chg:.2f}% {daily_pnl_sign}¥{abs(daily_pnl_amt):,.0f}</div>
            </div>
          </div>
          <hr class="moc-divider">
          <div class="moc-grid">
            <div class="moc-item">
              <span class="moc-item-label">持仓成本</span>
              <span class="moc-item-val">¥{s["cost"]:.3f}</span>
            </div>
            <div class="moc-item">
              <span class="moc-item-label">持仓数量</span>
              <span class="moc-item-val">{s["quantity"]:,}股</span>
            </div>
            <div class="moc-item">
              <span class="moc-item-label">总盈亏</span>
              <span class="moc-pnl" style="color:{pc}">{ps}¥{abs(pnl_amt or 0):,.0f} ({ps}{pnl:.2f}%)</span>
            </div>
            <div class="moc-item">
              <span class="moc-item-label">主力资金</span>
              <span class="moc-item-val" style="color:{mf_c_m}">{mf_text}</span>
            </div>
          </div>
        </div>'''

    # ============ 逐股分析卡片（折叠式）============
    cards_html = ""
    for idx, s in enumerate(stocks):
        price = s.get("price", 0)
        chg = s.get("realtime", {}).get("change_pct", 0)
        pnl = s.get("pnl_pct")
        pnl_amt = s.get("pnl_amt")
        pc = "#FF4444" if (pnl or 0) >= 0 else "#00CC66"
        ps = "+" if (pnl or 0) >= 0 else ""
        prc_c = "#FF4444" if chg >= 0 else "#00CC66"
        adv = s.get("advice", {})
        adv_bg = adv.get('color','#888')
        tech = s.get("tech", {})

        # ---- 技术指标说明 + 利好/利空分栏 ----
        # MACD
        macd = tech.get("macd", {})
        macd_label, macd_type, macd_explain = describe_macd_form(macd)
        macd_info = TECH_INDICATOR_INFO.get("MACD", {})
        
        # KDJ
        kdj = tech.get("kdj", {})
        kdj_label, kdj_type, kdj_explain = describe_kdj_form(kdj, s.get("kline_recent", []))
        kdj_info = TECH_INDICATOR_INFO.get("KDJ", {})
        
        # BOLL
        boll = tech.get("boll", {})
        boll_label, boll_type, boll_explain = describe_boll_form(boll)
        boll_info = TECH_INDICATOR_INFO.get("BOLL", {})
        
        # 均线
        ma_status = tech.get("ma_status", "")
        ma_info = TECH_INDICATOR_INFO.get("均线", {})
        if "多头" in ma_status:
            ma_label, ma_type, ma_explain = f"🟢 {ma_status}", "bull", "【利好】均线多头排列，上升趋势"
        elif "空头" in ma_status:
            ma_label, ma_type, ma_explain = f"🔴 {ma_status}", "bear", "【利空】均线空头排列，下降趋势"
        else:
            ma_label, ma_type, ma_explain = f"🟡 {ma_status}", "neutral", "【中性】均线交叉整理"
        
        # 汇总利好/利空信号
        all_bull = []
        all_bear = []
        all_neutral = []
        
        for sig_name, sig_type, sig_exp in [(macd_label, macd_type, macd_explain), 
                                               (kdj_label, kdj_type, kdj_explain),
                                               (boll_label, boll_type, boll_explain),
                                               (ma_label, ma_type, ma_explain)]:
            if sig_type == "bull":
                all_bull.append((sig_name, sig_exp))
            elif sig_type == "bear":
                all_bear.append((sig_name, sig_exp))
            else:
                all_neutral.append((sig_name, sig_exp))
        
        # 技术指标分栏HTML
        def sig_block(title, items, color):
            if not items: return ""
            items_html = "".join([f'<div class="sig-item"><span class="sig-name">{name}</span><span class="sig-exp">{exp}</span></div>' 
                                 for name, exp in items])
            return f'<div class="sig-column"><div class="sig-column-title" style="color:{color}">{title}</div>{items_html}</div>'
        
        tech_bull_html = sig_block("📈 利好信号", all_bull, "#FF6B6B")
        tech_bear_html = sig_block("📉 利空信号", all_bear, "#26A69A")
        tech_neutral_html = sig_block("⚖️ 中性信号", all_neutral, "#8B949E")
        
        # 技术指标详情说明
        macd_detail = f'<div class="indicator-detail"><b>MACD：</b>{macd_info.get("name","")}，{macd_info.get("bull_signals",[])[0] if macd_info.get("bull_signals") else ""}</div>'
        
        # ---- K线形态 ----
        kline_patterns = s.get("kline_patterns", [])
        patterns_bull_html = ""
        patterns_bear_html = ""
        patterns_neutral_html = ""
        
        for p in kline_patterns:
            info = CANDLESTICK_INFO.get(p, {"meaning": "", "type": "neutral", "type_label": "中性"})
            meaning = info.get("meaning", "")
            p_type = info.get("type", "neutral")
            type_label = info.get("type_label", "中性")
            
            if p_type == "bull":
                patterns_bull_html += f'<div class="pattern-item bull-pattern"><span class="pattern-name">{p}</span><span class="pattern-meaning">{meaning}</span><span class="pattern-type-label">✅ {type_label}</span></div>'
            elif p_type == "bear":
                patterns_bear_html += f'<div class="pattern-item bear-pattern"><span class="pattern-name">{p}</span><span class="pattern-meaning">{meaning}</span><span class="pattern-type-label">⚠️ {type_label}</span></div>'
            else:
                patterns_neutral_html += f'<div class="pattern-item neutral-pattern"><span class="pattern-name">{p}</span><span class="pattern-meaning">{meaning}</span><span class="pattern-type-label">⚖️ {type_label}</span></div>'
        
        # ---- 资金流向（含分级：来自晚报）----
        mf = s.get("money_flow", {})
        mf_html = ""
        if mf:
            mfi = mf.get("main_net_inflow", 0)
            mf_c = "#FF4444" if mfi >= 0 else "#00CC66"
            mf_icon = "📈" if mfi > 0 else "📉"
            mf_text = f'{"净流入" if mfi >= 0 else "净流出"}{abs(mfi)/10000:.1f}万'
            mf_type = "利好" if mfi > 0 else ("利空" if mfi < -5000 else "中性")
            # 分级资金展示
            super_in = mf.get("super_net_inflow", 0) or 0
            large_in = mf.get("large_net_inflow", 0) or 0
            medium_in = mf.get("medium_net_inflow", 0) or 0
            small_in = mf.get("small_net_inflow", 0) or 0
            detail_html = f'''<div class="mf-detail-row">
                <span>超大单: <b style="color:{"#FF4444" if super_in>=0 else "#00CC66"}">{"+" if super_in>=0 else ""}{super_in/10000:.1f}万</b></span>
                <span>大单: <b style="color:{"#FF4444" if large_in>=0 else "#00CC66"}">{"+" if large_in>=0 else ""}{large_in/10000:.1f}万</b></span>
                <span>中单: <b style="color:{"#FF4444" if medium_in>=0 else "#00CC66"}">{"+" if medium_in>=0 else ""}{medium_in/10000:.1f}万</b></span>
                <span>小单: <b style="color:{"#FF4444" if small_in>=0 else "#00CC66"}">{"+" if small_in>=0 else ""}{small_in/10000:.1f}万</b></span>
            </div>'''
            mf_html = f'<div class="money-flow-box" style="border-color:{mf_c}33"><span class="mf-icon">{mf_icon}</span><span class="mf-text" style="color:{mf_c}">{mf_text}</span><span class="mf-type">{"✅ " + mf_type if mfi > 0 else "⚠️ " + mf_type if mfi < -5000 else mf_type}</span>{detail_html}</div>'
        else:
            mf_html = '<div class="money-flow-box"><span class="mf-text">暂无资金流向数据</span></div>'
        
        # ---- 波动特征（来自晚报）----
        vol = s.get("volatility", {})
        vol_level = vol.get("vol_level", "")
        vol_amp = vol.get("amplitude", 0)
        vol_ratio = vol.get("vol_ratio", 0)
        vol_features = vol.get("features", [])
        vl_color = {"高波动": "#FF4444", "中高波动": "#F59E0B", "正常": "#F59E0B", "低波动": "#64748B"}.get(vol_level, "#64748B")
        vol_feat_html = ""
        for f in vol_features:
            vol_feat_html += f'<div class="feat-item">• {f}</div>'
        vol_block = f'''<div class="volatility-block" style="border-color:{vl_color}22">
            <span class="vol-level" style="color:{vl_color};border-color:{vl_color}33">{vol_level}</span>
            <span class="vol-stat">振幅 {vol_amp:.2f}% | 量比 {vol_ratio:.1f}</span>
            <div class="features-section">{vol_feat_html}</div>
        </div>'''
        
        # ---- 资讯（带链接，每条资讯明确标注利好/利空）----
        sentiment_detail = s.get("sentiment_detail", {"pos": 0, "neg": 0, "neu": 0, "total": 0})
        sd_pos = sentiment_detail["pos"]
        sd_neg = sentiment_detail["neg"]
        sd_neu = sentiment_detail["neu"]
        sd_total = sentiment_detail["total"]
        
        # 股票情绪标签（顶部显示）
        if sd_total > 0:
            # 判断该股整体情绪
            if sd_pos > sd_neg * 1.5:
                stock_sentiment_tag = f'<span class="sentiment-chip bull-chip">📈 利好占优 {sd_pos}>{sd_neg}</span>'
            elif sd_neg > sd_pos * 1.5:
                stock_sentiment_tag = f'<span class="sentiment-chip bear-chip">📉 利空占优 {sd_neg}>{sd_pos}</span>'
            else:
                stock_sentiment_tag = f'<span class="sentiment-chip neutral-chip">⚖️ 中性 {sd_pos}/{sd_neu}/{sd_neg}</span>'
            
            sd_pct_pos = sd_pos / sd_total * 100
            sd_pct_neg = sd_neg / sd_total * 100
            sd_pct_neu = sd_neu / sd_total * 100
            sentiment_bar_html = f'''
            <div class="sentiment-bar">
              <div class="sentiment-row">
                <div class="sentiment-fill" style="width:{sd_pct_pos}%;background:#FF6B6B"></div>
                <div class="sentiment-fill" style="width:{sd_pct_neu}%;background:#8B949E"></div>
                <div class="sentiment-fill" style="width:{sd_pct_neg}%;background:#26A69A"></div>
              </div>
              <div class="sentiment-labels">
                <span class="s-label" style="color:#FF6B6B">📈利多 {sd_pos}条({sd_pct_pos:.0f}%)</span>
                <span class="s-label" style="color:#8B949E">⚖️中性 {sd_neu}条({sd_pct_neu:.0f}%)</span>
                <span class="s-label" style="color:#26A69A">📉利空 {sd_neg}条({sd_pct_neg:.0f}%)</span>
              </div>
            </div>'''
        else:
            stock_sentiment_tag = '<span class="sentiment-chip neutral-chip">⚖️ 暂无资讯</span>'
            sentiment_bar_html = '<div class="sentiment-bar"><div class="sentiment-labels"><span class="s-label" style="color:#8B949E">暂无资讯数据</span></div></div>'
        
        news_html = ""
        # 将资讯按利好/利空分组
        news_bull = []
        news_bear = []
        news_neutral = []
        for n in (s.get("news") or [])[:8]:
            t = n.get("title","")
            c_text = n.get("content","")[:120]
            dt = n.get("datetime","")
            src = n.get("source","")
            url = n.get("url", "")
            pos_cnt = sum(1 for kw in POSITIVE_KW if kw in (t + c_text))
            neg_cnt = sum(1 for kw in NEGATIVE_KW if kw in (t + c_text))
            s_type = "bull" if pos_cnt > neg_cnt else ("bear" if neg_cnt > pos_cnt else "neutral")
            
            link_html = f'<a href="{url}" target="_blank" class="news-link">🔗</a>' if url else ""
            
            news_item = {"title": t, "content": c_text, "datetime": dt, "source": src, "url": url, "link_html": link_html}
            if s_type == "bull":
                news_bull.append(news_item)
            elif s_type == "bear":
                news_bear.append(news_item)
            else:
                news_neutral.append(news_item)
        
        def render_news_group(items, group_label, group_icon, group_color, group_bg):
            if not items:
                return ""
            items_html = ""
            for ni in items:
                items_html += f'''<div class="news-item" style="border-left:3px solid {group_color}">
                  <div class="news-title">{ni['title']}</div>
                  <div class="news-meta-row">
                    <span class="news-meta">{ni['source']} {ni['datetime']}</span>
                    {ni['link_html']}
                  </span>
                  </div>
                </div>'''
            return f'''<div class="news-group">
              <div class="news-group-title" style="color:{group_color};background:{group_bg}">{group_icon} {group_label}({len(items)}条)</div>
              {items_html}
            </div>'''
        
        news_bull_html = render_news_group(news_bull, "利好资讯", "📈", "#FF6B6B", "rgba(255,107,107,0.08)")
        news_bear_html = render_news_group(news_bear, "利空资讯", "📉", "#26A69A", "rgba(38,166,154,0.08)")
        news_neutral_html = render_news_group(news_neutral, "中性资讯", "📰", "#8B949E", "var(--bg-3)")
        
        news_html = f'''<div class="news-split-grid">
          {news_bull_html}
          {news_bear_html}
          {news_neutral_html}
        </div>'''
        
        if not news_bull and not news_bear and not news_neutral:
            news_html = '<p class="no-data">暂无最新资讯</p>'
        
        # ---- 风险提示 ----
        risk_html = ""
        for r in s.get("risks", []):
            risk_html += f'<div class="risk-note">⚠️ {r}</div>'
        for e in s.get("errors", []):
            risk_html += f'<div class="risk-note error-note">❌ {e}</div>'
        risk_block = f'<div class="risk-inline">{risk_html}</div>' if risk_html else ''

        # ---- K线数据 ----
        kl = s.get("kline_latest", {})
        kl_text = ""
        if kl:
            kl_text = f'<div class="basic-row"><span class="basic-item">📅 {kl.get("date","")}</span><span class="basic-item">开 {kl.get("open",0):.2f}</span><span class="basic-item">高 {kl.get("high",0):.2f}</span><span class="basic-item">低 {kl.get("low",0):.2f}</span><span class="basic-item">收 {kl.get("close",0):.2f}</span><span class="basic-item">量 {kl.get("volume",0)/10000:.0f}万手</span></div>'

        # 卡片完整HTML（折叠式）
        cards_html += f'''
        <div class="stock-card" id="card-{idx}">
          <div class="card-header" onclick="toggleCard('detail-{idx}')">
            <div class="stock-identity">
              <div class="stock-name-row">
                <span class="stock-name">{s["name"]}</span>
                <span class="advice-badge" style="background:{adv_bg}22;color:{adv_bg};border:1px solid {adv_bg}44">{adv.get('icon','⚖️')}&nbsp;{adv.get('label','持有')}</span>
              </div>
              <div class="stock-meta-row">
                <span class="stock-code">{s["code"]}</span>
                {stock_sentiment_tag}
              </div>
              {risk_block}
            </div>
            <div class="card-header-right">
              <div class="price-block">
                <span class="cur-price" style="color:{prc_c}">¥{price:.3f}</span>
                <span class="price-change" style="color:{prc_c}">{"+" if chg>=0 else ""}{chg:.2f}%</span>
              </div>
              <div class="mini-stats">
                <span class="mini-stat">成本 ¥{s["cost"]:.2f}</span>
                <span class="mini-stat" style="color:{pc}">{ps}{pnl:.2f}% {ps}¥{abs(pnl_amt or 0):,.0f}</span>
              </div>
              <span class="expand-icon" id="icon-detail-{idx}">▼ 点击展开</span>
            </div>
          </div>
          <div class="card-detail" id="detail-{idx}" style="display:none;">
            {kl_text}
            
            <div class="section-title">⚡ 当日波动特征</div>
            {vol_block}
            
            <div class="section-title">📊 技术指标形态</div>
            <div class="tech-signals-grid">
              {tech_bull_html if tech_bull_html else '<div class="sig-column"><div class="sig-column-title" style="color:#8B949E">📈 利好信号</div><div class="no-signal">暂无明显利好信号</div></div>'}
              {tech_bear_html if tech_bear_html else '<div class="sig-column"><div class="sig-column-title" style="color:#8B949E">📉 利空信号</div><div class="no-signal">暂无明显利空信号</div></div>'}
              {tech_neutral_html if tech_neutral_html else ''}
            </div>
            
            <div class="section-title">🕯️ K线形态识别</div>
            <div class="patterns-section">
              {patterns_bull_html if patterns_bull_html else '<div class="pattern-item neutral-pattern"><span class="pattern-name">暂无明显利好形态</span></div>'}
              {patterns_bear_html if patterns_bear_html else '<div class="pattern-item neutral-pattern"><span class="pattern-name">暂无明显利空形态</span></div>'}
              {patterns_neutral_html}
            </div>
            
            <div class="section-title">💰 资金流向</div>
            {mf_html}
            
            <div class="section-title">📰 资讯情绪分析</div>
            {sentiment_bar_html}
            <div class="news-section">{news_html}</div>
          </div>
        </div>'''

    # 关注重点HTML（来自晚报）
    focus_html = ""
    for fp in focus_points:
        focus_html += f'<div class="focus-item">{fp}</div>'

    return f'''<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>{chinese_date}交易日综合报告</title>
<style>
*,*::before,*::after{{box-sizing:border-box;margin:0;padding:0}}
:root{{
  --bg-primary:#FFFFFF;
  --bg-secondary:#F8FAFC;
  --bg-card:#FFFFFF;
  --bg-tertiary:#F1F5F9;
  --bg-hover:#F8FAFC;
  --text-primary:#1E293B;
  --text-secondary:#475569;
  --text-muted:#94A3B8;
  --border:#E2E8F0;
  --border-hover:#CBD5E1;
  --primary:#3B82F6;
  --primary-light:#EFF6FF;
  --accent:#10B981;
  --accent-light:#ECFDF5;
  --gold:#F59E0B;
  --gold-light:#FEF3C7;
  --bull:#EF4444;
  --bull-light:#FEF2F2;
  --bear:#10B981;
  --bear-light:#F0FDF4;
  --neutral:#64748B;
  --radius:16px;
  --shadow:0 1px 3px rgba(0,0,0,0.08),0 1px 2px rgba(0,0,0,0.06);
  --shadow-lg:0 10px 15px -3px rgba(0,0,0,0.08),0 4px 6px -2px rgba(0,0,0,0.04);
}}
html{{scroll-behavior:smooth}}
body{{font-family:'Noto Sans SC','PingFang SC',-apple-system,sans-serif;background:var(--bg-secondary);color:var(--text-primary);font-size:14px;line-height:1.6}}
.hero{{background:linear-gradient(135deg,#FFFFFF 0%,#F8FAFC 50%,#EFF6FF 100%);border-bottom:1px solid var(--border);padding:32px 24px 24px;position:relative;overflow:hidden}}
.hero::before{{content:'';position:absolute;top:-80px;right:-80px;width:400px;height:400px;background:radial-gradient(circle,#3B82F610 0%,transparent 70%);pointer-events:none}}
.hero::after{{content:'';position:absolute;bottom:-40px;left:-40px;width:200px;height:200px;background:radial-gradient(circle,#10B98108 0%,transparent 70%);pointer-events:none}}
.hero-top{{display:flex;align-items:flex-start;justify-content:space-between;flex-wrap:wrap;gap:16px}}
.hero-title{{font-size:24px;font-weight:700;letter-spacing:.5px;color:var(--text-primary)}}
.hero-sub{{color:var(--text-muted);font-size:13px;margin-top:6px}}
.hero-badge{{background:linear-gradient(135deg,#EFF6FF,#F0FDF4);border:1px solid #BFDBFE;border-radius:12px;padding:10px 18px;font-size:12px;color:var(--text-secondary);text-align:right;box-shadow:var(--shadow)}}
.hero-badge strong{{display:block;font-size:22px;color:var(--primary)}}
.market-bar{{display:flex;gap:20px;flex-wrap:wrap;padding:14px 24px;background:var(--bg-card);border-bottom:1px solid var(--border);box-shadow:0 1px 2px rgba(0,0,0,0.04)}}
.idx-item{{font-size:14px;color:var(--text-secondary)}}.idx-item b{{margin-right:6px;color:var(--text-primary);font-weight:600}}
.summary-bar{{display:flex;gap:16px;flex-wrap:wrap;padding:20px 24px;background:var(--bg-card);border-bottom:1px solid var(--border);box-shadow:0 1px 2px rgba(0,0,0,0.04)}}
.summary-item{{flex:1;min-width:140px;background:var(--bg-secondary);border:1px solid var(--border);border-radius:var(--radius);padding:16px 20px;transition:all .25s}}
.summary-item:hover{{border-color:var(--primary);transform:translateY(-2px);box-shadow:var(--shadow)}}
.summary-label{{font-size:11px;color:var(--text-muted);text-transform:uppercase;letter-spacing:.8px;margin-bottom:8px}}
.summary-value{{font-size:22px;font-weight:700}}.summary-sub{{font-size:12px;color:var(--text-muted);margin-top:4px}}
.main{{max-width:1400px;margin:0 auto;padding:24px}}
.section-header{{display:flex;align-items:center;gap:12px;font-size:17px;font-weight:600;margin:32px 0 18px;padding-bottom:12px;border-bottom:2px solid var(--border)}}
.section-header::before{{content:'';width:4px;height:20px;background:linear-gradient(180deg,var(--primary),var(--accent));border-radius:2px}}
.table-wrap{{overflow-x:auto;border-radius:var(--radius);border:1px solid var(--border);box-shadow:var(--shadow);background:var(--bg-card)}}
.overview-table{{width:100%;border-collapse:collapse}}
.overview-table th{{background:var(--bg-tertiary);color:var(--text-muted);font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.5px;padding:12px 16px;text-align:left;border-bottom:2px solid var(--border)}}
.overview-table td{{padding:14px 16px;border-bottom:1px solid var(--border);color:var(--text-secondary);vertical-align:middle;background:var(--bg-card)}}
.overview-table tr:last-child td{{border-bottom:none}}.overview-table tr:hover td{{background:var(--bg-hover)}}
.advice-cell{{min-width:110px;text-align:center;vertical-align:middle;white-space:nowrap}}
.advice-badge{{display:inline-block;padding:6px 14px;border-radius:20px;font-size:12px;font-weight:600;cursor:pointer;white-space:nowrap}}
.stock-cell{{min-width:120px}}.stock-name{{font-size:15px;font-weight:700;color:var(--text-primary)}}.dim{{color:var(--text-muted);font-size:12px}}
.qty-cell{{min-width:100px;white-space:nowrap}}
.qty-num{{font-size:14px;font-weight:600}}
.price-compare{{min-width:160px}}
.compare-row{{display:flex;justify-content:space-between;gap:12px;line-height:1.8}}
.compare-label{{color:var(--text-muted);font-size:12px;flex-shrink:0}}
.compare-val{{font-weight:600;font-size:13px;text-align:right}}
.change-cell{{min-width:220px}}
.change-row{{display:flex;justify-content:space-between;gap:8px;line-height:1.8}}
.change-label{{color:var(--text-muted);font-size:12px;flex-shrink:0;min-width:36px}}
.change-val{{font-weight:600;font-size:13px;text-align:right}}
.daily-pnl{{font-size:11px;font-weight:400;opacity:0.85;margin-left:4px}}
.money-cell{{min-width:100px;text-align:right;font-size:13px;font-weight:500}}
.sentiment-cell{{min-width:80px;text-align:center;vertical-align:middle}}
.sent-table-tag{{display:inline-block;font-size:11px;font-weight:600;padding:3px 10px;border-radius:12px;white-space:nowrap}}
.sent-bull{{background:var(--bull-light);color:var(--bull)}}
.sent-bear{{background:var(--bear-light);color:var(--bear)}}
.sent-neutral{{background:var(--bg-tertiary);color:var(--neutral)}}
.num{{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}}
.sep{{color:var(--border);margin:0 4px}}

/* 逐股卡片 */
.cards-container{{display:grid;grid-template-columns:repeat(auto-fill,minmax(400px,1fr));gap:20px}}
.stock-card{{background:var(--bg-card);border:1px solid var(--border);border-radius:var(--radius);transition:all .3s;box-shadow:var(--shadow)}}
.stock-card:hover{{border-color:var(--primary);box-shadow:var(--shadow-lg);transform:translateY(-2px)}}
.card-header{{display:flex;justify-content:space-between;align-items:flex-start;padding:18px 20px;cursor:pointer;user-select:none;border-radius:var(--radius) var(--radius) 0 0}}
.card-header:hover{{background:var(--bg-hover)}}
.stock-identity{{display:flex;flex-direction:column;gap:4px;min-width:0}}
.stock-name-row{{display:flex;align-items:center;gap:10px;flex-wrap:wrap}}
.stock-name{{font-size:17px;font-weight:700;color:var(--text-primary)}}
.stock-meta-row{{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-top:4px}}
.stock-code{{font-size:12px;color:var(--text-muted);font-family:monospace}}
.sentiment-chip{{font-size:11px;padding:4px 10px;border-radius:12px;font-weight:600}}
.bull-chip{{background:var(--bull-light);color:var(--bull)}}
.bear-chip{{background:var(--bear-light);color:var(--bear)}}
.neutral-chip{{background:var(--bg-tertiary);color:var(--neutral)}}
.card-header-right{{display:flex;flex-direction:column;align-items:flex-end;gap:6px}}
.price-block{{text-align:right}}.cur-price{{font-size:22px;font-weight:700}}.price-change{{font-size:14px;margin-left:8px;font-weight:500}}
.mini-stats{{display:flex;gap:14px;font-size:12px;color:var(--text-muted)}}
.mini-stat{{}}
.expand-icon{{font-size:12px;color:var(--text-muted);transition:transform .2s;padding:4px 10px;background:var(--bg-tertiary);border-radius:8px}}
.risk-inline{{margin-top:6px;display:flex;flex-direction:column;gap:4px}}
.risk-note{{font-size:11px;color:#D97706;background:#FEF3C7;border-radius:6px;padding:4px 10px;display:inline-block;width:fit-content;font-weight:500}}.error-note{{color:#DC2626;background:#FEF2F2}}

/* 折叠详情 */
.card-detail{{padding:0 20px 20px;border-top:1px solid var(--border);background:var(--bg-secondary);border-radius:0 0 var(--radius) var(--radius)}}
.basic-row{{display:flex;gap:10px;flex-wrap:wrap;margin:14px 0}}.basic-item{{font-size:11px;color:var(--text-secondary);padding:4px 10px;background:var(--bg-card);border-radius:8px;font-weight:500;border:1px solid var(--border)}}
.section-title{{font-size:12px;color:var(--text-muted);text-transform:uppercase;letter-spacing:.6px;margin:18px 0 10px;padding-top:12px;border-top:1px solid var(--border)}}

/* 技术指标分栏 */
.tech-signals-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px}}
.sig-column{{background:var(--bg-card);border-radius:12px;padding:14px;border:1px solid var(--border)}}
.sig-column-title{{font-size:12px;font-weight:600;margin-bottom:10px;padding-bottom:8px;border-bottom:1px solid var(--border)}}
.sig-item{{padding:6px 0;border-bottom:1px dashed var(--border)}}
.sig-item:last-child{{border-bottom:none}}
.sig-name{{font-weight:600;font-size:13px}}
.sig-exp{{display:block;font-size:11px;color:var(--text-muted);margin-top:3px}}
.no-signal{{font-size:12px;color:var(--text-muted);font-style:italic}}

/* K线形态 */
.patterns-section{{display:flex;flex-direction:column;gap:10px}}
.pattern-item{{background:var(--bg-card);border-radius:10px;padding:12px 16px;border-left:4px solid}}
.bull-pattern{{border-color:var(--bull);background:var(--bull-light)}}
.bear-pattern{{border-color:var(--bear);background:var(--bear-light)}}
.neutral-pattern{{border-color:var(--text-muted);background:var(--bg-tertiary)}}
.pattern-name{{font-weight:600;font-size:13px}}
.pattern-meaning{{display:block;font-size:12px;color:var(--text-secondary);margin-top:4px}}
.pattern-type-label{{font-size:11px;font-weight:600;margin-top:6px;display:inline-block}}

/* 资金流向 */
.money-flow-box{{display:flex;align-items:center;gap:14px;background:var(--bg-card);border-radius:12px;padding:14px 18px;border:1px solid;box-shadow:var(--shadow)}}
.mf-icon{{font-size:20px}}
.mf-text{{font-size:16px;font-weight:600}}
.mf-type{{font-size:11px;padding:4px 10px;border-radius:10px;background:var(--bg-tertiary);font-weight:500}}

/* 资讯 */
.news-split-grid{{display:flex;flex-direction:column;gap:12px}}
.news-group{{border-radius:12px;overflow:hidden;background:var(--bg-card)}}
.news-group-title{{font-size:12px;font-weight:600;padding:10px 14px;border-radius:10px 10px 0 0}}
.news-item{{padding:12px 14px;border-bottom:1px solid var(--border)}}
.news-item:last-child{{border-bottom:none;border-radius:0 0 10px 10px}}
.sentiment-bar{{margin-bottom:12px}}
.sentiment-row{{display:flex;height:8px;border-radius:4px;overflow:hidden;background:var(--bg-tertiary)}}
.sentiment-fill{{height:100%;transition:width .6s ease;border-radius:4px}}
.sentiment-labels{{display:flex;justify-content:space-between;margin-top:6px;gap:8px;flex-wrap:wrap}}
.s-label{{font-size:11px;font-weight:500}}
.sentiment-mini{{}}
.sent-mini-bar{{display:flex;height:6px;border-radius:3px;overflow:hidden;background:var(--bg-tertiary);margin-bottom:6px}}
.sent-mini-labels{{display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap}}
.news-title{{font-size:13px;color:var(--text-primary);font-weight:500;line-height:1.5}}
.news-summary{{font-size:12px;color:var(--text-secondary);margin-top:4px;line-height:1.5}}
.news-meta-row{{display:flex;justify-content:space-between;align-items:center;margin-top:6px;flex-wrap:wrap;gap:6px}}
.news-meta{{font-size:11px;color:var(--text-muted)}}
.news-link{{font-size:11px;color:var(--primary);text-decoration:none;padding:4px 10px;border:1px solid var(--primary);border-radius:8px;transition:all .2s;font-weight:500}}
.news-link:hover{{background:var(--primary);color:white}}
.no-data{{color:var(--text-muted);font-size:13px;padding:12px 0}}

.disclaimer{{margin-top:40px;padding:18px 22px;background:var(--bg-tertiary);border:1px solid var(--border);border-radius:var(--radius);border-left:4px solid var(--gold);font-size:12px;color:var(--text-secondary);line-height:1.7}}

/* 板块情绪 */
.sector-grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:14px}}
.sector-card{{background:var(--bg-card);border:1px solid var(--border);border-radius:12px;padding:16px 18px;box-shadow:var(--shadow);transition:all .25s}}
.sector-card:hover{{border-color:var(--accent);transform:translateY(-2px)}}
.sector-name{{font-size:14px;font-weight:600;margin-bottom:6px;color:var(--text-primary)}}
.sector-detail{{font-size:13px;color:var(--text-secondary)}}

/* 关注重点 */
.focus-section{{background:var(--bg-card);border:1px solid var(--border);border-radius:var(--radius);padding:20px;box-shadow:var(--shadow)}}
.focus-item{{font-size:13px;padding:12px 16px;border-left:4px solid var(--accent);margin-bottom:8px;color:var(--text-secondary);line-height:1.6;background:var(--bg-secondary);border-radius:0 10px 10px 0;font-weight:500}}
.focus-item:last-child{{margin-bottom:0}}

/* 波动特征 */
.volatility-block{{background:var(--bg-card);border-radius:12px;padding:14px 18px;border:1px solid;box-shadow:var(--shadow);margin-bottom:8px}}
.vol-level{{font-size:11px;padding:4px 10px;border:1px solid;border-radius:12px;font-weight:500;margin-right:10px}}
.vol-stat{{font-size:13px;color:var(--text-secondary);font-weight:500}}
.feat-item{{font-size:13px;color:var(--text-secondary);padding:6px 12px;background:var(--bg-card);border-radius:8px;font-weight:500;border-left:3px solid var(--accent)}}
.features-section{{display:flex;flex-direction:column;gap:6px;margin-top:8px}}

/* 资金分级 */
.mf-detail-row{{display:flex;gap:16px;font-size:12px;color:var(--text-secondary);padding-top:8px;border-top:1px dashed var(--border);flex-wrap:wrap}}
.mf-detail-row span{{white-space:nowrap}}

/* 移动端总览卡片（隐藏桌面端表格） */
.mobile-overview-cards{{display:none}}
@media(max-width:768px){{
  .hero{{padding:20px 16px}}
  .hero-title{{font-size:20px}}
  .main{{padding:16px}}
  .cards-container{{grid-template-columns:1fr}}
  .tech-signals-grid{{grid-template-columns:1fr}}
  /* 桌面表格在移动端隐藏，改为卡片 */
  .table-wrap{{display:none}}
  .mobile-overview-cards{{display:flex;flex-direction:column;gap:14px}}
  .mobile-overview-card{{background:var(--bg-card);border:1px solid var(--border);border-radius:var(--radius);padding:16px;box-shadow:var(--shadow)}}
  .moc-header{{display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:12px;gap:10px}}
  .moc-left{{display:flex;flex-direction:column;gap:4px;min-width:0}}
  .moc-name{{font-size:16px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
  .moc-code{{font-size:11px;color:var(--text-muted)}}
  .moc-advice{{font-size:11px;font-weight:600;padding:4px 12px;border-radius:14px;white-space:nowrap}}
  .moc-price-block{{text-align:right;flex-shrink:0}}
  .moc-price{{font-size:18px;font-weight:700}}
  .moc-change{{font-size:13px;margin-top:3px}}
  .moc-divider{{border:none;border-top:1px solid var(--border);margin:12px 0}}
  .moc-grid{{display:grid;grid-template-columns:1fr 1fr;gap:12px}}
  .moc-item{{display:flex;flex-direction:column;gap:3px}}
  .moc-item-label{{font-size:10px;color:var(--text-muted);text-transform:uppercase;letter-spacing:.5px}}
  .moc-item-val{{font-size:14px;font-weight:600}}
  .moc-item-row{{display:flex;justify-content:space-between;align-items:center;gap:10px}}
  .moc-item-row-label{{font-size:11px;color:var(--text-muted)}}
  .moc-item-row-val{{font-size:12px;font-weight:600}}
  .moc-section-label{{font-size:11px;color:var(--text-muted);margin-top:10px;margin-bottom:6px}}
  .moc-pnl{{font-size:14px;font-weight:700}}
}}
@keyframes fadeInUp{{from{{opacity:0;transform:translateY(16px)}}to{{opacity:1;transform:translateY(0)}}}}
.stock-card{{animation:fadeInUp .4s ease both}}.stock-card:nth-child(1){{animation-delay:.05s}}.stock-card:nth-child(2){{animation-delay:.10s}}.stock-card:nth-child(3){{animation-delay:.15s}}.stock-card:nth-child(4){{animation-delay:.20s}}.stock-card:nth-child(5){{animation-delay:.25s}}.stock-card:nth-child(6){{animation-delay:.30s}}

/* 折叠JS */
.card-detail.open{{display:block !important}}
</style>
<script>
function toggleCard(id){{
  var el = document.getElementById(id);
  var iconId = 'icon-' + id;
  var icon = document.getElementById(iconId);
  if(el.classList.contains('open')){{
    el.classList.remove('open');
    icon.textContent = '▼ 点击展开';
  }} else {{
    el.classList.add('open');
    icon.textContent = '▲ 点击收起';
  }}
}}
</script>
</head><body>
<div class="hero"><div class="hero-top"><div><div class="hero-title">📊 {chinese_date} 交易日综合报告</div>
<div class="hero-sub">报告生成：{fetch_time} &nbsp;|&nbsp; 数据源：新浪财经/东方财富/Tushare Pro（多源冗余）</div></div>
<div class="hero-badge"><strong>{chinese_date}</strong>综合报告</div></div></div>
<div class="market-bar">{mi_html}</div>
<div class="summary-bar">
  <div class="summary-item"><div class="summary-label">持仓股数</div><div class="summary-value">{len(stocks)}</div><div class="summary-sub">只A股</div></div>
  <div class="summary-item"><div class="summary-label">持仓总成本</div><div class="summary-value">¥{total_cost:,.0f}</div><div class="summary-sub">元</div></div>
  <div class="summary-item"><div class="summary-label">总持仓盈亏</div><div class="summary-value" style="color:{pnl_c}">{pnl_sign}¥{abs(total_pnl):,.0f}</div><div class="summary-sub">元</div></div>
  <div class="summary-item"><div class="summary-label">今日盈亏</div><div class="summary-value" style="color:{day_c}">{day_sign}¥{abs(day_pnl):,.0f}</div><div class="summary-sub">元（当日涨跌差额）</div></div>
  {overall_sentiment_html}
</div>
<div class="main">
  <div class="section-header">📋 持仓总览</div>
  <div class="table-wrap"><table class="overview-table">
    <thead><tr>
      <th>建议</th><th>股票</th><th>持仓</th><th>成本/现价</th><th>涨跌 / 盈亏</th><th>主力资金</th>
    </tr></thead>
    <tbody>{rows_html}</tbody>
  </table></div>
  <!-- 移动端响应式卡片（768px 以下显示） -->
  <div class="mobile-overview-cards">{mobile_cards_html}</div>
  
  <div class="section-header">🏭 板块情绪概览</div>
  <div class="sector-grid">{sector_overview_html}</div>
  
  <div class="section-header">📈 逐股深度分析 <span style="font-size:12px;color:var(--text-2);font-weight:400">（点击卡片展开详情）</span></div>
  <div class="cards-container">{cards_html}</div>
  
  <div class="section-header">🎯 下一交易日关注重点</div>
  <div class="focus-section">{focus_html}</div>
  
  <div class="disclaimer">⚠️ <strong>风险提示：</strong>本报告由 AI 自动生成（早晚报合并版），仅供参考，不构成任何投资建议。股市有风险，投资须谨慎。行情数据及技术指标基于新浪财经/东方财富日K线本地计算，资金流向（含分级）来自东方财富/AKShare，板块数据为申万行业分类，资讯来自东方财富。历史表现不代表未来收益。</div>
</div></body></html>'''


if __name__ == "__main__":
    path = main()
    print(f"\nOpen in browser: file:///{path.replace(chr(92), '/')}")

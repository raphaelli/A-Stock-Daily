#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
analyzer.py — 多维度分析引擎（v2 重构版）
基于新浪实时行情 + Tushare 技术因子 + 分时量能 + 新闻情绪
"""

import logging
from typing import Optional

logger = logging.getLogger(__name__)

# ===== 操作建议枚举 =====
ADVICE_STRONG_BUY = {"label": "强烈买入", "level": 5, "color": "#FF4444", "icon": "🚀"}
ADVICE_BUY        = {"label": "买入",     "level": 4, "color": "#FF8C00", "icon": "📈"}
ADVICE_HOLD       = {"label": "持有",     "level": 3, "color": "#FFAA00", "icon": "⚖️"}
ADVICE_REDUCE     = {"label": "减仓",     "level": 2, "color": "#26A69A", "icon": "📉"}
ADVICE_SELL       = {"label": "清仓",     "level": 1, "color": "#00CC66", "icon": "🔴"}


def score_to_advice(score: float) -> dict:
    if score >= 75: return ADVICE_STRONG_BUY
    elif score >= 60: return ADVICE_BUY
    elif score >= 40: return ADVICE_HOLD
    elif score >= 25: return ADVICE_REDUCE
    else: return ADVICE_SELL


# ===========================
# 技术面分析（基于 Tushare stk_factor）
# ===========================
def analyze_technical(stock_data: dict) -> dict:
    """
    基于结构化技术因子数据评分
    """
    result = {
        "score": 50,
        "signals": [],
        "macd": None,
        "rsi": None,
        "kdj": None,
        "boll": None,
        "ma_status": None,
        "price_change": None,
        "current_price": None,
        "detail": {}
    }

    tech = stock_data.get("tech_factors")
    realtime = stock_data.get("realtime")
    ma_info = stock_data.get("ma_status")

    score = 50
    signals = []

    # --- 当前价格 ---
    if realtime:
        result["current_price"] = realtime.get("price")
        result["price_change"] = realtime.get("change_pct")
    elif tech:
        result["current_price"] = tech.get("close")
        result["price_change"] = tech.get("pct_change")

    # --- MACD 信号 ---
    if tech and tech.get("macd_dif") is not None:
        macd_signal = tech.get("macd_signal", "")
        macd_val = tech.get("macd", 0)
        dif = tech.get("macd_dif", 0)
        dea = tech.get("macd_dea", 0)

        result["macd"] = macd_signal or ("零轴上方" if dif > 0 else "零轴下方")

        if macd_signal == "金叉":
            score += 18
            signals.append({"text": "MACD 金叉", "type": "bullish"})
        elif macd_signal == "死叉":
            score -= 18
            signals.append({"text": "MACD 死叉", "type": "bearish"})
        elif dif > dea and dif > 0:
            score += 8
            signals.append({"text": "MACD 零轴上方多头", "type": "bullish"})
        elif dif < dea and dif < 0:
            score -= 8
            signals.append({"text": "MACD 零轴下方空头", "type": "bearish"})
        elif dif > dea:
            score += 4
            signals.append({"text": "MACD 多头运行", "type": "bullish"})
        elif dif < dea:
            score -= 4
            signals.append({"text": "MACD 空头运行", "type": "bearish"})

        result["detail"]["macd"] = f"DIF:{dif:.3f} DEA:{dea:.3f} MACD:{macd_val:.3f}"

    # --- RSI 信号 ---
    if tech and tech.get("rsi_6") is not None:
        rsi6 = tech.get("rsi_6", 50)
        rsi12 = tech.get("rsi_12", 50)
        rsi24 = tech.get("rsi_24", 50)
        result["rsi"] = rsi6
        result["detail"]["rsi"] = f"RSI6:{rsi6:.1f} RSI12:{rsi12:.1f} RSI24:{rsi24:.1f}"

        if rsi6 < 20:
            score += 15
            signals.append({"text": f"RSI 严重超卖({rsi6:.1f})", "type": "bullish"})
        elif rsi6 < 30:
            score += 10
            signals.append({"text": f"RSI 超卖({rsi6:.1f})", "type": "bullish"})
        elif rsi6 < 45:
            score += 4
            signals.append({"text": f"RSI 低位({rsi6:.1f})", "type": "bullish"})
        elif rsi6 < 60:
            score += 0
            signals.append({"text": f"RSI 中性({rsi6:.1f})", "type": "neutral"})
        elif rsi6 < 75:
            score -= 4
            signals.append({"text": f"RSI 偏高({rsi6:.1f})", "type": "bearish"})
        elif rsi6 < 80:
            score -= 10
            signals.append({"text": f"RSI 超买({rsi6:.1f})", "type": "bearish"})
        else:
            score -= 15
            signals.append({"text": f"RSI 严重超买({rsi6:.1f})", "type": "bearish"})

    # --- KDJ 信号 ---
    if tech and tech.get("kdj_k") is not None:
        k = tech.get("kdj_k", 50)
        d = tech.get("kdj_d", 50)
        j = tech.get("kdj_j", 50)
        result["kdj"] = f"K:{k:.1f} D:{d:.1f} J:{j:.1f}"

        if j < 0:
            score += 8
            signals.append({"text": f"KDJ 超卖(J={j:.1f})", "type": "bullish"})
        elif j > 100:
            score -= 8
            signals.append({"text": f"KDJ 超买(J={j:.1f})", "type": "bearish"})
        # K上穿D
        if k > d and k < 80:
            score += 5
            signals.append({"text": "KDJ K线在D线上方", "type": "bullish"})
        elif k < d and k > 20:
            score -= 5
            signals.append({"text": "KDJ K线在D线下方", "type": "bearish"})

    # --- 布林带 ---
    if tech and tech.get("boll_upper") is not None:
        boll_upper = tech.get("boll_upper", 0)
        boll_mid = tech.get("boll_mid", 0)
        boll_lower = tech.get("boll_lower", 0)
        price = result["current_price"] or tech.get("close", 0)
        result["boll"] = f"上:{boll_upper:.2f} 中:{boll_mid:.2f} 下:{boll_lower:.2f}"

        if price and boll_upper and boll_lower:
            if price >= boll_upper:
                score -= 5
                signals.append({"text": "触及布林上轨", "type": "bearish"})
            elif price <= boll_lower:
                score += 5
                signals.append({"text": "触及布林下轨", "type": "bullish"})

    # --- 均线状态 ---
    if ma_info:
        ma_status = ma_info.get("status", "")
        result["ma_status"] = ma_status
        if ma_status == "多头排列":
            score += 15
            signals.append({"text": "均线多头排列", "type": "bullish"})
        elif ma_status == "空头排列":
            score -= 15
            signals.append({"text": "均线空头排列", "type": "bearish"})
        elif ma_status == "交叉整理":
            score += 0
            signals.append({"text": "均线交叉整理", "type": "neutral"})

    # --- 涨跌幅 ---
    pct = result.get("price_change") or 0
    if pct:
        if pct >= 5:
            score += 6
            signals.append({"text": f"今日涨幅 +{pct:.2f}%", "type": "bullish"})
        elif pct >= 1:
            score += 3
        elif pct <= -5:
            score -= 6
            signals.append({"text": f"今日跌幅 {pct:.2f}%", "type": "bearish"})
        elif pct <= -1:
            score -= 3

    result["score"] = max(0, min(100, score))
    result["signals"] = signals
    return result


# ===========================
# 消息面分析
# ===========================
POSITIVE_KEYWORDS = [
    "增长", "盈利", "超预期", "利好", "获得", "中标", "签约", "合作",
    "增持", "回购", "分红", "派息", "突破", "获批", "上涨",
    "超额完成", "大幅增长", "强劲", "买入", "推荐", "上调"
]
NEGATIVE_KEYWORDS = [
    "下降", "亏损", "低于预期", "利空", "风险", "处罚", "诉讼", "违规",
    "减持", "质押", "爆雷", "危机", "下滑", "跌", "违约", "问询",
    "监管", "暂停", "调查", "负增长", "卖出", "下调", "退市"
]


def analyze_sentiment(news_list: list) -> dict:
    result = {
        "score": 50,
        "positive_count": 0,
        "negative_count": 0,
        "neutral_count": 0,
        "key_news": [],
        "signals": []
    }
    if not news_list:
        result["signals"].append({"text": "暂无最新资讯", "type": "neutral"})
        return result

    pos = neg = 0
    scored_news = []
    for news in news_list[:10]:
        title = news.get("title", "")
        content = news.get("content", "")
        full_text = title + content

        news_pos = sum(1 for kw in POSITIVE_KEYWORDS if kw in full_text)
        news_neg = sum(1 for kw in NEGATIVE_KEYWORDS if kw in full_text)

        sentiment = "neutral"
        if news_pos > news_neg:
            sentiment = "bullish"
            pos += 1
        elif news_neg > news_pos:
            sentiment = "bearish"
            neg += 1

        scored_news.append({**news, "sentiment": sentiment})

    total = len(news_list[:10])
    neutral = total - pos - neg

    result["positive_count"] = pos
    result["negative_count"] = neg
    result["neutral_count"] = neutral
    result["key_news"] = scored_news[:5]

    if total > 0:
        sentiment_score = 50 + (pos - neg) / total * 30
        result["score"] = max(0, min(100, sentiment_score))

    if pos > neg * 2:
        result["signals"].append({"text": f"资讯以利好为主({pos}正/{neg}负)", "type": "bullish"})
    elif neg > pos * 2:
        result["signals"].append({"text": f"资讯以利空为主({pos}正/{neg}负)", "type": "bearish"})
    else:
        result["signals"].append({"text": f"资讯情绪中性({pos}正/{neg}负/{neutral}中)", "type": "neutral"})

    return result


# ===========================
# 资金面分析（分时量能 + 基本面）
# ===========================
def analyze_fund_flow(stock_data: dict) -> dict:
    result = {
        "score": 50,
        "signals": [],
        "minute_summary": None,
        "volume_ratio": None,
        "turnover_rate": None,
    }

    minute = stock_data.get("minute_analysis")
    daily_basic = stock_data.get("daily_basic")
    score = 50

    # 分时量能信号
    if minute and "error" not in minute:
        dist = minute.get("distribution", {})
        open_pct = dist.get("open_30min", {}).get("percent", 0)
        close_pct = dist.get("close_30min", {}).get("percent", 0)
        ms = minute.get("signals", [])

        result["minute_summary"] = f"早盘{open_pct}% 尾盘{close_pct}%"

        for sig in ms:
            if "抢筹" in sig and "出货" not in sig:
                score += 10
                result["signals"].append({"text": sig, "type": "bullish"})
            elif "出货" in sig:
                score -= 10
                result["signals"].append({"text": sig, "type": "bearish"})
            elif "放量" in sig:
                score += 5
                result["signals"].append({"text": sig, "type": "neutral"})

    # 量比
    if daily_basic and daily_basic.get("volume_ratio") is not None:
        vr = daily_basic["volume_ratio"]
        result["volume_ratio"] = vr
        if vr > 2.0:
            score += 8
            result["signals"].append({"text": f"量比{vr:.2f} 放量明显", "type": "bullish"})
        elif vr > 1.0:
            score += 3
            result["signals"].append({"text": f"量比{vr:.2f} 温和放量", "type": "neutral"})
        elif vr < 0.5:
            score -= 5
            result["signals"].append({"text": f"量比{vr:.2f} 缩量", "type": "bearish"})

    # 换手率
    if daily_basic and daily_basic.get("turnover_rate") is not None:
        tr = daily_basic["turnover_rate"]
        result["turnover_rate"] = tr
        if tr > 10:
            result["signals"].append({"text": f"换手率{tr:.1f}% 活跃", "type": "neutral"})
        elif tr > 5:
            result["signals"].append({"text": f"换手率{tr:.1f}%", "type": "neutral"})

    result["score"] = max(0, min(100, score))
    return result


# ===========================
# 综合分析
# ===========================
def analyze_stock(stock_data: dict) -> dict:
    code = stock_data.get("code", "")
    name = stock_data.get("name", "")
    cost = stock_data.get("cost", 0.0)
    quantity = stock_data.get("quantity", 0)

    technical = analyze_technical(stock_data)
    sentiment = analyze_sentiment(stock_data.get("news", []))
    fund_flow = analyze_fund_flow(stock_data)

    total_score = (
        technical["score"] * 0.40 +
        sentiment["score"] * 0.30 +
        fund_flow["score"] * 0.30
    )

    current_price = technical.get("current_price") or 0.0
    pct_change = technical.get("price_change") or 0.0

    if current_price > 0 and cost > 0:
        pnl_pct = (current_price - cost) / cost * 100
        pnl_amount = (current_price - cost) * quantity
    else:
        pnl_pct = None
        pnl_amount = None

    advice = score_to_advice(total_score)

    risk_notes = []
    if technical["score"] < 35:
        risk_notes.append("技术形态偏弱，注意止损")
    if sentiment["score"] < 35:
        risk_notes.append("近期利空消息较多，谨慎操作")
    if fund_flow["score"] < 35:
        risk_notes.append("资金缩量，注意流动性风险")
    if pnl_pct is not None and pnl_pct < -15:
        risk_notes.append(f"当前亏损 {pnl_pct:.1f}%，建议评估止损位")

    # 基本面指标
    daily_basic = stock_data.get("daily_basic") or {}

    return {
        "code": code,
        "name": name,
        "cost": cost,
        "quantity": quantity,
        "current_price": current_price,
        "pct_change": pct_change,
        "pnl_pct": pnl_pct,
        "pnl_amount": pnl_amount,
        "technical": technical,
        "sentiment": sentiment,
        "fund_flow": fund_flow,
        "daily_basic": daily_basic,
        "total_score": round(total_score, 1),
        "advice": advice,
        "risk_notes": risk_notes,
        "errors": stock_data.get("errors", [])
    }


def analyze_portfolio(all_data: dict) -> dict:
    analyzed_stocks = []
    for stock_data in all_data.get("stocks", []):
        analyzed = analyze_stock(stock_data)
        analyzed_stocks.append(analyzed)

    total_cost = sum(s["cost"] * s["quantity"] for s in analyzed_stocks if s["cost"])
    total_pnl = sum(s["pnl_amount"] for s in analyzed_stocks if s["pnl_amount"] is not None)

    advice_dist = {"强烈买入": 0, "买入": 0, "持有": 0, "减仓": 0, "清仓": 0}
    for s in analyzed_stocks:
        label = s["advice"]["label"]
        if label in advice_dist:
            advice_dist[label] += 1

    return {
        "portfolio_name": all_data.get("portfolio_name", ""),
        "fetch_time": all_data.get("fetch_time", ""),
        "market_indices": all_data.get("market_indices", {}),
        "stocks": analyzed_stocks,
        "summary": {
            "total_cost": total_cost,
            "total_pnl": total_pnl,
            "advice_distribution": advice_dist,
            "stock_count": len(analyzed_stocks)
        }
    }

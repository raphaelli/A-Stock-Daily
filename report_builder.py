#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
report_builder.py — 深色主题 HTML 操作建议报告生成器（v2 重构版）
"""

import json
from pathlib import Path
from datetime import datetime


REPORTS_DIR = Path(__file__).parent / "reports"
REPORTS_DIR.mkdir(exist_ok=True)


def _advice_badge(advice: dict) -> str:
    label = advice.get("label", "持有")
    icon = advice.get("icon", "⚖️")
    color_map = {"强烈买入": "#FF4444", "买入": "#FF8C00", "持有": "#FFAA00", "减仓": "#26A69A", "清仓": "#00CC66"}
    color = color_map.get(label, "#888")
    return f'<span class="advice-badge" style="background:{color}22;color:{color};border:1px solid {color}44">{icon} {label}</span>'


def _score_bar(score: float, label: str = "") -> str:
    color = "#FF4444" if score >= 60 else "#FFAA00" if score >= 40 else "#26A69A"
    return f'''<div class="score-bar-wrap"><div class="score-bar-label">{label}</div>
    <div class="score-bar-bg"><div class="score-bar-fill" style="width:{score}%;background:{color}"></div></div>
    <div class="score-val">{score:.0f}</div></div>'''


def _signal_tags(signals: list) -> str:
    html = ""
    for sig in signals[:5]:
        t = sig.get("type", "neutral")
        color = {"bullish": "#FF6B6B", "bearish": "#26A69A", "neutral": "#8B949E"}.get(t, "#8B949E")
        html += f'<span class="tag" style="border-color:{color};color:{color}">{sig["text"]}</span> '
    return html


def _news_items(news_list: list) -> str:
    if not news_list:
        return '<p class="no-data">暂无最新资讯</p>'
    html = ""
    for news in news_list[:5]:
        sentiment = news.get("sentiment", "neutral")
        s_color = {"bullish": "#FF6B6B", "bearish": "#26A69A", "neutral": "#8B949E"}.get(sentiment, "#8B949E")
        s_icon = {"bullish": "📈", "bearish": "📉", "neutral": "📰"}.get(sentiment, "📰")
        title = news.get("title", "")
        content = news.get("content", "")[:120]
        dt = news.get("datetime", "")
        src = news.get("channels", news.get("source", ""))
        time_str = f'<span class="news-meta">{src} {dt}</span>' if (src or dt) else ""
        html += f'''<div class="news-item" style="border-left:3px solid {s_color}22">
          <div class="news-title">{s_icon} {title}</div>
          <div class="news-summary">{content}</div>{time_str}</div>'''
    return html


def _tech_detail_row(tech: dict) -> str:
    """技术指标详情行"""
    items = []
    if tech.get("macd"):
        items.append(f'<div class="indicator-item"><span class="ind-label">MACD</span><span class="ind-val">{tech["macd"]}</span></div>')
    if tech.get("rsi") is not None:
        items.append(f'<div class="indicator-item"><span class="ind-label">RSI6</span><span class="ind-val">{tech["rsi"]:.1f}</span></div>')
    if tech.get("kdj"):
        items.append(f'<div class="indicator-item"><span class="ind-label">KDJ</span><span class="ind-val">{tech["kdj"]}</span></div>')
    if tech.get("ma_status"):
        items.append(f'<div class="indicator-item"><span class="ind-label">均线</span><span class="ind-val">{tech["ma_status"]}</span></div>')
    if tech.get("boll"):
        items.append(f'<div class="indicator-item"><span class="ind-label">BOLL</span><span class="ind-val" style="font-size:11px">{tech["boll"]}</span></div>')
    detail = tech.get("detail", {})
    for key in ["macd", "rsi"]:
        if detail.get(key):
            items.append(f'<div class="indicator-detail">{detail[key]}</div>')
    return f'<div class="tech-indicators">{"".join(items)}</div>' if items else ""


def _basic_row(daily_basic: dict) -> str:
    """基本面指标行"""
    if not daily_basic:
        return ""
    items = []
    if daily_basic.get("pe_ttm") is not None:
        items.append(f'<span class="basic-item">PE(TTM) <b>{daily_basic["pe_ttm"]:.1f}</b></span>')
    if daily_basic.get("pb") is not None:
        items.append(f'<span class="basic-item">PB <b>{daily_basic["pb"]:.2f}</b></span>')
    if daily_basic.get("turnover_rate") is not None:
        items.append(f'<span class="basic-item">换手率 <b>{daily_basic["turnover_rate"]:.2f}%</b></span>')
    if daily_basic.get("volume_ratio") is not None:
        items.append(f'<span class="basic-item">量比 <b>{daily_basic["volume_ratio"]:.2f}</b></span>')
    if daily_basic.get("total_mv") is not None:
        items.append(f'<span class="basic-item">总市值 <b>{daily_basic["total_mv"]/10000:.0f}亿</b></span>')
    return f'<div class="basic-row">{"".join(items)}</div>' if items else ""


def _fund_flow_section(fund: dict) -> str:
    """资金面摘要"""
    items = []
    if fund.get("minute_summary"):
        items.append(f'<span class="basic-item">量能 {fund["minute_summary"]}</span>')
    if fund.get("volume_ratio") is not None:
        items.append(f'<span class="basic-item">量比 {fund["volume_ratio"]:.2f}</span>')
    if fund.get("turnover_rate") is not None:
        items.append(f'<span class="basic-item">换手 {fund["turnover_rate"]:.1f}%</span>')
    return f'<div class="basic-row">{"".join(items)}</div>' if items else ""


def build_stock_card(s: dict) -> str:
    tech = s.get("technical", {})
    sent = s.get("sentiment", {})
    fund = s.get("fund_flow", {})
    advice = s.get("advice", {"label": "持有", "icon": "⚖️"})
    score = s.get("total_score", 50)
    errors = s.get("errors", [])
    risk_notes = s.get("risk_notes", [])

    cur_price = s.get("current_price", 0)
    cost = s.get("cost", 0)
    pct_change = s.get("pct_change", 0) or 0
    pnl_pct = s.get("pnl_pct")
    quantity = s.get("quantity", 0)

    price_color = "#FF4444" if pct_change >= 0 else "#00CC66"
    price_str = f"{cur_price:.3f}" if cur_price else "—"
    change_sign = "+" if pct_change >= 0 else ""
    change_str = f"{change_sign}{pct_change:.2f}%" if pct_change else "—"

    pnl_color = "#FF4444" if (pnl_pct or 0) >= 0 else "#00CC66"
    pnl_sign = "+" if (pnl_pct or 0) >= 0 else ""
    pnl_str = f"{pnl_sign}{pnl_pct:.2f}%" if pnl_pct is not None else "—"
    pnl_amt_str = f"{pnl_sign}¥{abs(pnl_amount):,.0f}" if (pnl_amount := s.get("pnl_amount")) is not None else "—"

    risk_html = ""
    for r in risk_notes:
        risk_html += f'<div class="risk-note">⚠️ {r}</div>'
    for e in errors:
        risk_html += f'<div class="risk-note error-note">❌ {e}</div>'

    return f'''
    <div class="stock-card">
      <div class="card-header">
        <div class="stock-identity">
          <span class="stock-name">{s["name"]}</span>
          <span class="stock-code">{s["code"]}</span>
        </div>
        <div class="card-header-right">
          <div class="price-block">
            <span class="cur-price" style="color:{price_color}">¥{price_str}</span>
            <span class="price-change" style="color:{price_color}">{change_str}</span>
          </div>
          {_advice_badge(advice)}
        </div>
      </div>

      <div class="core-row">
        <div class="core-item"><div class="core-label">持仓</div><div class="core-val">{quantity:,}股</div></div>
        <div class="core-item"><div class="core-label">成本</div><div class="core-val">¥{cost:.3f}</div></div>
        <div class="core-item"><div class="core-label">盈亏</div><div class="core-val" style="color:{pnl_color}">{pnl_str}<br><small>{pnl_amt_str}</small></div></div>
        <div class="core-item"><div class="core-label">综合评分</div><div class="core-val score-num">{score:.0f}<span class="score-unit">/100</span></div></div>
      </div>

      <div class="scores-section">
        {_score_bar(tech.get("score", 50), "技术面")}
        {_score_bar(sent.get("score", 50), "消息面")}
        {_score_bar(fund.get("score", 50), "资金面")}
      </div>

      <div class="section-title">📊 技术指标</div>
      {_tech_detail_row(tech)}
      <div class="signals-row">{_signal_tags(tech.get("signals", []))}</div>

      {_basic_row(s.get("daily_basic", {}))}

      <div class="section-title">💹 资金面</div>
      {_fund_flow_section(fund)}
      <div class="signals-row">{_signal_tags(fund.get("signals", []))}</div>

      <div class="section-title">📰 近期资讯</div>
      <div class="news-section">
        {_news_items(sent.get("key_news", []))}
        <div class="signals-row" style="margin-top:6px">{_signal_tags(sent.get("signals", []))}</div>
      </div>

      {f'<div class="risks-section">{risk_html}</div>' if risk_notes or errors else ""}
    </div>'''


def build_overview_table(stocks: list) -> str:
    rows = ""
    for s in stocks:
        advice = s.get("advice", {"label": "持有", "icon": "⚖️"})
        cur_price = s.get("current_price", 0)
        pct_change = s.get("pct_change") or 0
        pnl_pct = s.get("pnl_pct")
        pnl_amount = s.get("pnl_amount")
        score = s.get("total_score", 50)

        price_color = "#FF4444" if pct_change >= 0 else "#00CC66"
        price_str = f"{cur_price:.3f}" if cur_price else "—"
        change_sign = "+" if pct_change >= 0 else ""
        change_str = f"{change_sign}{pct_change:.2f}%" if pct_change else "—"
        pnl_color = "#FF4444" if (pnl_pct or 0) >= 0 else "#00CC66"
        pnl_sign = "+" if (pnl_pct or 0) >= 0 else ""
        pnl_str = f"{pnl_sign}{pnl_pct:.2f}%" if pnl_pct is not None else "—"
        amt_str = f"{pnl_sign}¥{abs(pnl_amount):,.0f}" if pnl_amount is not None else "—"

        rows += f'''<tr>
          <td><strong>{s["name"]}</strong><br><small class="dim">{s["code"]}</small></td>
          <td class="num">{s["quantity"]:,}</td>
          <td class="num">¥{s["cost"]:.3f}</td>
          <td class="num" style="color:{price_color}">¥{price_str}</td>
          <td class="num" style="color:{price_color}">{change_str}</td>
          <td class="num" style="color:{pnl_color}">{pnl_str}</td>
          <td class="num" style="color:{pnl_color}">{amt_str}</td>
          <td class="num">{score:.0f}</td>
          <td>{_advice_badge(advice)}</td>
        </tr>'''

    return f'''<table class="overview-table"><thead><tr>
      <th>股票</th><th>持仓</th><th>成本</th><th>现价</th><th>今日涨跌</th><th>盈亏%</th><th>盈亏额</th><th>评分</th><th>建议</th>
    </tr></thead><tbody>{rows}</tbody></table>'''


def build_market_bar(indices: dict) -> str:
    """市场指数概览条"""
    if not indices:
        return '<div class="market-text">市场数据获取中...</div>'
    items = []
    for name, data in indices.items():
        pct = data.get("change_pct", 0)
        color = "#FF4444" if pct >= 0 else "#00CC66"
        sign = "+" if pct >= 0 else ""
        items.append(f'<span class="index-item"><b>{name}</b> <span style="color:{color}">{sign}{pct:.2f}%</span></span>')
    return f'<div class="market-bar">{"".join(items)}</div>'


def build_report(analysis: dict, output_path: str = None) -> str:
    portfolio_name = analysis.get("portfolio_name", "我的持仓")
    fetch_time = analysis.get("fetch_time", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    report_date = fetch_time[:10]
    stocks = analysis.get("stocks", [])
    summary = analysis.get("summary", {})
    market_indices = analysis.get("market_indices", {})

    total_cost = summary.get("total_cost") or 0
    total_pnl = summary.get("total_pnl") or 0
    stock_count = summary.get("stock_count", len(stocks))
    advice_dist = summary.get("advice_distribution", {})

    pnl_color = "#FF4444" if total_pnl >= 0 else "#00CC66"
    pnl_sign = "+" if total_pnl >= 0 else ""

    dist_html = ""
    dist_colors = {"强烈买入": "#FF4444", "买入": "#FF8C00", "持有": "#FFAA00", "减仓": "#26A69A", "清仓": "#00CC66"}
    for label, cnt in advice_dist.items():
        if cnt > 0:
            color = dist_colors.get(label, "#888")
            dist_html += f'<span class="dist-badge" style="background:{color}22;color:{color};border:1px solid {color}55">{label} {cnt}</span>'

    cards_html = "\n".join(build_stock_card(s) for s in stocks)
    overview_table = build_overview_table(stocks)
    market_bar = build_market_bar(market_indices)

    html = f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{portfolio_name} · 每日操作建议 · {report_date}</title>
  <style>
    *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}
    :root {{
      --bg-0: #0D1117; --bg-1: #161B22; --bg-2: #21262D; --bg-3: #2D333B;
      --text-0: #E6EDF3; --text-1: #C9D1D9; --text-2: #8B949E;
      --border: #30363D; --primary: #1E88E5; --accent: #26A69A;
      --bull: #FF4444; --bear: #00CC66; --gold: #FFAA00;
      --radius: 12px;
    }}
    html {{ scroll-behavior: smooth; }}
    body {{ font-family: 'Noto Sans SC','PingFang SC',-apple-system,sans-serif; background:var(--bg-0); color:var(--text-0); font-size:14px; line-height:1.6; min-height:100vh; }}

    .hero {{ background:linear-gradient(135deg,#0D1117 0%,#161B22 40%,#1a2040 100%); border-bottom:1px solid var(--border); padding:32px 24px 24px; position:relative; overflow:hidden; }}
    .hero::before {{ content:''; position:absolute; top:-60px; right:-60px; width:300px; height:300px; background:radial-gradient(circle,#1E88E522 0%,transparent 70%); pointer-events:none; }}
    .hero-top {{ display:flex; align-items:flex-start; justify-content:space-between; flex-wrap:wrap; gap:16px; }}
    .hero-title {{ font-size:22px; font-weight:700; color:var(--text-0); letter-spacing:.5px; }}
    .hero-sub {{ color:var(--text-2); font-size:13px; margin-top:4px; }}
    .hero-badge {{ background:linear-gradient(135deg,#1E88E533,#26A69A22); border:1px solid #1E88E544; border-radius:8px; padding:8px 16px; font-size:12px; color:var(--text-1); text-align:right; }}
    .hero-badge strong {{ display:block; font-size:20px; color:var(--primary); }}

    .market-bar {{ display:flex; gap:20px; flex-wrap:wrap; padding:12px 24px; background:var(--bg-1); border-bottom:1px solid var(--border); }}
    .index-item {{ font-size:14px; color:var(--text-1); }}
    .index-item b {{ margin-right:6px; color:var(--text-0); }}

    .summary-bar {{ display:flex; gap:16px; flex-wrap:wrap; padding:20px 24px; background:var(--bg-1); border-bottom:1px solid var(--border); }}
    .summary-item {{ flex:1; min-width:140px; background:var(--bg-2); border:1px solid var(--border); border-radius:var(--radius); padding:14px 18px; transition:border-color .2s; }}
    .summary-item:hover {{ border-color:var(--primary); }}
    .summary-label {{ font-size:11px; color:var(--text-2); text-transform:uppercase; letter-spacing:.8px; margin-bottom:6px; }}
    .summary-value {{ font-size:20px; font-weight:700; color:var(--text-0); }}
    .summary-sub {{ font-size:12px; color:var(--text-2); margin-top:2px; }}

    .main {{ max-width:1280px; margin:0 auto; padding:24px; }}
    .section-header {{ display:flex; align-items:center; gap:10px; font-size:16px; font-weight:600; color:var(--text-0); margin:32px 0 16px; padding-bottom:8px; border-bottom:1px solid var(--border); }}
    .section-header::before {{ content:''; width:4px; height:18px; background:linear-gradient(180deg,var(--primary),var(--accent)); border-radius:2px; }}

    .table-wrap {{ overflow-x:auto; border-radius:var(--radius); border:1px solid var(--border); }}
    .overview-table {{ width:100%; border-collapse:collapse; }}
    .overview-table th {{ background:var(--bg-2); color:var(--text-2); font-size:11px; text-transform:uppercase; letter-spacing:.5px; padding:10px 14px; text-align:left; border-bottom:1px solid var(--border); }}
    .overview-table td {{ padding:12px 14px; border-bottom:1px solid var(--border); color:var(--text-1); vertical-align:middle; }}
    .overview-table tr:last-child td {{ border-bottom:none; }}
    .overview-table tr:hover td {{ background:var(--bg-2); }}
    .num {{ text-align:right; font-variant-numeric:tabular-nums; }}
    .dim {{ color:var(--text-2); font-size:12px; }}

    .cards-grid {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(520px,1fr)); gap:20px; }}
    .stock-card {{ background:var(--bg-1); border:1px solid var(--border); border-radius:var(--radius); padding:20px; transition:border-color .25s,transform .2s,box-shadow .2s; }}
    .stock-card:hover {{ border-color:var(--primary); transform:translateY(-2px); box-shadow:0 8px 32px #1E88E515; }}
    .card-header {{ display:flex; justify-content:space-between; align-items:flex-start; margin-bottom:16px; }}
    .stock-identity {{ display:flex; flex-direction:column; gap:2px; }}
    .stock-name {{ font-size:18px; font-weight:700; color:var(--text-0); }}
    .stock-code {{ font-size:12px; color:var(--text-2); font-family:monospace; }}
    .card-header-right {{ display:flex; flex-direction:column; align-items:flex-end; gap:8px; }}
    .price-block {{ text-align:right; }}
    .cur-price {{ font-size:22px; font-weight:700; }}
    .price-change {{ font-size:13px; margin-left:6px; }}

    .advice-badge {{ display:inline-block; padding:4px 12px; border-radius:20px; font-size:13px; font-weight:600; letter-spacing:.3px; }}

    .core-row {{ display:grid; grid-template-columns:repeat(4,1fr); gap:12px; margin-bottom:16px; }}
    .core-item {{ background:var(--bg-2); border-radius:8px; padding:10px 12px; text-align:center; }}
    .core-label {{ font-size:11px; color:var(--text-2); margin-bottom:4px; }}
    .core-val {{ font-size:15px; font-weight:600; color:var(--text-0); }}
    .score-num {{ font-size:20px; font-weight:800; color:var(--gold); }}
    .score-unit {{ font-size:12px; color:var(--text-2); font-weight:400; }}

    .scores-section {{ margin-bottom:16px; display:flex; flex-direction:column; gap:6px; }}
    .score-bar-wrap {{ display:flex; align-items:center; gap:8px; }}
    .score-bar-label {{ width:48px; font-size:12px; color:var(--text-2); flex-shrink:0; }}
    .score-bar-bg {{ flex:1; height:6px; background:var(--bg-3); border-radius:3px; overflow:hidden; }}
    .score-bar-fill {{ height:100%; border-radius:3px; transition:width .8s cubic-bezier(.4,0,.2,1); }}
    .score-val {{ width:28px; font-size:12px; color:var(--text-2); text-align:right; flex-shrink:0; }}

    .section-title {{ font-size:12px; color:var(--text-2); text-transform:uppercase; letter-spacing:.6px; margin:12px 0 8px; }}
    .tech-indicators {{ display:flex; gap:10px; flex-wrap:wrap; margin-bottom:6px; }}
    .indicator-item {{ background:var(--bg-2); border-radius:6px; padding:5px 10px; display:flex; gap:5px; align-items:center; }}
    .ind-label {{ font-size:11px; color:var(--text-2); }}
    .ind-val {{ font-size:13px; font-weight:600; color:var(--text-1); }}
    .indicator-detail {{ font-size:11px; color:var(--text-2); padding:2px 8px; }}

    .basic-row {{ display:flex; gap:12px; flex-wrap:wrap; margin:6px 0; }}
    .basic-item {{ font-size:12px; color:var(--text-2); padding:3px 8px; background:var(--bg-2); border-radius:4px; }}
    .basic-item b {{ color:var(--text-1); }}

    .signals-row {{ display:flex; flex-wrap:wrap; gap:6px; margin-bottom:4px; }}
    .tag {{ font-size:11px; padding:2px 8px; border:1px solid; border-radius:12px; }}

    .news-section {{ display:flex; flex-direction:column; gap:8px; }}
    .news-item {{ padding:8px 10px 8px 12px; background:var(--bg-2); border-radius:6px; }}
    .news-title {{ font-size:13px; color:var(--text-1); font-weight:500; line-height:1.4; }}
    .news-summary {{ font-size:12px; color:var(--text-2); margin-top:3px; line-height:1.5; }}
    .news-meta {{ font-size:11px; color:var(--text-2); margin-top:4px; display:block; }}
    .no-data {{ color:var(--text-2); font-size:13px; padding:8px 0; }}

    .risks-section {{ margin-top:12px; display:flex; flex-direction:column; gap:4px; }}
    .risk-note {{ font-size:12px; color:#FFAA00; background:#FFAA0015; border-radius:4px; padding:4px 10px; }}
    .error-note {{ color:#888; background:#88888815; }}

    .dist-badge {{ display:inline-block; padding:4px 12px; border-radius:20px; font-size:12px; font-weight:600; margin:4px; }}

    .market-text {{ font-size:13px; color:var(--text-2); line-height:1.8; }}

    .disclaimer {{ margin-top:40px; padding:16px 20px; background:var(--bg-2); border:1px solid var(--border); border-radius:var(--radius); border-left:3px solid var(--gold); font-size:12px; color:var(--text-2); line-height:1.7; }}

    @media (max-width:768px) {{
      .hero {{ padding:20px 16px; }}
      .main {{ padding:16px; }}
      .cards-grid {{ grid-template-columns:1fr; }}
      .core-row {{ grid-template-columns:repeat(2,1fr); }}
      .summary-bar {{ padding:16px; }}
    }}
    @media print {{ .stock-card:hover {{ transform:none; box-shadow:none; }} body {{ background:white; color:black; }} }}

    @keyframes fadeInUp {{ from {{ opacity:0; transform:translateY(16px); }} to {{ opacity:1; transform:translateY(0); }} }}
    .stock-card {{ animation:fadeInUp .4s ease both; }}
    .stock-card:nth-child(1) {{ animation-delay:.05s; }}
    .stock-card:nth-child(2) {{ animation-delay:.10s; }}
    .stock-card:nth-child(3) {{ animation-delay:.15s; }}
    .stock-card:nth-child(4) {{ animation-delay:.20s; }}
    .stock-card:nth-child(5) {{ animation-delay:.25s; }}
    .stock-card:nth-child(6) {{ animation-delay:.30s; }}
  </style>
</head>
<body>
<div class="hero"><div class="hero-top">
  <div><div class="hero-title">📊 {portfolio_name} · 每日操作建议</div>
  <div class="hero-sub">报告生成：{fetch_time} &nbsp;|&nbsp; 数据源：新浪财经 · Tushare · NeoData</div></div>
  <div class="hero-badge"><strong>{report_date}</strong>每日晨报</div>
</div></div>

{market_bar}

<div class="summary-bar">
  <div class="summary-item"><div class="summary-label">持仓股数</div><div class="summary-value">{stock_count}</div><div class="summary-sub">只A股</div></div>
  <div class="summary-item"><div class="summary-label">持仓总成本</div><div class="summary-value">¥{total_cost:,.0f}</div><div class="summary-sub">元</div></div>
  <div class="summary-item"><div class="summary-label">总持仓盈亏</div><div class="summary-value" style="color:{pnl_color}">{pnl_sign}¥{abs(total_pnl):,.0f}</div><div class="summary-sub">元</div></div>
  <div class="summary-item"><div class="summary-label">建议分布</div><div class="summary-value" style="font-size:14px;line-height:1.8">{dist_html}</div></div>
</div>

<div class="main">
  <div class="section-header">持仓总览</div>
  <div class="table-wrap">{overview_table}</div>

  <div class="section-header">逐股深度分析 &amp; 操作建议</div>
  <div class="cards-grid">{cards_html}</div>

  <div class="disclaimer">
    ⚠️ <strong>风险提示：</strong>本报告由 AI 自动生成，仅供参考，不构成任何投资建议。股市有风险，投资须谨慎。操作建议基于技术指标、资讯情绪和资金流向的综合评分，实际操作请结合自身风险承受能力和基本面分析。数据来源：新浪财经（实时行情）、Tushare Pro（技术因子）、NeoData（资讯）。历史表现不代表未来收益，数据可能存在延迟或误差。
  </div>
</div>

<script>
document.querySelectorAll('.score-num').forEach(el => {{
  const target = parseFloat(el.textContent);
  let current = 0; const step = target / 40;
  const timer = setInterval(() => {{
    current = Math.min(current + step, target);
    el.childNodes[0].textContent = Math.round(current);
    if (current >= target) clearInterval(timer);
  }}, 20);
}});
</script>
</body></html>'''

    if output_path is None:
        output_path = REPORTS_DIR / f"report_{report_date}.html"
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)
    return str(output_path)

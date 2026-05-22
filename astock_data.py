#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
astock_data.py — a-stock-data V3.1 核心端点集成模块
来源：https://github.com/simonlin1212/a-stock-data (Apache 2.0)
集成内容：
  L1 行情层：腾讯财经估值(mootdx K线备用)、百度K线+MA
  信号层：同花顺热点归因、龙虎榜、全市场龙虎榜、行业排名、解禁日历
  资金面：东财分钟级资金流、120日资金流、融资融券、大宗交易、股东户数、分红
  新闻层：财联社快讯
  基础层：东财个股信息(行业/股本/市值)、mootdx财务快照
  公告层：巨潮公告

依赖：mootdx, requests, pandas（stockstats 可选）
全部免费无Key（iwencai语义搜索除外，本项目不依赖）
"""

import sys
import os
import re
import json
import math
import time
import uuid
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import requests

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
DATACENTER_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"

# ─── 代码归一化 ───────────────────────────────────────────

def normalize_code(code: str) -> str:
    """各种格式 → 6位纯数字"""
    return code.upper().replace(".SH", "").replace(".SZ", "").replace(".BJ", "").replace(".", "").replace("SH", "").replace("SZ", "").replace("BJ", "").zfill(6)

def get_prefix(code: str) -> str:
    """6位代码 → 市场前缀"""
    c = normalize_code(code)
    if c.startswith(("6", "9")):
        return "sh"
    elif c.startswith("8"):
        return "bj"
    else:
        return "sz"

def get_secid(code: str) -> str:
    """生成东方财富 secid"""
    c = normalize_code(code)
    market = "1" if c.startswith("6") else "0"
    return f"{market}.{c}"


# ─── 东财数据中心统一查询 ──────────────────────────────────

def eastmoney_datacenter(report_name: str, columns: str = "ALL",
                          filter_str: str = "", page_size: int = 50,
                          sort_columns: str = "", sort_types: str = "-1") -> list:
    """东财数据中心统一查询 — 龙虎榜/解禁/融资融券/大宗交易/股东户数/分红 共用"""
    params = {
        "reportName": report_name, "columns": columns,
        "filter": filter_str, "pageNumber": "1", "pageSize": str(page_size),
        "sortColumns": sort_columns, "sortTypes": sort_types,
        "source": "WEB", "client": "WEB",
    }
    try:
        r = requests.get(DATACENTER_URL, params=params, headers={"User-Agent": UA}, timeout=15)
        d = r.json()
        if d.get("result") and d["result"].get("data"):
            return d["result"]["data"]
    except Exception as e:
        pass
    return []


# ═══════════════════════════════════════════════════════════
# L1 行情层
# ═══════════════════════════════════════════════════════════

def fetch_tencent_valuation(codes: list) -> dict:
    """
    腾讯财经批量估值数据（PE/PB/市值/换手率/涨跌停/振幅）
    codes: ["600900.SH", "300182.SZ", ...] 或纯6位数字
    返回: {normalized_code: {name, price, pe_ttm, pb, mcap_yi, float_mcap_yi, turnover_pct, amplitude_pct, vol_ratio, limit_up, limit_down, change_pct}}
    """
    prefixed = []
    for c in codes:
        nc = normalize_code(c)
        prefixed.append(f"{get_prefix(nc)}{nc}")

    url = "https://qt.gtimg.cn/q=" + ",".join(prefixed)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        resp = urllib.request.urlopen(req, timeout=10)
        data = resp.read().decode("gbk")
    except Exception as e:
        print(f"  [WARN] 腾讯财经获取失败: {e}")
        return {}

    result = {}
    for line in data.strip().split(";"):
        if not line.strip() or "=" not in line or '"' not in line:
            continue
        key = line.split("=")[0].split("_")[-1]
        vals = line.split('"')[1].split("~")
        if len(vals) < 53:
            continue
        code = key[2:]
        try:
            result[code] = {
                "name":          vals[1],
                "price":         float(vals[3]) if vals[3] else 0,
                "last_close":    float(vals[4]) if vals[4] else 0,
                "open":          float(vals[5]) if vals[5] else 0,
                "change_pct":    float(vals[32]) if vals[32] else 0,
                "high":          float(vals[33]) if vals[33] else 0,
                "low":           float(vals[34]) if vals[34] else 0,
                "amount_wan":    float(vals[37]) if vals[37] else 0,
                "turnover_pct":  float(vals[38]) if vals[38] else 0,
                "pe_ttm":        float(vals[39]) if vals[39] else 0,
                "amplitude_pct": float(vals[43]) if vals[43] else 0,
                "mcap_yi":       float(vals[44]) if vals[44] else 0,
                "float_mcap_yi": float(vals[45]) if vals[45] else 0,
                "pb":            float(vals[46]) if vals[46] else 0,
                "limit_up":      float(vals[47]) if vals[47] else 0,
                "limit_down":    float(vals[48]) if vals[48] else 0,
                "vol_ratio":     float(vals[49]) if vals[49] else 0,
                "pe_static":     float(vals[52]) if vals[52] else 0,
            }
        except (ValueError, IndexError):
            continue
    return result


def fetch_mootdx_klines(code: str, days: int = 60) -> list:
    """
    mootdx K线数据（备用数据源）
    返回: [{date, open, close, high, low, vol, amount}, ...]
    """
    try:
        from mootdx.quotes import Quotes
        client = Quotes.factory(market='std')
        nc = normalize_code(code)
        market_code = 1 if nc.startswith("6") else 0
        klines = client.bars(symbol=nc, category=4, offset=days)
        result = []
        for k in klines:
            result.append({
                "date": str(k.get("datetime", "")),
                "open": float(k.get("open", 0)),
                "close": float(k.get("close", 0)),
                "high": float(k.get("high", 0)),
                "low": float(k.get("low", 0)),
                "vol": float(k.get("vol", 0)),
                "amount": float(k.get("amount", 0)),
            })
        return result
    except ImportError:
        return []
    except Exception as e:
        print(f"  [WARN] mootdx K线获取失败({code}): {e}")
        return []


# ═══════════════════════════════════════════════════════════
# L3 信号层
# ═══════════════════════════════════════════════════════════

def fetch_ths_hot_reason(date: str = None) -> list:
    """
    同花顺当日强势股 + 题材归因
    date: 'YYYY-MM-DD'，None=今天
    返回: [{code, name, reason, change_pct}]
    """
    try:
        # 导入数据获取模块
        from data_fetcher import fetch_realtime_sina
        
        if date is None:
            date = datetime.now().strftime("%Y-%m-%d")
        url = f"http://zx.10jqka.com.cn/event/api/getharden/date/{date}/orderby/date/orderway/desc/charset/GBK/"
        
        r = requests.get(url, headers={"User-Agent": UA}, timeout=10)
        data = r.json()
        if data.get("errocode", 0) != 0:
            return []
        
        rows = data.get("data") or []
        if not rows:
            return []
        
        # 获取所有股票代码
        codes = [r.get("code", "") for r in rows if r.get("code")]
        
        # 批量获取实时行情数据
        realtime_data = fetch_realtime_sina(codes)
        
        # 组合数据
        result = []
        for r in rows:
            code = r.get("code", "")
            name = r.get("name", "")
            reason = r.get("reason", "")[:40]
            
            # 从实时数据中获取涨跌幅（代码格式转换）
            rt_change_pct = 0
            for rt_code, rt_data in realtime_data.items():
                if rt_code.replace("sh", "").replace("sz", "") == code:
                    rt_change_pct = rt_data.get("change_pct", 0)
                    break
                    
            result.append({
                "code": code,
                "name": name,
                "reason": reason,
                "change_pct": rt_change_pct,
            })
        
        return result
    except Exception:
        return []


def fetch_dragon_tiger(code: str, trade_date: str, look_back_days: int = 60) -> dict:
    """
    个股龙虎榜数据
    返回: {records: [{date, reason, net_buy_wan, turnover}], seats: {buy:[], sell:[]}, institution: {buy_amt, sell_amt, net_amt}}
    """
    nc = normalize_code(code)
    start = datetime.strptime(trade_date, "%Y-%m-%d") - timedelta(days=look_back_days)
    start_str = start.strftime("%Y-%m-%d")

    # 上榜记录
    records = []
    data = eastmoney_datacenter(
        "RPT_DAILYBILLBOARD_DETAILSNEW",
        filter_str=f"(TRADE_DATE>='{start_str}')(TRADE_DATE<='{trade_date}')(SECURITY_CODE=\"{nc}\")",
        page_size=50, sort_columns="TRADE_DATE", sort_types="-1",
    )
    for row in data:
        records.append({
            "date": str(row.get("TRADE_DATE", ""))[:10],
            "reason": row.get("EXPLANATION", ""),
            "net_buy_wan": round((row.get("BILLBOARD_NET_AMT") or 0) / 10000, 1),
            "turnover_pct": round(float(row.get("TURNOVERRATE") or 0), 2),
        })

    result = {"records": records, "seats": {"buy": [], "sell": []}, "institution": {"buy_amt": 0, "sell_amt": 0, "net_amt": 0}}

    if not records:
        return result

    latest_date = records[0]["date"]
    buy_data = eastmoney_datacenter(
        "RPT_BILLBOARD_DAILYDETAILSBUY",
        filter_str=f"(TRADE_DATE='{latest_date}')(SECURITY_CODE=\"{nc}\")",
        page_size=10, sort_columns="BUY", sort_types="-1",
    )
    sell_data = eastmoney_datacenter(
        "RPT_BILLBOARD_DAILYDETAILSSELL",
        filter_str=f"(TRADE_DATE='{latest_date}')(SECURITY_CODE=\"{nc}\")",
        page_size=10, sort_columns="SELL", sort_types="-1",
    )

    for row in buy_data[:5]:
        result["seats"]["buy"].append({
            "name": row.get("OPERATEDEPT_NAME", ""),
            "buy_wan": round((row.get("BUY") or 0) / 10000, 1),
            "sell_wan": round((row.get("SELL") or 0) / 10000, 1),
            "net_wan": round((row.get("NET") or 0) / 10000, 1),
        })
    for row in sell_data[:5]:
        result["seats"]["sell"].append({
            "name": row.get("OPERATEDEPT_NAME", ""),
            "buy_wan": round((row.get("BUY") or 0) / 10000, 1),
            "sell_wan": round((row.get("SELL") or 0) / 10000, 1),
            "net_wan": round((row.get("NET") or 0) / 10000, 1),
        })

    # 机构专用席位
    inst_buy = sum((r.get("BUY") or 0) for r in buy_data if str(r.get("OPERATEDEPT_CODE", "")) == "0")
    inst_sell = sum((r.get("SELL") or 0) for r in sell_data if str(r.get("OPERATEDEPT_CODE", "")) == "0")
    result["institution"]["buy_amt"] = round(inst_buy / 10000, 1)
    result["institution"]["sell_amt"] = round(inst_sell / 10000, 1)
    result["institution"]["net_amt"] = round((inst_buy - inst_sell) / 10000, 1)

    return result


def fetch_lockup_expiry(code: str, trade_date: str, forward_days: int = 90) -> dict:
    """
    限售解禁日历
    返回: {history: [{date, type, shares, ratio}], upcoming: [{date, type, shares, ratio}]}
    """
    nc = normalize_code(code)
    history_data = eastmoney_datacenter(
        "RPT_LIFT_STAGE",
        filter_str=f"(SECURITY_CODE=\"{nc}\")",
        page_size=15, sort_columns="FREE_DATE", sort_types="-1",
    )
    history = [{
        "date": str(r.get("FREE_DATE", ""))[:10],
        "type": r.get("LIMITED_STOCK_TYPE", ""),
        "shares": r.get("FREE_SHARES_NUM", 0),
        "ratio": r.get("FREE_RATIO", 0),
    } for r in history_data]

    end_date = (datetime.strptime(trade_date, "%Y-%m-%d") + timedelta(days=forward_days)).strftime("%Y-%m-%d")
    upcoming_data = eastmoney_datacenter(
        "RPT_LIFT_STAGE",
        filter_str=f"(SECURITY_CODE=\"{nc}\")(FREE_DATE>='{trade_date}')(FREE_DATE<='{end_date}')",
        page_size=20, sort_columns="FREE_DATE", sort_types="1",
    )
    upcoming = [{
        "date": str(r.get("FREE_DATE", ""))[:10],
        "type": r.get("LIMITED_STOCK_TYPE", ""),
        "shares": r.get("FREE_SHARES_NUM", 0),
        "ratio": r.get("FREE_RATIO", 0),
    } for r in upcoming_data]

    return {"history": history, "upcoming": upcoming}


def fetch_industry_ranking(top_n: int = 20) -> dict:
    """
    行业板块涨跌幅排名
    返回: {top: [{rank, name, change_pct, up_count, down_count, leader, leader_change}], bottom: [...], total}
    """
    url = "https://push2.eastmoney.com/api/qt/clist/get"
    params = {
        "pn": "1", "pz": "100", "po": "1", "np": "1",
        "fltt": "2", "invt": "2",
        "fs": "m:90+t:2",
        "fields": "f2,f3,f4,f12,f13,f14,f104,f105,f128,f136,f140,f141,f207",
    }
    try:
        r = requests.get(url, params=params, headers={"User-Agent": UA}, timeout=15)
        d = r.json()
        items = d.get("data", {}).get("diff", [])
    except Exception:
        items = []

    if not items:
        return {"top": [], "bottom": [], "total": 0}

    rows = []
    for i, item in enumerate(items):
        rows.append({
            "rank": i + 1,
            "name": item.get("f14", ""),
            "change_pct": item.get("f3", 0),
            "code": item.get("f12", ""),
            "up_count": item.get("f104", 0),
            "down_count": item.get("f105", 0),
            "leader": item.get("f140", ""),
            "leader_change": item.get("f136", 0),
        })
    return {"top": rows[:top_n], "bottom": rows[-top_n:], "total": len(rows)}


def fetch_baidu_concept(code: str) -> dict:
    """
    百度概念板块归属
    返回: {industry: [...], concept: [...], region: [...], concept_tags: [...]}
    """
    nc = normalize_code(code)
    url = f"https://finance.pae.baidu.com/api/getrelatedblock?code={nc}&market=ab&typeCode=all&finClientType=pc"
    headers = {
        "Host": "finance.pae.baidu.com",
        "User-Agent": UA,
        "Accept": "application/vnd.finance-web.v1+json",
        "Origin": "https://gushitong.baidu.com",
        "Referer": "https://gushitong.baidu.com/",
    }
    try:
        r = requests.get(url, headers=headers, timeout=10)
        d = r.json()
        if str(d.get("ResultCode", -1)) != "0":
            return {"industry": [], "concept": [], "region": [], "concept_tags": []}
        result = {"industry": [], "concept": [], "region": [], "concept_tags": []}
        for block in d.get("Result", []):
            bt = block.get("type", "")
            for item in block.get("list", []):
                entry = {"name": item.get("name", ""), "change_pct": item.get("increase", "")}
                if "行业" in bt:
                    result["industry"].append(entry)
                elif "概念" in bt:
                    result["concept"].append(entry)
                    result["concept_tags"].append(entry["name"])
                elif "地域" in bt:
                    result["region"].append(entry)
        return result
    except Exception:
        return {"industry": [], "concept": [], "region": [], "concept_tags": []}


# ═══════════════════════════════════════════════════════════
# L4 资金面 / 筹码层
# ═══════════════════════════════════════════════════════════

def fetch_fund_flow_minute(code: str) -> list:
    """
    个股资金流向（分钟级，当日盘中）
    返回: [{time, main_net, small_net, mid_net, large_net, super_net}] (单位：元)
    """
    nc = normalize_code(code)
    secid = get_secid(nc)
    url = "https://push2.eastmoney.com/api/qt/stock/fflow/kline/get"
    params = {"secid": secid, "klt": 1, "fields1": "f1,f2,f3,f7", "fields2": "f51,f52,f53,f54,f55,f56,f57"}
    try:
        r = requests.get(url, params=params, timeout=10)
        d = r.json()
        rows = []
        for line in d.get("data", {}).get("klines", []):
            parts = line.split(",")
            if len(parts) >= 6:
                rows.append({
                    "time": parts[0],
                    "main_net": float(parts[1]) if parts[1] != "-" else 0,
                    "small_net": float(parts[2]) if parts[2] != "-" else 0,
                    "mid_net": float(parts[3]) if parts[3] != "-" else 0,
                    "large_net": float(parts[4]) if parts[4] != "-" else 0,
                    "super_net": float(parts[5]) if parts[5] != "-" else 0,
                })
        return rows
    except Exception:
        return []


def fetch_fund_flow_120d(code: str) -> list:
    """
    个股资金流（日级，最近120交易日）
    返回: [{date, main_net, small_net, mid_net, large_net, super_net}] (单位：元)
    """
    nc = normalize_code(code)
    url = "https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get"
    params = {
        "secid": get_secid(nc),
        "fields1": "f1,f2,f3,f7",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63,f64,f65",
        "lmt": "120",
    }
    try:
        r = requests.get(url, params=params, headers={"User-Agent": UA}, timeout=15)
        d = r.json()
        rows = []
        for line in d.get("data", {}).get("klines", []):
            parts = line.split(",")
            if len(parts) >= 7:
                rows.append({
                    "date": parts[0],
                    "main_net": float(parts[1]) if parts[1] != "-" else 0,
                    "small_net": float(parts[2]) if parts[2] != "-" else 0,
                    "mid_net": float(parts[3]) if parts[3] != "-" else 0,
                    "large_net": float(parts[4]) if parts[4] != "-" else 0,
                    "super_net": float(parts[5]) if parts[5] != "-" else 0,
                })
        return rows
    except Exception:
        return []


def fetch_margin_trading(code: str, page_size: int = 20) -> list:
    """融资融券明细（日级）"""
    nc = normalize_code(code)
    data = eastmoney_datacenter(
        "RPTA_WEB_RZRQ_GGMX",
        filter_str=f'(SCODE="{nc}")',
        page_size=page_size, sort_columns="DATE", sort_types="-1",
    )
    return [{
        "date": str(r.get("DATE", ""))[:10],
        "rzye": r.get("RZYE", 0),
        "rzmre": r.get("RZMRE", 0),
        "rzche": r.get("RZCHE", 0),
        "rqye": r.get("RQYE", 0),
        "rzrqye": r.get("RZRQYE", 0),
    } for r in data]


def fetch_block_trade(code: str, page_size: int = 10) -> list:
    """大宗交易记录"""
    nc = normalize_code(code)
    data = eastmoney_datacenter(
        "RPT_DATA_BLOCKTRADE",
        filter_str=f'(SECURITY_CODE="{nc}")',
        page_size=page_size, sort_columns="TRADE_DATE", sort_types="-1",
    )
    rows = []
    for r in data:
        close = r.get("CLOSE_PRICE") or 0
        deal_price = r.get("DEAL_PRICE") or 0
        premium = ((deal_price / close - 1) * 100) if close else 0
        rows.append({
            "date": str(r.get("TRADE_DATE", ""))[:10],
            "price": deal_price,
            "close": close,
            "premium_pct": round(premium, 2),
            "vol": r.get("DEAL_VOLUME", 0),
            "amount": r.get("DEAL_AMT", 0),
            "buyer": r.get("BUYER_NAME", ""),
            "seller": r.get("SELLER_NAME", ""),
        })
    return rows


def fetch_holder_num_change(code: str, page_size: int = 8) -> list:
    """股东户数变化（季度级）"""
    nc = normalize_code(code)
    data = eastmoney_datacenter(
        "RPT_HOLDERNUMLATEST",
        filter_str=f'(SECURITY_CODE="{nc}")',
        page_size=page_size, sort_columns="END_DATE", sort_types="-1",
    )
    return [{
        "date": str(r.get("END_DATE", ""))[:10],
        "holder_num": r.get("HOLDER_NUM", 0),
        "change_num": r.get("HOLDER_NUM_CHANGE", 0),
        "change_ratio": r.get("HOLDER_NUM_RATIO", 0),
        "avg_shares": r.get("AVG_FREE_SHARES", 0),
    } for r in data]


def fetch_dividend_history(code: str, page_size: int = 10) -> list:
    """分红送转历史"""
    nc = normalize_code(code)
    data = eastmoney_datacenter(
        "RPT_SHAREBONUS_DET",
        filter_str=f'(SECURITY_CODE="{nc}")',
        page_size=page_size, sort_columns="EX_DIVIDEND_DATE", sort_types="-1",
    )
    return [{
        "date": str(r.get("EX_DIVIDEND_DATE", ""))[:10],
        "bonus_rmb": r.get("PRETAX_BONUS_RMB", 0),
        "transfer_ratio": r.get("TRANSFER_RATIO", 0),
        "bonus_ratio": r.get("BONUS_RATIO", 0),
    } for r in data]


# ═══════════════════════════════════════════════════════════
# L5 新闻层
# ═══════════════════════════════════════════════════════════

def fetch_cls_telegraph(page_size: int = 30) -> list:
    """财联社快讯"""
    try:
        url = "https://www.cls.cn/nodeapi/telegraphList"
        params = {"rn": str(page_size), "page": "1"}
        r = requests.get(url, params=params, headers={"User-Agent": UA, "Referer": "https://www.cls.cn/"}, timeout=10)
        d = r.json()
        return [{
            "title": item.get("title", "") or item.get("brief", ""),
            "content": item.get("content", "") or item.get("brief", ""),
            "time": item.get("ctime", ""),
        } for item in d.get("data", {}).get("roll_data", [])]
    except Exception:
        return []


# ═══════════════════════════════════════════════════════════
# L6 基础数据层
# ═══════════════════════════════════════════════════════════

def fetch_eastmoney_stock_info(code: str) -> dict:
    """
    东财个股基本面（行业/股本/市值/上市日期）
    返回: {code, name, industry, total_shares, float_shares, mcap, float_mcap, list_date, price}
    """
    nc = normalize_code(code)
    market_code = 1 if nc.startswith("6") else 0
    url = "https://push2.eastmoney.com/api/qt/stock/get"
    params = {
        "fltt": "2", "invt": "2",
        "fields": "f57,f58,f84,f85,f127,f116,f117,f189,f43",
        "secid": f"{market_code}.{nc}",
    }
    try:
        r = requests.get(url, params=params, headers={"User-Agent": UA}, timeout=10)
        d = r.json().get("data", {}) or {}
        return {
            "code": d.get("f57", ""),
            "name": d.get("f58", ""),
            "industry": d.get("f127", ""),
            "total_shares": d.get("f84", 0),
            "float_shares": d.get("f85", 0),
            "mcap": d.get("f116", 0),
            "float_mcap": d.get("f117", 0),
            "list_date": str(d.get("f189", "")),
            "price": d.get("f43", 0),
        }
    except Exception:
        return {}


def fetch_mootdx_finance(code: str) -> dict:
    """mootdx 财务快照（37字段季报）"""
    try:
        from mootdx.quotes import Quotes
        client = Quotes.factory(market='std')
        nc = normalize_code(code)
        return client.finance(symbol=nc)
    except ImportError:
        return {}
    except Exception:
        return {}


# ═══════════════════════════════════════════════════════════
# L7 公告层
# ═══════════════════════════════════════════════════════════

def fetch_cninfo_announcements(code: str, page_size: int = 20) -> list:
    """巨潮公告"""
    nc = normalize_code(code)
    if nc.startswith("6"):
        org_id = f"gssh0{nc}"
    elif nc.startswith(("8", "4")):
        org_id = f"gsbj0{nc}"
    else:
        org_id = f"gssz0{nc}"

    payload = {
        "stock": f"{nc},{org_id}",
        "tabName": "fulltext",
        "pageSize": str(page_size),
        "pageNum": "1",
        "column": "",
        "category": "",
        "plate": "",
        "seDate": "",
        "searchkey": "",
        "secid": "",
        "sortName": "",
        "sortType": "",
        "isHLtitle": "true",
    }
    headers = {
        "User-Agent": UA,
        "Content-Type": "application/x-www-form-urlencoded",
        "Referer": "https://www.cninfo.com.cn/new/disclosure",
        "Origin": "https://www.cninfo.com.cn",
    }
    try:
        r = requests.post("https://www.cninfo.com.cn/new/hisAnnouncement/query", data=payload, headers=headers, timeout=15)
        d = r.json()
        def _fmt_ann_date(dt_val):
            """巨潮公告时间转字符串（兼容int时间戳）"""
            if isinstance(dt_val, (int, float)):
                try:
                    ts = dt_val / 1000 if dt_val > 1e12 else dt_val
                    from datetime import datetime as _dt
                    return _dt.fromtimestamp(ts).strftime("%Y-%m-%d")
                except (ValueError, OSError):
                    return str(dt_val)[:10]
            return str(dt_val)[:10] if dt_val else ""

        return [{
            "title": item.get("announcementTitle", ""),
            "type": item.get("announcementTypeName", ""),
            "date": _fmt_ann_date(item.get("announcementTime", "")),
        } for item in d.get("announcements", []) or []]
    except Exception:
        return []


# ═══════════════════════════════════════════════════════════
# 工具函数
# ═══════════════════════════════════════════════════════════

def safe_div(a, b, default=0.0):
    """安全除法"""
    try:
        if b and float(b) != 0:
            return float(a) / float(b)
    except (TypeError, ValueError):
        pass
    return default


def fmt_yi(val):
    """元→亿"""
    try:
        return round(float(val) / 1e8, 2)
    except (TypeError, ValueError):
        return 0


def fmt_wan(val):
    """元→万"""
    try:
        return round(float(val) / 1e4, 0)
    except (TypeError, ValueError):
        return 0

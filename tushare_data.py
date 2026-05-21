#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tushare_data.py — 混合数据源模块
数据源策略：
  - 新浪财经：个股实时行情、日K线（免费无限制）
  - 东方财富API：行业板块涨跌数据
  - Tushare Pro：申万行业板块(已验证可用)、交易日历
  - NeoData：新闻资讯
说明：Tushare Pro 免费账号无 daily/daily_basic/index_daily/moneyflow 权限，
      这些接口需要 120+ 积分，因此行情数据回退到新浪财经。
"""

import sys
import os
import json
import re
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# Tushare Pro Token
TUSHARE_TOKEN = "578b2745ad3b792ebdc8e5c8f9af730d68b172825a5f43a6da03e678"

# 全局 tushare pro 接口实例
_pro = None

def get_pro():
    """获取 Tushare Pro API 实例（懒加载）"""
    global _pro
    if _pro is None:
        import tushare as ts
        ts.set_token(TUSHARE_TOKEN)
        _pro = ts.pro_api()
    return _pro


# ============ 新浪财经：个股行情 ============

def sina_symbol(code):
    """将 ts_code 转为新浪格式：600900.SH -> sh600900"""
    code = code.upper().replace(".SH", "").replace(".SZ", "").replace(".", "")
    if code.startswith("6"): return "sh" + code
    elif code.startswith(("0", "3")): return "sz" + code
    return "sh" + code


def fetch_realtime_sina(codes):
    """
    批量获取实时行情（新浪财经）
    codes: list of ts_code ["600900.SH", ...]
    返回: dict {ts_code: {name, price, open, high, low, pre_close, volume, amount, change_pct, amplitude, turnover}}
    """
    symbols = [sina_symbol(c) for c in codes]
    url = f'https://hq.sinajs.cn/list={",".join(symbols)}'
    req = urllib.request.Request(url, headers={
        "Referer": "https://finance.sina.com.cn",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0",
    })
    # 建立 ts_code -> sina_symbol 映射
    code_map = {sina_symbol(c): c for c in codes}
    try:
        resp = urllib.request.urlopen(req, timeout=10)
        text = resp.read().decode("gbk")
    except Exception as e:
        print(f"  [ERROR] 新浪实时行情获取失败: {e}")
        return {}

    result = {}
    for line in text.strip().split("\n"):
        m = re.match(r'var hq_str_(\w+)="([^"]*)"', line.strip())
        if not m: continue
        sym, data = m.group(1), m.group(2)
        if not data: continue
        fs = data.split(",")
        if len(fs) < 10: continue
        ts_code = code_map.get(sym)
        if not ts_code: continue
        try:
            pre_close = float(fs[2]) if fs[2] else 0
            price = float(fs[3]) if fs[3] else 0
            if price == 0 and pre_close > 0: price = pre_close
            chg = price - pre_close if pre_close else 0
            chg_pct = (chg / pre_close * 100) if pre_close else 0
            amplitude = (float(fs[4]) - float(fs[5])) / pre_close * 100 if pre_close else 0
            result[ts_code] = {
                "name": fs[0], "price": price,
                "open": float(fs[1]) if fs[1] else 0,
                "pre_close": pre_close,
                "high": float(fs[4]) if fs[4] else 0,
                "low": float(fs[5]) if fs[5] else 0,
                "volume": int(float(fs[8])) // 100 if fs[8] else 0,
                "amount": float(fs[9]) if fs[9] else 0,
                "change_pct": round(chg_pct, 2),
                "amplitude": round(amplitude, 2),
                "turnover": float(fs[38]) if len(fs) > 38 and fs[38] else 0,
            }
        except:
            continue
    return result


def fetch_realtime_batch(codes, trade_date=None):
    """
    批量获取行情数据（统一接口，内部调用新浪）
    """
    return fetch_realtime_sina(codes)


def fetch_daily_sina(ts_code, count=120):
    """
    获取日K线数据（新浪财经）
    ts_code: "600900.SH"
    返回: list of dict [{date, open, high, low, close, volume, amount}, ...]
    按日期升序排列
    """
    sym = sina_symbol(ts_code)
    url = f"https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?symbol={sym}&scale=240&ma=no&datalen={count}"
    req = urllib.request.Request(url, headers={
        "Referer": "https://finance.sina.com.cn",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0",
    })
    try:
        resp = urllib.request.urlopen(req, timeout=10)
        data = json.loads(resp.read().decode("utf-8"))
        result = []
        for d in data:
            result.append({
                "date": d["day"],
                "open": float(d["open"]),
                "high": float(d["high"]),
                "low": float(d["low"]),
                "close": float(d["close"]),
                "volume": int(d["volume"]),
                "amount": float(d.get("amount", 0)),
            })
        return result
    except Exception as e:
        print(f"  [ERROR] K线获取失败 {ts_code}: {e}")
        return []


def fetch_daily(ts_code, start_date=None, end_date=None, count=120):
    """统一K线接口，内部调用新浪"""
    return fetch_daily_sina(ts_code, count=count)


def fetch_daily_basic(ts_code, trade_date=None):
    """
    获取每日指标（从新浪实时行情获取 amplitude / volume_ratio / turnover）
    返回: {amplitude, volume_ratio, turnover} 或 None
    """
    data = fetch_realtime_sina([ts_code])
    if ts_code in data:
        rt = data[ts_code]
        return {
            "amplitude": rt.get("amplitude", 0),
            "turnover": rt.get("turnover", 0),  # 换手率(%)
            "volume_ratio": rt.get("volume_ratio", 0),  # 量比（需额外计算）
        }
    return None


# ============ 指数数据（新浪） ============

def fetch_index_realtime(indices=["000001.SH", "399001.SZ", "000300.SH"]):
    """获取指数实时数据（新浪财经）"""
    data = fetch_realtime_sina(indices)
    idx_names = {
        "000001.SH": "上证指数",
        "399001.SZ": "深证成指",
        "000300.SH": "沪深300",
    }
    result = {}
    for code, name in idx_names.items():
        if code in data:
            d = data[code]
            result[name] = {
                "price": d["price"],
                "change_pct": d.get("change_pct", 0)
            }
    return result


def fetch_index_daily(ts_code="000001.SH", count=30):
    """获取指数日K线（新浪）"""
    return fetch_daily_sina(ts_code, count=count)


# ============ 板块数据 ============

def fetch_sector_daily(trade_date=None):
    """
    获取行业板块每日涨跌数据
    优先：Tushare Pro 申万行业 → 备选：东方财富API
    """
    sectors = {}

    # 方法1：Tushare Pro 申万行业
    pro = get_pro()
    try:
        df = pro.sw_daily(start_date=trade_date, end_date=trade_date)
        if df is not None and not df.empty:
            try:
                df_names = pro.sw_basic(level="L1", fields="ts_code,industry_name")
                name_map = {}
                if df_names is not None and not df_names.empty:
                    for _, row in df_names.iterrows():
                        name_map[str(row["ts_code"])] = str(row["industry_name"])
                for _, row in df.iterrows():
                    code = str(row["ts_code"])
                    name = name_map.get(code, code)
                    pre_close = float(row["pre_close"]) if row["pre_close"] else 0
                    close = float(row["close"]) if row["close"] else 0
                    pct = (close - pre_close) / pre_close * 100 if pre_close else 0
                    sectors[name] = {"change_pct": round(pct, 2), "close": close}
                print(f"  申万行业(Tushare): 获取到 {len(sectors)} 个板块")
            except Exception as e:
                print(f"  [WARN] 申万行业名称获取失败: {e}")
    except Exception as e:
        print(f"  [WARN] Tushare申万行业获取失败: {e}")

    # 方法2：东方财富行业板块（补充或备选）
    if len(sectors) < 20:
        try:
            url = "https://push2.eastmoney.com/api/qt/clist/get?pn=1&pz=100&po=1&np=1&fltt=2&invt=2&fid=f3&fs=m:90+t:2&fields=f2,f3,f4,f12,f14"
            req = urllib.request.Request(url, headers={
                "Referer": "https://data.eastmoney.com",
                "User-Agent": "Mozilla/5.0",
            })
            resp = urllib.request.urlopen(req, timeout=10)
            data = json.loads(resp.read().decode("utf-8"))
            items = data.get("data", {}).get("diff", [])
            for item in items:
                name = item.get("f14", "")
                if name not in sectors:
                    sectors[name] = {
                        "change_pct": item.get("f3", 0) / 100 if item.get("f3") else 0,
                    }
            print(f"  东方财富板块补充后: 共 {len(sectors)} 个板块")
        except Exception as e:
            print(f"  [WARN] 东方财富板块获取失败: {e}")

    return sectors


# ============ 资金流向（多源回退，6级保障） ============

def _build_fund_flow_result(main_in, super_in, large_in, medium_in, small_in):
    """构造统一的资金流向返回格式（金额单位：元）"""
    return {
        "main_net_inflow": round(main_in, 2),
        "super_net_inflow": round(super_in, 2),
        "large_net_inflow": round(large_in, 2),
        "medium_net_inflow": round(medium_in, 2),
        "small_net_inflow": round(small_in, 2),
    }


def fetch_money_flow(ts_code, trade_date=None):
    """
    获取个股资金流向（4级回退策略）
    返回: {main_net_inflow: 元, super_net_inflow: 元, large_net_inflow: 元, medium_net_inflow: 元, small_net_inflow: 元}

    接口优先级：
      1. 东方财富 fflow/kline/get 日K线资金流（最稳定，2026-04验证可用）
      2. AKShare stock_individual_fund_flow（开源库降级）
      3. 东方财富 ulist 个股列表资金流（可能恢复）
      4. 东方财富 datacenter-web 数据中心（备用）
    """
    # ts_code: 600900.SH -> 1.600900, 300182.SZ -> 0.300182
    code_num = ts_code.split(".")[0]
    market = "1" if ts_code.endswith(".SH") else "0"
    secid = f"{market}.{code_num}"

    # ---- 方法1：东方财富 fflow/kline/get 日K线资金流（最稳定，2026-04验证可用）----
    # 返回格式: klines=["日期,主力净流入,小单净流入,中单净流入,大单净流入,超大单净流入"]
    # 金额单位：元
    try:
        url = f"https://push2.eastmoney.com/api/qt/stock/fflow/kline/get?secid={secid}&fields1=f1,f2,f3,f7&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63&klt=101&lmt=1"
        req = urllib.request.Request(url, headers={
            "Referer": "https://data.eastmoney.com/",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        })
        resp = urllib.request.urlopen(req, timeout=10)
        data = json.loads(resp.read().decode("utf-8"))
        klines = data.get("data", {}).get("klines", [])
        if klines:
            last = klines[-1]
            parts = last.split(",")
            if len(parts) >= 6:
                main_in = float(parts[1])
                small_in = float(parts[2])
                medium_in = float(parts[3])
                large_in = float(parts[4])
                super_in = float(parts[5])
                print(f"  资金流向(fflow-kline) {ts_code}: 主力净流入 {main_in/10000:.1f}万")
                return _build_fund_flow_result(main_in, super_in, large_in, medium_in, small_in)
    except Exception as e:
        print(f"  [WARN] 资金流向(fflow-kline)获取失败 {ts_code}: {e}")

    # ---- 方法2：AKShare 个股资金流（开源库降级）----
    try:
        import akshare as ak
        market_flag = "sh" if ts_code.endswith(".SH") else "sz"
        df = ak.stock_individual_fund_flow(stock=code_num, market=market_flag)
        if df is not None and not df.empty:
            latest = df.iloc[-1]  # 最新一行
            main_in = float(latest.get("主力净流入-净额", 0) or 0)
            super_in = float(latest.get("超大单净流入-净额", 0) or 0)
            large_in = float(latest.get("大单净流入-净额", 0) or 0)
            medium_in = float(latest.get("中单净流入-净额", 0) or 0)
            small_in = float(latest.get("小单净流入-净额", 0) or 0)
            print(f"  资金流向(AKShare) {ts_code}: 主力净流入 {main_in/10000:.1f}万")
            return _build_fund_flow_result(main_in, super_in, large_in, medium_in, small_in)
    except ImportError:
        print(f"  [WARN] 资金流向(AKShare)跳过 {ts_code}: akshare 未安装")
    except Exception as e:
        print(f"  [WARN] 资金流向(AKShare)获取失败 {ts_code}: {e}")

    # ---- 方法3：东方财富 ulist 接口（个股列表资金流向，可能恢复）----
    try:
        url2 = f"https://push2.eastmoney.com/api/qt/ulist.np/get?secids={secid}&fields=f12,f14,f2,f3,f62,f184,f66,f69,f72,f75,f78,f81,f84,f87,f124"
        req2 = urllib.request.Request(url2, headers={
            "Referer": "https://data.eastmoney.com",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        })
        resp2 = urllib.request.urlopen(req2, timeout=10)
        data2 = json.loads(resp2.read().decode("utf-8"))
        items = data2.get("data", {}).get("diff", [])
        if items:
            item = items[0]
            main_in = float(item.get("f62", 0) or 0)
            super_in = float(item.get("f66", 0) or 0)
            large_in = float(item.get("f72", 0) or 0)
            medium_in = float(item.get("f78", 0) or 0)
            small_in = float(item.get("f84", 0) or 0)
            if main_in != 0:
                print(f"  资金流向(ulist) {ts_code}: 主力净流入 {main_in/10000:.1f}万")
                return _build_fund_flow_result(main_in, super_in, large_in, medium_in, small_in)
    except Exception as e:
        print(f"  [WARN] 资金流向(ulist)获取失败 {ts_code}: {e}")

    # ---- 方法4：东方财富 datacenter-web 数据中心（备用）----
    try:
        secucode = f"{code_num}.{'SH' if ts_code.endswith('.SH') else 'SZ'}"
        url3 = (
            "https://datacenter-web.eastmoney.com/api/data/v1/get"
            "?reportName=RPT_CAPITAL_FLOW_STOCK"
            f"&columns=SECUCODE,SECURITY_CODE,SECURITY_NAME_ABBR,CLOSE_PRICE,CHANGE_RATE,"
            "MAIN_NET_INFLOW,MAIN_NET_INFLOW_RATE,SUPER_LARGE_NET_INFLOW,SUPER_LARGE_NET_INFLOW_RATE,"
            "LARGE_NET_INFLOW,LARGE_NET_INFLOW_RATE,MEDIUM_NET_INFLOW,MEDIUM_NET_INFLOW_RATE,"
            "SMALL_NET_INFLOW,SMALL_NET_INFLOW_RATE"
            f"&filter=(SECUCODE%3D%22{secucode}%22)"
            "&pageNumber=1&pageSize=1&sortTypes=-1&sortColumns=TRADE_DATE"
        )
        req3 = urllib.request.Request(url3, headers={
            "Referer": "https://data.eastmoney.com",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        })
        resp3 = urllib.request.urlopen(req3, timeout=10)
        data3 = json.loads(resp3.read().decode("utf-8"))
        items3 = data3.get("result", {}).get("data", []) if data3.get("result") else []
        if items3:
            item3 = items3[0]
            # 接口返回金额单位为万元，需转为元
            main_in = float(item3.get("MAIN_NET_INFLOW", 0) or 0) * 10000
            super_in = float(item3.get("SUPER_LARGE_NET_INFLOW", 0) or 0) * 10000
            large_in = float(item3.get("LARGE_NET_INFLOW", 0) or 0) * 10000
            medium_in = float(item3.get("MEDIUM_NET_INFLOW", 0) or 0) * 10000
            small_in = float(item3.get("SMALL_NET_INFLOW", 0) or 0) * 10000
            print(f"  资金流向(数据中心) {ts_code}: 主力净流入 {main_in/10000:.1f}万")
            return _build_fund_flow_result(main_in, super_in, large_in, medium_in, small_in)
    except Exception as e:
        print(f"  [WARN] 资金流向(数据中心)获取失败 {ts_code}: {e}")

    print(f"  资金流向: 所有4个接口均失败 {ts_code}")
    return None


# ============ 工具函数 ============

def get_latest_trade_date():
    """获取最近一个交易日日期 (YYYYMMDD)"""
    pro = get_pro()
    try:
        df = pro.trade_cal(exchange="SSE", is_open=1, limit=1)
        if df is not None and not df.empty:
            today = datetime.now().strftime("%Y%m%d")
            df = df[df["cal_date"] <= today].sort_values("cal_date", ascending=False)
            if not df.empty:
                return str(df.iloc[0]["cal_date"])
    except:
        pass
    # Tushare 交易日历也不可用时，回退到简单判断
    today = datetime.now()
    if today.weekday() < 5:  # 周一到周五
        return today.strftime("%Y%m%d")
    else:
        last_fri = today - timedelta(days=today.weekday() - 4)
        return last_fri.strftime("%Y%m%d")


def get_chinese_date(trade_date=None):
    """将 YYYYMMDD 格式转为中文日期格式：2026年4月21日"""
    if not trade_date:
        trade_date = get_latest_trade_date()
    d = datetime.strptime(str(trade_date), "%Y%m%d")
    return f"{d.year}年{d.month}月{d.day}日"


# ============ NeoData 新闻 ============

def _format_news_datetime(dt_val):
    """将新闻时间字段转为可读日期格式
    支持：Unix时间戳（秒/毫秒）、ISO日期字符串、已有格式字符串
    """
    if not dt_val:
        return ""
    # 如果是纯数字，视为 Unix 时间戳
    if isinstance(dt_val, (int, float)):
        try:
            ts = dt_val if dt_val < 1e12 else dt_val / 1000  # 毫秒→秒
            return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")
        except (ValueError, OSError):
            return str(dt_val)
    s = str(dt_val).strip()
    if s.isdigit() and len(s) >= 9:
        try:
            ts = int(s) if len(s) <= 10 else int(s) / 1000
            return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")
        except (ValueError, OSError):
            return s
    # 已经是日期字符串，截取前16字符（"2026-05-06 10:30"）
    if "T" in s:
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            return dt.strftime("%Y-%m-%d %H:%M")
        except (ValueError, TypeError):
            return s[:16]
    return s[:16]


def fetch_news_neodata(name, code):
    """通过 NeoData 获取新闻"""
    try:
        sys.path.insert(0, r"C:\Users\Administrator\.workbuddy\skills\NeoData金融搜索服务\scripts")
        from query import query_neodata
        resp = query_neodata(
            query=f"{name}（{code}）最新公告、行业动态、重大事件、研报评级",
            data_type="doc"
        )
        if resp and str(resp.get("code")) == "200":
            doc_data = resp.get("data", {}).get("docData", {})
            news_list = []
            for group in doc_data.get("docRecall", []):
                for doc in group.get("docList", []):
                    raw_dt = doc.get("publishTime", doc.get("publish_time", ""))
                    news_list.append({
                        "title": doc.get("title", ""),
                        "content": doc.get("summary", doc.get("content", ""))[:200],
                        "datetime": _format_news_datetime(raw_dt),
                        "source": doc.get("source", ""),
                        "url": doc.get("url", ""),
                    })
            return news_list[:8]
    except SystemExit:
        print(f"  [WARN] NeoData认证失败，跳过", file=sys.stderr)
    except Exception as e:
        print(f"  [WARN] NeoData新闻获取异常: {e}", file=sys.stderr)
    return []


# ============ 东方财富新闻（精确个股）============
import urllib.parse

def fetch_news_eastmoney(ts_code):
    """
    通过东方财富获取个股新闻资讯（精确到个股）
    ts_code: "600900.SH" 或 "300182.SZ"
    """
    # 解析股票代码和交易所
    parts = ts_code.split(".")
    code_num = parts[0]
    suffix = parts[1] if len(parts) > 1 else ""

    # ---- 方法1：东方财富资讯（精确个股，优先）----
    try:
        secucode = f"{code_num}.{suffix}"
        params = urllib.parse.urlencode({
            "reportName": "RPT_NEWS_STOCKBASICINFO",
            "columns": "ALL",
            "filter": f"(SECUCODE%3D%22{secucode}%22)",
            "pageNumber": 1,
            "pageSize": 8,
            "sortTypes": -1,
            "sortColumns": "PUSHDATE",
            "source": "WEB",
            "client": "WEB",
        })
        url = f"https://datacenter-web.eastmoney.com/api/data/v1/get?{params}"
        req = urllib.request.Request(url, headers={
            'Referer': 'https://data.eastmoney.com',
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        })
        resp = urllib.request.urlopen(req, timeout=10)
        data = json.loads(resp.read().decode('utf-8'))

        items = (data.get("result") or {}).get("data", []) or []
        news_list = []
        for item in items:
            title = item.get("TITLE", "") or item.get("title", "") or ""
            content = str(item.get("CONTENT", "") or item.get("content", "") or title)[:200]
            pub_date = _format_news_datetime(item.get("PUSHDATE", "") or item.get("pub_date", ""))
            src = item.get("MEDIANAME", "") or item.get("source", "") or "东方财富"
            url_link = item.get("SHOWURL", "") or item.get("url", "") or ""

            if title:
                news_list.append({
                    "title": title,
                    "content": content,
                    "datetime": pub_date,
                    "source": str(src),
                    "url": url_link,
                })

        if news_list:
            print(f"  东方财富资讯: 获取到 {len(news_list)} 条")
            return news_list[:8]
    except Exception as e:
        print(f"  [WARN] 东方财富资讯获取异常: {e}")

    # ---- 方法2：东方财富公告（备用）----
    try:
        url2 = (
            f"https://np-anotice-stock.eastmoney.com/api/security/ann"
            f"?sr=-1&page_size=10&page_index=1"
            f"&ann_type=SHA%2CCYB%2CSZA"
            f"&client_source=web&stock_list={code_num}"
        )
        req2 = urllib.request.Request(url2, headers={
            'Referer': 'https://data.eastmoney.com',
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        })
        resp2 = urllib.request.urlopen(req2, timeout=10)
        data2 = json.loads(resp2.read().decode('utf-8'))

        news_items = data2.get("data", {}).get("list", []) or []
        news_list = []
        for item in news_items:
            title = item.get("title", "")
            if not title:
                continue
            notice_date = _format_news_datetime(item.get("notice_date", ""))
            columns = item.get("columns", [])
            col_name = columns[0].get("column_name", "公告") if columns else "公告"

            news_list.append({
                "title": f"[{col_name}] {title}",
                "content": title,
                "datetime": notice_date,
                "source": "东方财富公告",
                "url": f"https://data.eastmoney.com/notices/detail/{item.get('art_code', '')}.html",
            })

        if news_list:
            print(f"  东方财富公告: 获取到 {len(news_list)} 条")
            return news_list[:8]
    except Exception as e:
        print(f"  [WARN] 东方财富公告获取异常: {e}")

    # ---- 方法3：新浪财经个股新闻（备用）----
    try:
        sina_url = (
            f"https://feed.mix.sina.com.cn/api/roll/get"
            f"?pageid=153&lid=2516&num=10&versionNumber=1.2.4&page=1&stock={code_num}"
        )
        req3 = urllib.request.Request(sina_url, headers={
            'Referer': 'https://finance.sina.com.cn',
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        })
        resp3 = urllib.request.urlopen(req3, timeout=10)
        data3 = json.loads(resp3.read().decode('utf-8', errors='replace'))

        items3 = data3.get("result", {}).get("data", []) or []
        news_list = []
        for item in items3:
            title = item.get("title", "")
            ctime = item.get("ctime", "")
            if ctime:
                try:
                    ctime = datetime.fromtimestamp(int(ctime)).strftime("%Y-%m-%d %H:%M")
                except:
                    pass
            if title:
                news_list.append({
                    "title": title,
                    "content": item.get("intro", title)[:200],
                    "datetime": ctime,
                    "source": item.get("media_name", "新浪财经"),
                    "url": item.get("url", ""),
                })
        if news_list:
            print(f"  新浪财经: 获取到 {len(news_list)} 条")
            return news_list[:8]
    except Exception as e:
        print(f"  [WARN] 新浪财经获取异常: {e}")

    return []

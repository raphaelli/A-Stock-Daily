#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
data_fetcher.py — 多源数据采集模块（v2 重构版）

数据源优先级：
1. 新浪财经 → 实时行情 + 分时量能（主力动向）
2. Tushare Pro → 技术因子(MACD/RSI/KDJ/BOLL) + 每日指标(PE/PB/换手率) + 新闻
3. NeoData → 新闻资讯补充
"""

import sys
import json
import logging
import re
import urllib.request
from pathlib import Path
from typing import Optional
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

# ========== 新浪财经接口（无依赖，最可靠） ==========

def get_sina_symbol(code: str) -> str:
    """股票代码 → 新浪格式 (sh600900 / sz300182)"""
    code = code.upper().replace(".SH", "").replace(".SZ", "").replace(".", "")
    if code.startswith("6"):
        return "sh" + code
    elif code.startswith(("0", "3")):
        return "sz" + code
    elif code.startswith(("8", "4")):
        return "bj" + code
    return "sh" + code


def fetch_realtime_sina(codes: list) -> dict:
    """从新浪获取实时行情（支持批量）
    返回: { "sh600900": { name, price, open, pre_close, high, low, volume, amount, change_amt, change_pct }, ... }
    """
    result = {}
    try:
        symbols = [get_sina_symbol(c) for c in codes]
        codes_str = ",".join(symbols)
        url = f"https://hq.sinajs.cn/list={codes_str}"
        req = urllib.request.Request(url, headers={
            "Referer": "https://finance.sina.com.cn",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0",
        })
        resp = urllib.request.urlopen(req, timeout=10)
        text = resp.read().decode("gbk")

        for line in text.strip().split("\n"):
            line = line.strip()
            if not line:
                continue
            match = re.match(r'var hq_str_(\w+)="([^"]*)"', line)
            if not match:
                continue
            symbol = match.group(1)
            data_str = match.group(2)
            if not data_str:
                continue
            fields = data_str.split(",")
            if len(fields) < 32:
                continue
            try:
                pre_close = float(fields[2]) if fields[2] else None
                price = float(fields[3]) if fields[3] else None
                if not price or price <= 0:
                    continue
                change_amt = price - pre_close if pre_close else 0
                change_pct = (change_amt / pre_close * 100) if pre_close and pre_close > 0 else 0
                result[symbol] = {
                    "code": symbol[2:],
                    "name": fields[0],
                    "price": price,
                    "open": float(fields[1]) if fields[1] else None,
                    "pre_close": pre_close,
                    "high": float(fields[4]) if fields[4] else None,
                    "low": float(fields[5]) if fields[5] else None,
                    "volume": int(float(fields[8])) // 100 if fields[8] else 0,  # 手
                    "amount": float(fields[9]) if fields[9] else 0,  # 元
                    "change_amt": round(change_amt, 3),
                    "change_pct": round(change_pct, 2),
                }
            except (ValueError, IndexError):
                continue
    except Exception as e:
        logger.error(f"新浪实时接口错误: {e}")
    return result


def fetch_minute_sina(symbol: str, count: int = 250) -> list:
    """从新浪获取分时K线数据"""
    try:
        url = f"https://quotes.sina.cn/cn/api/jsonp_v2.php/var%20_{symbol}=/CN_MarketDataService.getKLineData?symbol={symbol}&scale=1&ma=no&datalen={count}"
        req = urllib.request.Request(url, headers={
            "Referer": "https://finance.sina.com.cn",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0",
        })
        resp = urllib.request.urlopen(req, timeout=10)
        text = resp.read().decode("utf-8")
        match = re.search(r"\(\[(.*)\]\)", text, re.DOTALL)
        if not match:
            return []
        data = json.loads("[" + match.group(1) + "]")
        return [{
            "time": item["day"],
            "open": float(item["open"]),
            "high": float(item["high"]),
            "low": float(item["low"]),
            "close": float(item["close"]),
            "volume": int(item["volume"]),
            "amount": float(item["amount"]),
        } for item in data]
    except Exception as e:
        logger.error(f"新浪分时接口错误: {e}")
        return []


def analyze_minute_volume(minute_data: list) -> dict:
    """分析分时量能"""
    if not minute_data:
        return {"error": "无分时数据"}

    trading_data = [d for d in minute_data if d["volume"] > 0 and "09:25" <= d["time"][-8:-3] <= "15:00"]
    if not trading_data:
        return {"error": "无有效交易数据"}

    total_vol = sum(d["volume"] for d in trading_data)

    def period_vol(start, end):
        return sum(d["volume"] for d in trading_data if start <= d["time"][-8:-3] < end)

    open_30 = period_vol("09:30", "10:00")
    mid_am = period_vol("10:00", "11:30")
    mid_pm = period_vol("13:00", "14:30")
    close_30 = period_vol("14:30", "15:01")

    sorted_by_vol = sorted(trading_data, key=lambda x: x["volume"], reverse=True)[:10]
    top_volumes = [{
        "time": d["time"][-8:],
        "price": d["close"],
        "volume": d["volume"] // 100,
        "amount": d["amount"],
    } for d in sorted_by_vol]

    signals = []
    if total_vol > 0:
        if close_30 / total_vol > 0.25:
            signals.append("尾盘大幅放量，可能有主力抢筹或出货")
        elif close_30 / total_vol > 0.15:
            signals.append("尾盘有一定放量")
        if open_30 / total_vol > 0.30:
            signals.append("早盘主力抢筹明显")
        if open_30 / total_vol > 0.40:
            signals.append("早盘放量异常，主力强势介入")

    return {
        "total_volume": total_vol // 100,
        "total_amount": sum(d["amount"] for d in trading_data),
        "distribution": {
            "open_30min": {"volume": open_30 // 100, "percent": round(open_30 / total_vol * 100, 1) if total_vol else 0},
            "mid_am": {"volume": mid_am // 100, "percent": round(mid_am / total_vol * 100, 1) if total_vol else 0},
            "mid_pm": {"volume": mid_pm // 100, "percent": round(mid_pm / total_vol * 100, 1) if total_vol else 0},
            "close_30min": {"volume": close_30 // 100, "percent": round(close_30 / total_vol * 100, 1) if total_vol else 0},
        },
        "top_volumes": top_volumes,
        "signals": signals,
    }


# ========== Tushare Pro 接口 ==========

_ts_pro = None

def _get_ts_pro():
    """获取 Tushare pro_api 实例（懒加载）"""
    global _ts_pro
    if _ts_pro is not None:
        return _ts_pro
    try:
        import tushare as ts
        token = _get_tushare_token()
        if token:
            ts.set_token(token)
            _ts_pro = ts.pro_api()
            logger.info("Tushare Pro 初始化成功")
        else:
            logger.warning("未找到 Tushare Token，技术因子数据将不可用")
    except ImportError:
        logger.warning("tushare 未安装，技术因子数据将不可用")
    except Exception as e:
        logger.warning(f"Tushare 初始化失败: {e}")
    return _ts_pro


def _get_tushare_token() -> Optional[str]:
    """读取 Tushare Token"""
    import os
    # 1. 环境变量
    token = os.environ.get("TUSHARE_TOKEN", "")
    if token:
        return token
    # 2. 本地文件
    token_file = Path.home() / ".workbuddy" / ".tushare_token"
    if token_file.exists():
        return token_file.read_text().strip()
    return None


def fetch_tech_factors(ts_code: str, days: int = 30) -> Optional[dict]:
    """
    通过 Tushare stk_factor 获取技术指标
    返回最新一天的技术因子数据 dict
    """
    pro = _get_ts_pro()
    if not pro:
        return None

    try:
        end_date = datetime.now().strftime("%Y%m%d")
        start_date = (datetime.now() - timedelta(days=days + 10)).strftime("%Y%m%d")

        df = pro.stk_factor(
            ts_code=ts_code,
            start_date=start_date,
            end_date=end_date,
            fields="ts_code,trade_date,close,pct_change,vol,macd_dif,macd_dea,macd,kdj_k,kdj_d,kdj_j,rsi_6,rsi_12,rsi_24,boll_upper,boll_mid,boll_lower,cci"
        )
        if df is None or df.empty:
            logger.warning(f"[{ts_code}] stk_factor 返回空数据")
            return None

        # 取最新一行
        latest = df.iloc[0].to_dict()  # 按日期降序
        # 取倒数一行（最早）用于判断金叉/死叉
        prev = df.iloc[1].to_dict() if len(df) > 1 else None

        result = {
            "trade_date": str(latest.get("trade_date", "")),
            "close": float(latest.get("close", 0)),
            "pct_change": float(latest.get("pct_change", 0)),
            "vol": float(latest.get("vol", 0)),
            "macd_dif": float(latest.get("macd_dif", 0)) if latest.get("macd_dif") is not None else None,
            "macd_dea": float(latest.get("macd_dea", 0)) if latest.get("macd_dea") is not None else None,
            "macd": float(latest.get("macd", 0)) if latest.get("macd") is not None else None,
            "kdj_k": float(latest.get("kdj_k", 0)) if latest.get("kdj_k") is not None else None,
            "kdj_d": float(latest.get("kdj_d", 0)) if latest.get("kdj_d") is not None else None,
            "kdj_j": float(latest.get("kdj_j", 0)) if latest.get("kdj_j") is not None else None,
            "rsi_6": float(latest.get("rsi_6", 0)) if latest.get("rsi_6") is not None else None,
            "rsi_12": float(latest.get("rsi_12", 0)) if latest.get("rsi_12") is not None else None,
            "rsi_24": float(latest.get("rsi_24", 0)) if latest.get("rsi_24") is not None else None,
            "boll_upper": float(latest.get("boll_upper", 0)) if latest.get("boll_upper") is not None else None,
            "boll_mid": float(latest.get("boll_mid", 0)) if latest.get("boll_mid") is not None else None,
            "boll_lower": float(latest.get("boll_lower", 0)) if latest.get("boll_lower") is not None else None,
            "cci": float(latest.get("cci", 0)) if latest.get("cci") is not None else None,
        }

        # MACD 金叉/死叉判断
        if prev and result["macd_dif"] is not None and result["macd_dea"] is not None:
            prev_dif = float(prev.get("macd_dif", 0)) if prev.get("macd_dif") is not None else None
            prev_dea = float(prev.get("macd_dea", 0)) if prev.get("macd_dea") is not None else None
            if prev_dif is not None and prev_dea is not None:
                if prev_dif <= prev_dea and result["macd_dif"] > result["macd_dea"]:
                    result["macd_signal"] = "金叉"
                elif prev_dif >= prev_dea and result["macd_dif"] < result["macd_dea"]:
                    result["macd_signal"] = "死叉"
                elif result["macd_dif"] > result["macd_dea"]:
                    result["macd_signal"] = "多头"
                else:
                    result["macd_signal"] = "空头"

        # 最近N天数据（用于均线和趋势）
        result["history"] = df.head(min(days, len(df))).to_dict("records")

        return result

    except Exception as e:
        logger.error(f"[{ts_code}] Tushare stk_factor 异常: {e}")
        return None


def fetch_daily_basic(ts_code: str) -> Optional[dict]:
    """通过 Tushare daily_basic 获取基本面指标"""
    pro = _get_ts_pro()
    if not pro:
        return None
    try:
        end_date = datetime.now().strftime("%Y%m%d")
        start_date = (datetime.now() - timedelta(days=14)).strftime("%Y%m%d")
        df = pro.daily_basic(
            ts_code=ts_code,
            start_date=start_date,
            end_date=end_date,
            fields="ts_code,trade_date,close,turnover_rate,volume_ratio,pe,pe_ttm,pb,ps,total_mv,circ_mv"
        )
        if df is None or df.empty:
            return None
        latest = df.iloc[0].to_dict()
        return {
            "turnover_rate": float(latest.get("turnover_rate", 0)) if latest.get("turnover_rate") is not None else None,
            "volume_ratio": float(latest.get("volume_ratio", 0)) if latest.get("volume_ratio") is not None else None,
            "pe": float(latest.get("pe", 0)) if latest.get("pe") is not None else None,
            "pe_ttm": float(latest.get("pe_ttm", 0)) if latest.get("pe_ttm") is not None else None,
            "pb": float(latest.get("pb", 0)) if latest.get("pb") is not None else None,
            "total_mv": float(latest.get("total_mv", 0)) if latest.get("total_mv") is not None else None,
            "circ_mv": float(latest.get("circ_mv", 0)) if latest.get("circ_mv") is not None else None,
        }
    except Exception as e:
        logger.error(f"[{ts_code}] Tushare daily_basic 异常: {e}")
        return None


def fetch_news_tushare(ts_code: str, name: str, hours: int = 24) -> list:
    """
    通过 Tushare news 接口获取新闻（需要单独权限）
    如无权限则返回空列表，由 NeoData 降级补充
    """
    pro = _get_ts_pro()
    if not pro:
        return []
    try:
        end_dt = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        start_dt = (datetime.now() - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")
        df = pro.news(src='sina', start_date=start_dt, end_date=end_dt)
        if df is None or df.empty:
            return []
        # 过滤包含股票名称的新闻
        mask = df['content'].str.contains(name, na=False) | df['title'].str.contains(name, na=False)
        filtered = df[mask].head(10)
        return [{
            "title": str(row.get("title", "")),
            "content": str(row.get("content", ""))[:200],
            "datetime": str(row.get("datetime", "")),
            "channels": str(row.get("channels", "")),
        } for _, row in filtered.iterrows()]
    except Exception as e:
        logger.debug(f"Tushare news 接口不可用(可能无权限): {e}")
        return []


# ========== NeoData 接口（新闻降级方案） ==========

def _format_news_datetime(dt_val) -> str:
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


def fetch_news_neodata(name: str, code: str) -> list:
    """通过 NeoData 获取新闻资讯"""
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
                        "channels": doc.get("source", ""),
                    })
            return news_list[:10]
    except Exception as e:
        logger.debug(f"NeoData 新闻获取异常: {e}")
    return []


# ========== 均线计算 ==========

def calc_moving_averages(history: list) -> dict:
    """从历史日线数据计算均线状态"""
    if not history or len(history) < 5:
        return {"status": "数据不足", "ma5": None, "ma10": None, "ma20": None, "ma60": None}

    closes = [float(h.get("close", 0)) for h in reversed(history)]  # 从旧到新

    def ma(data, period):
        if len(data) < period:
            return None
        return round(sum(data[-period:]) / period, 3)

    ma5 = ma(closes, 5)
    ma10 = ma(closes, 10)
    ma20 = ma(closes, 20)
    ma60 = ma(closes, 60)

    # 判断均线排列
    if ma5 and ma10 and ma20:
        if ma5 > ma10 > ma20:
            status = "多头排列"
        elif ma5 < ma10 < ma20:
            status = "空头排列"
        else:
            status = "交叉整理"
    else:
        status = "数据不足"

    return {"status": status, "ma5": ma5, "ma10": ma10, "ma20": ma20, "ma60": ma60}


# ========== 主采集函数 ==========

def fetch_stock_data(code: str, name: str) -> dict:
    """为单只股票采集全维度数据"""
    sina_symbol = get_sina_symbol(code)
    result = {
        "code": code,
        "name": name,
        "realtime": None,
        "tech_factors": None,
        "daily_basic": None,
        "minute_analysis": None,
        "news": [],
        "ma_status": None,
        "errors": []
    }

    # 1. 新浪实时行情
    try:
        logger.info(f"[{name}] 获取实时行情...")
        realtime_data = fetch_realtime_sina([code])
        result["realtime"] = realtime_data.get(sina_symbol)
        if not result["realtime"]:
            result["errors"].append("实时行情获取失败")
    except Exception as e:
        result["errors"].append(f"实时行情异常: {e}")

    # 2. Tushare 技术因子
    try:
        logger.info(f"[{name}] 获取技术因子...")
        result["tech_factors"] = fetch_tech_factors(code, days=30)
        if result["tech_factors"]:
            # 计算均线
            result["ma_status"] = calc_moving_averages(result["tech_factors"].get("history", []))
        else:
            result["errors"].append("技术因子获取失败(Tushare不可用或无权限)")
    except Exception as e:
        result["errors"].append(f"技术因子异常: {e}")

    # 3. Tushare 每日指标
    try:
        logger.info(f"[{name}] 获取每日指标...")
        result["daily_basic"] = fetch_daily_basic(code)
    except Exception as e:
        result["errors"].append(f"每日指标异常: {e}")

    # 4. 分时量能
    try:
        logger.info(f"[{name}] 获取分时量能...")
        minute_data = fetch_minute_sina(sina_symbol)
        if minute_data:
            result["minute_analysis"] = analyze_minute_volume(minute_data)
        else:
            result["errors"].append("分时量能获取失败(可能非交易时段)")
    except Exception as e:
        result["errors"].append(f"分时量能异常: {e}")

    # 5. 新闻资讯（先 Tushare，失败则 NeoData 降级）
    try:
        logger.info(f"[{name}] 获取新闻资讯...")
        news = fetch_news_tushare(code, name, hours=48)
        if not news:
            logger.info(f"[{name}] Tushare news 无数据，尝试 NeoData...")
            news = fetch_news_neodata(name, code)
        result["news"] = news
        if not news:
            result["errors"].append("新闻资讯获取失败")
    except Exception as e:
        result["errors"].append(f"新闻资讯异常: {e}")

    return result


def fetch_market_indices() -> dict:
    """获取市场主要指数行情"""
    indices = {}
    try:
        # 上证指数、深证成指、沪深300
        codes = ["sh000001", "sz399001", "sh000300"]
        url = f"https://hq.sinajs.cn/list={','.join(codes)}"
        req = urllib.request.Request(url, headers={
            "Referer": "https://finance.sina.com.cn",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0",
        })
        resp = urllib.request.urlopen(req, timeout=10)
        text = resp.read().decode("gbk")
        name_map = {"sh000001": "上证指数", "sz399001": "深证成指", "sh000300": "沪深300"}
        for line in text.strip().split("\n"):
            match = re.match(r'var hq_str_(\w+)="([^"]*)"', line.strip())
            if not match:
                continue
            symbol = match.group(1)
            data_str = match.group(2)
            if not data_str:
                continue
            fields = data_str.split(",")
            if len(fields) < 10:
                continue
            try:
                pre_close = float(fields[2]) if fields[2] else None
                price = float(fields[3]) if fields[3] else None
                change_pct = round((price - pre_close) / pre_close * 100, 2) if pre_close and price else 0
                indices[name_map.get(symbol, symbol)] = {
                    "price": price,
                    "change_pct": change_pct,
                }
            except (ValueError, IndexError):
                continue
    except Exception as e:
        logger.error(f"市场指数获取失败: {e}")
    return indices


def fetch_all_portfolio(portfolio_path: str) -> dict:
    """读取持仓文件，批量采集所有持仓股数据"""
    with open(portfolio_path, "r", encoding="utf-8") as f:
        portfolio = json.load(f)

    stocks = portfolio.get("stocks", [])
    logger.info(f"开始采集 {len(stocks)} 只持仓股数据...")

    all_data = {
        "portfolio_name": portfolio.get("portfolio_name", "我的持仓"),
        "fetch_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "market_indices": {},
        "stocks": []
    }

    # 获取市场指数
    logger.info("获取市场主要指数...")
    all_data["market_indices"] = fetch_market_indices()

    # 逐股采集
    for i, stock in enumerate(stocks):
        logger.info(f"[{i+1}/{len(stocks)}] 采集 {stock['name']}({stock['code']})...")
        stock_data = fetch_stock_data(code=stock["code"], name=stock["name"])
        stock_data["quantity"] = stock.get("quantity", 0)
        stock_data["cost"] = stock.get("cost", 0.0)
        all_data["stocks"].append(stock_data)

    logger.info("所有数据采集完成")
    return all_data

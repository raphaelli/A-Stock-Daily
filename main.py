#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
main.py — 主入口脚本（v2 重构版）
用法：
  python main.py             # 运行完整分析，生成今日报告
  python main.py --preview   # 生成报告后自动在浏览器打开
  python main.py --mock      # 使用模拟数据（不请求真实数据，用于测试）
"""

import argparse
import logging
import json
import sys
import random
import webbrowser
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent))

from analyzer import analyze_portfolio
from report_builder import build_report

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S"
)
logger = logging.getLogger(__name__)

PORTFOLIO_FILE = Path(__file__).parent / "portfolio.json"


def load_portfolio():
    if not PORTFOLIO_FILE.exists():
        logger.error(f"持仓文件不存在: {PORTFOLIO_FILE}")
        sys.exit(1)
    with open(PORTFOLIO_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def mock_data(portfolio: dict) -> dict:
    """生成模拟数据（用于测试报告格式）"""
    stocks_data = []
    for s in portfolio.get("stocks", []):
        mock_price = s["cost"] * (1 + random.uniform(-0.08, 0.05))
        pct = (mock_price - s["cost"]) / s["cost"] * 100
        sina = "sh" if s["code"].endswith(".SH") else "sz"
        stocks_data.append({
            "code": s["code"],
            "name": s["name"],
            "quantity": s["quantity"],
            "cost": s["cost"],
            "realtime": {
                "code": s["code"].split(".")[0],
                "name": s["name"],
                "price": round(mock_price, 3),
                "pre_close": round(s["cost"] * 0.98, 3),
                "open": round(mock_price * 0.99, 3),
                "high": round(mock_price * 1.02, 3),
                "low": round(mock_price * 0.97, 3),
                "volume": random.randint(50000, 500000),
                "amount": round(mock_price * random.randint(50000, 500000) * 100, 0),
                "change_amt": round(mock_price - s["cost"] * 0.98, 3),
                "change_pct": round(pct, 2),
            },
            "tech_factors": {
                "trade_date": datetime.now().strftime("%Y%m%d"),
                "close": round(mock_price, 3),
                "pct_change": round(pct, 2),
                "vol": random.randint(50000, 500000),
                "macd_dif": round(random.uniform(-0.5, 0.5), 4),
                "macd_dea": round(random.uniform(-0.5, 0.5), 4),
                "macd": round(random.uniform(-0.3, 0.3), 4),
                "macd_signal": random.choice(["金叉", "死叉", "多头", "空头"]),
                "kdj_k": round(random.uniform(20, 80), 1),
                "kdj_d": round(random.uniform(20, 80), 1),
                "kdj_j": round(random.uniform(0, 100), 1),
                "rsi_6": round(random.uniform(30, 70), 1),
                "rsi_12": round(random.uniform(30, 70), 1),
                "rsi_24": round(random.uniform(30, 70), 1),
                "boll_upper": round(mock_price * 1.05, 2),
                "boll_mid": round(mock_price, 2),
                "boll_lower": round(mock_price * 0.95, 2),
                "cci": round(random.uniform(-100, 100), 1),
                "history": [],
            },
            "ma_status": {
                "status": random.choice(["多头排列", "空头排列", "交叉整理"]),
                "ma5": round(mock_price * random.uniform(0.98, 1.02), 3),
                "ma10": round(mock_price * random.uniform(0.97, 1.03), 3),
                "ma20": round(mock_price * random.uniform(0.95, 1.05), 3),
                "ma60": None,
            },
            "daily_basic": {
                "turnover_rate": round(random.uniform(0.5, 5), 2),
                "volume_ratio": round(random.uniform(0.5, 2), 2),
                "pe_ttm": round(random.uniform(10, 60), 1),
                "pb": round(random.uniform(1, 8), 2),
                "total_mv": round(random.uniform(500000, 5000000), 0),
                "circ_mv": round(random.uniform(300000, 3000000), 0),
            },
            "minute_analysis": {
                "total_volume": random.randint(50000, 500000),
                "total_amount": round(mock_price * random.randint(50000, 500000) * 100, 0),
                "distribution": {
                    "open_30min": {"volume": 0, "percent": round(random.uniform(15, 40), 1)},
                    "mid_am": {"volume": 0, "percent": round(random.uniform(25, 40), 1)},
                    "mid_pm": {"volume": 0, "percent": round(random.uniform(10, 25), 1)},
                    "close_30min": {"volume": 0, "percent": round(random.uniform(8, 20), 1)},
                },
                "top_volumes": [],
                "signals": random.choice([["早盘主力抢筹明显"], ["尾盘有一定放量"], []]),
            },
            "news": [
                {"title": f"{s['name']}：近期经营动态", "content": "公司经营正常，暂无重大事项披露。", "datetime": datetime.now().strftime("%Y-%m-%d"), "channels": "模拟数据", "sentiment": "neutral"}
            ],
            "errors": ["⚠️ 使用模拟数据，非真实行情"]
        })
    return {
        "portfolio_name": portfolio.get("portfolio_name", ""),
        "fetch_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "market_indices": {
            "上证指数": {"price": 3100 + random.uniform(-50, 50), "change_pct": round(random.uniform(-1, 1), 2)},
            "深证成指": {"price": 9500 + random.uniform(-100, 100), "change_pct": round(random.uniform(-1, 1), 2)},
            "沪深300": {"price": 3600 + random.uniform(-60, 60), "change_pct": round(random.uniform(-1, 1), 2)},
        },
        "stocks": stocks_data
    }


def run(use_mock: bool = False, preview: bool = False):
    logger.info("=" * 50)
    logger.info("A股持仓分析系统 v2 启动")
    logger.info(f"当前时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info("=" * 50)

    portfolio = load_portfolio()
    stocks = portfolio.get("stocks", [])
    if not stocks:
        logger.warning("持仓为空！请先编辑 portfolio.json")
        sys.exit(0)
    logger.info(f"持仓股数：{len(stocks)} 只")

    if use_mock:
        logger.info("使用模拟数据模式...")
        raw_data = mock_data(portfolio)
    else:
        logger.info("开始采集实时数据（新浪+Tushare+NeoData）...")
        try:
            from data_fetcher import fetch_all_portfolio
            raw_data = fetch_all_portfolio(str(PORTFOLIO_FILE))
        except Exception as e:
            logger.error(f"数据采集失败: {e}")
            logger.info("提示：可使用 --mock 参数测试报告格式")
            import traceback
            traceback.print_exc()
            sys.exit(1)

    logger.info("进行多维度分析...")
    analysis = analyze_portfolio(raw_data)

    logger.info("生成 HTML 报告...")
    report_path = build_report(analysis)
    logger.info(f"报告已生成: {report_path}")

    # 打印摘要
    logger.info("\n操作建议汇总：")
    for stock in analysis.get("stocks", []):
        advice = stock.get("advice", {})
        logger.info(f"  {stock['name']:8s} ({stock['code']})  评分:{stock.get('total_score',0):5.1f}  建议:{advice.get('icon','')} {advice.get('label','')}")

    if preview:
        logger.info("正在浏览器中打开报告...")
        webbrowser.open(f"file:///{report_path.replace(chr(92), '/')}")

    logger.info("\n分析完成！")
    return report_path


def main():
    parser = argparse.ArgumentParser(description="A股持仓每日分析报告生成器 v2")
    parser.add_argument("--mock", action="store_true", help="使用模拟数据")
    parser.add_argument("--preview", action="store_true", help="生成后在浏览器中打开")
    args = parser.parse_args()
    run(use_mock=args.mock, preview=args.preview)


if __name__ == "__main__":
    main()

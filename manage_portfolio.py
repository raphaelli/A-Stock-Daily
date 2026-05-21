#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
持仓管理 CLI 脚本
用法：
  python manage_portfolio.py list                          # 查看持仓
  python manage_portfolio.py add 600519.SH 贵州茅台 100 1680.00   # 添加持仓
  python manage_portfolio.py remove 600519.SH              # 删除持仓
  python manage_portfolio.py update 600519.SH --quantity 200 --cost 1720.00  # 更新持仓
"""

import json
import sys
import argparse
from pathlib import Path
from datetime import datetime

PORTFOLIO_FILE = Path(__file__).parent / "portfolio.json"


def load_portfolio():
    with open(PORTFOLIO_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_portfolio(data):
    data["updated_at"] = datetime.now().strftime("%Y-%m-%d")
    with open(PORTFOLIO_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def cmd_list(args):
    portfolio = load_portfolio()
    stocks = portfolio.get("stocks", [])
    if not stocks:
        print("当前持仓为空。使用 add 命令添加持仓。")
        return
    print(f"\n{'='*60}")
    print(f"  持仓组合：{portfolio['portfolio_name']}")
    print(f"  更新时间：{portfolio.get('updated_at', '-')}")
    print(f"{'='*60}")
    print(f"{'代码':<14} {'名称':<10} {'数量':>8} {'成本价':>10} {'市场':<10}")
    print(f"{'-'*60}")
    for s in stocks:
        print(f"{s['code']:<14} {s['name']:<10} {s['quantity']:>8} {s['cost']:>10.3f} {s.get('market',''):<10}")
    print(f"{'='*60}")
    print(f"  共 {len(stocks)} 只持仓\n")


def cmd_add(args):
    portfolio = load_portfolio()
    stocks = portfolio.get("stocks", [])
    # 检查是否已存在
    for s in stocks:
        if s["code"] == args.code:
            print(f"错误：{args.code} 已存在于持仓中，如需修改请使用 update 命令")
            sys.exit(1)
    # 推断市场
    market = "上海A股" if args.code.endswith(".SH") else "深圳A股"
    stocks.append({
        "code": args.code,
        "name": args.name,
        "quantity": int(args.quantity),
        "cost": float(args.cost),
        "market": market
    })
    portfolio["stocks"] = stocks
    save_portfolio(portfolio)
    print(f"✅ 已添加持仓：{args.name}({args.code})，数量 {args.quantity}，成本 {args.cost}")


def cmd_remove(args):
    portfolio = load_portfolio()
    stocks = portfolio.get("stocks", [])
    before = len(stocks)
    stocks = [s for s in stocks if s["code"] != args.code]
    if len(stocks) == before:
        print(f"错误：未找到代码 {args.code}")
        sys.exit(1)
    portfolio["stocks"] = stocks
    save_portfolio(portfolio)
    print(f"✅ 已删除持仓：{args.code}")


def cmd_update(args):
    portfolio = load_portfolio()
    stocks = portfolio.get("stocks", [])
    found = False
    for s in stocks:
        if s["code"] == args.code:
            if args.quantity is not None:
                s["quantity"] = int(args.quantity)
            if args.cost is not None:
                s["cost"] = float(args.cost)
            if args.name is not None:
                s["name"] = args.name
            found = True
            print(f"✅ 已更新持仓：{s['name']}({s['code']})")
            break
    if not found:
        print(f"错误：未找到代码 {args.code}")
        sys.exit(1)
    portfolio["stocks"] = stocks
    save_portfolio(portfolio)


def main():
    parser = argparse.ArgumentParser(description="A股持仓管理工具")
    subparsers = parser.add_subparsers(dest="command")

    # list
    subparsers.add_parser("list", help="查看当前持仓")

    # add
    add_parser = subparsers.add_parser("add", help="添加持仓")
    add_parser.add_argument("code", help="股票代码，如 600519.SH")
    add_parser.add_argument("name", help="股票名称")
    add_parser.add_argument("quantity", help="持仓数量")
    add_parser.add_argument("cost", help="成本价")

    # remove
    rm_parser = subparsers.add_parser("remove", help="删除持仓")
    rm_parser.add_argument("code", help="股票代码")

    # update
    upd_parser = subparsers.add_parser("update", help="更新持仓")
    upd_parser.add_argument("code", help="股票代码")
    upd_parser.add_argument("--quantity", help="新数量", default=None)
    upd_parser.add_argument("--cost", help="新成本价", default=None)
    upd_parser.add_argument("--name", help="新名称", default=None)

    args = parser.parse_args()

    if args.command == "list":
        cmd_list(args)
    elif args.command == "add":
        cmd_add(args)
    elif args.command == "remove":
        cmd_remove(args)
    elif args.command == "update":
        cmd_update(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()

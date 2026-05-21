#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
scheduler.py — Windows 定时任务管理
用法：
  python scheduler.py install    # 安装定时任务（工作日 07:30 自动运行）
  python scheduler.py uninstall  # 卸载定时任务
  python scheduler.py status     # 查看任务状态
"""

import subprocess
import sys
import argparse
from pathlib import Path

TASK_NAME = "StockTrackerDailyReport"
PYTHON_EXE = r"C:\Users\Administrator\.workbuddy\binaries\python\versions\3.13.12\python.exe"
MAIN_SCRIPT = str(Path(__file__).parent / "main.py")
# 定时规则：工作日（一到五）07:30
SCHEDULE_TIME = "07:30"
SCHEDULE_DAYS = "MON,TUE,WED,THU,FRI"


def install_task():
    """注册 Windows 定时任务"""
    cmd = [
        "schtasks", "/Create",
        "/TN", TASK_NAME,
        "/TR", f'"{PYTHON_EXE}" "{MAIN_SCRIPT}" --preview',
        "/SC", "WEEKLY",
        "/D", SCHEDULE_DAYS,
        "/ST", SCHEDULE_TIME,
        "/F",            # 强制覆盖已有同名任务
        "/RL", "HIGHEST" # 最高权限运行
    ]
    print(f"正在注册定时任务: {TASK_NAME}")
    print(f"  执行时间: 工作日 {SCHEDULE_TIME}")
    print(f"  Python: {PYTHON_EXE}")
    print(f"  脚本: {MAIN_SCRIPT}")

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode == 0:
        print(f"\n✅ 定时任务安装成功！")
        print(f"   每个工作日 {SCHEDULE_TIME} 将自动生成持仓分析报告。")
        print(f"\n💡 提示：")
        print(f"   - 确保电脑在该时间处于开机状态")
        print(f"   - 任务管理器中可以查看 '{TASK_NAME}'")
        print(f"   - 运行 'python scheduler.py status' 查看任务状态")
    else:
        print(f"\n❌ 安装失败: {result.stderr}")
        print("   请尝试以管理员身份运行此脚本")
        sys.exit(1)


def uninstall_task():
    """卸载 Windows 定时任务"""
    cmd = ["schtasks", "/Delete", "/TN", TASK_NAME, "/F"]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode == 0:
        print(f"✅ 定时任务 '{TASK_NAME}' 已成功卸载")
    else:
        if "无法找到" in result.stderr or "cannot find" in result.stderr.lower():
            print(f"ℹ️  任务 '{TASK_NAME}' 不存在，无需卸载")
        else:
            print(f"❌ 卸载失败: {result.stderr}")
            sys.exit(1)


def check_status():
    """查询任务状态"""
    cmd = ["schtasks", "/Query", "/TN", TASK_NAME, "/FO", "LIST"]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="gbk", errors="replace")
    if result.returncode == 0:
        print(f"📋 任务 '{TASK_NAME}' 状态：\n")
        print(result.stdout)
    else:
        print(f"ℹ️  未找到任务 '{TASK_NAME}'，可运行 'python scheduler.py install' 安装。")


def main():
    parser = argparse.ArgumentParser(description="Windows 定时任务管理")
    parser.add_argument("action", choices=["install", "uninstall", "status"], help="操作类型")
    args = parser.parse_args()

    if args.action == "install":
        install_task()
    elif args.action == "uninstall":
        uninstall_task()
    elif args.action == "status":
        check_status()


if __name__ == "__main__":
    main()

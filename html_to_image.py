#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
将早报HTML报告转换为PNG图片
"""
import sys
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

def html_to_png(html_path, png_path, width=1400, scale=2):
    """将HTML文件转换为高清PNG图片"""
    html_path = str(Path(html_path).resolve())
    png_path = str(Path(png_path).resolve())
    
    if not os.path.exists(html_path):
        print(f"[ERROR] HTML文件不存在: {html_path}")
        return False
    
    file_url = f"file:///{html_path.replace(os.sep, '/')}"
    
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=['--no-sandbox'])
        page = browser.new_page(viewport={'width': width, 'height': 900})
        page.goto(file_url, wait_until='networkidle', timeout=30000)
        
        # 等待页面完全渲染
        page.wait_for_timeout(2000)
        
        # 获取页面实际高度
        height = page.evaluate("document.documentElement.scrollHeight")
        page.set_viewport_size({'width': width, 'height': height})
        
        # 截图
        page.screenshot(
            path=png_path,
            full_page=True,
            type='png'
        )
        browser.close()
    
    size_kb = os.path.getsize(png_path) // 1024
    print(f"[OK] 图片已生成: {png_path} ({size_kb} KB)")
    return True

if __name__ == "__main__":
    reports_dir = Path(__file__).parent / "reports"
    
    # 找到最新的早报HTML文件
    html_files = sorted(reports_dir.glob("*早报*.html"), reverse=True)
    if not html_files:
        print("[ERROR] 未找到早报HTML文件")
        sys.exit(1)
    
    html_file = html_files[0]
    png_file = html_file.with_suffix(".png")
    
    print(f"源文件: {html_file}")
    print(f"目标文件: {png_file}")
    print("正在生成图片...")
    
    success = html_to_png(html_file, png_file)
    sys.exit(0 if success else 1)

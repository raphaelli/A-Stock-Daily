#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
A-Stock-Daily Web 管理后台
Flask 单文件应用 — 仪表盘 / 持仓管理 / 报告配置 / 预览 / 手动生成
启动: python web_app.py
访问: http://localhost:5000
"""

import json
import sys
import os
import subprocess
import time
from pathlib import Path
from datetime import datetime

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from flask import Flask, request, jsonify, send_from_directory, render_template_string

# ─── 配置 ──────────────────────────────────
BASE_DIR = Path(__file__).parent
PORTFOLIO_FILE = BASE_DIR / "portfolio.json"
CONFIG_FILE = BASE_DIR / "report_config.json"
REPORTS_DIR = BASE_DIR / "reports"
PYTHON = r"C:\Users\Administrator\.workbuddy\binaries\python\envs\default\Scripts\python.exe"
GENERATE_SCRIPT = BASE_DIR / "generate_report.py"

app = Flask(__name__)


# ─── 辅助函数 ──────────────────────────────

def load_portfolio():
    try:
        with open(PORTFOLIO_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"portfolio_name": "A-Stock-Daily", "stocks": [], "updated_at": "-"}


def save_portfolio(data):
    data["updated_at"] = datetime.now().strftime("%Y-%m-%d")
    with open(PORTFOLIO_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_config():
    default = {
        "modules": {k: True for k in [
            "valuation","concept","fund_flow","margin","holders","dividends",
            "lockup","dragon_tiger","f10_basic","block_trade","announcements",
            "cls_telegraph","hot_stocks","industry_ranking",
            "tech_indicators","kline_patterns","news_sentiment","fund_minute","mootdx_finance"
        ]},
        "parameters": {"news_count": 10, "telegraph_count": 30, "flow_days": 20}
    }
    try:
        if CONFIG_FILE.exists():
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            for k, v in default["modules"].items():
                cfg.setdefault("modules", {}).setdefault(k, v)
            return cfg
    except Exception:
        pass
    return default


def save_config(cfg):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def get_latest_report():
    """获取最新的报告文件"""
    reports = sorted(REPORTS_DIR.glob("*.html"), key=lambda p: p.stat().st_mtime, reverse=True)
    if reports:
        return reports[0]
    return None


def get_all_reports():
    """获取所有报告列表"""
    return sorted(REPORTS_DIR.glob("*.html"), key=lambda p: p.stat().st_mtime, reverse=True)


# ─── 路由 ──────────────────────────────────

@app.route("/")
def index():
    portfolio = load_portfolio()
    stocks = portfolio.get("stocks", [])
    total_cost = sum(s["cost"] * s["quantity"] for s in stocks if s.get("cost") and s.get("quantity"))
    latest = get_latest_report()
    latest_name = latest.name if latest else "无"
    latest_time = datetime.fromtimestamp(latest.stat().st_mtime).strftime("%Y-%m-%d %H:%M") if latest else "-"

    return _render_dashboard(stocks, total_cost, latest_name, latest_time)


@app.route("/portfolio")
def portfolio_page():
    portfolio = load_portfolio()
    return _render_portfolio(portfolio)


@app.route("/config")
def config_page():
    cfg = load_config()
    return _render_config(cfg)


@app.route("/preview")
def preview():
    latest = get_latest_report()
    if not latest:
        return "<h3 style='text-align:center;padding:40px;color:#888'>暂无报告，请先生成</h3>"
    return send_from_directory(str(REPORTS_DIR), latest.name)


@app.route("/reports/<path:filename>")
def serve_report(filename):
    return send_from_directory(str(REPORTS_DIR), filename)


# ─── API ───────────────────────────────────

@app.route("/api/portfolio/list")
def api_portfolio_list():
    return jsonify(load_portfolio())


@app.route("/api/portfolio/add", methods=["POST"])
def api_portfolio_add():
    data = request.json
    portfolio = load_portfolio()
    stocks = portfolio.get("stocks", [])
    code = data.get("code", "").strip()
    if any(s["code"] == code for s in stocks):
        return jsonify({"ok": False, "error": f"{code} 已存在"}), 400
    market = "上海A股" if code.endswith(".SH") else ("深圳A股" if code.endswith(".SZ") else "北京A股")
    stocks.append({
        "code": code,
        "name": data.get("name", "").strip(),
        "quantity": int(data.get("quantity", 0)),
        "cost": float(data.get("cost", 0)),
        "market": market
    })
    portfolio["stocks"] = stocks
    save_portfolio(portfolio)
    return jsonify({"ok": True, "count": len(stocks)})


@app.route("/api/portfolio/remove", methods=["POST"])
def api_portfolio_remove():
    data = request.json
    code = data.get("code", "")
    portfolio = load_portfolio()
    stocks = [s for s in portfolio.get("stocks", []) if s["code"] != code]
    if len(stocks) == len(portfolio.get("stocks", [])):
        return jsonify({"ok": False, "error": f"未找到 {code}"}), 404
    portfolio["stocks"] = stocks
    save_portfolio(portfolio)
    return jsonify({"ok": True, "count": len(stocks)})


@app.route("/api/portfolio/update", methods=["POST"])
def api_portfolio_update():
    data = request.json
    code = data.get("code", "")
    portfolio = load_portfolio()
    for s in portfolio.get("stocks", []):
        if s["code"] == code:
            if "quantity" in data and data["quantity"] is not None:
                s["quantity"] = int(data["quantity"])
            if "cost" in data and data["cost"] is not None:
                s["cost"] = float(data["cost"])
            if "name" in data and data["name"] is not None:
                s["name"] = data["name"]
            save_portfolio(portfolio)
            return jsonify({"ok": True})
    return jsonify({"ok": False, "error": f"未找到 {code}"}), 404


@app.route("/api/config/load")
def api_config_load():
    return jsonify(load_config())


@app.route("/api/config/save", methods=["POST"])
def api_config_save():
    cfg = request.json
    save_config(cfg)
    return jsonify({"ok": True})


@app.route("/api/report/generate", methods=["POST"])
def api_report_generate():
    try:
        result = subprocess.run(
            [PYTHON, str(GENERATE_SCRIPT)],
            capture_output=True, text=True, timeout=300,
            cwd=str(BASE_DIR), encoding="utf-8", errors="replace"
        )
        latest = get_latest_report()
        return jsonify({
            "ok": result.returncode == 0,
            "output": result.stdout[-2000:] if result.stdout else "",
            "error": result.stderr[-2000:] if result.stderr else "",
            "report": latest.name if latest else None
        })
    except subprocess.TimeoutExpired:
        return jsonify({"ok": False, "error": "生成超时（5分钟）"}), 500
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/api/reports/list")
def api_reports_list():
    reports = get_all_reports()
    return jsonify([{
        "name": r.name,
        "time": datetime.fromtimestamp(r.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
        "size": r.stat().st_size
    } for r in reports])


@app.route("/api/status")
def api_status():
    try:
        result = subprocess.run([PYTHON, "-c", "print('OK')"], capture_output=True, text=True, timeout=10)
        py_ok = result.returncode == 0
    except Exception:
        py_ok = False

    latest = get_latest_report()
    portfolio = load_portfolio()
    return jsonify({
        "python": "OK" if py_ok else "FAIL",
        "latest_report": latest.name if latest else None,
        "stocks": len(portfolio.get("stocks", [])),
        "time": datetime.now().strftime("%H:%M:%S")
    })


# ─── 模板渲染 ─────────────────────────────

BASE_CSS = """
:root {
  --bg: #0f172a; --bg2: #1e293b; --card: #1e293b; --border: #334155;
  --text: #e2e8f0; --text2: #94a3b8; --accent: #3b82f6; --green: #10b981;
  --red: #ef4444; --yellow: #f59e0b;
  --radius: 10px;
}
* { box-sizing:border-box; margin:0; padding:0; }
body { font-family:'Segoe UI','PingFang SC',sans-serif; background:var(--bg); color:var(--text); min-height:100vh; }
.nav { display:flex; gap:0; background:var(--bg2); border-bottom:1px solid var(--border); padding:0 24px; }
.nav a { color:var(--text2); text-decoration:none; padding:14px 20px; font-size:14px; border-bottom:2px solid transparent; transition:.2s; }
.nav a:hover, .nav a.active { color:var(--accent); border-bottom-color:var(--accent); }
.nav-title { padding:14px 24px 14px 0; font-weight:700; font-size:16px; color:var(--text); white-space:nowrap; }
.container { max-width:1200px; margin:0 auto; padding:24px; }
.card { background:var(--card); border:1px solid var(--border); border-radius:var(--radius); padding:20px; margin-bottom:16px; }
.card-header { font-size:15px; font-weight:600; margin-bottom:16px; padding-bottom:10px; border-bottom:1px solid var(--border); display:flex; align-items:center; gap:8px; }
.grid2 { display:grid; grid-template-columns:1fr 1fr; gap:16px; }
.grid3 { display:grid; grid-template-columns:repeat(3,1fr); gap:16px; }
.grid4 { display:grid; grid-template-columns:repeat(4,1fr); gap:16px; }
.stat { text-align:center; padding:16px; }
.stat-val { font-size:28px; font-weight:700; }
.stat-label { font-size:12px; color:var(--text2); margin-top:4px; }
.btn { display:inline-flex; align-items:center; gap:6px; padding:10px 20px; border-radius:8px; border:none; cursor:pointer; font-size:14px; font-weight:500; transition:.2s; text-decoration:none; }
.btn-primary { background:var(--accent); color:#fff; }
.btn-primary:hover { background:#2563eb; }
.btn-green { background:var(--green); color:#fff; }
.btn-green:hover { background:#059669; }
.btn-red { background:var(--red); color:#fff; }
.btn-red:hover { background:#dc2626; }
.btn-outline { background:transparent; border:1px solid var(--border); color:var(--text); }
.btn-outline:hover { border-color:var(--accent); color:var(--accent); }
.btn-sm { padding:6px 14px; font-size:12px; }
table { width:100%; border-collapse:collapse; }
th { text-align:left; padding:10px 12px; font-size:12px; color:var(--text2); border-bottom:2px solid var(--border); font-weight:600; }
td { padding:10px 12px; border-bottom:1px solid var(--border); font-size:13px; }
tr:hover td { background:rgba(59,130,246,0.05); }
input, select { background:var(--bg); border:1px solid var(--border); color:var(--text); padding:8px 12px; border-radius:6px; font-size:13px; width:100%; }
input:focus, select:focus { border-color:var(--accent); outline:none; }
.form-group { margin-bottom:14px; }
.form-group label { display:block; font-size:12px; color:var(--text2); margin-bottom:4px; }
.form-row { display:flex; gap:12px; }
.form-row > * { flex:1; }
.toggle-group { display:grid; grid-template-columns:repeat(auto-fill,minmax(200px,1fr)); gap:8px; }
.toggle-item { display:flex; align-items:center; gap:10px; padding:10px 14px; background:var(--bg); border:1px solid var(--border); border-radius:8px; cursor:pointer; transition:.2s; }
.toggle-item:hover { border-color:var(--accent); }
.toggle-item.active { border-color:var(--green); background:rgba(16,185,129,0.1); }
.toggle-dot { width:12px; height:12px; border-radius:50%; border:2px solid var(--border); flex-shrink:0; }
.toggle-item.active .toggle-dot { background:var(--green); border-color:var(--green); }
.log { background:var(--bg); border:1px solid var(--border); border-radius:8px; padding:16px; font-family:'Cascadia Code','Consolas',monospace; font-size:12px; max-height:300px; overflow-y:auto; white-space:pre-wrap; color:var(--text2); }
.badge { display:inline-block; padding:3px 10px; border-radius:12px; font-size:11px; font-weight:600; }
.badge-ok { background:rgba(16,185,129,0.15); color:var(--green); }
.badge-warn { background:rgba(245,158,11,0.15); color:var(--yellow); }
.badge-err { background:rgba(239,68,68,0.15); color:var(--red); }
.spinner { display:none; width:18px; height:18px; border:2px solid var(--border); border-top-color:var(--accent); border-radius:50%; animation:spin .6s linear infinite; }
@keyframes spin { to {transform:rotate(360deg);} }
.modal { display:none; position:fixed; top:0;left:0;width:100%;height:100%;background:rgba(0,0,0,0.6);z-index:100;align-items:center;justify-content:center; }
.modal.show { display:flex; }
.modal-content { background:var(--card); border:1px solid var(--border); border-radius:var(--radius); padding:24px; max-width:500px; width:90%; }
.msg { padding:12px 16px; border-radius:8px; margin-bottom:12px; font-size:13px; display:none; }
.msg-success { background:rgba(16,185,129,0.15); color:var(--green); border:1px solid var(--green); display:block; }
.msg-error { background:rgba(239,68,68,0.15); color:var(--red); border:1px solid var(--red); display:block; }
@media(max-width:768px) { .grid2,.grid3,.grid4 { grid-template-columns:1fr; } }
"""


def _base_layout(content, active=""):
    nav_items = [
        ("/", "仪表盘", active == "dashboard"),
        ("/portfolio", "持仓管理", active == "portfolio"),
        ("/config", "报告配置", active == "config"),
        ("/preview", "报告预览", active == "preview"),
    ]
    nav_html = ""
    for url, name, is_active in nav_items:
        cls = "active" if is_active else ""
        nav_html += f'<a href="{url}" class="{cls}">{name}</a>'

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>A-Stock-Daily 管理后台</title>
<style>{BASE_CSS}</style>
</head>
<body>
<div class="nav">
  <div class="nav-title">📊 A-Stock-Daily</div>
  {nav_html}
</div>
<div class="container">{content}</div>
</body></html>"""


def _render_dashboard(stocks, total_cost, latest_name, latest_time):
    content = f"""
<div class="card">
  <div class="card-header">📋 系统概况</div>
  <div class="grid4">
    <div class="stat"><div class="stat-val" style="color:var(--accent)">{len(stocks)}</div><div class="stat-label">持仓股票数</div></div>
    <div class="stat"><div class="stat-val" style="color:var(--yellow)">¥{total_cost:,.0f}</div><div class="stat-label">持仓总成本</div></div>
    <div class="stat"><div class="stat-val" style="color:var(--green)">{latest_name}</div><div class="stat-label">最新报告</div></div>
    <div class="stat"><div class="stat-val" style="font-size:16px">{latest_time}</div><div class="stat-label">报告时间</div></div>
  </div>
</div>

<div class="card">
  <div class="card-header">⚡ 快速操作</div>
  <div style="display:flex;gap:12px;flex-wrap:wrap">
    <button class="btn btn-green" onclick="generateReport()">
      <span class="spinner" id="gen-spinner"></span> 📊 生成综合报告
    </button>
    <a href="/preview" class="btn btn-outline">👁️ 预览最新报告</a>
    <a href="/config" class="btn btn-outline">⚙️ 报告配置</a>
    <a href="/portfolio" class="btn btn-outline">📝 持仓管理</a>
  </div>
</div>

<div class="card">
  <div class="card-header">💼 当前持仓</div>
  <table>
    <thead><tr><th>代码</th><th>名称</th><th>数量</th><th>成本价</th><th>市值</th></tr></thead>
    <tbody>
""" + "".join([
        f"<tr><td>{s['code']}</td><td>{s['name']}</td><td>{s['quantity']:,}</td><td>¥{s['cost']:.3f}</td><td>{s.get('market','')}</td></tr>"
        for s in stocks
    ]) + """
    </tbody>
  </table>
</div>

<div class="card">
  <div class="card-header">📜 历史报告</div>
  <div id="reports-list">加载中...</div>
</div>

<div class="card" id="output-card" style="display:none">
  <div class="card-header">📟 生成日志</div>
  <div class="log" id="gen-output"></div>
</div>

<script>
async function generateReport() {{
  var btn = event.target.closest('.btn');
  var spinner = document.getElementById('gen-spinner');
  var outputCard = document.getElementById('output-card');
  var output = document.getElementById('gen-output');
  btn.disabled = true;
  spinner.style.display = 'inline-block';
  outputCard.style.display = 'block';
  output.textContent = '正在生成报告...（可能需要1-3分钟）';

  try {{
    var r = await fetch('/api/report/generate', {{method:'POST'}});
    var d = await r.json();
    output.textContent = d.output || d.error || '(无输出)';
    if (d.ok) {{
      output.textContent += '\\n\\n✅ 报告生成成功: ' + (d.report || '');
    }} else {{
      output.textContent += '\\n\\n❌ 生成失败';
    }}
  }} catch(e) {{
    output.textContent = '错误: ' + e.message;
  }}
  btn.disabled = false;
  spinner.style.display = 'none';
}}

async function loadReports() {{
  try {{
    var r = await fetch('/api/reports/list');
    var reports = await r.json();
    var html = reports.length ? '<table><thead><tr><th>报告文件</th><th>时间</th><th>大小</th><th>操作</th></tr></thead><tbody>' : '';
    reports.forEach(function(rep) {{
      html += '<tr><td>' + rep.name + '</td><td>' + rep.time + '</td><td>' + (rep.size/1024).toFixed(0) + 'KB</td>';
      html += '<td><a href="/reports/' + rep.name + '" class="btn btn-outline btn-sm" target="_blank">查看</a></td></tr>';
    }});
    html += reports.length ? '</tbody></table>' : '<p style="color:var(--text2)">暂无报告</p>';
    document.getElementById('reports-list').innerHTML = html;
  }} catch(e) {{}}
}}
loadReports();

setInterval(async function() {{
  try {{ var r = await fetch('/api/status'); var d = await r.json(); }} catch(e) {{}}
}}, 30000);
</script>"""
    return _base_layout(content, "dashboard")


def _render_portfolio(portfolio):
    stocks = portfolio.get("stocks", [])
    rows = ""
    for s in stocks:
        rows += f"""<tr>
          <td>{s['code']}</td><td>{s['name']}</td><td>{s['quantity']:,}</td>
          <td>¥{s['cost']:.3f}</td><td>{s.get('market','')}</td>
          <td>
            <button class="btn btn-outline btn-sm" onclick="editStock('{s['code']}','{s['name']}',{s['quantity']},{s['cost']})">编辑</button>
            <button class="btn btn-red btn-sm" onclick="removeStock('{s['code']}')">删除</button>
          </td>
        </tr>"""

    content = f"""
<div id="msg"></div>

<div class="grid2">
  <div class="card">
    <div class="card-header">💼 当前持仓 ({len(stocks)}只)</div>
    <table><thead><tr><th>代码</th><th>名称</th><th>数量</th><th>成本</th><th>市场</th><th>操作</th></tr></thead>
    <tbody>{rows if rows else '<tr><td colspan="6" style="text-align:center;color:var(--text2)">暂无持仓</td></tr>'}</tbody></table>
  </div>

  <div class="card">
    <div class="card-header" id="form-title">➕ 添加持仓</div>
    <input type="hidden" id="edit-code">
    <div class="form-group"><label>股票代码</label><input id="stock-code" placeholder="如 600519.SH"></div>
    <div class="form-group"><label>股票名称</label><input id="stock-name" placeholder="如 贵州茅台"></div>
    <div class="form-row">
      <div class="form-group"><label>持仓数量</label><input id="stock-qty" type="number" placeholder="0"></div>
      <div class="form-group"><label>成本价</label><input id="stock-cost" type="number" step="0.001" placeholder="0.000"></div>
    </div>
    <div style="display:flex;gap:12px">
      <button class="btn btn-primary" onclick="saveStock()" id="save-btn">💾 添加</button>
      <button class="btn btn-outline" onclick="resetForm()" id="cancel-btn" style="display:none">取消编辑</button>
    </div>
  </div>
</div>

<script>
function showMsg(text, type) {{
  var m = document.getElementById('msg');
  m.textContent = text; m.className = 'msg msg-' + type;
  setTimeout(function(){{ m.className='msg'; }}, 3000);
}}

function resetForm() {{
  document.getElementById('edit-code').value = '';
  document.getElementById('stock-code').value = '';
  document.getElementById('stock-name').value = '';
  document.getElementById('stock-qty').value = '';
  document.getElementById('stock-cost').value = '';
  document.getElementById('form-title').textContent = '➕ 添加持仓';
  document.getElementById('save-btn').textContent = '💾 添加';
  document.getElementById('cancel-btn').style.display = 'none';
}}

function editStock(code, name, qty, cost) {{
  document.getElementById('edit-code').value = code;
  document.getElementById('stock-code').value = code;
  document.getElementById('stock-name').value = name;
  document.getElementById('stock-qty').value = qty;
  document.getElementById('stock-cost').value = cost;
  document.getElementById('form-title').textContent = '✏️ 编辑 ' + name;
  document.getElementById('save-btn').textContent = '💾 更新';
  document.getElementById('cancel-btn').style.display = 'inline-flex';
}}

async function saveStock() {{
  var code = document.getElementById('stock-code').value.trim();
  var name = document.getElementById('stock-name').value.trim();
  var qty = document.getElementById('stock-qty').value;
  var cost = document.getElementById('stock-cost').value;
  var editCode = document.getElementById('edit-code').value;

  if (!code || !name || !qty || !cost) {{ showMsg('请完整填写所有字段', 'error'); return; }}

  if (editCode) {{
    var r = await fetch('/api/portfolio/update', {{
      method:'POST', headers:{{'Content-Type':'application/json'}},
      body: JSON.stringify({{code:editCode, name:name, quantity:qty, cost:cost}})
    }});
  }} else {{
    var r = await fetch('/api/portfolio/add', {{
      method:'POST', headers:{{'Content-Type':'application/json'}},
      body: JSON.stringify({{code:code, name:name, quantity:qty, cost:cost}})
    }});
  }}
  var d = await r.json();
  if (d.ok) {{ showMsg(editCode ? '✅ 更新成功' : '✅ 添加成功', 'success'); resetForm(); setTimeout(function(){{ location.reload(); }}, 800); }}
  else {{ showMsg('❌ ' + (d.error || '操作失败'), 'error'); }}
}}

async function removeStock(code) {{
  if (!confirm('确认删除 ' + code + '？')) return;
  var r = await fetch('/api/portfolio/remove', {{
    method:'POST', headers:{{'Content-Type':'application/json'}},
    body: JSON.stringify({{code:code}})
  }});
  var d = await r.json();
  if (d.ok) {{ showMsg('✅ 删除成功', 'success'); setTimeout(function(){{ location.reload(); }}, 800); }}
  else {{ showMsg('❌ ' + d.error, 'error'); }}
}}
</script>"""
    return _base_layout(content, "portfolio")


def _render_config(cfg):
    modules = cfg.get("modules", {})
    params = cfg.get("parameters", {})

    toggle_html = ""
    module_labels = {
        "valuation": "📊 估值快照 (PE/PB/市值)",
        "concept": "🔍 概念板块归属",
        "fund_flow": "📈 120日资金流趋势",
        "fund_minute": "⏱️ 日内资金流",
        "margin": "💳 融资融券",
        "holders": "👥 股东户数/筹码集中度",
        "dividends": "🧧 分红送转历史",
        "lockup": "⚠️ 解禁预警(未来90天)",
        "dragon_tiger": "🐉 龙虎榜记录",
        "f10_basic": "📋 F10 基础信息(行业/股本)",
        "block_trade": "🤝 大宗交易",
        "announcements": "📣 巨潮公告",
        "cls_telegraph": "⚡ 财联社实时快讯",
        "hot_stocks": "🔥 同花顺热点强势股",
        "industry_ranking": "🏆 行业板块排名 TOP/BOT",
        "tech_indicators": "📊 技术指标(MACD/KDJ/BOLL)",
        "kline_patterns": "🕯️ K线形态识别",
        "news_sentiment": "📰 新闻情绪分析",
        "mootdx_finance": "📊 财务快照(EPS/ROE/营收)"
    }

    for key, label in module_labels.items():
        checked = modules.get(key, True)
        active = "active" if checked else ""
        toggle_html += f'<div class="toggle-item {active}" onclick="toggleModule(this, \'{key}\')"><div class="toggle-dot"></div><span>{label}</span></div>'

    content = f"""
<div id="msg"></div>

<div class="card">
  <div class="card-header">⚙️ 报告模块配置（勾选即启用）</div>
  <p style="color:var(--text2);margin-bottom:16px;font-size:13px">
    关闭不需要的模块可加快报告生成速度。修改后即时生效，无需重启。
  </p>
  <div class="toggle-group" id="module-toggles">
    {toggle_html}
  </div>
</div>

<div class="card">
  <div class="card-header">📐 参数设置</div>
  <div class="form-row">
    <div class="form-group"><label>新闻条数</label><input id="param-news" type="number" value="{params.get('news_count',10)}"></div>
    <div class="form-group"><label>快讯条数</label><input id="param-telegraph" type="number" value="{params.get('telegraph_count',30)}"></div>
    <div class="form-group"><label>资金流天数</label><input id="param-flow" type="number" value="{params.get('flow_days',20)}"></div>
  </div>
</div>

<div style="display:flex;gap:12px">
  <button class="btn btn-green" onclick="saveConfig()">💾 保存配置</button>
  <button class="btn btn-outline" onclick="resetConfig()">🔄 全部开启</button>
</div>

<script>
var modules = {{}};

function toggleModule(el, key) {{
  el.classList.toggle('active');
  modules[key] = el.classList.contains('active');
}}

function saveConfig() {{
  // 同步所有 toggle 状态
  document.querySelectorAll('.toggle-item').forEach(function(el) {{
    var key = el.getAttribute('onclick').match(/'([^']+)'/)[1];
    modules[key] = el.classList.contains('active');
  }});

  var cfg = {{
    modules: modules,
    parameters: {{
      news_count: parseInt(document.getElementById('param-news').value) || 10,
      telegraph_count: parseInt(document.getElementById('param-telegraph').value) || 30,
      flow_days: parseInt(document.getElementById('param-flow').value) || 20
    }}
  }};

  fetch('/api/config/save', {{
    method:'POST', headers:{{'Content-Type':'application/json'}},
    body: JSON.stringify(cfg)
  }}).then(function(r){{ return r.json(); }}).then(function(d){{
    var m = document.getElementById('msg');
    m.textContent = d.ok ? '✅ 配置已保存，下次生成报告时生效' : '❌ 保存失败';
    m.className = 'msg msg-' + (d.ok ? 'success' : 'error');
    setTimeout(function(){{ m.className='msg'; }}, 3000);
  }});
}}

function resetConfig() {{
  document.querySelectorAll('.toggle-item').forEach(function(el) {{
    el.classList.add('active');
  }});
}}

// 初始读取配置
fetch('/api/config/load').then(function(r){{ return r.json(); }}).then(function(cfg){{
  modules = cfg.modules || {{}};
  var tm = cfg.modules || {{}};
  document.querySelectorAll('.toggle-item').forEach(function(el) {{
    var key = el.getAttribute('onclick').match(/'([^']+)'/)[1];
    if (tm[key] === false) el.classList.remove('active');
    else el.classList.add('active');
    modules[key] = tm[key] !== false;
  }});
  document.getElementById('param-news').value = (cfg.parameters || {{}}).news_count || 10;
  document.getElementById('param-telegraph').value = (cfg.parameters || {{}}).telegraph_count || 30;
  document.getElementById('param-flow').value = (cfg.parameters || {{}}).flow_days || 20;
}});
</script>"""
    return _base_layout(content, "config")


# ─── 启动 ──────────────────────────────────

# ─── 启动 ──────────────────────────────────

def _check_port(port):
    """检查端口是否已被占用"""
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(('127.0.0.1', port)) == 0


if __name__ == "__main__":
    import signal

    log_file = BASE_DIR / "web_app.log"
    print(f"A-Stock-Daily Web 管理后台")
    print(f"访问: http://localhost:5000")
    print(f"工作目录: {BASE_DIR}")
    print(f"日志文件: {log_file}")

    # 端口冲突检测 & 自动释放
    if _check_port(5000):
        print("⚠️  端口 5000 已被占用，尝试释放...")
        import subprocess, time
        # 使用 PowerShell 获取占用端口的进程（编码安全）
        ps_cmd = (
            "Get-NetTCPConnection -LocalPort 5000 -State Listen "
            "| Select-Object -ExpandProperty OwningProcess"
        )
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True, text=True, timeout=10,
        )
        pids = [p.strip() for p in result.stdout.strip().splitlines() if p.strip().isdigit()]
        for pid in pids:
            print(f"  终止占用进程 PID={pid}...")
            subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 f"Stop-Process -Id {pid} -Force"],
                capture_output=True, timeout=10,
            )
        time.sleep(2)
        if _check_port(5000):
            print("❌ 端口 5000 仍被占用，请手动检查")
            sys.exit(1)
        print("✅ 端口已释放")

    # 信号处理——让 Ctrl+C / terminate 正常关闭
    def _graceful_shutdown(signum, frame):
        print("\n收到终止信号，Flask 正在关闭...")
        # 使用 Werkzeug 的 shutdown 机制
        from flask import request
        func = request.environ.get('werkzeug.server.shutdown')
        if func:
            func()
        sys.exit(0)

    signal.signal(signal.SIGINT, _graceful_shutdown)
    signal.signal(signal.SIGTERM, _graceful_shutdown)

    print("✅ 启动成功，按 Ctrl+C 退出")
    sys.stdout.flush()

    app.run(
        host="0.0.0.0",
        port=5000,
        debug=False,
        use_reloader=False,
        threaded=True,
    )

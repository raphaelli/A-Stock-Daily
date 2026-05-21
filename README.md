# A股持仓追踪 · 每日操作建议系统

## 快速使用

### 1. 查看当前持仓
```bash
python manage_portfolio.py list
```

### 2. 立即生成分析报告（使用真实数据）
```bash
python main.py --preview
```

### 3. 生成测试报告（使用模拟数据，无需网络）
```bash
python main.py --mock --preview
```

### 4. 安装每日定时任务（工作日 07:30 自动运行）
```bash
python scheduler.py install
```

---

## 持仓管理

```bash
# 添加持仓
python manage_portfolio.py add 600519.SH 贵州茅台 100 1680.00

# 更新持仓量
python manage_portfolio.py update 600519.SH --quantity 200

# 更新成本价
python manage_portfolio.py update 600519.SH --cost 1720.00

# 删除持仓
python manage_portfolio.py remove 600519.SH
```

---

## 文件结构

```
stock_tracker/
├── portfolio.json          # 持仓配置（可直接编辑）
├── main.py                 # 主入口
├── data_fetcher.py         # NeoData 数据采集模块
├── analyzer.py             # 多维度分析引擎
├── report_builder.py       # HTML 报告生成器
├── manage_portfolio.py     # 持仓管理 CLI
├── scheduler.py            # Windows 定时任务管理
└── reports/                # 生成的报告（按日期命名）
    └── report_YYYY-MM-DD.html
```

---

## 报告内容

- **持仓总览表** — 现价/涨跌/盈亏一览
- **逐股深度分析卡片**
  - 技术面评分（MACD/RSI/均线）
  - 消息面评分（近期公告/行业动态情绪）
  - 资金面评分（主力/北向资金流向）
  - 综合评分(0-100) + 操作建议（强烈买入/买入/持有/减仓/清仓）
- **风险提示**

---

## 定时任务

```bash
python scheduler.py install    # 安装（工作日 07:30 自动运行）
python scheduler.py status     # 查看任务状态
python scheduler.py uninstall  # 卸载定时任务
```

---

> ⚠️ 免责声明：本系统由 AI 自动生成分析，仅供参考，不构成投资建议。股市有风险，投资须谨慎。

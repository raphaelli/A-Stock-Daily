# A-Stock-Daily · A股持仓每日综合报告

> v6 — 多源数据整合 | 17 模块深度分析 | Web 管理后台

基于 a-stock-data V3.1（simonlin1212）+ 新浪财经 + 东方财富 + Tushare Pro，自动生成 A 股持仓的综合分析日报。

---

## 快速使用

### 1. 生成综合报告
```bash
python generate_report.py
```
报告输出至 `reports/` 目录，包含 17 个分析模块。

### 2. Web 管理后台
```bash
python web_app.py
```
访问 `http://localhost:5000`，支持：仪表盘 / 持仓管理 / 报告配置 / 预览。

### 3. 持仓管理（CLI）
```bash
python manage_portfolio.py list              # 查看持仓
python manage_portfolio.py add 600519 茅台 100 1680  # 添加持仓
python manage_portfolio.py remove 600519     # 删除持仓
```

---

## 报告模块（19 个可配置开关）

| 分类 | 模块 | 数据源 |
|------|------|--------|
| 行情估值 | 持仓总览 / PE/PB/市值 / 估值快照 | 腾讯财经 |
| 技术分析 | MACD/KDJ/BOLL/RSI / K线形态 | 新浪财经 |
| 资金面 | 主力资金分级 / 120日趋势 / 融资融券 / 日内资金流 | 东方财富 |
| 筹码 | 股东户数 / 大宗交易 | 东方财富 |
| 信号 | 龙虎榜 / 解禁预警 / 同花顺热点 / 行业排名 | 东方财富+同花顺 |
| 资讯 | 财联社快讯 / 新闻情绪分析 / 巨潮公告 | 财联社+东方财富+巨潮 |
| 财务 | F10 基础信息 / mootdx 财务快照 | mootdx+东财 |

---

## 文件结构

```
A-Stock-Daily/
├── generate_report.py      # 综合报告生成主脚本
├── web_app.py              # Flask Web 管理后台
├── portfolio.json          # 持仓配置
├── report_config.json      # 报告模块配置
├── tushare_data.py         # Tushare/东方财富/新浪数据源
├── astock_data.py          # a-stock-data V3.1 端点（14个）
├── manage_portfolio.py     # 持仓管理 CLI
├── scheduler.py            # Windows 定时任务
├── analyzer.py             # 技术指标 + 评分引擎
├── data_fetcher.py         # 数据获取抽象层
├── report_builder.py       # HTML 构建器
└── reports/                # 生成的报告
    └── YYYY年M月D日交易日综合报告.html
```

---

## 数据源架构

| 层级 | 数据源 | 作用 |
|------|--------|------|
| 实时行情 | 新浪财经 | 当日价格/涨跌（第一优先级） |
| K线历史 | 新浪财经/东方财富 | 技术指标计算 |
| 资金流向 | 东方财富（4级回退链）| fflow-kline → AKShare → ulist.np → datacenter |
| 板块数据 | Tushare Pro / 东方财富 | 申万行业分类 |
| 新闻资讯 | NeoData → 东方财富 | 多源冗余 |
| 增强数据 | a-stock-data V3.1 | 腾讯估值/融资融券/龙虎榜/解禁等 |

---

> ⚠️ 免责声明：本系统由 AI 自动生成分析，仅供参考，不构成投资建议。股市有风险，投资须谨慎。

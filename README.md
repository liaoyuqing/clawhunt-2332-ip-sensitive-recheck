# ip-sensitive-recheck · 敏感内容模型复判与标红结果合并

会员空间平台「个人 IP 内容助手」的一个工单交付：在规则检测之后用模型做补充识别与复判，
把规则命中与模型标记按「同一片段」合并成一条记录，写入 **ip_sensitive_flags**，处置状态初始为 **pending**，
作为 L1 草稿进入人工复核队列（不直接对外发送）。

- 提示词版本：**ip.sensitive.v1**
- 语言与运行时：Python 3.11+
- 依赖：FastAPI / SQLAlchemy 2 / Pydantic 2 / httpx（仅真实模型 provider 需要）
- 评测集：全部虚构，由 ```tools/fixtures.py``` 生成，不联网、不需要任何密钥

## 1. 目录

```
prompts/ip.sensitive.v1.md      提示词正文（含输出 JSON 契约与判定策略）
prompts/ip.sensitive.v1.json    机器可读契约（类别、字段、阈值、批大小）
app/anonymize.py                统一脱敏入口（接口桩）：手机号/证件号/银行卡/邮箱 转占位符，可还原
app/segmenter.py                切段，给出全局 seq 与字符偏移
app/batching.py                 每批 30 段核心 + 前后各 1 段上下文
app/rules.py                    规则层（正则 + 关键词），产出 RuleHit
app/model_client.py             提示词渲染、模型调用、JSON 解析、逐字引用校验、置信度过滤
app/merge.py                    合并层：规则与模型同片段折叠为 1 条，detector=rule+model
app/db.py                       ip_sensitive_flags 表模型 + 幂等写入
app/pipeline.py                 端到端编排
app/api.py                      FastAPI 接口（复判 / 读回 / 健康检查）
tools/fixtures.py               虚构评测集（10 篇 / 60 段 / 47 条人工标注）
tools/eval.py                   评测：召回率与精确率，输出 JSON + Markdown
tools/make_evidence.py          跑测试与评测，落证据到 docs/checks/
tests/                          68 个单元与集成用例
reports/eval_report.md|json     已生成的评测报告（提交时的快照）
docs/checks/                    原始测试日志、junit、机读验收状态
```

## 2. 依赖与安装

Python 3.11 及以上。核心依赖只有 5 个包：

```bash
python -m venv .venv
. .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

预期输出最后一行形如 ```Successfully installed fastapi-... sqlalchemy-... uvicorn-...```。

不需要：数据库服务、Redis、任何模型 API Key、任何外网访问。
默认 ```IP_SENSITIVE_MODEL_PROVIDER=mock```，用确定性假模型跑通全链路；
数据库默认走内存 SQLite，进程退出即释放。

## 3. 跑测试

```bash
python -m pytest tests -v
```

预期输出（实测）：

```
68 passed
```

带 junit 报告：

```bash
python -m pytest tests -v --junitxml=docs/checks/pytest-junit.xml
```

## 4. 跑评测

```bash
python tools/eval.py --out-dir reports
```

预期输出（实测）：

```
documents=10 segments=60 targets=47
recall=0.9574 hits=45 missed=2
precision=0.8868 records=53 matched_records=47 false_positives=6
detectors={"model": 32, "rule": 9, "rule+model": 6}
duplicate_records=merged:0 unmerged:6
baseline_no_dedup_records=61
passed=true
```

同时写出 ```reports/eval_report.md```（人读）与 ```reports/eval_report.json```（机读）。
脚本退出码 0 表示两项门槛（召回率 大于等于 95%、精确率 大于等于 60%）都通过。

指标口径（报告里每个数字都能互相验算）：

- 召回率 = 命中标注数 / 标注总数 = 45 / 47；
- 精确率 = 命中标注的记录数 / 落地记录数 = 47 / 53（分子分母同源，不是 45/51）；
- 对账恒等式一：命中标注的记录数 47 + 误报记录数 6 = 落地记录数 53；
- 对账恒等式二：唯一片段数 53 + 重复记录数 0 = 落地记录数 53；
- 关闭合并（对照）时落地记录 61 条，其中重复记录 6 条、唯一片段 55 条。

## 5. 一键生成证据

```bash
python tools/make_evidence.py
```

跑一遍 pytest（verbose + junit）与评测，把原始输出写进 ```docs/checks/```，
并生成机读验收状态 ```docs/checks/ac-states.log```（字段：AC编号｜状态项｜期望值｜实测值｜证据文件）
与 ```docs/checks/summary.json```。

## 6. 起服务

```bash
uvicorn app.api:app --port 8000
```

预期输出包含 ```Application startup complete.``` 与 ```Uvicorn running on``` 两行（地址部分省略）。

三个接口：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | /healthz | 存活检查，返回提示词版本与脱敏后的配置视图（不含凭据） |
| POST | /api/ip-sensitive/recheck | 传正文，返回 L1 草稿标记并写入 ip_sensitive_flags |
| GET | /api/ip-sensitive/flags?document_id=... | 读回该稿件的记录，可按 disposition 过滤 |

调用示例（端口按本机实际改）：

```bash
curl -X POST 本机服务根/api/ip-sensitive/recheck \
  -H "Content-Type: application/json" \
  -d '{"document_id":"doc-demo","text":"对接人陈默留了手机号 13900001234。\n\n保密条款不得外传。"}'
```

预期响应要点：```records_written``` 与 ```flags``` 条数一致，每条 ```disposition``` 为 ```pending```。

## 7. 合并与过滤规则（与需求逐条对应）

1. 规则与模型命中**同一片段**（区间相交或包含）时合并为 1 条，```detector = rule+model```；
   类别以规则类别为准，confidence 取两者较高值，同时保留 ```model_confidence```。
2. 仅模型命中且 ```confidence 小于 0.5``` 时丢弃（丢弃原因 ```low_confidence```）。
3. ```quote``` 必须在该段原文中**逐字**找到，否则丢弃（丢弃原因 ```quote_not_verbatim```）；
   占位符形式的引用会先经 ```BlindMap.restore``` 还原再比对。
4. 结果写入 ```ip_sensitive_flags```，```disposition``` 初始 ```pending```；
   同一 (org, site, document, seq, quote, flag_type) 幂等，重跑不重复落库。
5. 输出只是 L1 草稿，进复核队列由员工逐条处置，不直接对外发送；不计算金额、不做单位换算。

## 8. 对接点（依赖其他工单时的桩）

| 对接点 | 本仓库现状 | 接真实系统时改哪里 |
| --- | --- | --- |
| 统一脱敏入口 | ```app/anonymize.py``` 本地实现（接口桩），签名 ```redact(text) -> RedactionResult``` | 换成平台统一脱敏服务，保持返回 BlindMap 供还原 |
| 模型服务 | ```MockModelClient```（默认）或 ```HttpModelClient```（OpenAI 兼容） | 设 ```IP_SENSITIVE_MODEL_PROVIDER=http``` 与三项环境变量 |
| 复核队列 | ```GET /api/ip-sensitive/flags``` 读回 pending 记录 | 队列工单读同一张表 |
| 规则引擎 | ```app/rules.py``` 内置 7 条规则 | 换成平台规则检测结果，保持 ```RuleHit(seq,start,end,quote,flag_type)``` 结构 |
| 稿件正文 | 由请求体直接传入 | 从内容中台按 document_id 取 |

## 9. 环境变量

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| IP_SENSITIVE_MODEL_PROVIDER | mock | mock 或 http |
| IP_SENSITIVE_MODEL_BASE_URL | 空 | OpenAI 兼容根地址，仅 http 用 |
| IP_SENSITIVE_MODEL_API_KEY | 空 | 只从环境变量读取，仓库内没有任何凭据 |
| IP_SENSITIVE_MODEL_NAME | ip-sensitive-local | 模型名 |
| IP_SENSITIVE_BATCH_SIZE | 30 | 每批核心段数 |
| IP_SENSITIVE_CONTEXT_SIZE | 1 | 前后上下文段数 |
| IP_SENSITIVE_MIN_CONFIDENCE | 0.5 | 仅模型命中的置信度下限 |
| DATABASE_URL | 内存 SQLite | 生产换成 PostgreSQL 16 |

## 10. 数据与合规

评测集、示例正文、企业名与联系方式全部虚构，不指向任何真实主体；
仓库内不含客户名称、真实个人信息、任何凭据或令牌。
对 ```cph_``` / ```gho_``` / ```sk-``` 的密钥扫描结果为 0 命中（见 docs/checks/secret-scan.log）。

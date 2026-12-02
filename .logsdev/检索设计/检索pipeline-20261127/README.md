日期：2026-11-27
来源：用户指令（2026-1127 1711）
状态：草案（待用户选定实施范围）

# 检索链路审计与“小而美”检索方案

入口：[检索链路审计（HTML）](index.html)。单文件、离线可开，含可交互的词项解剖台。

## 一句话结论

检索不是排序公式不行，是**词项生成**不行：中文按 2-gram 切开，再用标题子串反推“主题词”，一半的检索词跨在词边界上；核心短语在进入排序前就丢了。

## 实测底数

- 11 个资料库、1,122 篇报告、14,540 个 chunk（医疗 517 / 5,199；机器人 510 / 5,519）。
- 14 组真实问法；现行结果直接调用 `Knowledge.retrieve(task3)`，不改参数。
- 证据脚本与原始输出：`.logsdev/verification/retrieval-audit-20261127/`（probe*.py、prototype_v21.py、probe.json）。

## 七个病灶（详见 HTML §03）


| 级别  | 问题                                            | 关键数字                            |
| --- | --------------------------------------------- | ------------------------------- |
| P0  | 词项：2-gram 跨词边界、核心短语丢失                         | 54 / 108 跨边界；多模态问法 14 词项 → 1 单元 |
| P0  | 召回：任一碎片交集就把全库拉进来                              | 候选 516 / 517；5,199 chunk 全量重排   |
| P0  | 置信：specific 退化，cover 仍 1.0；空 specific 走 broad | 1 词 cover=1.0 × 8 篇；具身智能 401 候选 |
| P1  | 装配：整篇从头截 12k，命中片段不在上下文                        | 44 / 124（35%）未入模                |
| P1  | 多轮：只用最后一句；补查同词重跑                              | 追问 504 候选；补查 0 新词               |
| P2  | 索引与分块：每问重算；15% chunk 从半句开始                    | 426ms + 397ms；787 / 5,199       |
| P2  | 评测：样本失效，无基线                                   | `tests/data/` 不存在；历史 15 条饱和     |




## 方案（详见 HTML §05）

一条离线索引线（chunk v2、领域词典、统计持久化）+ 五段在线链路：

1. **归一**：年份/项目号/负责人/scope；用上轮主题补指代。
2. **词项**：领域词典最大匹配 + jieba 兜底 + 疑问壳剥离 + 别名扩展 → `QueryPlan`。
3. **召回**：BM25F（标题 3× / 章节 2× / 正文 1×）+ 短语邻近 + 内容单元门控。
4. **装配**：命中 chunk + 同章节邻居；命中必入模；最强证据放前面。
5. **核验**：逐单元 `hit / body_only / df0 / budget_cut`；只对 df0 / body_only 做一次带新词的补查。

不新增服务、不换存储、不引入向量库。默认 0 次模型调用。

## 需要用户定的三件事

1. 范围：A 词项+评测 / **B A+召回+装配** / C B+dense/rerank。
2. 词典构建位置：**A 入库时** / B 首查惰性 / C 独立 CLI。
3. LLM 计划器：**A 先不做** / B 可选开关 / C 默认开启。

建议 B + A + B。

## 文件

- `index.html`：交付报告（自包含，内联 CSS/JS/词典）。
- `template.html`、`report.css`、`app.js`、`build.py`：报告源码与构建脚本；改内容后跑 `.venv/bin/python .logsdev/检索pipeline-20261127/build.py`。



## 复跑

```bash
cd /home/mvr/wslcodespace/dox_agent
.venv/bin/python .logsdev/verification/retrieval-audit-20261127/probe.py
.venv/bin/python .logsdev/verification/retrieval-audit-20261127/probe2.py
.venv/bin/python .logsdev/verification/retrieval-audit-20261127/probe3.py
.venv/bin/python .logsdev/verification/retrieval-audit-20261127/prototype_v21.py
```



## 限制

14 组问法不是评测集；原型只替换词项层，未改分块/装配，不宣称端到端排序提升；未做回答质量评估。下一步用 60–100 条真实问法建立基线，再验收方案。
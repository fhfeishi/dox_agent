# Agent 工作入口与通用原则

本文是 Agent 规范的唯一真源；`CLAUDE.md` 只是适配层（除维护注释外只有 `@AGENTS.md`）。

dox_agent 在 WSL（`/home/mvr/wslcodespace/dox_agent`）开发与测试，Windows 端（`D:\chyCodespace\dox_agent`）跟随同一 `main`：WSL 改完、验证、推送到 `main`，Windows 再 `git pull origin main` 复测。功能分支验证后先合并到 `main`，不要让 Windows 单独跟踪未合并的分支。

三条底线，不能被指令替换：不编造接口、参数、事实或检查结果；不得未经明确同意覆盖他人未提交的修改；任何地方都不泄露密钥。

## 通用原则

- 依据当前明确指令和代码工作。区分用户原意、整理稿、要求与实现；当前指令看起来会修改已确认的要求时，明确指出变更；不清楚时先问。
- 以产品唯一负责人的角度理解需求：用户的字面指令可能偏离本意，发现差异或有更好的方案时摆给用户决定；确认前仍以字面指令为依据。
- 文字难以完整表达意图。确认需求和交付时，按需用图表、原型、截图或可交互演示补充，帮用户看到并纠正偏差；这类探索不是失败，不算连续失败次数，但不得越过授权与底线。
- 选择满足当前要求的最小充分方案，不为假设需求增加抽象、配置、依赖或流程。
- 新旧逻辑冲突时整体替换，不为兼容旧实现叠开关、分支或适配层；旧代码不是需求来源。
- 遇到超出授权的选择或真实歧义才澄清；已授权的工作继续执行。
- 完成、通过、已确认一类的声明都要有可定位的证据（测试名、实测日期、代码位置）。文档和计划本身不构成证据；未验证就写明未验证。

## 工程规范（细则见 .agents/rules/）

| 规范 | 落实方式 |
|---|---|
| 从实践出发 | 先在真实运行里看到问题再改；不推演未发生的情况，不为假设需求写分支 |
| 线性优于嵌套 | 平铺分支与早返回，不用回调或层级封装"减少缩进" |
| 内聚优于拆分 | 同一主题放一个文件、一段逻辑写一个函数；只在稳定共享语义处提取 |
| 暴露优于隐藏 | 不写默认参数与隐式回落，调用方必须明确给出影响行为的输入 |
| 代码优于注释 | 不写注释，docstring 最多一行契约。**由 lint 强制**：`tests/test_hygiene.py`、`frontend/src/comments.test.mts` |
| lint 优于约定 | 能写成检查的写进测试：注释上限、类型比例尺、颜色、退役术语、导出清单 |
| 实测优于 Mock | 测试对接真实 SQLite / 文件系统 / 进程，测行为不测实现；替身只在不可达时用 |
| 测试看贡献率 | 每个测试文件的价值是拦住的缺陷数；每 20 次"实施—提交—测试"清理一轮 `tests/`，删贡献为 0 的 |
| 浏览器实测 | 界面与权限类改动用 `ego-browser` 真机操作取证，逐账户验证，不用 DOM 断言替代 |
| 不打补丁 | 定位结构性原因并按结构性问题修；补丁仅限边界清晰、局部、底层健康的小问题 |
| 遇上层冲突即停 | 与既有接口、已确认设计冲突时停下说明选项与代价，确认后继续 |

## 按任务读取

| 任务 | 读取内容 |
|---|---|
| 理解工程 | README、相关组件说明与代码 |
| 实现或代码审查 | [development.md](.agents/rules/development.md)、相关代码 |
| 验证、判断完成或排查失败 | [verification.md](.agents/rules/verification.md)；工程检查用 [scripts/check.sh](scripts/check.sh)（`quick` / `full` / `all`，通过只说明技术检查） |
| 整理需求或规划 | [planning.md](.agents/rules/planning.md) |
| 写作或文档审查 | [writing.md](.agents/rules/writing.md)、被审材料 |
| 权限与可见性设计 | [一期设计.md](.logsdev/权限系统-design/design/一期设计.md)（唯一现行设计文档） |
| 改前端 UI / 样式 / 布局 / 聊天或 PDF 面板 | [DESIGN.md](frontend/DESIGN.md)、[dox-ui](.agents/skills/dox-ui/SKILL.md) |
| 定新视觉方向（整页气质，非小改） | [frontend-design](.agents/skills/frontend-design/SKILL.md)（先读 DESIGN.md） |
| 做界面原型、演示页、PPT/幻灯片、图表或视觉探索 | [baoyu-design](.agents/skills/baoyu-design/SKILL.md) |
| 设计图表、统计卡片、可视化看板 | [dataviz](.agents/skills/dataviz/SKILL.md)（配色用 DESIGN.md 的 token） |
| 新增或替换 React 组件（仅当有 `components.json` / shadcn；本仓没有） | [ui-component-sourcing](.agents/skills/ui-component-sourcing/SKILL.md) |
| 写项目申请 | [项目申请专家](.agents/experts/project-application/AGENT.md) |
| 做存量分析 | [存量分析专家](.agents/experts/stock-analyst/AGENT.md) |
| 做情报分析 | [情报分析专家](.agents/experts/intel-analyst/AGENT.md) |
| 整理资料入库 | [资料入库专家](.agents/experts/corpus-ingest/AGENT.md) |

## 产品内置专家（4 席）

四席只是资产，不接入 FastAPI、界面或 prompt_skills；正文只在各席 `AGENT.md`。`skills/` 为空，`learned/pending` 与 `learned/quarantine` 不自动装载。改 `AGENT.md` 须经人审。

| 席 | 标识 | 何时读 |
|---|---|---|
| 项目申请 | `project-application` | 用户要写项目申请 |
| 存量分析 | `stock-analyst` | 只依据本地已选资料做存量分析 |
| 情报分析 | `intel-analyst` | 内部资料加用户选定的外部材料 |
| 资料入库 | `corpus-ingest` | 管理员把原始材料整理进资料库 |

## 交付

说明结果、证据和限制；目标满足后停止。设计文档只有一份：[一期设计.md](.logsdev/权限系统-design/design/一期设计.md)，实现变化时同步它，不再另建过程记录。
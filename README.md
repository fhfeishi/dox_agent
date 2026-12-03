# dox_agent

面向科研项目资料的本地、单用户研究助手，支持知识库检索、带来源的对话、跨库对比、技术研判、专项报告，情报分析，以及独立执行的申报书形式审查和专业审查。

前端采用 React 19、TypeScript、React Router、TanStack Query、Tailwind 4 和 Vite；后端采用 FastAPI、LangGraph、SQLite 和 BM25。

领域分析01支持三个视角与年度分布：点圆选中，再点进入，点空白逐步退出对比、取消选中或返回上一层；从一个圆拖到另一个圆，松开即可蓝线连接并排对比；拖到空白或按 Esc 取消拖线。悬停只显示图上提示，面包屑可返回并切换同级。四象限图始终显示全景；滚轮正常滚动页面，空白拖动不移动图或改变层级。年度指标可点选、用方向键切换并随视角联动，年份可点选或框选。缺失不补零，均值需至少3个有记录项目，成熟度仅计已判定条目。

领域分析02技术谱系默认不拦截滚轮：单击节点展开或收起，多个领域、体系、方向与主题可同时展开，中心“人工智能”始终连着各资料库；展开只向外生长、不缩小：名称沿辐线书写，子节点从父节点名称末尾分叉，图框随之加高，名称互不重叠；双击图内空白（或点“↕ 浏览页面”按钮）进入图谱操作后才可滚轮缩放、拖动平移，Esc、再双击或点击图外退出。“放大查看”打开共享展开状态的全屏大图，返回后页面位置不变。

- 开发文档: ./.logsdev/, 项目需求记录在./.logsdev/query.md,新的需求大概率也会留存到此处，这里是与项目需求的简单交互空间。


## 当前进度

截至 **2026-10-10**，界面包含对话、资料库、存量分析、资料审查、情报分析五个入口。成果与回收站统一在右侧检查器的「成果」中，按存量分析、资料审查、情报分析报告分组。

| 功能 | 当前能力与验证边界 |
| --- | --- |
| 知识库 | 本地目录管理、上传与增量导入、原文预览；四维筛选、只读对照、证据返回和按所选资料发起新任务已实现，浏览器旅程通过；项目元数据/资金单独抽取，四维与事实分两段 |
| 对话与检索 | 1–6 库检索、会话恢复、分支、重新生成、过程和 token 信息；引用携带所属库及版本，同文档多个片段合并为一个来源 |
| 任务 | 四个内置任务（精准问答、对比分析、技术研判、专项报告）；任务与报告模板在同一视图中按大纲预览和编辑，未发布草稿可删除、已发布可归档；报告模板库支持上传 Markdown |
| 成果 | 回答快照、自动归档的专项报告、跨会话列表、正文预览、编辑版本、Markdown / DOCX 导出；图文成果可导出 ZIP；成果可移入回收站，7 天内可还原，到期自动清理 |
| 网络资料 | 指定 URL 预览、确认快照与受控搜索；来源按快照回读 |
| 项目归纳 | 基金体系与批准号关联多文件，按项目统计四维证据；提供起始年份与经费图、按场景/问题/技术分级的项目关系图；字段冲突并列、缺失单列，不猜测金额单位 |
| 技术谱系 | 资料库「四维浏览」五个板块：技术谱系、场景、问题、技术、成果，每个板块只回答一个问题。技术谱系分“总览”（每个应用领域一张卡、共性技术底座、按业务环节的全部技术条目）与“细节”（学科体系 › 技术方向 › 方法主题 › 应用承载 › 项目技术五级树、项目周期与报告所述阶段图）。阶段与指标均来自项目报告，不是正式技术成熟度评定 |
| 场景层级 | 按库一次综合生成 场景 → 核心问题（已解决/待解决）→ 技术路线 与场景标志性成果；成果“相关分析”按八个方面标注完成度。场景与问题可归并命名，成员必须来自已有四维条目；技术与成果保留来源，回指不到的成员丢弃并计入缺口，数量不足按实际显示 |
| 报告中的场景层级 | 存量分析综合报告与情报分析报告复用同一层级记录，由服务端渲染为正文章节（只列与本次报告来源范围相交的场景、问题与成果），并随成果保存层级指纹快照 |
| 情报分析 | 外部材料上传、默认或自定义输出模板、生成正文成果；结果绑定输入和模板版本，旧引用随成果保留，外部材料不自动入库 |
| 资料审查 | 形式与专业审查各用一张模板主卡和一张上传申请书卡，共享材料、独立执行。模板可预览、复制后网页编辑、上传文字要求后整理成草稿，均有版本；内置“通用形式审查示例”含单位数、三章节字符数、总预算、计划区间与文字校对。章节对应需确认后才判通过或超限；专业审查按模板启用的评价问题执行，须选择一个子资料库，默认参考 3 篇报告（可设 1–5 篇），不足时显示限制。报告分页签展示，可定位原文、导出 Word。DOCX 正文可按模板检查字体与字号，其他格式显示未检查 |

四个 Demo 已使用真实医疗库（517 份）及机器人自动化库（510 份）测试。问答、对比、趋势和报告分别读取 3、5、8、10 份资料，26 条来源记录的正文与原文件检查均成功。报告自动产生唯一成果，浏览器验证了正文、引用、编辑保存、重开与旧版本回读；DOCX 导出成功。输入、回答及检查结果见 [Demo 验收记录](.logsdev/verification/demo-tasks-20260930/README.md)。

**检索结果是预算内的资料样本。** 项目数量与主题分布仅代表实际读取资料，不能作为全库统计或领域全貌。多方案提取 Profile（P2）、技术文档结构导航（P3）、完整提取质量标注验收，仍在后续工作中。全库项目页使用独立项目索引，并分别显示身份、维度证据与经费统计的有效数量，不复用检索样本作为分母。

接口与浏览器检查使用受控模型，覆盖多文件冲突、失效证据、材料版本、成果生命周期及两类审查独立执行（[实施验收记录](.logsdev/verification/business-20261001/README.md)）。2026-10-08 已用真实模型和真实面上项目申请书、填报说明完成形式审查、专业审查、模板提取与 Word 导出（[S4 实测记录](.logsdev/verification/s4-20261008/README.md)）；审查模型请求遵循系统代理设置。模型意见的专业质量仍需领域人员评定。

年度分布与项目关系位于四维浏览下方“更多视图”；项目关系图按 NSFC 学部划分扇区，大学部再按申请代码细分。主题合并/撤销及主题综合位于“管理资料 → 四维条目整理”。四维提取已升级到 schema v2（成果清单、技术角色、带日期事件）；仓库附带各库的场景层级 `hierarchy.json` 与技术谱系 `lineage.json`，新 clone 不调用模型即可浏览。语义关联只表示描述相近，不等于重复立项。部分库的层级仅覆盖部分项目，界面显示实际覆盖；模型归纳仍需人工核对。

## 启动与开发

前置：Python 3.12 或更高版本、[uv](https://docs.astral.sh/uv/)、Node.js 与 npm。当前检查使用 Node.js 26.8.1。仓库不会附带模型密钥。

Linux / macOS / WSL：

~~~bash
cp .env.example .env
# 编辑 .env，填写 MODEL_API_KEY、MODEL_BASE_URL、MODEL_NAME
bash launch.sh
~~~

Windows（cmd 或 PowerShell，在仓库根目录）：

~~~bat
copy .env.example .env
rem 编辑 .env，填写 MODEL_API_KEY、MODEL_BASE_URL、MODEL_NAME
launch.cmd
~~~

默认地址：<http://127.0.0.1:8000>。

WSL 与 Windows 使用同一技术栈并跟随同一 `main` 分支：先在 WSL 开发、验证并提交推送，再在 Windows 执行 `git pull origin main`、运行 `launch.cmd` 复测。临时功能分支验证后先合并到 `main`，Windows 再拉取；不要让 Windows 单独跟踪尚未合并的功能分支。两端的 Python 虚拟环境分别安装，源码与验证流程保持一致。

Windows 的 `launch.cmd` 为一键启动：

- 缺少 uv 时自动用官方脚本安装，缺少 Node.js 时自动下载便携版 LTS（依次尝试 `NODE_MIRROR`、nodejs.org、npmmirror），都装在 `%LOCALAPPDATA%\dox_agent`（可用 `DOX_TOOLS_DIR` 改），不需要管理员权限、不修改系统 PATH；缺少 Python 3.12 时由 uv 自动下载。
- 创建或复用 `.venv`（Windows 为 `.venv\Scripts\python.exe`），依赖变化时才安装。
- 前端源码（`src`、`index.html`、`package*.json`、`vite.config.ts`、`tsconfig.json`）与上次构建时相比有变化、或 `frontend/dist` 不存在时才执行 `npm run build`，未变化时跳过；设 `REBUILD_FRONTEND=1` 强制构建。`package-lock.json` 变化时先 `npm ci`；构建失败会重装依赖再试一次，仍失败但已有旧构建时继续用旧构建启动。
- 首次启动需联网下载依赖（Python 依赖约数分钟）；之后启动只在前端源码变化时重新构建（几秒）。
- 每次启动先跑一次首次初始化（`python src/launcher.py seed`）：建三个管理员（`admin-sys` / `admin-aut` / `admin-saf`，初始口令 `123456`）并给资料补部门/科室标签。账户库在 `.local/` 下、不入版本库，所以新机器上这一步是必须的。**幂等**：已存在的账户跳过、口令不会被重置，已有标签只补缺的，没事可做时静默退出。

`launch.sh`（Linux / WSL）仍要求预先安装 uv 与 Node.js，前端按同样规则（源码变化才构建、锁文件变化才 `npm ci`）自动构建。两个启动脚本都会在服务可以访问后自动用默认浏览器打开页面（WSL 下通过 Windows 浏览器）；不需要时设置 `OPEN_BROWSER=0`。服务已在运行时再次启动：仍按需构建前端（运行中的服务直接使用新构建），然后打开页面并退出；如果运行中的服务是旧版本后端代码，会提示先关闭原服务再启动。编辑器设置不入库：Windows 与 WSL 的解释器路径不同，VS Code 会自动识别项目下的 `.venv`。

首次初始化也可以手动跑（例如删掉 `.local/` 之后）：

~~~bash
python scripts/seed_access.py                 # 账户 + 标签
python scripts/seed_access.py --skip-labels   # 只建账户
python scripts/seed_access.py --password 你的口令
~~~

新 clone 后的首次使用：

1. 仓库附带各库的原始资料（`source/`）、解析缓存（`parsed/`）、文档档案（`archive/`）、检索数据库（`datadb/knowledge.sqlite3`）、场景层级与技术谱系，clone 后直接启动即可浏览与检索，无需重新导入。文档编号由入库时的路径派生，已提交的检索库保存了这些编号；不要删除 `datadb/` 后重新导入，否则编号会变、四维提取与谱系将对不上。库中原文路径来自原机器，服务会按 `.knowledge/` 之后的相对部分映射到本机仓库。
2. 只有对话、报告、审查以及重新生成场景层级/技术谱系才需要模型密钥。模型调用始终直连，不使用系统代理；若本机代理软件以 fake-ip 接管 DNS（模型地址解析为 198.18.x.x），需在该软件中把模型地址设为 DIRECT，启动脚本会给出提示。
3. 打开页面后登录：初始账户 `admin`，默认密码 `123456`。管理员可在“设置 → 账户”添加领导、管理员或普通用户账户，密码至少 4 位，不填时默认 `123456`。登录后所有角色进入“首页”（开始工作、我的工作、最近报告、报告统计）；管理员和领导另有“概览”（资料库建设、领域分析、近期工作）。各角色使用同一顶部菜单。系统资料库的维护（新建、上传、改名、删除）、共享的分析任务与审查模板、模型设置只限管理员；每个账户可在“资料库”页新建只有自己可见的个人资料库，在系统资料库里勾选项目“加入个人资料库”，也可上传自己的文件；个人资料库按一次任务绑定现有任务模版，分析页只读本次范围的已有记录（引用不复制原文，上传存本人工作区，不计入系统统计）。生成的报告、保存的回答与审查结果统一在“报告中心”查看；报告中心、周期总结、首页统计与会话历史只列本账户生成的记录，未记录生成人的早期记录归管理员，管理员可切换查看全部账户。账户与会话保存在项目 `.local/usr/`，不入库。
4. 仓库以 LF 行尾检出（`.cmd` 为 CRLF），请勿在 Windows 上改为 CRLF，否则解析文本版本会变化、已有提取证据会被判为过期。

启动脚本优先复用已激活的 VIRTUAL_ENV，其次使用 DOX_AGENT_VENV，否则使用项目 .venv；环境不存在时才创建。随后安装 web 依赖，前端未构建时安装并构建，最后启动服务。EMBEDDING_PATH 非空时安装 embedding 依赖。

从旧版本升级时，若 `.state` 下仍有旧的 `artifacts.sqlite3`、`reports.sqlite3` 或 `custom_templates.sqlite3`，服务会拒绝启动并提示迁移：停止服务后运行 `python -m src.artifact_migration --state-dir <STATE_DIR> --backup-dir <独立备份目录> --service-stopped` 完成一次性离线迁移（成组备份、迁移历史报告与会话引用、模板换路径）。

文档记录目录由 `target/` 改为 `archive/`（2026-11-09）：服务停着时运行 `python -m src.record_migration --root .knowledge` 完成一次性迁移；只移动文件、不重写记录，重复执行无副作用，旧 `target/` 记录在迁移前仍可读。

uv 不读取 pip 的镜像配置。首次创建虚拟环境或安装依赖时需要 uv 能访问 PyPI；受限网络可为本此调用指定镜像，如 `UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple bash launch.sh`。

修改前端代码后需重新构建：

~~~bash
cd frontend
npm ci
npm run build
~~~

开发前端使用 npm run dev。在 WSL 中，Node、npm 和 node_modules 应来自同一 Linux 环境；Windows 与 WSL 的原生依赖不能混用。

## 数据布局与备份

每个知识库是一个自包含目录：

| 路径 | 内容 |
| --- | --- |
| .knowledge/库/source/ | 原始 PDF、Markdown、txt、docx，可包含子目录 |
| .knowledge/库/datadb/ | 原文、版本、文件清单与检索块的 SQLite 数据库 |
| .knowledge/库/vectordb/ | 配置 embedding 后使用的向量索引 |
| .knowledge/库/archive/ | 每份文档一份档案记录：来源、解析、项目元数据/资金、四维与版本（旧 `target/` 兼容读取） |
| .knowledge/库/hierarchy.json | 库级场景层级综合结果、主题指纹与生成状态 |
| .knowledge/库/lineage.json | 技术谱系：学科体系 › 方向 › 主题框架、条目所属应用领域与业务环节、报告所述阶段与依据 |
| .knowledge/.state/ | 会话、运行、自定义任务、网页快照、Prompt / Skill，以及库显示信息 |
| .knowledge/.state/artifacts/ | 成果数据库（版本、引用、图片、外部输入快照、回收站状态）与模板数据库 |
| .knowledge/.state/review/ | 资料审查数据库（模板及版本、申请书与信息表、章节对应、运行记录）、上传的模板原文件和导出报告 |

`.knowledge/` 中跟踪各库资料与整理结果（`source/`、`parsed/`、`archive/`、`datadb/`、`hierarchy.json`、`lineage*.json`）及库注册表 `.state/corpora.json`；其余运行状态（会话、运行记录、审查上传与报告、成果、导出等）、按机器生成的 `vectordb/` 与迁移快照不入库，各机器各自保存。备份应包含源文件、数据库、提取结果及应用状态（含 .state/artifacts/ 整个子目录）；会话、运行与成果应成组恢复。

审查材料不会进入知识库，也不参与问答检索。新对话按实际知识库目录名字典序选首库，发送时保存显式库范围。

登录默认“保持登录 30 天”，同一浏览器与入口下次直接进入；取消勾选则只保持本次浏览器会话。登录页记住上次成功登录的账户，不保存密码；主动退出或密码重置后仍需重新登录。同一电脑上不同端口的服务分别保留登录状态。

对话工作台的资料库选择和点选提问在输入框上方切换，输入框位置不变；资料库可搜索、多选或“仅使用此库”。附带问题选“综合分析”、关注场景选“综合”，可生成覆盖主要要点的全库分析问题，预览后填入输入框再修改、发送。资料库技术研判中的五级谱系默认展示 R2–R5 并选择第一条主题路径，点击主题继续查看 R6 项目技术。

## 报告、引用与范围

专项报告任务先采集主题、项目年份和覆盖重点，再生成正文。**生成成功后自动归入成果板块**，可打开卡片预览、编辑新版本和导出。需求采集说明不能保存为报告正文；普通问答可手动保存为回答快照。已有误存快照不会自动删除。成果删除进入回收站，保留 7 天可还原；删除的成果不能从旧报告地址、会话或导出接口回读，到期后自动清理。

引用使用“所属知识库＋文档＋版本”定位。同文档多个命中片段保留在 locations 中，新回答每篇文档一个引用编号；历史回答保留原编号并合并来源列表入口。文档更新后应重新提问，避免把旧引用指向新正文。

BM25 在既有报告预算内选择互补主题资料，复用分词结果，补检替换上一轮结果。长文按剩余文档数分配上下文，截断会告知模型，未显示内容不代表原文为空。

明确给出的项目年份按**文件名起止区间与年份窗口相交**筛选，跨越窗口的项目仍属于范围内。项目时间不代表成果发生时间。覆盖重点补充检索候选，不改变已确认的年份和资料范围。

## 常用配置

以 [.env.example](.env.example) 为模板。终端里 export 的变量优先于 .env。上一级目录的 .env 不再自动读取；需要共用一份配置时，设 `DOX_ENV_FILE=<文件路径>`（本项目 .env 仍然优先）。

| 变量 | 默认值 / 用途 |
| --- | --- |
| MODEL_NAME / MODEL_BASE_URL / MODEL_API_KEY | deepseek-flash / https://api.deepseek.com / 空；OpenAI 兼容连接 |
| CORPORA_ROOT | 项目下 .knowledge；知识库根目录 |
| CORPORA_ENABLED | 在架的资料库名单（JSON 数组或逗号分隔）；未设时用代码里的默认两个。不在架的库目录可以留在本地，界面与检索都不出现 |
| STATE_DIR | CORPORA_ROOT 下 .state；应用状态 |
| EMBEDDING_PATH / EMBEDDING_DEVICE | 空 / cpu；空时不加载本地 embedding |
| MINERU_CMD / MINERU_HOME | PDF 解析命令与模型缓存目录；`MINERU_CMD` 支持 `{pdf}`、`{out}`，默认输出 ZIP。默认档位 `basic`；`standard` 只在有 GPU 时用，`flash` 是否联网未验证、不用 |
| MINERU_FALLBACK_TIER / MINERU_TIMEOUT | 空 / 1200；首次解析失败（崩溃、输出为空、页数不符、有文字页不足 80%）时用该档重试一次，默认关闭；超时按秒计 |
| WEB_PROVIDER | crawl4ai；也支持 firecrawl |
| RUN_TIMEOUT | 180；对话运行时限 |
| REVIEW_MODEL_* | 审查模型覆盖配置；未设置时复用 MODEL_*；可写在 .env，也可 export（export 优先） |
| REVIEW_RUN_TIMEOUT / REVIEW_MAX_CALLS | 900 / 32；审查运行预算 |

模型准备检查（只读，不下载）：`./scripts/models_prepare.sh --check`。它读取**运行它的那个环境**里的 `MINERU_HOME`，核对三件事：`.models/mineru` 有内容、`MINERU_HOME` 指向项目内且其 `config.yaml` 的 `base_dir` 在本机真实存在、`~/.mineru` 不会覆盖项目配置。应用自己会读 `.env` 并把 `MINERU_HOME` 传给 `mineru-kit`，所以用 shell 检查时要先带上同一个值：

~~~bash
MINERU_HOME="$PWD/.models/mineru-home" ./scripts/models_prepare.sh --check
~~~

**项目里有模型不等于运行时在用**：`base_dir` 从另一台机器复制过来（例如 Windows 的 `C:/...`）时，MinerU 找不到就按相对路径新建 `C:/...` 并重新下载。`.models/` 是每台机器自己的（已 gitignore）：新机器要放好 `.models/mineru`，并在 `.models/mineru-home/config.yaml` 里写本机的绝对 `base_dir`；worktree 没有 `.env` 和 `.models/`，在 worktree 里跑会落回 `~/.mineru`。

不要提交 .env。完整配置见 [src/agent/config.py](src/agent/config.py)，审查模型配置见 [src/review/model_client.py](src/review/model_client.py)。

## 主要接口

| 接口 | 用途 |
| --- | --- |
| GET /api/health | 服务、模型配置与知识库状态 |
| /api/corpora、/api/corpora/{id}/files、/api/corpora/{id}/ingest | 库与资料管理、按库导入 |
| /api/corpora/{id}/reports、/api/corpora/{id}/target | 四维结果、提取任务 |
| /api/corpora/{id}/facts、/api/corpora/{id}/facts/jobs/{job_id} | 项目元数据与资金抽取 |
| GET/POST /api/corpora/{id}/hierarchy | 读取场景层级；`{"force":true}` 重新综合 |
| /api/documents?corpus=、/api/documents/{id}/markdown?corpus=、/api/documents/{id}/file?corpus= | 文档列表、解析正文、原文件 |
| POST /api/chat | 流式对话 |
| /api/tasks、/api/templates | 内置与自定义任务、模板 |
| POST /api/reports/preflight、POST /api/reports | 报告范围核对与正文生成 |
| /api/artifacts、/api/artifacts/{id}/versions、/api/artifacts/{id}/export | 成果、版本与导出；DELETE {id}、POST {id}/restore、DELETE {id}/purge 管理回收站生命周期 |
| /api/workspace、/api/runs | 会话与运行记录 |
| /api/web、/api/prompt-skills | 网络快照与指令资产 |
| /api/review/* | 形式审查独立接口 |

运行后可通过 /docs 查看实际 OpenAPI 契约。

## 验证与工程文档

~~~bash
uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/python -m pytest -q
cd frontend
npm test
npm run build
~~~

浏览器旅程见 tests/browser_target_facets.py、tests/browser_answer_controls.py、tests/browser_artifacts_live.py。真实接口、模型替身与临时数据范围写在各脚本说明中，替身验收不能证明真实模型质量。

| 文档 | 用途 |
| --- | --- |
| AGENTS.md（本地工作环境文件） | 项目协作规则，不随代码发布 |
| [PROJECT.md](.logsdev/PROJECT.md) | 产品目标、有效要求与后续安排 |
| [ITERATION.md](.logsdev/ITERATION.md) | 当前实施进度、证据与未决项 |
| [DECISIONS.md](.logsdev/DECISIONS.md) | 长期架构与产品决定 |
| [Demo 验收记录](.logsdev/verification/demo-tasks-20260930/README.md) | 四个真实任务的回答、报告及验证边界 |

### 库内资料浏览与问答

资料文件以分页滚动列表展示；可切换文件名搜索或正文检索，勾选最多20份已入库资料后直接在当前页提问。更改选择会开始新的资料对话，不改变主对话的资料范围。文件维护仍限管理员：可拖入文件/文件夹或点击上传，文件夹相对目录保留，同名文件不会自动覆盖；支持预览、重命名与删除。

技术研判下可选择年度分布：按立项年显示批准资助金额的已知年度合计与各项目金额，支持切换直接经费/总经费；缺失与冲突金额单列，不作为零。领导打开库默认进入技术研判，周期成果总结从“成果”展开，报告的生成人在详情中查看。

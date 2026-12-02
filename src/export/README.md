# src/export — 文件出口

所有离开服务端的文件都从这里走：**带水印 PDF**（图片保持原格式但同样加水印）。一期不提供任何可编辑格式，旧格式请求返回 410。

## 结构

```
job.py      调度：ExportJob → 选渲染器 → 命名 → 审计 → ExportResult
render.py   渲染器：Markdown / 原文文件 / 表格 / 页图 → 加水印的字节
pdf.py      Markdown 排版（reportlab + CID 字体）、docx 反向解析、样张
table.py    表格版式（审计、科室清单）
naming.py   文件名与 Content-Disposition（中文用 RFC 5987）
```

## 一条导出的路径

```python
job = ExportJob(kind=Kind.MARKDOWN, profile=profile, markdown=text, title="报告",
                template=store.watermark()["template"], classified=False,
                audit=lambda kind, fmt: store.audit(...))
result = await build_async(job)      # 或 build(job)，同步场景
return Response(result.data, media_type=result.media_type, headers=result.headers)
```

## 职责边界

| 谁 | 负责 | 不负责 |
|---|---|---|
| 路由 | 鉴权、取数据、决定导什么 | 排版、水印、文件名 |
| `job.py` | 选渲染器、套水印、命名、写审计 | 判断谁能导 |
| `render.py` | 字节进、加水印字节出 | 读数据库、拼文件名 |
| `pdf.py` | Markdown → PDF 版式 | 水印、审计 |

**水印只在 `render` 里加**，路由层不碰字节；**权限只在路由里判**，导出层不读权限表。这样新增一种导出只需要加一个 `Kind`，新增一种水印只需要改 `access/watermark.py`。

## 现有调用方

| 接口 | Kind | 说明 |
|---|---|---|
| `GET /api/documents/{id}/file` | `DOCUMENT` | 原文下载；md/txt/docx 转 PDF，pdf 叠加，图片加水印 |
| `GET /api/documents/{id}/pages/{n}.png` | — | 走 `render.preview_page`，只渲染不加文件 |
| `POST /api/export/pdf` | `MARKDOWN` | 页面上的 Markdown |
| `GET /api/artifacts/{id}/export`、`/api/reports/{id}/export` | `MARKDOWN` | 报告，含图片 |
| `GET /api/access/audit.pdf` | `TABLE` | 审计事件 |
| `GET /api/access/sections/{id}/documents.pdf` | `TABLE` | 停用科室的资料清单 |
| `GET /api/review/runs/{id}/export/docx` | `DOCUMENT` | 审核报告（内部先出 docx，再转 PDF） |
| `GET /api/access/watermark/preview.png` | `SAMPLE` | 水印面板预览 |

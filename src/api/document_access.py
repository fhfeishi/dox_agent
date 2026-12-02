"""Document reads that leave the server: watermarked downloads and page images (design §7)."""

import asyncio

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ..access.brief import brief_for
from ..access.request import profile as profile_of
from ..access.request import require_readable
from ..access.request import store as access_store
from ..access.watermark import render_page
from ..export import ExportJob, Kind, build_async


def install(app, ctx):
    router = APIRouter()

    async def resolve(request: Request, doc_id: str, version: str | None, corpus: str | None):
        resolver = getattr(app.state, "resolve_document_file", None)
        if resolver is None:  # pragma: no cover - install order guards this
            raise HTTPException(503, "资料服务尚未就绪")
        return await resolver(request, doc_id, version, corpus)

    class MetaPatch(BaseModel):
        title: str | None = Field(default=None, max_length=300)
        project_no: str | None = Field(default=None, max_length=40)
        pi: str | None = Field(default=None, max_length=60)
        year_from: int | None = Field(default=None, ge=1900, le=2100)
        year_to: int | None = Field(default=None, ge=1900, le=2100)
        tech_field: list[str] | None = None
        abstract: str | None = Field(default=None, max_length=600)

    @router.get("/api/documents/meta/batch")
    def documents_meta(doc_ids: str = ""):
        """批量读资料元数据（P1 落表后的读口），最多 100 份。"""
        wanted = [item for item in doc_ids.split(",") if item][:100]
        return {"metas": {doc_id: current.meta(doc_id) for doc_id in wanted
                          if (current := access_store(app)) is not None}}

    @router.patch("/api/documents/{doc_id}/meta")
    def documents_meta_update(doc_id: str, body: MetaPatch, request: Request):
        """只有本科室的资料管理成员可以修正元数据；改动写 doc_meta 审计。"""
        current, profile = access_store(app), profile_of(app, request)
        if current is None or profile is None:
            raise HTTPException(503, "权限服务尚未就绪")
        if profile.post != "handler":
            raise HTTPException(403, "只有资料管理成员可以修改资料信息")
        label = current.label(doc_id) or {}
        if label.get("department_id") != profile.department_id:
            raise HTTPException(403, "只能修改本科室的资料")
        fields = {key: value for key, value in body.model_dump().items() if value is not None}
        if not fields:
            raise HTTPException(422, "没有要修改的字段")
        return current.set_meta(doc_id, actor=profile.username, **fields)

    @router.get("/api/documents/{doc_id}/brief")
    async def document_brief(request: Request, doc_id: str):
        """P0：资料的“是什么”——标题、负责人、年份、方向、摘要，现读不建表。"""
        require_readable(app, request, doc_id)
        data = await asyncio.to_thread(brief_for, ctx.settings.corpora_root, doc_id)
        if data is None:
            raise HTTPException(404, "没有这份资料的说明")
        return data

    @router.head("/api/documents/{doc_id}/file")
    async def document_file_head(request: Request, doc_id: str, version: str | None = None,
                                 corpus: str | None = None):
        require_readable(app, request, doc_id)
        path, media_type = await resolve(request, doc_id, version, corpus)
        return Response(status_code=200, headers={"Content-Type": media_type,
                                                  "Content-Length": str(path.stat().st_size)})

    @router.get("/api/documents/{doc_id}/file")
    async def document_file(request: Request, doc_id: str, version: str | None = None,
                            corpus: str | None = None):
        """Always a watermarked copy; the stored bytes never leave the server (I13)."""
        require_readable(app, request, doc_id)
        path, media_type = await resolve(request, doc_id, version, corpus)
        current, profile = access_store(app), profile_of(app, request)
        if current is None or profile is None:  # pragma: no cover - access is always installed
            raise HTTPException(503, "权限服务尚未就绪")
        if not current.downloadable(profile, doc_id):
            raise HTTPException(403, "该账户不提供下载")
        label = current.label(doc_id) or {}
        grant = current.active_grant(profile.username, doc_id)
        # 一期：原文一律以带水印 PDF 离开系统（图片保持原格式但同样加水印）。
        job = ExportJob(kind=Kind.DOCUMENT, profile=profile, title=path.stem,
                        data=await asyncio.to_thread(path.read_bytes), suffix=path.suffix,
                        template=current.watermark()["template"], style=current.watermark()["style"],
                        classified=bool(label.get("classified")),
                        until=grant["until"] if grant else None, inline=True,
                        audit=lambda kind, fmt: current.audit(profile.username, "doc_download", "doc",
                                                              doc_id, "watermarked",
                                                              {"format": fmt, "kind": kind}))
        try:
            result = await build_async(job)
        except Exception as exc:  # I16: never fall back to the unmarked original
            raise HTTPException(415, "这份文件无法加水印，已拒绝下载") from exc
        return Response(result.data, media_type=result.media_type, headers=result.headers)

    @router.get("/api/documents/{doc_id}/pages/{page}.png")
    async def document_page(request: Request, doc_id: str, page: int, version: str | None = None,
                            corpus: str | None = None):
        require_readable(app, request, doc_id)
        path, media_type = await resolve(request, doc_id, version, corpus)
        if media_type != "application/pdf":
            raise HTTPException(415, "只有 PDF 支持逐页图片")
        current, profile = access_store(app), profile_of(app, request)
        label = (current.label(doc_id) if current else None) or {}
        grant = current.active_grant(profile.username, doc_id) if current and profile else None
        config = current.watermark() if current else {"page": True, "template": "{部门}-{科室}-{账户}"}
        try:
            data = await asyncio.to_thread(render_page, path.read_bytes(), page, profile=profile,
                                           until=grant["until"] if grant else None,
                                           classified=bool(label.get("classified")),
                                           template=config["template"], marked=config["page"])
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc
        if current and profile:
            current.audit(profile.username, "doc_page", "doc", doc_id,
                          "watermarked" if config["page"] else "plain", {"page": page})
        return Response(data, media_type="image/png", headers={"Cache-Control": "private, max-age=300"})

    class DocxRequest(BaseModel):
        markdown: str = Field(min_length=1, max_length=500_000)

    @router.post("/api/export/pdf")
    async def export_pdf_page(payload: DocxRequest, request: Request):
        """页面自带的 Markdown 导出为带水印 PDF（一期不提供可编辑格式）。"""
        profile = profile_of(app, request)
        current = access_store(app)
        if profile is None or current is None:  # pragma: no cover
            raise HTTPException(503, "权限服务尚未就绪")
        job = ExportJob(kind=Kind.MARKDOWN, profile=profile, markdown=payload.markdown,
                        title="导出文档", template=current.watermark()["template"],
                        style=current.watermark()["style"],
                        audit=lambda kind, fmt: current.audit(profile.username, "export", "page",
                                                              "markdown", fmt, {"chars": len(payload.markdown)}))
        try:
            result = await build_async(job)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return Response(result.data, media_type=result.media_type, headers=result.headers)

    app.include_router(router)

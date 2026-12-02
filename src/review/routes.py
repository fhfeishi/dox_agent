"""形式审查 API：/api/review/* 前缀挂载，与既有接口语义隔离。

删减说明（2026-09-29 裁决）：删除 /documents/sample 样例端点、use_model=false 独立程序
核对路径、local_review 关键词本地评议；TrustedHost/Origin 与静态托管由主应用提供。
存储初始化与中断任务恢复由 init_storage() 在主应用 lifespan 中调用。
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from starlette.concurrency import run_in_threadpool

from ..access.request import profile as profile_of
from ..access.request import store as access_store_of
from ..access.watermark import DEFAULT_TEMPLATE
from ..agent.models import read_model_status, record_model_status
from ..auth import ADMIN_ONLY, CURRENT_USER, visible_owners
from ..export import ExportJob, Kind, build
from . import audit, guidelines, metadata, sections, templates
from . import storage as db
from .export import export_report
from .model_client import Client, ModelError, config, model_configured
from .models import (
    AppliedChoice,
    EvidenceInput,
    MappingUpdate,
    MetadataUpdate,
    ResearchQuery,
    ReviewRequest,
    RulePack,
)
from .parser import parse_document
from .presentation import LEVELS, present_report, suggestion_level
from .research import redact, search_crossref

logger = logging.getLogger(__name__)
executor = ThreadPoolExecutor(max_workers=2)
metadata_executor = ThreadPoolExecutor(max_workers=2)
metadata_lock = threading.RLock()
_metadata_futures = {}
run_lock = threading.RLock()

router = APIRouter(prefix="/api/review")


def init_storage(path):
    # Review data lives under the app's own state directory, never a process-wide default.
    db.DATA = Path(path).resolve()
    db.init()
    for rule in templates.builtins():
        old = db.get("rule", rule["id"])
        if old and all(old.get(k) == rule[k] for k in ("name", "scope_note", "checks")):
            continue
        # Built-in examples change only with code; each change is a new readable version.
        publish(rule, old)


def publish(data, old):
    data["version"] = (old["version"] + 1) if old else 1
    db.save("rule_version", {
        "id": f'{data["id"]}-v{data["version"]}',
        **{k: v for k, v in data.items() if k != "id"},
        "rule_id": data["id"],
    })
    return db.save("rule", data)


def require(kind, id):
    value = db.get(kind, id)
    if not value:
        raise HTTPException(404, "记录不存在。")
    return value


# Review templates (D-20261028-1): shared ones ("" owner: built-in, earlier, or an administrator's) are
# everyone's to read and use and the administrator's to change; every account also keeps its own,
# seen and changed by that account only.
def account(request: Request) -> tuple[str, str]:
    return request.state.user[0], request.state.user[1]


def rule_visible(rule: dict, request: Request) -> bool:
    return rule.get("owner", "") in ("", account(request)[0])


def rule_editable(rule: dict, request: Request) -> bool:
    username, role = account(request)
    return rule.get("owner", "") == ("" if role == "admin" else username)


def visible_rule(id: str, request: Request) -> dict:
    rule = require("rule", id)
    if not rule_visible(rule, request):
        raise HTTPException(404, "记录不存在。")
    return rule


def public_doc(doc):
    return {k: v for k, v in doc.items() if k not in ("pages", "path", "blocks")}


def blank(value):
    return value in (None, "", [])


def extract_document_metadata(id, revision):
    def progress(index, total):
        with metadata_lock:
            current = require("document", id)
            current["metadata_extraction"].update(stage_label=f"模型提取基本信息 · {index}/{total} 块")
            db.save("document", current)

    try:
        doc = require("document", id)
        result = metadata.extract(doc, progress=progress)
        with metadata_lock:
            current = require("document", id)
            result["extraction"]["finished_at"] = db.now()
            suggested = result["metadata"]
            if current.get("confirmed_at") or current.get("metadata_revision", 0) != revision:
                # Confirmed or edited values are never replaced; differences stay as suggestions.
                differ = [f for f, v in suggested.items() if not blank(v) and current["metadata"].get(f) != v]
                result["extraction"]["notes"].append(
                    "已保留人工确认或修改的字段；模型建议仅作参考" + (f"，与当前值不同：{'、'.join(differ)}。" if differ else "。"))
            else:
                # Unconfirmed: fill empty fields only, so earlier manual entry survives a re-run.
                current["metadata"] = {**current["metadata"], **{f: v for f, v in suggested.items()
                                                                if not blank(v) and blank(current["metadata"].get(f))}}
            current["metadata_extraction"] = {**result["extraction"], "suggested_metadata": result["metadata"]}
            db.save("document", current)
    except Exception as e:
        with metadata_lock:
            current = require("document", id)
            current["metadata_extraction"] = {
                "status": "failed",
                "method": "model",
                "error": str(e) if isinstance(e, ModelError) else "基本信息提取失败，文件已保存；可重试或手工填写。",
                "finished_at": db.now(),
            }
            db.save("document", current)


def start_metadata(id):
    with metadata_lock:
        doc = require("document", id)
        if doc.get("metadata_extraction", {}).get("status") == "running":
            return public_doc(doc)
        if not model_configured():
            doc["metadata_extraction"] = {
                "status": "unavailable", "method": "model",
                "error": "审查模型尚未配置，未执行模型提取。可配置后重试或手动填写。",
            }
            db.save("document", doc)
            return public_doc(doc)
        revision = doc.get("metadata_revision", 0)
        doc["metadata_extraction"] = {"status": "running", "method": "model", "stage_label": "等待模型读取申请书"}
        db.save("document", doc)
        _metadata_futures[id] = metadata_executor.submit(extract_document_metadata, id, revision)
    return public_doc(require("document", id))


def ingest(path, name, id=None):
    parsed = parse_document(path, extract_fields=False)
    id = id or uuid.uuid4().hex
    doc = {
        **parsed, "id": id, "filename": name, "path": str(path), "created_at": db.now(),
        "page_count": len(parsed["pages"]), "metadata_revision": 0,
    }
    db.save("document", doc)
    return start_metadata(id)


@router.get("/health")
def health(request: Request):
    settings = config()
    return {
        "model_status": read_model_status(request.app.state.settings, connection=settings),
        "ok": True,
        "app_id": "dox-agent-review",
        "model_configured": model_configured(),
        "model_name": settings["model"],
        "provider": "OpenAI 兼容模型服务",
    }


@router.post("/model/test")
def test_connection(request: Request):
    if not model_configured():
        raise HTTPException(400, "请先配置 MODEL_API_KEY（或 REVIEW_MODEL_*）。")
    client = Client()
    started = time.monotonic()
    try:
        client.ask("00_plan", {
            "sources": [],
            "note": "连接测试，不包含指南。返回 JSON：空 checks 数组、空 notes 数组。",
        })
        state = record_model_status(request.app.state.settings,
                                    {"ok": True, "latency_ms": round((time.monotonic()-started)*1000)},
                                    source="review", connection=client.settings)
        return {"ok": True, "model_status": state, "model": client.settings["model"], "message": "模型连接及 JSON 输出测试成功。"}
    except ModelError as e:
        state = record_model_status(request.app.state.settings,
                                    {"ok": False, "error": str(e), "latency_ms": round((time.monotonic()-started)*1000)},
                                    source="review", connection=client.settings)
        raise HTTPException(502, state["error"]) from e


@router.get("/documents")
def documents():
    return [public_doc(d) for d in db.all_items("document")]


async def persist_upload(file: UploadFile, folder: str):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in (".pdf", ".doc", ".docx", ".md", ".txt"):
        raise HTTPException(400, "仅支持 PDF、DOC、DOCX、Markdown 和 TXT。")
    id = uuid.uuid4().hex
    path = db.DATA / folder / (id + suffix)
    path.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    try:
        with path.open("wb") as target:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > 30 * 1024 * 1024:
                    raise HTTPException(413, "文件请控制在 30 MB 以内。")
                target.write(chunk)
        if size == 0:
            raise HTTPException(400, "文件为空。")
    except Exception:
        path.unlink(missing_ok=True)
        raise
    finally:
        await file.close()
    return id, path


@router.post("/documents")
async def upload_document(file: UploadFile = File(...)):
    name = Path(file.filename or "申请书").name
    id, path = await persist_upload(file, "uploads")
    try:
        return await run_in_threadpool(ingest, path, name, id)
    except Exception as e:
        path.unlink(missing_ok=True)
        raise HTTPException(400, str(e) if isinstance(e, ValueError) else "文件无法解析，请检查是否为完整且未加密的 PDF / DOCX。") from e


@router.get("/documents/{id}")
def document(id: str):
    return public_doc(require("document", id))


@router.post("/documents/{id}/extract")
def reextract_document(id: str):
    return start_metadata(id)


@router.patch("/documents/{id}")
def update_document(id: str, meta: MetadataUpdate):
    with metadata_lock:
        doc = require("document", id)
        doc["metadata"] = meta.model_dump(mode="json")
        doc["metadata"]["organizations"] = list(dict.fromkeys(n.strip() for n in meta.organizations if n.strip()))
        doc["confirmed_at"] = db.now()
        doc["metadata_revision"] = doc.get("metadata_revision", 0) + 1
        db.save("document", doc)
        return public_doc(doc)


@router.get("/documents/{id}/pages")
def pages(id: str):
    return require("document", id)["pages"]


@router.get("/documents/{id}/file")
def original(id: str):
    doc = require("document", id)
    media = {"pdf": "application/pdf", "doc": "application/msword", "md": "text/markdown; charset=utf-8",
             "txt": "text/plain; charset=utf-8"}.get(doc["kind"], "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    return FileResponse(doc["path"], media_type=media, content_disposition_type="inline", filename=doc["filename"])


@router.get("/rules")
def rules(request: Request):
    return [rule for rule in db.all_items("rule") if rule_visible(rule, request)]


@router.post("/rules")
def save_rule(rule: RulePack, request: Request):
    data = rule.model_dump(mode="json")
    if data["id"].startswith("builtin-") or data["source_kind"] == "builtin":
        raise HTTPException(403, "内置模版只读，请复制后编辑。")
    old = db.get("rule", rule.id)
    if old and not rule_editable(old, request):
        raise HTTPException(403 if rule_visible(old, request) else 404,
                            "共享模版由管理员维护，请复制后编辑为自己的模版。" if rule_visible(old, request) else "记录不存在。")
    username, role = account(request)
    data["owner"] = old.get("owner", "") if old else ("" if role == "admin" else username)
    if old and old.get("kind") and old["kind"] != data["kind"]:
        raise HTTPException(422, "已保存模版不能改变审查类型，请另存为新模版。")
    known = [c["original"] for v in db.all_items("rule_version") for c in v.get("checks", []) if c.get("original")]
    templates.preserve_origins(data, old, known)
    if data["confirmed"]:
        try:
            templates.validate_enabled(data)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
    return publish(data, old)


@router.delete("/rules/{id}")
def delete_rule(id: str, request: Request):
    """删除 a template (query 2026-1014 1737): it leaves the list and the workbench; reviews already run
    keep the version they used. Built-in templates are read only; a shared template is the
    administrator's to delete, an account's own template that account's (D-20261028-1)."""
    rule = visible_rule(id, request)
    if id.startswith("builtin-") or rule.get("source_kind") == "builtin":
        raise HTTPException(403, "内置模版不能删除。")
    if not rule_editable(rule, request):
        raise HTTPException(403, "共享模版由管理员维护。")
    rule["archived"] = True
    db.save("rule", rule)
    return {"id": id, "archived": True}


def applied_rules():
    """The template each review kind starts from (query 2026-1021 1629 应用): set by an administrator
    for everyone. A choice that is no longer usable — deleted, back to draft, or another kind — reads
    as none, so the workbench falls back to the built-in template instead of offering a broken one."""
    stored = db.get("applied", "default") or {}
    result = {}
    for kind in ("formal", "professional"):
        rule = db.get("rule", stored.get(kind) or "")
        result[kind] = rule["id"] if rule and rule.get("kind") == kind and rule.get("confirmed") and not rule.get("archived") else None
    return result


@router.get("/applied")
def applied():
    return applied_rules()


@router.put("/applied", dependencies=ADMIN_ONLY)
def apply_rule(choice: AppliedChoice):
    """应用 / 不应用: from now on new reviews of this kind start with the template; reviews already
    run keep the version they used. ``rule_id`` null returns the kind to the built-in template."""
    if choice.rule_id:
        rule = require("rule", choice.rule_id)
        if rule.get("kind") != choice.kind:
            raise HTTPException(422, "模版类型与审查类型不一致。")
        if rule.get("archived"):
            raise HTTPException(422, "模版已删除，不能应用。")
        if rule.get("owner", ""):
            raise HTTPException(422, "个人模版只供本人选用，不能设为所有人的默认模版。")
        if not rule.get("confirmed"):
            raise HTTPException(422, "草稿模版需先核对并启用，才能应用。")
    stored = db.get("applied", "default") or {"id": "default"}
    stored[choice.kind] = choice.rule_id
    db.save("applied", stored)
    return applied_rules()


@router.get("/rules/{id}/versions/{version}")
def rule_version(id: str, version: int, request: Request):
    visible_rule(id, request)
    return require("rule_version", f"{id}-v{version}")


def proposal_blocks(doc):
    if "blocks" not in doc:
        raise HTTPException(409, "该申请书在章节识别功能之前上传，请重新上传以识别章节。")
    return doc["blocks"]


@router.get("/documents/{id}/mappings")
def mappings(id: str, rule_id: str, request: Request):
    doc, rule = require("document", id), visible_rule(rule_id, request)
    blocks = proposal_blocks(doc)
    saved = db.get("mapping", f"{id}:{rule_id}") or {}
    return {"rule_id": rule_id, "rule_version": rule["version"], "revision": saved.get("revision", 0),
            "saved_at": saved.get("saved_at"), "algorithm": sections.ALGORITHM_NOTE,
            "mappings": sections.effective(blocks, rule, saved),
            "blocks": [{"id": b["id"], "page": b["page"], "level": b["level"], "image": b.get("image", False),
                        "text": b["text"][:160]} for b in blocks]}


@router.put("/documents/{id}/mappings")
def save_mappings(id: str, update: MappingUpdate, request: Request):
    doc, rule = require("document", id), visible_rule(update.rule_id, request)
    blocks = {b["id"] for b in proposal_blocks(doc)}
    key = f"{id}:{update.rule_id}"
    saved = db.get("mapping", key) or {}
    if update.revision != saved.get("revision", 0):
        raise HTTPException(409, "章节对应已在其他页面修改，请刷新后再保存。")
    if update.rule_version != rule["version"]:
        raise HTTPException(409, "模版已更新，请刷新后重新核对章节。")
    targets = {c["id"]: c["execution"]["section"] for c in sections.section_checks(rule)}
    for row in update.mappings:
        if row.check_id not in targets or not set(row.block_ids) <= blocks or (row.missing and row.block_ids):
            raise HTTPException(422, "章节对应包含未知条目或文本块。")
    chosen = {row.check_id: row for row in update.mappings}
    record = {"id": key, "document_id": id, "rule_id": update.rule_id, "rule_version": rule["version"],
              "revision": update.revision + 1, "saved_at": db.now(),
              "targets": {k: v for k, v in targets.items() if k in chosen},
              "mappings": [row.model_dump() for row in chosen.values()]}
    db.save("mapping", record)
    return mappings(id, update.rule_id, request)


@router.post("/rules/validate")
def validate_rule(rule: RulePack):
    return rule.model_dump(mode="json")


@router.post("/guidelines/plan")
async def plan_guidelines(request: Request, files: list[UploadFile] = File(...), kind: str = Form("formal")):
    if not model_configured():
        raise HTTPException(400, "请先配置审查模型，检查清单由大模型生成。")
    if not 1 <= len(files) <= 5:
        raise HTTPException(400, "每次请上传1至5份相关指南。")
    documents = []
    for file in files:
        name = Path(file.filename or "指南").name
        gid, path = await persist_upload(file, "guidelines")
        try:
            parsed = await run_in_threadpool(parse_document, path)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        guide = {**parsed, "id": gid, "filename": name, "path": str(path)}
        db.save("guideline", guide)
        documents.append(guide)
    try:
        if kind not in ("formal", "professional"):
            raise HTTPException(422, "请选择形式或专业模版。")
        draft = await run_in_threadpool(guidelines.generate, documents, kind)
        username, role = account(request)
        draft["owner"] = "" if role == "admin" else username
        return publish(draft, None)
    except ModelError as e:
        raise HTTPException(502, str(e)) from e


@router.get("/guidelines/{id}/file")
def guideline_file(id: str):
    guide = require("guideline", id)
    return FileResponse(guide["path"], filename=guide["filename"])




EVIDENCE_TEXT = 6000


@router.get("/evidence")
def evidence():
    # Uploaded files keep their page text for preview; the list stays light.
    return [{k: v for k, v in item.items() if k not in ("pages", "path")} for item in db.all_items("evidence")]


@router.post("/evidence/upload")
async def upload_evidence(file: UploadFile = File(...), published: str = Form(""), title: str = Form("")):
    """A local document as evidence (query 2026-1013 1520): the client network is restricted, so
    local files come first. Its extracted text is what the reviewer model reads."""
    from datetime import date
    if published:
        try:
            date.fromisoformat(published)
        except ValueError:
            raise HTTPException(422, "发表日期格式应为 YYYY-MM-DD") from None
    name = Path(file.filename or "文献").name
    ident, path = await persist_upload(file, "evidence")
    try:
        parsed = await run_in_threadpool(parse_document, path, False)
    except Exception as e:
        path.unlink(missing_ok=True)
        raise HTTPException(400, str(e) if isinstance(e, ValueError) else "文件无法解析，请检查是否为完整且未加密的文件。") from None
    text = "\n".join(page["text"] for page in parsed["pages"]).strip()
    item = db.save("evidence", {
        "id": ident, "title": (title.strip() or Path(name).stem)[:400], "published": published or None, "url": "",
        "summary": text[:EVIDENCE_TEXT], "keywords": [], "filename": name, "path": str(path), "pages": parsed["pages"],
        "origin": "本地文件 · " + name + " · 内容待人工核实", "verified": False,
    })
    return {k: v for k, v in item.items() if k not in ("pages", "path")}


@router.get("/evidence/{id}/pages")
def evidence_pages(id: str):
    item = require("evidence", id)
    if not item.get("pages"):
        raise HTTPException(404, "这条证据没有本地文件")
    return item["pages"]


@router.get("/evidence/{id}/file")
def evidence_file(id: str):
    item = require("evidence", id)
    if not item.get("path"):
        raise HTTPException(404, "这条证据没有本地文件")
    return FileResponse(item["path"], filename=item["filename"])


@router.post("/evidence")
def add_evidence(item: EvidenceInput):
    return db.save("evidence", {
        "id": uuid.uuid4().hex,
        **item.model_dump(mode="json"),
        "origin": "用户录入 · 内容待人工核实",
        "verified": False,
    })


@router.post("/research")
def research(q: ResearchQuery):
    try:
        return search_crossref(q.query, q.cutoff.isoformat())
    except Exception:
        raise HTTPException(502, "公开文献检索暂不可用。可改用本地证据或手动录入，不影响规范审核。") from None


STAGES = audit.STAGES


def run_review(id, doc, rule, req, evidence, settings):
    run = require("run", id)

    def progress(step, label=None):
        order = [0, 1, 2, 4] if req["kind"] == "formal" else [0, 3, 4]
        run.update(stage=order.index(step) if step in order else 0, stage_label=label or STAGES[step])
        db.save("run", run)

    try:
        run.update(status="running", stage_label="整理申请书并准备审查")
        db.save("run", run)
        # Upload may still be extracting metadata. Queue the task immediately, then
        # reuse that extraction; changes made by the user after submission do not enter this run.
        materials = doc.pop("_materials", [])
        prepared = []
        for material in materials:
            future = _metadata_futures.get(material["id"])
            if future and material.get("metadata_extraction", {}).get("status") == "running":
                future.result(timeout=240)
                current = require("document", material["id"])
                if current.get("metadata_revision", 0) == material.get("metadata_revision", 0):
                    material = {**material, "metadata": current["metadata"],
                                "metadata_extraction": current.get("metadata_extraction", {})}
            prepared.append(material)
        if prepared:
            refreshed = material_bundle(prepared[0], prepared[1] if len(prepared) > 1 else None)
            doc.update(metadata=refreshed["metadata"], field_conflicts=refreshed["field_conflicts"])
            run["document"] = public_doc(prepared[0])
            if len(prepared) > 1:
                run["information_sheet"] = public_doc(prepared[1])
        doc["metadata"]["title"] = doc["metadata"].get("title") or Path(run["document"]["filename"]).stem
        run["document"]["metadata"]["title"] = doc["metadata"]["title"]
        client = Client()
        run["audit"] = {"provider": "OpenAI 兼容模型服务", "model": client.settings["model"], "calls": client.calls}
        guides = [require("guideline", gid) for gid in rule.get("guideline_ids", [])]
        local_count = 0
        if req["kind"] == "professional":
            from dataclasses import replace
            from urllib.parse import urlencode

            from ..intelligence import corpus_knowledge
            from ..retrieval import RetrievalConfig, assemble_reports
            project_evidence = []
            # The chosen library's most similar reports are read in full as the comparison set.
            wanted = req["reference_count"]
            knowledge = corpus_knowledge(settings, req["corpus_ids"])
            query = str(doc["metadata"].get("title") or "申报技术方案") + " " + doc.get("proposal_text", "")[:2400]
            # Fill to the requested count by score; weaker matches are flagged partial by retrieval.
            base = RetrievalConfig()
            config = replace(base, min_reports={**base.min_reports, "task2": wanted},
                             max_reports={**base.max_reports, "task2": wanted})
            matches = knowledge.retrieve(query, task_id="task2", config=config)
            context = assemble_reports(matches.reports[:wanted], knowledge.read_markdown,
                                       total_tokens=wanted * 4000, report_tokens=4000)
            for report in context.reports:
                source = next((m for m in matches.reports if m.doc.doc_id == report["doc"].doc_id), None)
                if source:
                    project_evidence.append({"id": "project:" + source.corpus_id + ":" + source.doc.doc_id,
                                     "kind": "project", "title": source.doc.title, "published": None,
                                     "summary": redact(report["markdown"]), "project_period": [source.doc.year_from, source.doc.year_to],
                                     "url": "/api/documents/" + source.doc.doc_id + "/markdown?" + urlencode({"corpus": source.corpus_id, "version": source.doc.version}),
                                     "version": source.doc.version, "doc_id": source.doc.doc_id, "corpus_id": source.corpus_id})
            policy_evidence = [{"id": "policy:" + g["id"], "kind": "policy", "title": g["filename"],
                                "published": None, "summary": redact("\n".join(p["text"] for p in g["pages"])[:8000]),
                                "url": "/api/review/guidelines/" + g["id"] + "/file"} for g in guides]
            evidence = project_evidence + policy_evidence + evidence
            local_count = len(project_evidence)
        cutoff = req["cutoff_date"] or db.now()[:10]
        run.update(audit.review(doc, rule, evidence, cutoff, progress, client, guides, kind=req["kind"], mode=req["mode"]))
        if req["kind"] == "professional":
            run["technical"]["local_matches"] = local_count
            run["audit"]["limitations"].append("项目区间不代表发表时间；未检索到相近项目不等于原创。规划符合性需要提供有效政策原文。")
            if local_count < req["reference_count"]:
                run["audit"]["limitations"].insert(0, f"对照资料库中仅检索到 {local_count} 篇相近报告（设定 {req['reference_count']} 篇），对比范围相应缩小。")
        run["source_locations"] = doc["source_locations"]
        counts = {status: sum(f["status"] == status for f in run["findings"]) for status in ["pass", "issue", "warning", "pending", "na"]}
        run.update(status="completed", summary=counts, finished_at=db.now())
        db.save("run", run)
        output = db.DATA / "reports" / id
        output.mkdir(parents=True, exist_ok=True)
        (output / "report.json").write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        logger.warning("Review failed: %s", type(e).__name__)
        message = str(e) if isinstance(e, ModelError) else "模型结果结构或审核过程异常，未形成完整报告，请检查材料后重试。"
        run.update(status="failed", error=message, finished_at=db.now())
        db.save("run", run)


def material_bundle(proposal, sheet):
    from copy import deepcopy
    merged = deepcopy(proposal)
    merged["proposal_text"] = "\n".join(p["text"] for p in proposal["pages"])
    merged["proposal_pages"] = len(proposal["pages"])
    merged["information_sheet_present"] = sheet is not None
    # Only human-confirmed values feed program checks; an unconfirmed file contributes nothing.
    merged["metadata"] = dict(proposal["metadata"]) if proposal.get("confirmed_at") else {}
    merged.pop("confirmed_at", None)
    if proposal.get("confirmed_at"):
        merged["confirmed_at"] = proposal["confirmed_at"]
    merged["pages"], merged["source_locations"], merged["field_conflicts"] = [], {}, []
    for doc in [proposal] + ([sheet] if sheet else []):
        for page in doc["pages"]:
            number = len(merged["pages"]) + 1
            merged["pages"].append({**page, "page": number})
            merged["source_locations"][str(number)] = {"file_id": doc["id"], "source_page": page["page"],
                                                       "kind": doc["kind"], "filename": doc["filename"]}
    if sheet and sheet.get("confirmed_at"):
        # Conflicting fields do not acquire a "latest file wins" interpretation; empty is no value.
        for field, value in sheet["metadata"].items():
            previous = merged["metadata"].get(field)
            if field == "title" or blank(value):
                continue
            if not blank(previous) and previous != value:
                merged["field_conflicts"].append(field)
                merged["metadata"][field] = None
            else:
                merged["metadata"][field] = value
        merged["confirmed_at"] = merged.get("confirmed_at") or sheet["confirmed_at"]
    return merged

@router.post("/runs")
def new_run(req: ReviewRequest, request: Request):
    doc = require("document", req.document_id)
    sheet = require("document", req.information_sheet_id) if req.information_sheet_id else None
    if sheet and sheet["id"] == doc["id"]:
        raise HTTPException(422, "正文和信息表须分别指定，不能用同一文件冒充两份材料")
    current = visible_rule(req.rule_id, request)
    if current.get("kind") != req.kind:
        raise HTTPException(422, "模版类型与审查任务不一致，请选择对应类型的模版")
    if req.rule_version != current["version"]:
        raise HTTPException(409, "模版已更新，请刷新后确认使用最新保存的版本")
    rule = {**require("rule_version", f"{req.rule_id}-v{req.rule_version}"), "id": req.rule_id}
    if not rule.get("confirmed"):
        raise HTTPException(400, "请先保存并启用模版")
    try:
        templates.validate_enabled(rule)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    if not model_configured():
        raise HTTPException(400, "审查模型尚未配置")
    if req.kind == "professional":
        from ..agent.corpora import scan_corpora
        libraries = {c.id: c for c in scan_corpora(request.app.state.settings)}
        if req.corpus_ids[0] not in libraries or libraries[req.corpus_ids[0]].missing:
            raise HTTPException(422, "对照资料库不存在或目录已缺失，请重新选择")
    # Only explicitly chosen literature is read; an empty choice adds none from the stock.
    # The reviewer reads title, date and text summary; page copies and local paths stay out.
    items = [{k: v for k, v in e.items() if k not in ("pages", "path")} for e in db.all_items("evidence") if e["id"] in req.evidence_ids]
    if len(items) != len(req.evidence_ids):
        raise HTTPException(422, "所选文献不存在，请刷新后重新选择")
    ident = uuid.uuid4().hex
    data = req.model_dump(mode="json")
    bundle = material_bundle(doc, sheet)
    bundle["_materials"] = [doc] + ([sheet] if sheet else [])
    mapping = db.get("mapping", f"{doc['id']}:{req.rule_id}") or {}
    rows = sections.effective(doc.get("blocks", []), rule, mapping) if req.kind == "formal" else []
    for row in rows:
        if row["status"] == "found" and row.get("selected", {}).get("complete"):
            row["status"] = "automatic"  # Unique, completely read range needs no extra confirmation click.
    bundle["blocks"] = doc.get("blocks", [])
    bundle["section_mappings"] = {r["check_id"]: r for r in rows}
    run = {"id": ident, "created_at": db.now(), "created_by": CURRENT_USER.get(), "status": "queued", "stage": 0,
           "stage_label": "等待生成报告", "request": data, "rule": rule, "document": public_doc(doc),
           "information_sheet": public_doc(sheet) if sheet else None, "findings": [],
           "mappings": {"revision": mapping.get("revision", 0),
                        "rows": [{k: v for k, v in r.items() if k != "candidates"} for r in rows]},
           "evidence_selection": {"corpus_ids": req.corpus_ids, "evidence_ids": req.evidence_ids},
           "source_locations": bundle["source_locations"],
           "input_versions": [{"file_id": d["id"], "sha256": hashlib.sha256(Path(d["path"]).read_bytes()).hexdigest(), "metadata_revision": d.get("metadata_revision", 0)}
                              for d in [doc] + ([sheet] if sheet else [])]}
    with run_lock:
        if sum(r["status"] in ("queued", "running") for r in db.all_items("run")) >= 20:
            raise HTTPException(429, "任务队列已满，请稍后再提交")
        db.save("run", run)
        executor.submit(run_review, ident, bundle, rule, data, items, request.app.state.settings)
    return run


# What a list row needs; the findings, evidence and audit stay on /runs/{id} (节点审查 C1: the list was
# polled with every run's full analysis, about 70 KB a run).
LIST_FIELDS = ("id", "status", "stage", "stage_label", "error", "created_at", "finished_at", "request", "summary",
               "created_by")


def _list_row(run: dict) -> dict:
    row = {key: run[key] for key in LIST_FIELDS if key in run}
    document = run.get("document") or {}
    row["document"] = {key: document.get(key) for key in ("id", "filename", "metadata")}
    rule = run.get("rule") or {}
    row["rule"] = {key: rule.get(key) for key in ("id", "name", "version", "kind")}
    if run.get("status") == "completed":
        items = run.get("findings", []) + (run.get("technical") or {}).get("cards", [])
        levels = [suggestion_level(item) for item in items]
        row["levels"] = {key: levels.count(key) for key in LEVELS} | {"pending": sum(i.get("status") == "pending" for i in items)}
    return row


@router.get("/runs")
def runs(request: Request, scope: str = "mine"):
    """The signed-in account's reviews (query 2026-1023 1044), see auth.visible_owners."""
    owners = visible_owners(request, scope)
    return [_list_row(r) for r in db.all_items("run") if owners is None or (r.get("created_by") or "") in owners]


def readable_run(id: str, request: Request) -> dict:
    """A review run after authorisation (High#2, 2026-11-05).

    ``require`` only answers "does this record exist"; it is shared with rules, documents and
    templates, whose visibility differs, so it is deliberately left alone. A run is readable by the
    account recorded on it or by an administrator, and a run from before authorship was recorded
    belongs to the administrator — the same ownerless rule the rest of the application follows.
    """
    run = require("run", id)
    username, role = request.state.user[:2]
    owner = run.get("created_by") or ""
    if not (owner == username or (role == "admin" and not owner) or role == "admin" and owner == username):
        raise HTTPException(403, "这次审查属于其他账户。")
    return run


@router.get("/runs/{id}")
def run(id: str, request: Request):
    return present_report(readable_run(id, request))


@router.get("/runs/{id}/export/{kind}")
def download(id: str, kind: str, request: Request):
    # Authorisation first: a refused export must not create the output directory or write a file.
    run = readable_run(id, request)
    if run["status"] != "completed":
        raise HTTPException(409, "审核尚未完成。")
    output = db.DATA / "reports" / id
    output.mkdir(parents=True, exist_ok=True)
    if kind == "docx":
        # 一期：审核报告也只出带水印 PDF（2026-12-02）。
        path = export_report(run, output / "report.docx")
        profile = profile_of(request.app, request)
        current = access_store_of(request.app)
        job = ExportJob(kind=Kind.DOCUMENT, profile=profile, title="申请书预审报告",
                        data=path.read_bytes(), suffix=".docx",
                        template=current.watermark()["template"] if current else DEFAULT_TEMPLATE,
                        style=current.watermark()["style"] if current else None)
        try:
            result = build(job)
        except ValueError as exc:
            raise HTTPException(415, "审核报告无法转为 PDF，已拒绝导出") from exc
        if current and profile:
            current.audit(profile.username, "review_export", "review", id, "pdf")
        return Response(result.data, media_type=result.media_type, headers=result.headers)
    if kind == "json":
        path = output / "report.json"
        path.write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
        return FileResponse(path, filename="审核结果.json")
    raise HTTPException(404, "不支持该导出格式。")

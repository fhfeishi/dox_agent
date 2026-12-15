"""Permission API: profile, labels, access requests, audit, settings."""

import asyncio
import time
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..access import titles
from ..access.model import (
    ADMIN_LABELS,
    BUILTIN_ADMINS,
    DEPARTMENTS,
    ORGANISATION_FREE_POSTS,
    POST_LABELS,
    POSTS,
    SECTIONS,
    Profile,
    capabilities,
    section_name,
)
from ..access.request import corpus_visible
from ..agent.corpora import scan_corpora


class LabelBody(BaseModel):
    doc_id: str = Field(min_length=4, max_length=80)
    department_id: str | None = None
    section_id: str | None = None
    classified: bool = False
    reason: str = Field(default="", max_length=200)


class RequestBody(BaseModel):
    doc_ids: list[str] = Field(min_length=1, max_length=20)
    days: int = 15
    reason: str = Field(min_length=1, max_length=400)
    kind: str = "normal"
    renew_of: str | None = None


class DecideBody(BaseModel):
    approve: bool
    note: str = Field(default="", max_length=400)


class NewAccountBody(BaseModel):
    username: str = Field(min_length=1, max_length=40)
    password: str = Field(default="123456", max_length=256)
    account_class: Literal["business", "admin"]
    post: str | None = None
    admin_role: str | None = None
    department_id: str | None = None
    section_id: str | None = None
    note: str = Field(default="", max_length=200)


class AccountPatch(BaseModel):
    password: str | None = Field(default=None, max_length=256)
    post: str | None = None
    department_id: str | None = None
    section_id: str | None = None
    disabled: bool | None = None


def _section_ids(current, department_id: str) -> set[str]:
    return {item["id"] for dept in current.org() if dept["id"] == department_id for item in dept["sections"]}


def _validate_profile(current, body: NewAccountBody) -> None:
    if body.account_class == "admin":
        raise HTTPException(422, "系统管理员、授权管理员、安全审计员是初始账户，不能在界面新建")
    if body.post not in POSTS:
        raise HTTPException(422, "业务账户必须选择岗位")
    if body.post in ORGANISATION_FREE_POSTS:
        if body.department_id not in (None, "") or body.section_id not in (None, ""):
            raise HTTPException(422, "大领导不划部门与科室")
        return
    if body.department_id not in DEPARTMENTS:
        raise HTTPException(422, "业务账户必须选择部门")
    if body.post == "leader":
        if body.section_id not in (None, ""):
            raise HTTPException(422, "部门领导不划科室")
    elif body.section_id not in _section_ids(current, body.department_id):
        raise HTTPException(422, "科室不属于该部门")
    if body.admin_role:
        raise HTTPException(422, "业务账户不能带管理角色")


def _legacy_role(body: NewAccountBody) -> str:
    if body.account_class == "admin":
        return "admin"
    return "leader" if body.post in ("leader", "chief", "agency") else "user"


def _profile(request: Request):
    return request.app.state.access.profile(request.state.user[0])


def install(app, ctx):
    router = APIRouter()
    store = app.state.access

    @router.get("/api/access/me")
    def me(request: Request):
        profile = _profile(request)
        return {
            "username": profile.username,
            "class": profile.account_class,
            "post": profile.post,
            "post_label": POST_LABELS.get(profile.post or "", ""),
            "admin_role": profile.admin_role,
            "admin_label": ADMIN_LABELS.get(profile.admin_role or "", ""),
            "department_id": profile.department_id,
            "department": DEPARTMENTS.get(profile.department_id or "", ""),
            "section_id": profile.section_id,
            "section": next((name for sid, name, _ in SECTIONS.get(profile.department_id or "", [])
                             if sid == profile.section_id), ""),
            "interface": store.interface_of(profile),
            "type_label": store.type_label(profile),
            "capabilities": capabilities(profile),
        }

    @router.get("/api/access/card")
    async def card(request: Request):
        """右上角用户卡片：身份、可读范围、申请与授权的实况，一处看全。"""
        profile = _profile(request)
        now = time.time()
        mine = store.requests(requester=profile.username)
        active = [item for item in store.all_grants(active_only=True)
                  if item["account"] == profile.username]
        expiring = [item for item in active if item["until"] - now <= 7 * 86400]
        section = next((sec["name"] for dept in store.org() if dept["id"] == profile.department_id
                        for sec in dept["sections"] if sec["id"] == profile.section_id), "")
        recent_titles = await asyncio.to_thread(
            titles.resolve, store, ctx, sorted({item["doc_id"] for item in active[:5]}))
        return {
            "username": profile.username,
            "type_label": store.type_label(profile),
            "interface": store.interface_of(profile),
            "capabilities": capabilities(profile),
            "department": DEPARTMENTS.get(profile.department_id or "", ""),
            "section": section,
            "post_label": POST_LABELS.get(profile.post or "", ""),
            "admin_label": ADMIN_LABELS.get(profile.admin_role or "", ""),
            "admin_role": profile.admin_role,
            "stats": {
                "pending": sum(1 for item in mine
                               if item["state"] in ("pending", "pending_leader", "pending_aut")),
                "granted": sum(1 for item in mine if item["state"] == "granted"
                               and store.any_active_grant(item["requester"], item["doc_ids"])),
                "rejected": sum(1 for item in mine if item["state"] == "rejected"),
                "expired": sum(1 for item in mine if item["state"] == "expired"),
                "revoked": sum(1 for item in mine if item["state"] == "granted"
                               and not store.any_active_grant(item["requester"], item["doc_ids"])),
                "documents": len(active),
                "expiring": len(expiring),
            },
            "recent": [{**grant_row(item, holder_name=profile.username, doc_titles=recent_titles),
                        "days_left": max(0, int((item["until"] - now) // 86400))}
                       for item in sorted(active, key=lambda row: row["until"])[:5]],
            "requests": mine[:5],
        }

    @router.get("/api/access/org")
    def org(request: Request):
        """组织面板专用：含每个科室的精确文档数。只有系统管理员能看——8 份的科室报出「8」"""
        if _profile(request).admin_role != "sys":
            raise HTTPException(403, "只有系统管理员可以查看组织与科室计数")
        return {"departments": store.org()}

    class SectionSpec(BaseModel):
        name: str = Field(min_length=1, max_length=40)
        type: Literal["tech", "publicity"] = "tech"

    class DepartmentBody(BaseModel):
        name: str = Field(min_length=1, max_length=60)
        corpus_name: str = Field(min_length=1, max_length=120)
        sections: list[SectionSpec] = Field(default_factory=list, max_length=12)

    class SectionBody(BaseModel):
        department_id: str
        name: str = Field(min_length=1, max_length=60)
        type: Literal["tech", "publicity"] = "tech"

    class OrgPatch(BaseModel):
        name: str | None = Field(default=None, min_length=1, max_length=60)
        active: bool | None = None
        department_id: str | None = None

    @router.post("/api/access/departments", status_code=201)
    async def add_department(body: DepartmentBody, request: Request):
        if _profile(request).admin_role != "sys":
            raise HTTPException(403, "只有系统管理员可以调整组织")
        if store.department_of_corpus(body.corpus_name):
            raise HTTPException(409, "这个资料库已属于其他部门")
        names = {info.name for info in await asyncio.to_thread(scan_corpora, ctx.settings)}
        if body.corpus_name not in names:
            raise HTTPException(422, "资料库不存在，请先在磁盘上建好资料库目录")
        return store.add_department(body.name, body.corpus_name, actor=_profile(request).username,
                                    sections=[(item.name, item.type) for item in body.sections] or None)

    @router.patch("/api/access/departments/{department_id}")
    def patch_department(department_id: str, body: OrgPatch, request: Request):
        if _profile(request).admin_role != "sys":
            raise HTTPException(403, "只有系统管理员可以调整组织")
        if body.name:
            store.rename_department(department_id, body.name, actor=_profile(request).username)
        return {"id": department_id}

    @router.post("/api/access/sections", status_code=201)
    def add_section(body: SectionBody, request: Request):
        if _profile(request).admin_role != "sys":
            raise HTTPException(403, "只有系统管理员可以调整组织")
        return store.add_section(body.department_id, body.name, body.type, actor=_profile(request).username)

    @router.patch("/api/access/sections/{section_id}")
    def patch_section(section_id: str, body: OrgPatch, request: Request):
        if _profile(request).admin_role != "sys":
            raise HTTPException(403, "只有系统管理员可以调整组织")
        if body.name:
            store.rename_section(section_id, body.name, actor=_profile(request).username)
        moved = 0
        if body.active is not None:
            moved = store.set_section_active(section_id, body.active, actor=_profile(request).username,
                                             department_id=body.department_id)
        return {"id": section_id, "unassigned": moved}

    @router.get("/api/access/accounts")
    def list_accounts(request: Request):
        profile = _profile(request)
        if profile.admin_role != "sys":
            raise HTTPException(403, "只有系统管理员可以管理账户")
        rows = {item["username"]: item for item in request.app.state.accounts.list()}
        for item in store.profiles():
            row = rows.setdefault(item.username, {"username": item.username, "role": "", "created": 0})
            row.update({"class": item.account_class, "post": item.post, "post_label": POST_LABELS.get(item.post or "", ""),
                        "admin_role": item.admin_role, "admin_label": ADMIN_LABELS.get(item.admin_role or "", ""),
                        "department_id": item.department_id, "department": DEPARTMENTS.get(item.department_id or "", ""),
                        "section_id": item.section_id,
                        "section": next((sec["name"] for dept in store.org()
                                         if dept["id"] == item.department_id
                                         for sec in dept["sections"] if sec["id"] == item.section_id), ""),
                        "disabled": store.disabled(item.username),
                        "type_label": store.type_label(item)})
        return {"accounts": sorted(rows.values(), key=lambda item: item["username"])}

    @router.post("/api/access/accounts", status_code=201)
    def create_account(body: NewAccountBody, request: Request):
        profile = _profile(request)
        if profile.admin_role != "sys":
            raise HTTPException(403, "只有系统管理员可以新建账户")
        _validate_profile(store, body)
        request.app.state.accounts.create(body.username, body.password, _legacy_role(body))
        store.set_profile(body.username, account_class=body.account_class, post=body.post,
                          admin_role=body.admin_role, department_id=body.department_id,
                          section_id=body.section_id)
        store.audit(profile.username, "account_create", "account", body.username, "created",
                    {"class": body.account_class, "post": body.post, "admin_role": body.admin_role,
                     "department_id": body.department_id, "section_id": body.section_id, "note": body.note})
        return {"username": body.username}

    @router.delete("/api/access/accounts/{username}")
    def delete_account(username: str, request: Request):
        profile = _profile(request)
        if profile.admin_role != "sys":
            raise HTTPException(403, "只有系统管理员可以删除账户")
        if username in BUILTIN_ADMINS:
            raise HTTPException(422, "初始管理员账户不可删除")
        if username == profile.username:
            raise HTTPException(422, "不能删除自己")
        target = store.profile(username)
        if target.is_admin:
            raise HTTPException(422, "管理员账户不可删除")
        request.app.state.accounts.delete(username)
        store.delete_profile(username)
        store.audit(profile.username, "account_delete", "account", username, "deleted", {})
        return {"username": username}

    @router.patch("/api/access/accounts/{username}")
    def patch_account(username: str, body: AccountPatch, request: Request):
        profile = _profile(request)
        if profile.admin_role != "sys":
            raise HTTPException(403, "只有系统管理员可以修改账户")
        known = {row["username"] for row in request.app.state.accounts.list()}
        if username not in known:
            raise HTTPException(404, "账户不存在")
        if username == profile.username and body.disabled:
            raise HTTPException(422, "不能停用自己")
        if username in BUILTIN_ADMINS and body.disabled is not None:
            raise HTTPException(422, "初始管理员账户不可停用")
        target = store.profile(username)
        if target.is_admin and (body.post is not None or body.department_id is not None):
            raise HTTPException(422, "管理员账户不挂岗位、部门或科室")
        if body.password is not None:
            request.app.state.accounts.change(username, body.password, None)
        if body.disabled is not None:
            store.set_disabled(username, body.disabled, actor=profile.username)
        if body.post is not None or body.department_id is not None or body.section_id is not None:
            if target.is_admin:
                raise HTTPException(422, "管理账户不挂岗位、部门或科室")
            post = body.post or target.post
            department = body.department_id or target.department_id
            if post not in POSTS or department not in {item["id"] for item in store.org()}:
                raise HTTPException(422, "岗位或部门不合法")
            if post == "leader":
                section = None
            else:
                section = body.section_id or target.section_id
                if section not in _section_ids(store, department):
                    raise HTTPException(422, "科室不属于该部门")
            store.set_profile(username, account_class="business", post=post,
                              department_id=department, section_id=section)
            request.app.state.accounts.change(username, None, "leader" if post == "leader" else "user")
        store.audit(profile.username, "account_update", "account", username, "updated",
                    body.model_dump(exclude_none=True))
        return {"username": username}

    @router.get("/api/access/labels")
    async def labels(request: Request, corpus: str | None = None, doc_ids: str = ""):
        _profile(request)
        wanted = [item for item in doc_ids.split(",") if item][:500]
        if not wanted:
            kn = await ctx.knowledge_for_request(corpus)
            wanted = [doc["doc_id"] for doc in await asyncio.to_thread(kn.current)]
        return {"labels": {doc_id: store.label(doc_id) for doc_id in wanted}}

    @router.post("/api/access/labels")
    def set_label(body: LabelBody, request: Request):
        profile = _profile(request)
        if profile.account_class != "business" or profile.post != "handler":
            raise HTTPException(403, "只有资料整理员可以设置标签")
        if body.department_id is not None and body.department_id != profile.department_id:
            raise HTTPException(403, "只能处理本科室的资料")
        existing = store.label(body.doc_id)
        if existing is not None and existing["department_id"] not in (None, profile.department_id):
            raise HTTPException(403, "只能处理本科室的资料")
        try:
            label = store.set_label(body.doc_id, department_id=body.department_id,
                                    section_id=body.section_id, classified=body.classified,
                                    actor=profile.username, reason=body.reason.strip())
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return label

    class IssueBody(BaseModel):
        doc_id: str = Field(min_length=1, max_length=120)
        kind: Literal["label", "parse", "content"]
        note: str = Field(default="", max_length=500)

    @router.post("/api/access/issues", status_code=201)
    def report_issue(body: IssueBody, request: Request):
        """上报资料问题（设计 §7.1.2）。任何登录账户都能报自己读得到的资料。"""
        profile = _profile(request)
        if not store.readable(profile, body.doc_id):
            raise HTTPException(403, "只能上报自己读得到的资料")
        try:
            issue = store.report_issue(doc_id=body.doc_id, kind=body.kind,
                                       note=body.note, reporter=profile.username)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        store.audit(profile.username, "doc_issue", body.doc_id, "issue", "report", {"kind": body.kind})
        return issue

    @router.get("/api/access/issues")
    def list_issues(request: Request, state: str = "open"):
        """问题清单。资料管理成员看本科室的，三员看全部，其他成员只看自己报的。"""
        profile = _profile(request)
        rows = store.issues(state=state if state in ("open", "resolved") else "")
        if profile.is_admin:
            return {"issues": rows}
        if profile.post == "handler":
            mine = [row for row in rows
                    if (store.label(row["doc_id"]) or {}).get("department_id") == profile.department_id]
            return {"issues": mine}
        return {"issues": [row for row in rows if row["reporter"] == profile.username]}

    @router.post("/api/access/issues/{issue_id}/resolve")
    def resolve_issue(issue_id: int, request: Request):
        """标记已解决。资料管理成员限本科室，三员不限。"""
        profile = _profile(request)
        try:
            issue = store.issue(issue_id)
        except KeyError as exc:
            raise HTTPException(404, "问题不存在") from exc
        if not profile.is_admin:
            if profile.post != "handler":
                raise HTTPException(403, "只有资料管理成员可以处理问题")
            if (store.label(issue["doc_id"]) or {}).get("department_id") != profile.department_id:
                raise HTTPException(403, "只能处理本科室资料的问题")
        resolved = store.resolve_issue(issue_id, actor=profile.username)
        store.audit(profile.username, "doc_issue", issue["doc_id"], "issue", "resolve", {})
        return resolved

    @router.get("/api/corpora/{corpus_id}/readable-sections")
    async def readable_sections(corpus_id: str, request: Request):
        """某库各科室的「可读 / 共」份数（设计 §7.4）。"""
        profile = _profile(request)
        info = await asyncio.to_thread(ctx.find_corpus, corpus_id)
        if info is None or info.missing:
            raise HTTPException(404, "资料库不存在或目录缺失")
        if not corpus_visible(store, profile, info.name):
            raise HTTPException(403, "无权访问其他部门的资料库")
        kn = await ctx.knowledge_for_request(corpus_id)
        doc_ids = [doc["doc_id"] for doc in await asyncio.to_thread(kn.current)]
        rows: dict[tuple[str, str], dict] = {}
        for doc_id in doc_ids:
            label = store.label(doc_id)
            if label is None:
                continue
            key = (label["department_id"], label["section_id"])
            row = rows.setdefault(key, {"department_id": key[0], "section_id": key[1],
                                        "total": 0, "readable": 0})
            row["total"] += 1
            if store.readable(profile, doc_id):
                row["readable"] += 1
        order = {sid: index for index, (sid, _, _) in
                 enumerate(SECTIONS.get(profile.department_id or "", []))}
        items = sorted(rows.values(), key=lambda r: (r["department_id"], order.get(r["section_id"], 99)))
        for item in items:
            item["name"] = next((name for sid, name, _ in
                                 SECTIONS.get(item["department_id"], []) if sid == item["section_id"]),
                                item["section_id"])
        return {"corpus_id": corpus_id, "total": len(doc_ids), "sections": items}

    @router.get("/api/access/labels/{doc_id}/history")
    async def label_history(doc_id: str, request: Request):
        """一份资料的科室变更链（设计 §9.1）。任何已登录账户可读，与标签本身同级。"""
        _profile(request)
        return {"doc_id": doc_id, "history": store.label_history(doc_id)}

    @router.post("/api/access/requests", status_code=201)
    def create_request(body: RequestBody, request: Request):
        profile = _profile(request)
        if profile.account_class != "business":
            raise HTTPException(403, "管理账户不参与业务申请")
        kind = "renew" if body.renew_of else ("secret" if body.kind == "secret" else "normal")
        try:
            return store.create_request(requester=profile.username, doc_ids=body.doc_ids,
                                        days=body.days, reason=body.reason, kind=kind,
                                        renew_of=body.renew_of)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    def enrich(items: list[dict]) -> list[dict]:
        """审批卡片要看清“谁、要什么、为什么”：申请人归属 + 每份资料归属。"""
        out = []
        for item in items:
            applicant = store.profile(item["requester"])
            docs = []
            for doc_id in item["doc_ids"]:
                label = store.label(doc_id) or {}
                docs.append({"doc_id": doc_id,
                             "department": DEPARTMENTS.get(label.get("department_id") or "", "未标注部门"),
                             "section": section_name(label.get("department_id"), label.get("section_id")) or "未标注科室",
                             "classified": bool(label.get("classified"))})
            revoked = item["state"] == "granted" and not store.any_active_grant(item["requester"], item["doc_ids"])
            out.append({**item, "revoked": revoked,
                        "requester_department": DEPARTMENTS.get(applicant.department_id or "", ""),
                        "requester_section": section_name(applicant.department_id, applicant.section_id),
                        "requester_post": POST_LABELS.get(applicant.post or "", ""),
                        "docs": docs})
        return out

    @router.get("/api/access/requests")
    def list_requests(request: Request, scope: str = "mine"):
        profile = _profile(request)
        if scope == "pending":
            if profile.admin_role == "aut":
                return {"requests": enrich(store.requests(state="pending_aut")
                                           + store.requests(state="pending"))}
            if profile.post == "leader":
                return {"requests": enrich(store.pending_for_department(profile.department_id or ""))}
            raise HTTPException(403, "只有部门领导与授权管理员可以查看待审批")
        if scope == "all" and profile.admin_role == "aut":
            return {"requests": enrich(store.requests())}
        return {"requests": enrich(store.requests(requester=profile.username))}

    @router.post("/api/access/requests/{request_id}/decide")
    def decide(request_id: str, body: DecideBody, request: Request):
        profile = _profile(request)
        if profile.admin_role == "aut":
            stage = "aut"
        elif profile.post == "leader":
            try:
                item = store.request(request_id)
            except KeyError as exc:
                raise HTTPException(404, "申请不存在") from exc
            if store.profile(item["requester"]).department_id != profile.department_id:
                raise HTTPException(403, "只能审核本部门的申请")
            stage = "leader"
        else:
            raise HTTPException(403, "只有部门领导与授权管理员可以审批")
        try:
            return store.decide(request_id, actor=profile.username, approve=body.approve,
                                note=body.note, stage=stage)
        except KeyError as exc:
            raise HTTPException(404, "申请不存在") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    def grant_row(row: dict, *, holder_name: str = "", doc_titles: dict[str, str] | None = None) -> dict:
        """授权清单要能直接读：谁、哪个科室、哪份资料、谁批的、还剩几天。"""
        account = row.get("account") or holder_name
        holder = store.profile(account)
        row = {**row, "account": account}
        section = next((sec["name"] for dept in store.org() if dept["id"] == holder.department_id
                        for sec in dept["sections"] if sec["id"] == holder.section_id), "")
        return {**row,
                "department": DEPARTMENTS.get(holder.department_id or "", ""),
                "section": section,
                "type_label": store.type_label(holder),
                "doc_title": (doc_titles or {}).get(row["doc_id"]) or row["doc_id"],
                "doc_department": DEPARTMENTS.get((store.label(row["doc_id"]) or {}).get("department_id") or "", ""),
                "doc_section": section_name((store.label(row["doc_id"]) or {}).get("department_id"),
                                            (store.label(row["doc_id"]) or {}).get("section_id")),
                "classified": bool((store.label(row["doc_id"]) or {}).get("classified"))}

    class RevokeBody(BaseModel):
        note: str = Field(default="", max_length=200)

    @router.get("/api/access/grants")
    async def grants(request: Request, scope: str = "mine", active_only: bool = False):
        """scope=mine 是我的授权；scope=all 是授权管理员的授权清单（可收回）。"""
        profile = _profile(request)
        if scope == "all" and profile.admin_role != "aut":
            raise HTTPException(403, "只有授权管理员可以查看全部授权")
        rows = (store.all_grants(active_only=active_only) if scope == "all"
                else store.grants_for(profile.username, active_only=active_only))
        doc_titles = await asyncio.to_thread(titles.resolve, store, ctx,
                                             sorted({row["doc_id"] for row in rows}))
        return {"grants": [grant_row(row, holder_name=profile.username, doc_titles=doc_titles) for row in rows]}

    @router.post("/api/access/grants/{grant_id}/revoke")
    def revoke_grant(grant_id: str, request: Request, body: RevokeBody | None = None):
        profile = _profile(request)
        if profile.admin_role != "aut":
            raise HTTPException(403, "只有授权管理员可以收回授权")
        try:
            return store.revoke_grant(grant_id, actor=profile.username,
                                      note=(body.note if body else "") or "")
        except KeyError as exc:
            raise HTTPException(404, "授权不存在") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    class WatermarkStyle(BaseModel):
        """样式：字体、字号、角度、深浅、疏密。取值由 normalize_style 收口，这里只做类型。"""
        font: str = "hei"
        size: float = 12.0
        angle: int = 30
        shade: str = "gray"
        gap: float = 1.0

    class GrantWatermark(BaseModel):
        """查阅水印：含授权资料的报告是否附起止、用什么格式（设计 §7.7）。"""
        enabled: bool = True
        date_format: str = Field(default="%Y.%m.%d", max_length=12)
        separator: str = Field(default=" · ", max_length=8)

    class ClassifiedWatermark(BaseModel):
        """保密水印：文案、颜色、相对主水印的字号倍数。"""
        text: str = Field(default="保密", max_length=20)
        color: list[int] = Field(default_factory=lambda: [190, 60, 50], min_length=3, max_length=3)
        scale: float = 2.4
        alpha: float = 0.10
        angle_offset: int = 15

    class WatermarkBody(BaseModel):
        page: bool = True
        template: str = Field(default="{部门}-{科室}-{账户}", max_length=120)
        style: WatermarkStyle = Field(default_factory=WatermarkStyle)
        grant: GrantWatermark | None = None
        classified: ClassifiedWatermark | None = None

    class TaskModelEntry(BaseModel):
        provider: str
        model: str
        thinking: bool = True

    class TaskModelsBody(BaseModel):
        tasks: dict[str, TaskModelEntry]

    def model_payload() -> dict:
        """模型接入：目录（只有两个）+ 三类任务各用哪个 + 是否思考。"""
        from .. import task_models
        from ..agent import providers as catalogue
        tasks = task_models.read(app.state.settings.state_dir)
        models = [{"provider": item.id, "provider_label": item.label,
                   "model": model.name, "label": model.label, "context": model.context,
                   "max_output": model.max_output,
                   "thinking_supported": task_models.supports_thinking(item.id)}
                  for item in catalogue.PROVIDERS for model in item.models]
        return {"models": models,
                "tasks": [tasks[key] for key in task_models.TASKS],
                "default": {"provider": task_models.DEFAULT_MODEL[0],
                            "model": task_models.DEFAULT_MODEL[1]}}

    @router.get("/api/access/models")
    def task_model_settings(request: Request):
        if _profile(request).admin_role != "sys":
            raise HTTPException(403, "只有系统管理员可以查看模型接入")
        return model_payload()

    @router.post("/api/access/models")
    def set_task_models(body: TaskModelsBody, request: Request):
        profile = _profile(request)
        if profile.admin_role != "sys":
            raise HTTPException(403, "只有系统管理员可以修改模型接入")
        from .. import task_models
        try:
            task_models.write(app.state.settings.state_dir,
                              {key: value.model_dump() for key, value in body.tasks.items()})
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        store.audit(profile.username, "task_models", "settings", "models", "update",
                    {key: value.model_dump() for key, value in body.tasks.items()})
        return model_payload()

    @router.get("/api/access/models")
    def catalogue(request: Request):
        """接入层清单（设计 §7.8）：有哪些模型、上下文多大、能否思考、强度有几级。"""
        from ..agent import providers
        profile = _profile(request)
        if "manage_system" not in capabilities(profile):
            raise HTTPException(403, "只有系统管理员能看接入清单")
        rows = []
        for item in providers.catalogue():
            thinking = providers.provider(item["id"]).thinking is not None
            for model in item["models"]:
                rows.append({**model, "provider": item["id"], "provider_label": item["label"],
                             "thinking": thinking})
        return {"models": rows}

    @router.get("/api/access/my-models")
    def my_models(request: Request):
        """我的模型（设计 §7.8）：三类任务各用哪个、开不开思考。"""
        from .. import task_models
        from ..agent import providers as catalogue
        profile = _profile(request)
        root = app.state.settings.state_dir
        mine = task_models.read(root, profile.username)
        global_ = task_models.read(root)
        models = [{"provider": item.id, "provider_label": item.label,
                   "model": model.name, "label": model.label, "context": model.context,
                   "max_output": model.max_output,
                   "thinking_supported": task_models.supports_thinking(item.id)}
                  for item in catalogue.PROVIDERS for model in item.models]
        return {"models": models,
                "tasks": [{**mine[key], "overridden": mine[key] != global_[key]}
                          for key in task_models.TASKS],
                "default": {"provider": task_models.DEFAULT_MODEL[0],
                            "model": task_models.DEFAULT_MODEL[1]}}

    @router.post("/api/access/my-models")
    def set_my_models(body: TaskModelsBody, request: Request):
        """保存我自己的模型搭配。任何已登录账户都可以改自己的，不影响别人。"""
        from .. import task_models
        profile = _profile(request)
        try:
            task_models.write(app.state.settings.state_dir,
                              {key: value.model_dump() for key, value in body.tasks.items()},
                              username=profile.username)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        store.audit(profile.username, "my_models", "account", profile.username, "update",
                    {key: value.model_dump() for key, value in body.tasks.items()})
        return my_models(request)

    @router.delete("/api/access/my-models")
    def reset_my_models(request: Request):
        """把我自己的模型配置整个删掉，三类任务回到全局默认。"""
        from .. import task_models
        profile = _profile(request)
        task_models.reset(app.state.settings.state_dir, profile.username)
        store.audit(profile.username, "my_models", "account", profile.username, "reset", {})
        return my_models(request)

    @router.get("/api/access/watermark")
    def watermark_config(request: Request):
        if _profile(request).admin_role != "sys":
            raise HTTPException(403, "只有系统管理员可以查看水印设置")
        return store.watermark()

    @router.post("/api/access/watermark")
    def set_watermark_config(body: WatermarkBody, request: Request):
        profile = _profile(request)
        if profile.admin_role != "sys":
            raise HTTPException(403, "只有系统管理员可以修改水印设置")
        current = store.watermark()
        return store.set_watermark(page=body.page, template=body.template,
                                   style=body.style.model_dump(), actor=profile.username,
                                   grant=(body.grant.model_dump() if body.grant else current["grant"]),
                                   classified=(body.classified.model_dump() if body.classified
                                               else current["classified"]))

    @router.get("/api/access/sections/{section_id}/documents.pdf")
    def section_documents_pdf(section_id: str, request: Request, department_id: str = ""):
        """停用科室时导出资料清单：水印单独标「已停用科室」，与日常导出区分。"""
        profile = _profile(request)
        if profile.admin_role != "sys":
            raise HTTPException(403, "只有系统管理员可以导出科室清单")
        from datetime import UTC, datetime

        from fastapi.responses import Response

        from ..export import ExportJob, Kind, build
        section = next((item for dept in store.org() if dept["id"] == department_id
                        for item in dept["sections"] if item["id"] == section_id), None)
        if section is None:
            raise HTTPException(404, "科室不存在")
        rows = [[item["title"], item["pi"] or "—",
                 f"{item['year_from'] or ''}–{item['year_to'] or ''}".strip("–") or "—",
                 "是" if item["classified"] else "否", item["doc_id"]]
                for item in store.section_documents(department_id, section_id)]
        stamp = datetime.now(UTC).strftime("%Y-%m-%d")
        mark = f"已停用科室 · {section['name']} · {profile.username} · {stamp}"
        result = build(ExportJob(kind=Kind.TABLE, profile=profile,
                                 headers=["资料", "负责人", "年份", "保密", "doc_id"],
                                 rows=rows, title=f"{section['name']} · 资料清单", template=mark,
                                 note=f"共 {len(rows)} 份 · 导出人 {profile.username}"))
        store.audit(profile.username, "section_export", "section", section_id, "pdf", {"rows": len(rows)})
        return Response(result.data, media_type=result.media_type, headers=result.headers)

    @router.get("/api/access/watermark/preview.png")
    def watermark_preview(request: Request, template: str = "", page: int = 1,
                          classified: bool = False, font: str = "", size: float = 0,
                          angle: int = -1, shade: str = "", gap: float = 0, sample: int = -1,
                          grant: int = 0, classified_text: str = "", classified_scale: float = 0):
        """把样张 PDF 的某一页按当前设置加水印后返回图片：所见即所得，不是示意图。"""
        profile = _profile(request)
        if profile.admin_role != "sys":
            raise HTTPException(403, "只有系统管理员可以预览水印")
        from fastapi.responses import Response

        from ..export import ExportJob, Kind, build
        from ..export.render import preview_page

        text = (template or store.watermark()["template"]).strip() or "{部门}-{科室}-{账户}"
        style = {"font": font or store.watermark()["style"]["font"],
                 "size": size or store.watermark()["style"]["size"],
                 "angle": angle if angle >= 0 else store.watermark()["style"]["angle"],
                 "shade": shade or store.watermark()["style"]["shade"],
                 "gap": gap or store.watermark()["style"]["gap"]}
        if sample in (0, 1):
            store.set_setting("watermark.preview_sample", "1" if sample else "0")
        use_sample = (sample == 1) if sample in (0, 1) else store.setting("watermark.preview_sample", "") == "1"
        sample_profile = (Profile("示例成员", "business", "member", None, "robot", "perceive")
                          if use_sample else profile)
        now = datetime.now(UTC)
        until = (now + timedelta(days=30)).timestamp() if grant else None
        secret = dict(store.watermark()["classified"])
        if classified_text.strip():
            secret["text"] = classified_text.strip()[:20]
        if classified_scale:
            secret["scale"] = max(1.0, min(6.0, classified_scale))
        sample_pdf = build(ExportJob(kind=Kind.SAMPLE, profile=sample_profile, title="资料样张"))
        data = preview_page(sample_pdf.data, page, profile=sample_profile, classified=classified,
                            until=until, template=text, marked=store.watermark()["page"],
                            style=(style or store.watermark()["style"]),
                            grant=store.watermark()["grant"], classified_config=secret)
        return Response(data, media_type="image/png", headers={"Cache-Control": "no-store"})

    @router.get("/api/access/audit.pdf")
    def audit_pdf(request: Request, limit: int = 500):
        """审计导出：带水印 PDF（一期不提供可编辑表格）。"""
        profile = _profile(request)
        if profile.admin_role != "saf":
            raise HTTPException(403, "只有安全审计员可以导出审计")
        from datetime import UTC, datetime

        from fastapi.responses import Response

        from ..access.watermark import identity
        from ..export import ExportJob, Kind, build

        events = store.audit_events(limit=max(1, min(limit, 500)))
        stamp = datetime.fromtimestamp(events[0]["ts"], UTC).strftime("%Y.%m.%d") if events else ""
        rows = [[datetime.fromtimestamp(event["ts"], UTC).strftime("%Y-%m-%d %H:%M:%S"),
                 event["actor"], event["action"], f"{event['object_type']}:{event['object_id']}",
                 event["decision"], event["hash"][:12]] for event in events]
        result = build(ExportJob(kind=Kind.TABLE, profile=profile,
                                 headers=["时间", "操作人", "动作", "对象", "结果", "哈希前 12 位"],
                                 rows=rows, title="审计事件", template=store.watermark()["template"],
                                 style=store.watermark()["style"],
                                 note=f"共 {len(rows)} 条 · 导出人 "
                                      f"{identity(profile, store.watermark()['template'])}"))
        store.audit(profile.username, "audit_export", "audit", stamp or "all", "pdf", {"rows": len(rows)})
        return Response(result.data, media_type=result.media_type, headers=result.headers)

    @router.get("/api/access/audit")
    def audit(request: Request, limit: int = 100):
        profile = _profile(request)
        if profile.admin_role != "saf":
            raise HTTPException(403, "只有安全审计员可以查看审计")
        return {"events": store.audit_events(limit=max(1, min(limit, 500)))}

    app.include_router(router)

"""Request-scoped helpers shared by every route that touches a document."""

import asyncio

from fastapi import HTTPException, Request

from .model import CORPUS_DEPARTMENTS, is_institute_corpus


def store(app):
    return getattr(app.state, "access", None)


def profile(app, request: Request):
    current = store(app)
    user = getattr(request.state, "user", None)
    return current.profile(user[0]) if current and user else None


def require_readable(app, request: Request, doc_id: str) -> None:
    current = store(app)
    if current is not None and not current.readable(profile(app, request), doc_id):
        raise HTTPException(403, "没有这份资料的查阅权限，可在资料库列表申请")


async def ensure_upload_rights(app, request: Request, find_corpus) -> None:
    """上传 / 改名 / 删除系统库文件：管理员，或本科室的资料管理成员（设计 §2）。"""
    if request.state.user[1] == "admin":
        return
    current, actor = store(app), profile(app, request)
    if current is None or actor is None or actor.is_admin:
        return
    if actor.post != "handler":
        raise HTTPException(403, "只有本科室的资料管理成员可以维护资料")
    info = await asyncio.to_thread(find_corpus, request.path_params.get("corpus_id", ""))
    if info is None:
        raise HTTPException(404, "资料库不存在")
    if CORPUS_DEPARTMENTS.get(info.name) != actor.department_id:
        raise HTTPException(403, "只能维护本科室的资料")


def _reads_whole_institute(actor) -> bool:
    return actor is not None and (actor.is_admin or actor.post == "chief")


def corpus_visible(current, actor, corpus_name: str) -> bool:
    if is_institute_corpus(corpus_name) and not _reads_whole_institute(actor):
        return False
    department = current.department_of_corpus(corpus_name) if current else CORPUS_DEPARTMENTS.get(corpus_name)
    if department is None or actor is None or _reads_whole_institute(actor) or actor.department_id is None:
        return True
    return department == actor.department_id


def corpus_counted(current, actor, corpus_name: str) -> bool:
    if is_institute_corpus(corpus_name):
        return True
    return corpus_visible(current, actor, corpus_name)


def ensure_corpus_access(current, actor, corpus_name: str) -> None:
    if is_institute_corpus(corpus_name) and actor is not None and not _reads_whole_institute(actor):
        raise HTTPException(403, "该资料库归全所共用，只有全所级账户可以查阅")
    department = current.department_of_corpus(corpus_name) if current else CORPUS_DEPARTMENTS.get(corpus_name)
    if (actor is not None and not _reads_whole_institute(actor) and department
            and department != actor.department_id):
        raise HTTPException(403, "无权访问其他部门的资料库")


def upload_rights_dependency(app, find_corpus):
    """FastAPI dependency form of :func:`ensure_upload_rights`."""
    async def dependency(request: Request):
        await ensure_upload_rights(app, request, find_corpus)
    return dependency

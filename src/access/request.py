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
    """三员与大领导读全所资料库（2026-12-08）。

    大领导是所级岗位，没有部门；只按 ``department_id`` 比对会把他挡在所有库之外。
    """
    return actor is not None and (actor.is_admin or actor.post == "chief")


def corpus_visible(current, actor, corpus_name: str) -> bool:
    """资料库列表能不能列出这个库：部门过滤 + 全所共用库只给全所级账户（2026-12-08）。

    「能不能读到条目」和「首页图表算不算它」是两件事，别混用：
    - 这里管前者。全所共用库不下放到部门，部门领导与科室成员在资料库里看不到它。
    - 首页统计走 :func:`corpus_counted`，那个对所有账户都为真。
    """
    if is_institute_corpus(corpus_name) and not _reads_whole_institute(actor):
        return False
    department = current.department_of_corpus(corpus_name) if current else CORPUS_DEPARTMENTS.get(corpus_name)
    if department is None or actor is None or _reads_whole_institute(actor) or actor.department_id is None:
        return True
    return department == actor.department_id


def corpus_counted(current, actor, corpus_name: str) -> bool:
    """首页图表要不要把这个库算进家底：全所共用库对所有账户都算，其余按部门。

    只用于计数与占比，绝不用于「能不能打开某份资料」。轮播卡要说清「各领域」的家底，
    把四个共用库从部门成员的视图里抹掉，卡片就只剩一个部门，比不显示更误导。
    """
    if is_institute_corpus(corpus_name):
        return True
    return corpus_visible(current, actor, corpus_name)


def ensure_corpus_access(current, actor, corpus_name: str) -> None:
    """整库拒绝：跨部门不给条目、不给计数，直接 403（设计 §6.4）。

    全所共用库要单独挡一次（2026-12-08）：它不挂部门，部门比对对它恒为「无部门 = 放行」，
    于是任何账户只要知道 corpus_id 就能读到条目——列表里不显示不等于读不到。
    """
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

"""DEV ONLY — ``GET /api/dev/accounts`` for the login-page account picker.

The list is read from ``app.state.accounts`` and ``app.state.access``, the same stores the
administrator console uses, so a new or disabled account shows up without a second roster.
Never returns a password, salt, digest or creation time.
"""

import hashlib

from fastapi import APIRouter, Request

from ..access.model import DEPARTMENTS, section_name
from .flag import enabled


def slug(username: str) -> str:
    """Stable subdomain label for one account: same username always gives the same address."""
    return "w-" + hashlib.sha1(username.encode("utf-8")).hexdigest()[:6]


def _order(row: dict) -> tuple:
    # Three administrators first (sys, aut, saf), then business accounts by department, section, name.
    admin_rank = {"sys": 0, "aut": 1, "saf": 2}
    return (0 if row["class"] == "admin" else 1, admin_rank.get(row["admin_role"] or "", 9),
            row["department"], row["section"], row["username"])


def install(app, settings):
    if not enabled(settings):
        return
    router = APIRouter()

    @router.get("/api/dev/accounts")
    def accounts(request: Request):
        store = request.app.state.access
        # 已经登录的账户要标出来：同一账户再开一个标签会互相踢下线，选它没有意义。
        online = request.app.state.accounts.signed_in()
        rows = []
        for account in request.app.state.accounts.list():
            profile = store.profile(account["username"])
            rows.append({
                "username": profile.username,
                "class": profile.account_class,
                "type_label": store.type_label(profile),
                "admin_role": profile.admin_role or "",
                "department": DEPARTMENTS.get(profile.department_id or "", ""),
                "section": section_name(profile.department_id, profile.section_id),
                "disabled": store.disabled(profile.username),
                "signed_in": profile.username in online,
                "slug": slug(profile.username),
            })
        return {"accounts": sorted(rows, key=_order), "identity_origin": str(request.base_url).rstrip("/")}

    app.include_router(router)
    # The login page has no session yet; a GET is safe to expose, everything else stays protected.
    app.state.dev_paths = ("/api/dev/accounts",)
    print("开发模式：登录页账户下拉已启用（DOX_DEV_LOGIN=1，上线前删除）", flush=True)

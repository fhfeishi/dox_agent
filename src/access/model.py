"""Phase-1 permission model: two departments, five sections each, three business posts.

The department is the library; a section is one of its five groups. Publicity is a section *type*,
not a post: its members see the whole department read-only without holding a special role.
"""

from dataclasses import dataclass

# Two libraries are in scope (2026-11-30); the other nine hold too little material to pilot.
DEPARTMENTS: dict[str, str] = {
    "robot": "AI 与机器人自动化",
    "medical": "AI 与医疗",
}

# The two libraries in scope, by corpus display name; used to decide who may upload where.
CORPUS_DEPARTMENTS = {
    "自然科学基金-AI与机器人自动化": "robot",
    "自然科学基金-AI与医疗": "medical",
}

SECTIONS: dict[str, list[tuple[str, str, str]]] = {
    "robot": [
        ("perceive", "感知与视觉", "tech"),
        ("learn", "学习与决策", "tech"),
        ("control", "控制与系统", "tech"),
        ("mechanism", "机构与人机", "tech"),
        ("publicity", "宣传管理科", "publicity"),
    ],
    "medical": [
        ("imaging", "影像与形态", "tech"),
        ("signal", "信号与组学", "tech"),
        ("clinical", "临床决策", "tech"),
        ("data", "数据与平台", "tech"),
        ("publicity", "宣传管理科", "publicity"),
    ],
}

POSTS = ("member", "handler", "leader")
POST_LABELS = {"member": "科室成员", "handler": "科室成员-资料管理", "leader": "部门领导"}
ADMIN_ROLES = ("sys", "aut", "saf")
# 2026-12-01: the three administrators are seeded once and are not creatable, deletable or
# disableable from the interface; everything else is an ordinary account.
BUILTIN_ADMINS = {"admin-sys": "sys", "admin-aut": "aut", "admin-saf": "saf"}
ADMIN_LABELS = {"sys": "系统管理员", "aut": "授权管理员", "saf": "安全审计员"}

COMPRESSION = ("L1", "L2", "L3")  # 登记 / 主题 / 内容


@dataclass(frozen=True)
class Profile:
    """What the permission layer needs to know about an account."""

    username: str
    account_class: str  # business | admin
    post: str | None
    admin_role: str | None
    department_id: str | None
    section_id: str | None

    @property
    def is_admin(self) -> bool:
        return self.account_class == "admin"


def account_type_label(profile: "Profile") -> str:
    """The five account types the interface and documents use (§2)."""
    if profile.is_admin:
        return ADMIN_LABELS.get(profile.admin_role or "", "管理员")
    if profile.post == "leader":
        return "部门领导"
    if profile.post == "handler":
        return "科室成员-资料管理"
    if section_type(profile.department_id, profile.section_id) == "publicity":
        return "科室成员-宣传管理"
    return "科室成员-技术向"


def section_name(department_id: str | None, section_id: str | None) -> str:
    for sid, name, _ in SECTIONS.get(department_id or "", []):
        if sid == section_id:
            return name
    return ""


def interface_of(profile: "Profile") -> str:
    """Which interface profile an account gets (design §18): admin / handler / publicity / leader / member."""
    if profile.is_admin:
        return "admin"
    if profile.post == "handler":
        return "handler"
    if profile.post == "leader":
        return "leader"
    if section_type(profile.department_id, profile.section_id) == "publicity":
        return "publicity"
    return "member"


def section_type(department_id: str | None, section_id: str | None) -> str | None:
    for sid, _, kind in SECTIONS.get(department_id or "", []):
        if sid == section_id:
            return kind
    return None

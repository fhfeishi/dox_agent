"""Phase-1 permission model: two departments, five sections each, three business posts.

The department is the library; a section is one of its five groups. Publicity is a section *type*,
not a post: its members see the whole department read-only without holding a special role.
"""

from dataclasses import dataclass

DEPARTMENTS: dict[str, str] = {
    "robot": "AI 与机器人自动化",
    "medical": "AI 与医疗",
}

CORPUS_DEPARTMENTS = {
    "自然科学基金-AI与机器人自动化": "robot",
    "自然科学基金-AI与医疗": "medical",
}

# 全所共用库：归所里，不挂部门，也不下放（2026-12-08）。
#
# 这四个库是找回的旧库，只做 PDF 解析与信息提取，不打部门/科室标签，用途是让首页的
# 四张轮播卡有跨领域的家底可比。因此它们有两层待遇：
#   - 统计口径：所有账户的首页图表都计入，否则轮播卡只剩一个部门，看不出「各领域」；
#   - 查阅口径：只有全所级账户（三员、大领导）能进资料库读条目，其余账户在资料库里看不到。
# 两层必须分开判断，用同一个函数会把统计数字也藏起来。
INSTITUTE_CORPORA = (
    "自然科学基金-AI与农业",
    "自然科学基金-AI与大数据",
    "自然科学基金-AI与材料",
    "自然科学基金-AI与金融经济",
)


def is_institute_corpus(corpus_name: str) -> bool:
    return corpus_name in INSTITUTE_CORPORA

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

# 大领导（chief）是所级岗位：读全所资料、能跑三种分析，但没有系统管理入口。
# 不是 admin（不参与三员互斥、不进系统管理），也不挂部门与科室。
POSTS = ("member", "handler", "leader", "chief")
POST_LABELS = {"member": "科室成员", "handler": "科室成员-资料管理", "leader": "部门领导",
               "chief": "大领导"}
# 不挂部门/科室的岗位：范围是「全所」，不是某个部门。
ORGANISATION_FREE_POSTS = ("chief",)
ADMIN_ROLES = ("sys", "aut", "saf")
BUILTIN_ADMINS = {"admin-sys": "sys", "admin-aut": "aut", "admin-saf": "saf"}
ADMIN_LABELS = {"sys": "系统管理员", "aut": "授权管理员", "saf": "安全审计员"}

COMPRESSION = ("L1", "L2", "L3")


@dataclass(frozen=True)
class Profile:
    """What the permission layer needs to know about an account."""

    username: str
    account_class: str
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
    if profile.post == "chief":
        return "大领导"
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
    if profile.post == "chief":
        return "chief"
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


CAPABILITIES: dict[str, str] = {
    "browse_library": "浏览资料库",
    "run_analysis": "运行存量分析",
    "run_review": "运行资料审查",
    "run_intelligence": "运行情报分析",
    "view_overview_domains": "看领域分析",
    "view_overview_build": "看资料库建设",
    "ingest_corpus": "维护资料（入库、打标）",
    "report_document_issue": "上报资料问题",
    "manage_access": "授权管理",
    "view_audit": "安全审计",
    "manage_system": "系统管理",
    "audit_experts": "专家审计",
}

_EVERYONE = (
    "browse_library", "run_analysis", "run_review", "run_intelligence",
    "view_overview_domains", "report_document_issue",
)


def capabilities(profile: "Profile") -> list[str]:
    """账户能做什么。唯一判据，导航与接口都调它。"""
    if profile is None:
        return []
    granted = set(_EVERYONE)
    if profile.is_admin:
        granted |= {"view_overview_build", "ingest_corpus", "audit_experts"}
        if profile.admin_role == "sys":
            granted.add("manage_system")
        elif profile.admin_role == "aut":
            granted.add("manage_access")
        elif profile.admin_role == "saf":
            granted.add("view_audit")
        return sorted(granted)
    if profile.post == "handler":
        granted.add("ingest_corpus")
    return sorted(granted)


def reads_whole_institute(profile: "Profile") -> bool:
    """是否读全所资料：三员与大领导（岗位 chief）。"""
    return profile is not None and (profile.is_admin or profile.post == "chief")

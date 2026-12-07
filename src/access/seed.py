"""一期权限的开箱初始化：三个管理员、试点账户、文档的部门/科室标签。

为什么要有这个模块
------------------
账号库（``.local/``）不入版本库，所以每台新机器、每次删掉 ``.local`` 之后都是空的。
在此之前唯一的做法是记得手动跑 ``scripts/seed_access.py``——没有文档提这件事，新部署
的人只会看到一个能登录、但没有任何管理台入口的旧 ``admin`` 账户（2026-12-03 实测）。

这个模块把初始化做成**幂等**的，让启动脚本可以每次都调用而不会重复干活：

- 三个管理员：按用户名 + ``admin_role`` 判断。已经对了就跳过，不重置口令。
- 试点账户（owner/user/admin）：只在没有部门归属时补一次。
- 文档标签：数一遍 ``doc_labels`` 和在架文档数，齐了就不重写；不齐只补缺的那些。

调用方：``src/launcher.py seed``（launch.cmd / launch.sh 调）、``scripts/seed_access.py``（手动）。
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from pathlib import Path

from .model import SECTIONS
from .store import AccessStore

ADMINS = (("admin-sys", "sys"), ("admin-aut", "aut"), ("admin-saf", "saf"))

# 试点账户：给真实的人一个能登录的测试身份。admin 有旧账户就不动它。
PILOTS = (
    # 领导是部门级，不挂科室（2026-12-07）。
    ("owner", "leader", "robot", None),
    ("user", "member", "robot", "perceive"),
    ("admin", "member", "robot", "perceive"),
)

# 资料库目录名 -> 部门 id。与 src/agent/config.PILOT_CORPORA 一致，但这里不导入 settings，
# 好让初始化能在不读 .env 的情况下被测试单独调用。
LIBRARIES = {
    "自然科学基金-AI与机器人自动化": "robot",
    "自然科学基金-AI与医疗": "medical",
}

# lineage.json 的一级分类 -> 科室。一个项目按出现最多的分类落到一个科室。
CATEGORY_SECTION = {
    "robot": {
        "计算机视觉与感知": "perceive", "传感与检测": "perceive",
        "机器学习": "learn", "运动规划与导航": "learn", "优化与决策": "learn",
        "控制理论与方法": "control", "建模与仿真": "control",
        "机构与驱动": "mechanism",
    },
    "medical": {
        "医学影像分析": "imaging",
        "生物医学信号处理": "signal", "组学分析": "signal",
        "临床决策支持": "clinical",
        "数据治理与隐私计算": "data",
    },
}

CODE = re.compile(r"^\d{4}_\d{4}_([A-Za-z0-9]+)_")

DEFAULT_PASSWORD = "123456"


# ---------------------------------------------------------------- 读取资料库
def dominant_from_categories(library: Path, mapping: dict[str, str]) -> dict[str, str]:
    """项目批准号 -> 科室 id，按 lineage.json 里出现最多的一级分类判定。"""
    path = library / "lineage.json"
    if not path.exists():
        return {}
    lineage = json.loads(path.read_text(encoding="utf-8"))
    tally: dict[str, Counter] = {}

    def walk(node, category):
        for theme in node.get("themes", []):
            for item in theme.get("items", []):
                code = item.split("|")[0].split(":")[-1]
                tally.setdefault(code, Counter())[category] += 1
        for child in node.get("children", []):
            walk(child, category)

    for top in lineage.get("categories", []):
        walk(top, top.get("name", ""))

    result = {}
    for code, counter in tally.items():
        for category, _ in counter.most_common():
            section = mapping.get(category)
            if section:
                result[code] = section
                break
    return result


def document_codes(database: Path) -> dict[str, str]:
    """doc_id -> 项目批准号，从存下来的原始文件名里解析。"""
    if not database.exists():
        return {}
    with sqlite3.connect(database) as db:
        rows = db.execute("SELECT id, payload FROM docs").fetchall()
    out = {}
    for doc_id, payload in rows:
        origin = json.loads(payload).get("origin", "")
        match = CODE.match(Path(origin.replace("\\", "/")).name)
        if match:
            out[doc_id] = match.group(1)
    return out


def labelled_documents(store: AccessStore) -> set[str]:
    """已经有标签的 doc_id。用来只补缺的部分。"""
    with store.connect() as db:
        return {row[0] for row in db.execute("SELECT doc_id FROM doc_labels")}


# ---------------------------------------------------------------- 初始化
def ensure_admins(store: AccessStore, accounts, *, password: str = DEFAULT_PASSWORD) -> list[str]:
    """三个管理员：缺的建，角色不对的纠正。返回实际动过的用户名。

    已经正确的账户完全不碰——重复执行不能重置别人改过的口令。
    """
    touched = []
    existing = {item["username"] for item in accounts.list()}
    for username, role in ADMINS:
        if username not in existing:
            accounts.create(username, password, "admin")
            touched.append(username)
        current = store.profile(username)
        if current.account_class != "admin" or current.admin_role != role:
            store.set_profile(username, account_class="admin", admin_role=role)
            if username not in touched:
                touched.append(username)
    return touched


def ensure_pilots(store: AccessStore, accounts) -> list[str]:
    """试点账户：只补没有部门归属的；已有归属的一律不动。"""
    touched = []
    existing = {item["username"] for item in accounts.list()}
    for username, post, department, section in PILOTS:
        if username not in existing:
            continue
        profile = store.profile(username)
        if profile.account_class == "business" and not profile.department_id:
            store.set_profile(username, account_class="business", post=post,
                              department_id=department, section_id=section)
            touched.append(username)
    return touched


def ensure_labels(store: AccessStore, root: Path, libraries: dict[str, str] | None = None) -> dict[str, dict]:
    """给在架文档打部门/科室标签。已有标签的跳过，只补缺的。

    返回每个库的统计：``total`` 文档数、``added`` 本次新写的、``unmapped`` 没有分类命中的。
    """
    libraries = libraries or LIBRARIES
    done = labelled_documents(store)
    report: dict[str, dict] = {}
    for library_name, department in libraries.items():
        library = root / ".knowledge" / library_name
        if not library.exists():
            report[library_name] = {"total": 0, "added": 0, "unmapped": 0, "missing": True}
            continue
        sections = dominant_from_categories(library, CATEGORY_SECTION[department])
        docs = document_codes(library / "datadb" / "knowledge.sqlite3")
        fallback = SECTIONS[department][0][0]
        added = unmapped = 0
        for doc_id, code in docs.items():
            if doc_id in done:
                continue
            section = sections.get(code, fallback)
            if code not in sections:
                unmapped += 1
            store.set_label(doc_id, department_id=department, section_id=section,
                            classified=False, actor="seed_access")
            added += 1
        report[library_name] = {"total": len(docs), "added": added, "unmapped": unmapped,
                                "missing": False}
    return report


def run(root: Path, user_dir: Path, *, password: str = DEFAULT_PASSWORD,
        with_labels: bool = True, accounts=None) -> dict:
    """把初始化做成一次可重复调用的操作。

    ``root`` 是项目根（找 ``.knowledge``），``user_dir`` 是 ``.local/usr``。
    返回做了什么，调用方据此决定要不要打印。
    """
    if accounts is None:
        from ..auth import Accounts
        accounts = Accounts(user_dir)
    store = AccessStore(user_dir)
    admins = ensure_admins(store, accounts, password=password)
    pilots = ensure_pilots(store, accounts)
    labels = ensure_labels(store, root) if with_labels else {}
    return {
        "admins": admins,
        "pilots": pilots,
        "labels": labels,
        "changed": bool(admins or pilots or any(item.get("added") for item in labels.values())),
    }


def summary(result: dict) -> list[str]:
    """把 ``run`` 的结果变成几行给人看的话；没做事就返回空列表。"""
    lines = []
    if result["admins"]:
        lines.append("已创建/纠正管理员：" + "、".join(result["admins"]))
    if result["pilots"]:
        lines.append("已补试点账户：" + "、".join(result["pilots"]))
    for name, stat in result["labels"].items():
        if stat.get("missing"):
            lines.append(f"{name}：目录不存在，跳过打标签")
        elif stat.get("added"):
            note = f"（{stat['unmapped']} 份没有分类命中，落在默认科室）" if stat["unmapped"] else ""
            lines.append(f"{name}：给 {stat['added']}/{stat['total']} 份资料打了科室标签{note}")
    return lines
"""Seed phase-1 access state: three admins, profiles for existing accounts, document labels.

    .venv/bin/python scripts/seed_access.py --labels
    .venv/bin/python scripts/seed_access.py --labels

Labels are derived from each corpus's lineage: project code -> dominant top category -> section.
A document whose code is missing lands in the department's first technical section and is counted
in the report, so the gap is visible instead of silent.
"""

import argparse
import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.access.model import SECTIONS  # noqa: E402
from src.access.store import AccessStore  # noqa: E402
from src.agent.config import get_settings  # noqa: E402
from src.auth import Accounts  # noqa: E402

LIBRARIES = {
    "自然科学基金-AI与机器人自动化": "robot",
    "自然科学基金-AI与医疗": "medical",
}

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


def project_sections(library: Path, department: str) -> dict[str, str]:
    """project code -> section id, by the dominant top category in lineage.json."""
    return dominant_from_categories(library, department, CATEGORY_SECTION[department])


def dominant_from_categories(library: Path, department: str, mapping: dict[str, str]) -> dict[str, str]:
    lineage = json.loads((library / "lineage.json").read_text(encoding="utf-8"))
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
    """doc_id -> project code, parsed from the stored origin filename."""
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


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--labels", action="store_true", help="backfill document labels")
    parser.add_argument("--password", default="123456")
    args = parser.parse_args()

    settings = get_settings()
    accounts = Accounts(settings.user_dir)
    store = AccessStore(settings.user_dir)

    existing = {item["username"] for item in accounts.list()}
    for username, role in (("admin-sys", "sys"), ("admin-aut", "aut"), ("admin-saf", "saf")):
        if username not in existing:
            accounts.create(username, args.password, "admin")
            print(f"created {username}")
        store.set_profile(username, account_class="admin", admin_role=role)

    # Legacy accounts get a business profile so the pilot has real people to test with.
    for username, post, department, section in (
        ("owner", "leader", "robot", "perceive"),
        ("user", "member", "robot", "perceive"),
        ("admin", "member", "robot", "perceive"),
    ):
        if username in existing or username == "admin":
            profile = store.profile(username)
            if profile.account_class == "business" and not profile.department_id:
                store.set_profile(username, account_class="business", post=post,
                                  department_id=department, section_id=section)
                print(f"profile {username}: {post} {department}/{section}")

    if args.labels:
        for library_name, department in LIBRARIES.items():
            library = ROOT / ".knowledge" / library_name
            sections = project_sections(library, department)
            docs = document_codes(library / "datadb" / "knowledge.sqlite3")
            fallback = SECTIONS[department][0][0]
            counts: Counter = Counter()
            for doc_id, code in docs.items():
                section = sections.get(code, fallback)
                if code not in sections:
                    counts["unmapped"] += 1
                store.set_label(doc_id, department_id=department, section_id=section,
                                classified=False, actor="seed_access")
                counts[section] += 1
            print(f"{library_name}: {len(docs)} docs -> {dict(counts)}")

    print("profiles:", {p.username: (p.account_class, p.post, p.admin_role, p.department_id, p.section_id)
                        for p in store.profiles()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

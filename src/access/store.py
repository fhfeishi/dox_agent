
import hashlib
import json
import secrets
import time
from pathlib import Path

from ..core.db import connect, migrate
from .model import CORPUS_DEPARTMENTS, DEPARTMENTS, SECTIONS, Profile, section_type


def _drop_compression(db):
    """删掉 doc_labels.compression（旧库才有）。"""
    columns = {row[1] for row in db.execute("PRAGMA table_info(doc_labels)")}
    if "compression" in columns:
        db.execute("ALTER TABLE doc_labels DROP COLUMN compression")


def _unassigned_labels(db):
    """标签的部门/科室允许为空：NULL 表示未分配资料。"""
    db.execute("""CREATE TABLE doc_labels_v2 (
         doc_id TEXT PRIMARY KEY, department_id TEXT, section_id TEXT,
         classified INTEGER NOT NULL DEFAULT 0,
         uploader TEXT NOT NULL DEFAULT '', updated_by TEXT NOT NULL DEFAULT '', updated_at REAL NOT NULL)""")
    db.execute("""INSERT INTO doc_labels_v2 SELECT doc_id, NULLIF(department_id, ''), NULLIF(section_id, ''),
         classified, uploader, updated_by, updated_at FROM doc_labels""")
    db.execute("DROP TABLE doc_labels")
    db.execute("ALTER TABLE doc_labels_v2 RENAME TO doc_labels")
    db.execute("""CREATE TABLE doc_label_history_v2 (
         id INTEGER PRIMARY KEY AUTOINCREMENT, doc_id TEXT NOT NULL,
         from_department TEXT, from_section TEXT, to_department TEXT, to_section TEXT,
         actor TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', at REAL NOT NULL)""")
    db.execute("""INSERT INTO doc_label_history_v2 SELECT id, doc_id, from_department, from_section,
         to_department, to_section, actor, reason, at FROM doc_label_history""")
    db.execute("DROP TABLE doc_label_history")
    db.execute("ALTER TABLE doc_label_history_v2 RENAME TO doc_label_history")
    db.execute("CREATE INDEX IF NOT EXISTS doc_label_history_doc ON doc_label_history(doc_id)")


SCHEMA = [
    """CREATE TABLE IF NOT EXISTS departments (id TEXT PRIMARY KEY, name TEXT NOT NULL);
       CREATE TABLE IF NOT EXISTS sections (
         id TEXT PRIMARY KEY, department_id TEXT NOT NULL, name TEXT NOT NULL, type TEXT NOT NULL);""",
    """CREATE TABLE IF NOT EXISTS profiles (
         username TEXT PRIMARY KEY, account_class TEXT NOT NULL DEFAULT 'business',
         post TEXT, admin_role TEXT, department_id TEXT, section_id TEXT,
         created_at REAL NOT NULL, updated_at REAL NOT NULL);""",
    """CREATE TABLE IF NOT EXISTS doc_labels (
         doc_id TEXT PRIMARY KEY, department_id TEXT NOT NULL, section_id TEXT NOT NULL,
         classified INTEGER NOT NULL DEFAULT 0,
         uploader TEXT NOT NULL DEFAULT '', updated_by TEXT NOT NULL DEFAULT '', updated_at REAL NOT NULL);""",
    """CREATE TABLE IF NOT EXISTS grants (
         id TEXT PRIMARY KEY, account TEXT NOT NULL, doc_id TEXT NOT NULL,
         granted_by TEXT NOT NULL, approved_by TEXT NOT NULL, from_ts REAL NOT NULL,
         until_ts REAL NOT NULL, reason TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT 'active',
         form_kind TEXT NOT NULL DEFAULT 'normal');""",
    """CREATE INDEX IF NOT EXISTS grants_account_doc ON grants(account, doc_id);""",
    """CREATE TABLE IF NOT EXISTS access_requests (
         id TEXT PRIMARY KEY, kind TEXT NOT NULL, payload TEXT NOT NULL, requester TEXT NOT NULL,
         state TEXT NOT NULL, created_at REAL NOT NULL, decided_by TEXT, decided_at REAL,
         expire_at REAL, note TEXT NOT NULL DEFAULT '');""",
    """CREATE TABLE IF NOT EXISTS audit_events (
         seq INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, actor TEXT NOT NULL,
         action TEXT NOT NULL, object_type TEXT NOT NULL, object_id TEXT NOT NULL,
         decision TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '',
         prev_hash TEXT NOT NULL, hash TEXT NOT NULL);""",
    """CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);""",
    "ALTER TABLE profiles ADD COLUMN disabled INTEGER NOT NULL DEFAULT 0;",
    """CREATE TABLE IF NOT EXISTS doc_meta (
         doc_id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '', project_no TEXT NOT NULL DEFAULT '',
         pi TEXT NOT NULL DEFAULT '', year_from INTEGER, year_to INTEGER,
         tech_field TEXT NOT NULL DEFAULT '[]', abstract TEXT NOT NULL DEFAULT '',
         method TEXT NOT NULL DEFAULT '', updated_by TEXT NOT NULL DEFAULT '', updated_at REAL NOT NULL);""",
    "ALTER TABLE departments ADD COLUMN corpus_name TEXT NOT NULL DEFAULT '';",
    "ALTER TABLE sections ADD COLUMN active INTEGER NOT NULL DEFAULT 1;",
    """UPDATE departments SET corpus_name='自然科学基金-AI与机器人自动化' WHERE id='robot' AND corpus_name='';
       UPDATE departments SET corpus_name='自然科学基金-AI与医疗' WHERE id='medical' AND corpus_name='';""",
    """CREATE TABLE sections_v2 (
         id TEXT NOT NULL, department_id TEXT NOT NULL, name TEXT NOT NULL, type TEXT NOT NULL,
         active INTEGER NOT NULL DEFAULT 1, PRIMARY KEY (id, department_id));
       INSERT OR IGNORE INTO sections_v2 (id, department_id, name, type, active)
         SELECT id, department_id, name, type, active FROM sections;
       DROP TABLE sections;
       ALTER TABLE sections_v2 RENAME TO sections;
       INSERT OR IGNORE INTO sections (id, department_id, name, type, active)
         VALUES ('publicity','medical','宣传管理科','publicity',1);""",
    _drop_compression,
    """CREATE TABLE IF NOT EXISTS doc_label_history (
         id INTEGER PRIMARY KEY AUTOINCREMENT, doc_id TEXT NOT NULL,
         from_department TEXT NOT NULL, from_section TEXT NOT NULL,
         to_department TEXT NOT NULL, to_section TEXT NOT NULL,
         actor TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', at REAL NOT NULL);""",
    """CREATE INDEX IF NOT EXISTS doc_label_history_doc ON doc_label_history(doc_id);""",
    """CREATE TABLE IF NOT EXISTS doc_issues (
         id INTEGER PRIMARY KEY AUTOINCREMENT, doc_id TEXT NOT NULL,
         kind TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
         reporter TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'open',
         created_at REAL NOT NULL, resolved_at REAL, resolved_by TEXT);""",
    """CREATE INDEX IF NOT EXISTS doc_issues_open ON doc_issues(state, created_at);""",
    _unassigned_labels,
]

REQUEST_DAYS = (7, 15, 30)
RENEW_CAP_DAYS = 90
CORPUS_DEPARTMENTS_BY_DEPT = {department: name for name, department in CORPUS_DEPARTMENTS.items()}
MAX_TOTAL_DAYS = 90
MAX_DOCS = 20
MAX_TOTAL_DAYS = 90


def _now() -> float:
    return time.time()


class AccessStore:
    def __init__(self, directory: Path):
        self.path = Path(directory) / "access.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        migrate(self.path, SCHEMA)
        self._seed_org()

    def connect(self):
        return connect(self.path, timeout=15)

    def _seed_org(self):
        with self.connect() as db:
            for department_id, name in DEPARTMENTS.items():
                corpus = CORPUS_DEPARTMENTS_BY_DEPT.get(department_id, "")
                db.execute("INSERT OR IGNORE INTO departments (id, name, corpus_name) VALUES (?,?,?)",
                           (department_id, name, corpus))
                for section_id, section_name, kind in SECTIONS[department_id]:
                    db.execute("INSERT OR IGNORE INTO sections (id, department_id, name, type) VALUES (?,?,?,?)",
                               (section_id, department_id, section_name, kind))

    def setting(self, key: str, default: str = "") -> str:
        with self.connect() as db:
            row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.connect() as db:
            db.execute("INSERT INTO settings VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                       (key, value))

    def watermark(self) -> dict:
        """水印配置：场景开关 + 文案模板 + 样式。下载/报告/审计强制开启，页图可关。"""
        import json

        from .watermark import DEFAULT_STYLE, normalize_style
        raw = self.setting("watermark.config", "")
        from .watermark import normalize_classified, normalize_grant
        config = {"page": True, "template": "{部门}-{科室}-{账户}", "style": dict(DEFAULT_STYLE),
                  "grant": normalize_grant(None), "classified": normalize_classified(None)}
        if raw:
            try:
                stored = json.loads(raw)
            except ValueError:
                stored = {}
            config.update({key: value for key, value in stored.items()
                           if key not in ("style", "grant", "classified")})
            config["style"] = normalize_style(stored.get("style"))
            config["grant"] = normalize_grant(stored.get("grant"))
            config["classified"] = normalize_classified(stored.get("classified"))
        return config

    def watermark_options(self) -> dict:
        """ExportJob 需要的水印参数，一处取齐（设计 §7.7）。"""
        config = self.watermark()
        return {"template": config["template"], "style": config["style"],
                "grant": config["grant"], "classified_config": config["classified"]}

    def set_watermark(self, *, page: bool, template: str, style: dict | None, actor: str,
                      grant: dict | None = None, classified: dict | None = None) -> dict:
        import json

        from .watermark import DEFAULT_TEMPLATE, normalize_classified, normalize_grant, normalize_style
        config = {"page": bool(page), "template": template.strip() or DEFAULT_TEMPLATE,
                  "style": normalize_style(style),
                  "grant": normalize_grant(grant), "classified": normalize_classified(classified)}
        self.set_setting("watermark.config", json.dumps(config, ensure_ascii=False))
        self.audit(actor, "watermark_config", "settings", "watermark", "update", config)
        return config

    def type_label(self, profile: Profile) -> str:
        """五类账户类型的显示名；科室类型从库里读，新增部门也认得宣传科。"""
        from .model import ADMIN_LABELS
        if profile.is_admin:
            return ADMIN_LABELS.get(profile.admin_role or "", "管理员")
        if profile.post == "chief":
            return "大领导"
        if profile.post == "agency":
            return "机关人员"
        if profile.post == "leader":
            return "部门领导"
        if profile.post == "handler":
            return "科室成员-资料管理"
        if profile.section_id is None:
            return "未分配科室成员"
        if self.section_type_of(profile.department_id, profile.section_id) == "publicity":
            return "科室成员-宣传管理"
        return "科室成员-技术向"

    def interface_of(self, profile: Profile) -> str:
        if profile.is_admin:
            return "admin"
        if profile.post in ("chief", "agency"):
            return profile.post
        if profile.post == "handler":
            return "handler"
        if profile.post == "leader":
            return "leader"
        if profile.section_id is None:
            return "unassigned"
        if self.section_type_of(profile.department_id, profile.section_id) == "publicity":
            return "publicity"
        return "member"

    def org(self) -> list[dict]:
        with self.connect() as db:
            departments = db.execute("SELECT id, name, corpus_name FROM departments ORDER BY id").fetchall()
            sections = db.execute("SELECT id, department_id, name, type, active FROM sections "
                                  "ORDER BY department_id, id").fetchall()
            counts = {(dept, sec): total for dept, sec, total in db.execute(
                "SELECT department_id, section_id, COUNT(*) FROM doc_labels GROUP BY 1,2")}
        return [{"id": dept_id, "name": name, "corpus_name": corpus,
                 "sections": [{"id": sid, "name": sname, "type": kind, "active": bool(active),
                               "documents": counts.get((dept, sid), 0)}
                              for sid, dept, sname, kind, active in sections if dept == dept_id]}
                for dept_id, name, corpus in departments]

    def section_documents(self, department_id: str, section_id: str) -> list[dict]:
        """停用科室前导出的清单：标题、负责人、年份都从 doc_meta 取。"""
        with self.connect() as db:
            return [{"doc_id": row[0], "title": row[1] or row[0], "pi": row[2],
                     "year_from": row[3], "year_to": row[4], "classified": bool(row[5])}
                    for row in db.execute(
                        "SELECT l.doc_id, m.title, m.pi, m.year_from, m.year_to, l.classified "
                        "FROM doc_labels l LEFT JOIN doc_meta m ON m.doc_id=l.doc_id "
                        "WHERE l.department_id=? AND l.section_id=? ORDER BY l.doc_id",
                        (department_id, section_id))]

    def department_of_corpus(self, corpus_name: str) -> str | None:
        with self.connect() as db:
            row = db.execute("SELECT id FROM departments WHERE corpus_name=?", (corpus_name,)).fetchone()
        return row[0] if row else None

    def section_type_of(self, department_id: str | None, section_id: str | None) -> str | None:
        with self.connect() as db:
            row = db.execute("SELECT type FROM sections WHERE id=? AND department_id=? AND active=1",
                             (section_id, department_id)).fetchone()
        return row[0] if row else section_type(department_id, section_id)

    def add_department(self, name: str, corpus_name: str, *, actor: str,
                       sections: list[tuple[str, str]] | None = None) -> dict:
        """建部门同时把科室建齐。"""
        department_id = "d-" + secrets.token_hex(3)
        planned = sections or ([(f"技术科室{i}", "tech") for i in range(1, 5)] + [("宣传管理科", "publicity")])
        with self.connect() as db:
            db.execute("INSERT INTO departments VALUES (?,?,?)", (department_id, name.strip(), corpus_name.strip()))
            for index, (section_name, kind) in enumerate(planned):
                suffix = "p" if kind == "publicity" else f"t{index + 1}"
                db.execute("INSERT INTO sections VALUES (?,?,?,?,1)",
                           (f"{department_id}-{suffix}", department_id, section_name.strip(), kind))
        self.audit(actor, "org_add", "department", department_id, "created",
                   {"name": name, "corpus": corpus_name, "sections": [n for n, _ in planned]})
        return {"id": department_id}

    def rename_department(self, department_id: str, name: str, *, actor: str) -> None:
        with self.connect() as db:
            db.execute("UPDATE departments SET name=? WHERE id=?", (name.strip(), department_id))
        self.audit(actor, "org_rename", "department", department_id, name)

    def add_section(self, department_id: str, name: str, kind: str, *, actor: str) -> dict:
        section_id = "s-" + secrets.token_hex(3)
        with self.connect() as db:
            db.execute("INSERT INTO sections VALUES (?,?,?,?,1)", (section_id, department_id, name.strip(), kind))
        self.audit(actor, "org_add", "section", section_id, "created", {"department": department_id, "name": name})
        return {"id": section_id}

    def rename_section(self, section_id: str, name: str, *, actor: str) -> None:
        with self.connect() as db:
            db.execute("UPDATE sections SET name=? WHERE id=?", (name.strip(), section_id))
        self.audit(actor, "org_rename", "section", section_id, name)

    def set_section_active(self, section_id: str, active: bool, *, actor: str,
                           department_id: str | None = None) -> int:
        """停用科室后，科室内的人变成“未分配科室成员”：保留账户与历史，等 sys 重新安排。"""
        with self.connect() as db:
            if department_id:
                db.execute("UPDATE sections SET active=? WHERE id=? AND department_id=?",
                           (int(active), section_id, department_id))
            else:
                db.execute("UPDATE sections SET active=? WHERE id=?", (int(active), section_id))
            moved = 0
            if not active:
                marks = "SELECT username FROM profiles WHERE section_id=? AND account_class='business'"
                moved = len(db.execute(marks, (section_id,)).fetchall())
                db.execute("UPDATE profiles SET section_id=NULL, updated_at=? "
                           "WHERE section_id=? AND account_class='business'", (_now(), section_id))
        self.audit(actor, "org_section", "section", section_id,
                   "active" if active else "inactive", {"unassigned": moved})
        return moved

    def set_disabled(self, username: str, disabled: bool, *, actor: str) -> None:
        with self.connect() as db:
            db.execute("UPDATE profiles SET disabled=?, updated_at=? WHERE username=?",
                       (int(disabled), _now(), username))
        self.audit(actor, "account_disable" if disabled else "account_enable", "account", username,
                   "disabled" if disabled else "active")

    def disabled(self, username: str) -> bool:
        with self.connect() as db:
            row = db.execute("SELECT disabled FROM profiles WHERE username=?", (username,)).fetchone()
        return bool(row and row[0])

    def profile(self, username: str) -> Profile:
        with self.connect() as db:
            row = db.execute(
                "SELECT username, account_class, post, admin_role, department_id, section_id "
                "FROM profiles WHERE username=?", (username,)).fetchone()
        if row is None:
            return Profile(username, "business", "member", None, None, None)
        return Profile(*row)

    def set_profile(self, username: str, *, account_class: str, post: str | None = None,
                    admin_role: str | None = None, department_id: str | None = None,
                    section_id: str | None = None) -> Profile:
        now = _now()
        with self.connect() as db:
            db.execute(
                "INSERT INTO profiles (username, account_class, post, admin_role, department_id, section_id, "
                "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?) "
                "ON CONFLICT(username) DO UPDATE SET account_class=excluded.account_class, "
                "post=excluded.post, admin_role=excluded.admin_role, department_id=excluded.department_id, "
                "section_id=excluded.section_id, updated_at=excluded.updated_at",
                (username, account_class, post, admin_role, department_id, section_id, now, now))
        return self.profile(username)

    META_FIELDS = ("title", "project_no", "pi", "year_from", "year_to", "tech_field", "abstract", "method")

    def meta(self, doc_id: str) -> dict | None:
        with self.connect() as db:
            row = db.execute("SELECT doc_id, title, project_no, pi, year_from, year_to, tech_field, abstract, "
                             "method, updated_by, updated_at FROM doc_meta WHERE doc_id=?", (doc_id,)).fetchone()
        if row is None:
            return None
        return {"doc_id": row[0], "title": row[1], "project_no": row[2], "pi": row[3],
                "year_from": row[4], "year_to": row[5], "tech_field": json.loads(row[6] or "[]"),
                "abstract": row[7], "method": row[8], "updated_by": row[9], "updated_at": row[10]}

    def set_meta(self, doc_id: str, *, actor: str, audit: bool = True, **fields) -> dict:
        values = {key: fields[key] for key in self.META_FIELDS if key in fields}
        current = self.meta(doc_id) or {"title": "", "project_no": "", "pi": "", "year_from": None,
                                        "year_to": None, "tech_field": [], "abstract": "", "method": ""}
        merged = {**current, **values}
        with self.connect() as db:
            db.execute("INSERT INTO doc_meta VALUES (?,?,?,?,?,?,?,?,?,?,?) "
                       "ON CONFLICT(doc_id) DO UPDATE SET title=excluded.title, project_no=excluded.project_no, "
                       "pi=excluded.pi, year_from=excluded.year_from, year_to=excluded.year_to, "
                       "tech_field=excluded.tech_field, abstract=excluded.abstract, method=excluded.method, "
                       "updated_by=excluded.updated_by, updated_at=excluded.updated_at",
                       (doc_id, merged["title"] or "", merged["project_no"] or "", merged["pi"] or "",
                        merged["year_from"], merged["year_to"],
                        json.dumps(merged["tech_field"] or [], ensure_ascii=False),
                        merged["abstract"] or "", merged["method"] or "", actor, _now()))
        if audit:
            self.audit(actor, "doc_meta", "document", doc_id, "update", {"fields": sorted(values)})
        return self.meta(doc_id) or {}

    def delete_profile(self, username: str) -> None:
        with self.connect() as db:
            db.execute("DELETE FROM profiles WHERE username=?", (username,))

    def profiles(self) -> list[Profile]:
        with self.connect() as db:
            rows = db.execute("SELECT username, account_class, post, admin_role, department_id, section_id "
                              "FROM profiles ORDER BY username").fetchall()
        return [Profile(*row) for row in rows]

    def label(self, doc_id: str) -> dict | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT department_id, section_id, classified, uploader, updated_by, updated_at "
                "FROM doc_labels WHERE doc_id=?", (doc_id,)).fetchone()
        if row is None:
            return None
        return {"department_id": row[0], "section_id": row[1], "classified": bool(row[2]),
                "uploader": row[3], "updated_by": row[4], "updated_at": row[5]}

    def labels(self) -> dict[str, dict]:
        with self.connect() as db:
            rows = db.execute("SELECT doc_id, department_id, section_id FROM doc_labels").fetchall()
        return {row[0]: {"department_id": row[1], "section_id": row[2]} for row in rows}

    def set_label(self, doc_id: str, *, department_id: str | None, section_id: str | None, classified: bool,
                  actor: str, reason: str = "") -> dict:
        if department_id is None:
            if section_id is not None:
                raise ValueError("未分配资料不能指定科室")
        else:
            with self.connect() as db:
                known_department = db.execute("SELECT 1 FROM departments WHERE id=?", (department_id,)).fetchone()
                known_section = db.execute(
                    "SELECT 1 FROM sections WHERE id=? AND department_id=?", (section_id, department_id)).fetchone()
            if known_department is None:
                raise ValueError("未知部门")
            if known_section is None:
                raise ValueError("未知科室")
        now = _now()
        with self.connect() as db:
            before = db.execute("SELECT department_id, section_id FROM doc_labels WHERE doc_id=?",
                                (doc_id,)).fetchone()
            db.execute(
                "INSERT INTO doc_labels (doc_id, department_id, section_id, classified, uploader, updated_by, updated_at) "
                "VALUES (?,?,?,?,?,?,?) "
                "ON CONFLICT(doc_id) DO UPDATE SET department_id=excluded.department_id, "
                "section_id=excluded.section_id, classified=excluded.classified, "
                "updated_by=excluded.updated_by, updated_at=excluded.updated_at",
                (doc_id, department_id, section_id, int(classified), actor, actor, now))
            moved = before is not None and tuple(before) != (department_id, section_id)
            if moved:
                db.execute(
                    "INSERT INTO doc_label_history (doc_id, from_department, from_section, "
                    "to_department, to_section, actor, reason, at) VALUES (?,?,?,?,?,?,?,?)",
                    (doc_id, before[0], before[1], department_id, section_id, actor, reason, now))
        self.audit(actor, "doc_label", "doc", doc_id, "set",
                   {"department_id": department_id, "section_id": section_id,
                    "classified": classified, "moved_from": list(before) if moved else None,
                    "reason": reason if moved else ""})
        return self.label(doc_id)

    ISSUE_KINDS = ("label", "parse", "content")

    def report_issue(self, *, doc_id: str, kind: str, note: str, reporter: str) -> dict:
        """记一条资料问题。同一人重复报同一份同一类，合并成一条，不刷屏。"""
        if kind not in self.ISSUE_KINDS:
            raise ValueError("问题类型不在可选范围内")
        now = time.time()
        with self.connect() as db:
            existing = db.execute(
                "SELECT id FROM doc_issues WHERE doc_id=? AND kind=? AND reporter=? AND state='open'",
                (doc_id, kind, reporter)).fetchone()
            if existing:
                db.execute("UPDATE doc_issues SET note=?, created_at=? WHERE id=?",
                           (note.strip()[:500], now, existing[0]))
                issue_id = existing[0]
            else:
                cursor = db.execute(
                    "INSERT INTO doc_issues (doc_id, kind, note, reporter, state, created_at) "
                    "VALUES (?,?,?,?,'open',?)", (doc_id, kind, note.strip()[:500], reporter, now))
                issue_id = cursor.lastrowid
        return self.issue(issue_id)

    def issue(self, issue_id: int) -> dict:
        with self.connect() as db:
            row = db.execute(
                "SELECT id, doc_id, kind, note, reporter, state, created_at, resolved_at, resolved_by "
                "FROM doc_issues WHERE id=?", (issue_id,)).fetchone()
        if row is None:
            raise KeyError(issue_id)
        return self._issue_row(row)

    @staticmethod
    def _issue_row(row) -> dict:
        return {"id": row[0], "doc_id": row[1], "kind": row[2], "note": row[3], "reporter": row[4],
                "state": row[5], "created_at": row[6], "resolved_at": row[7], "resolved_by": row[8]}

    def issues(self, *, state: str = "", doc_id: str = "", reporter: str = "") -> list[dict]:
        """问题清单，新的在前。资料管理成员按本科室看，三员看全部（调用方负责过滤范围）。"""
        where, args = [], []
        if state:
            where.append("state=?")
            args.append(state)
        if doc_id:
            where.append("doc_id=?")
            args.append(doc_id)
        if reporter:
            where.append("reporter=?")
            args.append(reporter)
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        with self.connect() as db:
            rows = db.execute(
                "SELECT id, doc_id, kind, note, reporter, state, created_at, resolved_at, resolved_by "
                f"FROM doc_issues{clause} ORDER BY created_at DESC, id DESC", args).fetchall()
        return [self._issue_row(row) for row in rows]

    def resolve_issue(self, issue_id: int, *, actor: str) -> dict:
        with self.connect() as db:
            db.execute("UPDATE doc_issues SET state='resolved', resolved_at=?, resolved_by=? WHERE id=?",
                       (time.time(), actor, issue_id))
        return self.issue(issue_id)

    def label_history(self, doc_id: str) -> list[dict]:
        """一份资料的科室变更链，新的在前。没移动过就是空列表。"""
        with self.connect() as db:
            rows = db.execute(
                "SELECT from_department, from_section, to_department, to_section, actor, reason, at "
                "FROM doc_label_history WHERE doc_id=? ORDER BY at DESC, id DESC", (doc_id,)).fetchall()
        return [{"from_department": r[0], "from_section": r[1], "to_department": r[2],
                 "to_section": r[3], "actor": r[4], "reason": r[5], "at": r[6]} for r in rows]

    def active_grant(self, username: str, doc_id: str, now: float | None = None) -> dict | None:
        now = now or _now()
        with self.connect() as db:
            row = db.execute(
                "SELECT id, from_ts, until_ts, form_kind FROM grants "
                "WHERE account=? AND doc_id=? AND state='active' AND until_ts>? ORDER BY until_ts DESC LIMIT 1",
                (username, doc_id, now)).fetchone()
        if row is None:
            return None
        return {"id": row[0], "from": row[1], "until": row[2], "form_kind": row[3]}

    def readable(self, profile: Profile, doc_id: str, now: float | None = None) -> bool:
        """The one decision. Unlabelled or unassigned documents are visible only to their uploader."""
        if profile.is_admin or profile.post in ("chief", "agency"):
            return True
        label = self.label(doc_id)
        if label is None:
            return False
        if label["department_id"] is None or label["section_id"] is None:
            return label["uploader"] == profile.username
        if label["department_id"] != profile.department_id:
            return False
        if label["section_id"] == profile.section_id:
            return True
        if profile.post == "leader":
            return True
        if self.section_type_of(profile.department_id, profile.section_id) == "publicity":
            return True
        return self.active_grant(profile.username, doc_id, now) is not None

    def downloadable(self, profile: Profile, doc_id: str) -> bool:
        """三员也允许下载：文件一律带水印，水印本身由系统管理台统一配置（§6）。"""
        return self.readable(profile, doc_id)

    def visible_doc_ids(self, profile: Profile, doc_ids: list[str]) -> set[str]:
        return {doc_id for doc_id in doc_ids if self.readable(profile, doc_id)}

    def section_of(self, doc_ids: list[str]) -> dict[str, str | None]:
        """每份资料归属的科室 id（没有标签的给 None）。"""
        if not doc_ids:
            return {}
        found: dict[str, str | None] = {}
        with self.connect() as db:
            for start in range(0, len(doc_ids), 400):
                chunk = doc_ids[start:start + 400]
                marks = ",".join("?" * len(chunk))
                for doc_id, section_id in db.execute(
                        f"SELECT doc_id, section_id FROM doc_labels WHERE doc_id IN ({marks})", chunk):
                    found[doc_id] = section_id
        return {doc_id: found.get(doc_id) for doc_id in doc_ids}

    def has_labels(self) -> bool:
        """是否已经有任何部门/科室标签。"""
        with self.connect() as db:
            return db.execute("SELECT 1 FROM doc_labels LIMIT 1").fetchone() is not None

    def create_request(self, *, requester: str, doc_ids: list[str], days: int,
                       reason: str, kind: str = "normal", renew_of: str | None = None) -> dict:
        if not doc_ids:
            raise ValueError("至少选择一份资料")
        if len(doc_ids) > MAX_DOCS:
            raise ValueError(f"单次最多 {MAX_DOCS} 份")
        if days not in REQUEST_DAYS:
            raise ValueError("期限只能是 7 / 15 / 30 天")
        if not reason.strip():
            raise ValueError("请填写申请事由")
        post = self.profile(requester).post
        if post == "leader":
            raise ValueError("部门领导可读本部门全部资料，无需申请")
        if post in ("chief", "agency"):
            raise ValueError("该岗位可读全所资料，无需申请")
        now = _now()
        cap_from = None
        if kind == "renew":
            original = self.request(renew_of or "")
            if original["state"] != "granted" or original["requester"] != requester:
                raise ValueError("只有本人已开通的申请可以续期")
            if sorted(original["doc_ids"]) != sorted(doc_ids):
                raise ValueError("续期必须针对同一批资料")
            cap_from = (original["decided_at"] or original["created_at"])
            base = max(now, original["expire_at"] or now)
            remaining_days = int((cap_from + RENEW_CAP_DAYS * 86400 - base) // 86400)
            if remaining_days <= 0:
                raise ValueError("这批资料已达 90 天上限，请重新申请")
            days = min(days, remaining_days)
        request_id = secrets.token_hex(8)
        payload = json.dumps({"doc_ids": doc_ids, "days": days, "reason": reason.strip(),
                              "renew_of": renew_of, "cap_from": cap_from}, ensure_ascii=False)
        with self.connect() as db:
            db.execute("INSERT INTO access_requests VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (request_id, kind, payload, requester, "pending_leader", now, None, None, None, ""))
        self.audit(requester, "access_request", "request", request_id, "create",
                   {"doc_ids": doc_ids, "days": days, "kind": kind, "reason": reason})
        return self.request(request_id)

    def request(self, request_id: str) -> dict:
        with self.connect() as db:
            row = db.execute("SELECT id, kind, payload, requester, state, created_at, decided_by, "
                             "decided_at, expire_at, note FROM access_requests WHERE id=?",
                             (request_id,)).fetchone()
        if row is None:
            raise KeyError(request_id)
        return self._request_dict(row)

    @staticmethod
    def _request_dict(row) -> dict:
        payload = json.loads(row[2])
        return {"id": row[0], "kind": row[1], "doc_ids": payload.get("doc_ids", []),
                "days": payload.get("days"), "reason": payload.get("reason", ""),
                "renew_of": payload.get("renew_of"), "cap_from": payload.get("cap_from"),
                "requester": row[3], "state": row[4],
                "created_at": row[5], "decided_by": row[6], "decided_at": row[7],
                "expire_at": row[8], "note": row[9]}

    def requests(self, *, requester: str | None = None, state: str | None = None) -> list[dict]:
        query = "SELECT id, kind, payload, requester, state, created_at, decided_by, decided_at, expire_at, note FROM access_requests"
        clauses, values = [], []
        if requester:
            clauses.append("requester=?")
            values.append(requester)
        if state:
            clauses.append("state=?")
            values.append(state)
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY created_at DESC"
        with self.connect() as db:
            rows = db.execute(query, values).fetchall()
        return [self._request_dict(row) for row in rows]

    def pending_for_department(self, department_id: str) -> list[dict]:
        """待本部门领导审核的申请：申请人属于该部门、状态停在 pending_leader。"""
        return [item for item in self.requests(state="pending_leader")
                if (self.profile(item["requester"]).department_id or "") == department_id]

    def decide(self, request_id: str, *, actor: str, approve: bool, note: str = "",
               stage: str = "aut") -> dict:
        """两级审批：leader 推 pending_leader→pending_aut 或驳回；aut 落成授权。旧 pending 视为已在 aut 环节。"""
        item = self.request(request_id)
        now = _now()
        if stage == "leader":
            if item["state"] != "pending_leader":
                raise ValueError("该申请不在部门领导审核环节")
            if not approve:
                with self.connect() as db:
                    db.execute("UPDATE access_requests SET state='rejected', decided_by=?, decided_at=?, note=? "
                               "WHERE id=?", (actor, now, note, request_id))
                self.audit(actor, "access_decide", "request", request_id, "rejected", {"note": note, "stage": "leader"})
                return self.request(request_id)
            with self.connect() as db:
                db.execute("UPDATE access_requests SET state='pending_aut' WHERE id=?", (request_id,))
            self.audit(actor, "access_decide", "request", request_id, "leader_approved", {"note": note})
            return self.request(request_id)
        if item["state"] not in ("pending", "pending_aut"):
            raise ValueError("该申请已处理")
        if item["requester"] == actor:
            raise ValueError("不能审批自己提交的申请")
        state = "granted" if approve else "rejected"
        until = None
        if approve and item["kind"] == "renew":
            cap = (item.get("cap_from") or now) + RENEW_CAP_DAYS * 86400
            with self.connect() as db:
                existing = {row[0]: row[1] for row in db.execute(
                    "SELECT doc_id, until_ts FROM grants WHERE account=? AND state='active'", (item["requester"],))}
                until = None
                for doc_id in item["doc_ids"]:
                    base = max(existing.get(doc_id) or now, now)
                    until = min(base + item["days"] * 86400, cap)
                    db.execute("UPDATE grants SET until_ts=? WHERE account=? AND doc_id=? AND state='active'",
                               (until, item["requester"], doc_id))
                    if doc_id not in existing:
                        db.execute("INSERT INTO grants VALUES (?,?,?,?,?,?,?,?,?,?)",
                                   (secrets.token_hex(8), item["requester"], doc_id, item["requester"],
                                    actor, item.get("cap_from") or now, until, note or "", "active", "renew"))
                if item.get("renew_of"):
                    db.execute("UPDATE access_requests SET expire_at=? WHERE id=?", (until, item["renew_of"]))
        elif approve:
            until = now + item["days"] * 86400
            with self.connect() as db:
                for doc_id in item["doc_ids"]:
                    db.execute("INSERT INTO grants VALUES (?,?,?,?,?,?,?,?,?,?)",
                               (secrets.token_hex(8), item["requester"], doc_id, item["requester"],
                                actor, now, until, note or "", "active", item["kind"]))
        with self.connect() as db:
            db.execute("UPDATE access_requests SET state=?, decided_by=?, decided_at=?, expire_at=?, note=? "
                       "WHERE id=?", (state, actor, now, until, note, request_id))
        self.audit(actor, "access_decide", "request", request_id, state, {"note": note})
        return self.request(request_id)

    def renew_direct(self, request_id: str, *, actor: str, note: str = "") -> dict:
        item = self.request(request_id)
        if item["state"] != "granted":
            raise ValueError("只有已开通的申请可以续期")
        now = _now()
        until = now + item["days"] * 86400
        with self.connect() as db:
            marks = ",".join("?" * len(item["doc_ids"]))
            db.execute(f"UPDATE grants SET until_ts=? WHERE account=? AND doc_id IN ({marks}) AND state='active'",
                       [until, item["requester"], *item["doc_ids"]])
            db.execute("UPDATE access_requests SET expire_at=?, note=? WHERE id=?", (until, note, request_id))
        self.audit(actor, "access_renew", "request", request_id, "renewed", {"until": until})
        return self.request(request_id)

    def any_active_grant(self, username: str, doc_ids: list[str], now: float | None = None) -> bool:
        """这批资料里是否还有一份仍在生效：用来区分「已开通」与「已收回」。"""
        if not doc_ids:
            return False
        now = now or _now()
        with self.connect() as db:
            marks = ",".join("?" * len(doc_ids))
            row = db.execute(
                f"SELECT 1 FROM grants WHERE account=? AND state='active' AND until_ts>? "
                f"AND doc_id IN ({marks}) LIMIT 1", [username, now, *doc_ids]).fetchone()
        return row is not None

    def all_grants(self, *, active_only: bool = False, now: float | None = None) -> list[dict]:
        """授权清单：谁、哪份资料、谁批的、什么时候到期。授权管理员据此收回。"""
        now = now or _now()
        query = ("SELECT id, account, doc_id, granted_by, approved_by, from_ts, until_ts, state, reason, form_kind "
                 "FROM grants")
        if active_only:
            query += " WHERE state='active' AND until_ts>?"
        query += " ORDER BY until_ts DESC"
        with self.connect() as db:
            rows = db.execute(query, (now,) if active_only else ()).fetchall()
        return [{"id": row[0], "account": row[1], "doc_id": row[2], "granted_by": row[3],
                 "approved_by": row[4], "from": row[5], "until": row[6],
                 "state": "expired" if row[7] == "active" and row[6] <= now else row[7],
                 "reason": row[8], "form_kind": row[9]} for row in rows]

    def revoke_grant(self, grant_id: str, *, actor: str, note: str = "") -> dict:
        """提前收回一份授权：立即失效，留审计，不删记录（可追溯是谁在什么时候收回的）。"""
        with self.connect() as db:
            row = db.execute("SELECT account, doc_id, state, until_ts FROM grants WHERE id=?",
                             (grant_id,)).fetchone()
            if row is None:
                raise KeyError(grant_id)
            if row[2] != "active" or row[3] <= _now():
                raise ValueError("这份授权已经失效，无需收回")
            db.execute("UPDATE grants SET state='revoked' WHERE id=?", (grant_id,))
        self.audit(actor, "access_revoke", "grant", grant_id, "revoked",
                   {"account": row[0], "doc_id": row[1], "note": note})
        return {"id": grant_id, "account": row[0], "doc_id": row[1], "state": "revoked"}

    def grants_for(self, username: str, *, active_only: bool = False) -> list[dict]:
        now = _now()
        query = ("SELECT id, doc_id, from_ts, until_ts, state, form_kind FROM grants WHERE account=?")
        if active_only:
            query += " AND state='active' AND until_ts>?"
        query += " ORDER BY until_ts DESC"
        with self.connect() as db:
            rows = db.execute(query, (username, now) if active_only else (username,)).fetchall()
        return [{"id": r[0], "doc_id": r[1], "from": r[2], "until": r[3],
                 "state": "expired" if r[3] <= now and r[4] == "active" else r[4],
                 "form_kind": r[5]} for r in rows]

    def expire_grants(self, now: float | None = None) -> int:
        now = now or _now()
        with self.connect() as db:
            cursor = db.execute("UPDATE grants SET state='expired' WHERE state='active' AND until_ts<=?", (now,))
            return cursor.rowcount

    def audit(self, actor: str, action: str, object_type: str, object_id: str,
              decision: str, detail: dict | None = None) -> None:
        detail_text = json.dumps(detail or {}, ensure_ascii=False, sort_keys=True)
        with self.connect() as db:
            row = db.execute("SELECT hash FROM audit_events ORDER BY seq DESC LIMIT 1").fetchone()
            prev = row[0] if row else "0" * 64
            digest = hashlib.sha256(f"{prev}{time.time()}{actor}{action}{object_id}{decision}{detail_text}".encode()).hexdigest()
            db.execute("INSERT INTO audit_events (ts, actor, action, object_type, object_id, decision, detail, prev_hash, hash) "
                       "VALUES (?,?,?,?,?,?,?,?,?)",
                       (_now(), actor, action, object_type, object_id, decision, detail_text, prev, digest))

    def audit_events(self, limit: int = 100) -> list[dict]:
        with self.connect() as db:
            rows = db.execute("SELECT seq, ts, actor, action, object_type, object_id, decision, detail, hash "
                              "FROM audit_events ORDER BY seq DESC LIMIT ?", (limit,)).fetchall()
        return [{"seq": r[0], "ts": r[1], "actor": r[2], "action": r[3], "object_type": r[4],
                 "object_id": r[5], "decision": r[6], "detail": json.loads(r[7]), "hash": r[8]} for r in rows]

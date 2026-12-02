"""P1：把两个试点库的 doc_meta 一次性补齐（文件名 + lineage + 四维归档）。

    .venv/bin/python scripts/backfill_meta.py [--dry-run]

只写 doc_meta，不动 doc_labels；每条都用 `method` 标注来源，方便回查。
"""

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.access.brief import brief_for
from src.access.model import CORPUS_DEPARTMENTS
from src.access.store import AccessStore
from src.agent.config import Settings


def main() -> int:
    settings = Settings()
    root = Path(settings.corpora_root)
    store = AccessStore(settings.user_dir)
    dry = "--dry-run" in sys.argv
    total = 0
    for corpus in sorted(root.iterdir()):
        if not corpus.is_dir() or corpus.name not in CORPUS_DEPARTMENTS:
            continue
        database = corpus / "datadb" / "knowledge.sqlite3"
        if not database.exists():
            continue
        with sqlite3.connect(f"file:{database}?mode=ro", uri=True) as db:
            ids = [row[0] for row in db.execute("SELECT id FROM docs")]
        filled = 0
        for doc_id in ids:
            brief = brief_for(root, doc_id)
            if not brief:
                continue
            if not dry:
                store.set_meta(doc_id, actor="backfill", audit=False,
                               title=brief["title"], project_no=brief["project_no"], pi=brief["pi"],
                               year_from=brief["year_from"], year_to=brief["year_to"],
                               tech_field=brief["tech_field"], abstract=brief["abstract"],
                               method=brief["method"])
            filled += 1
        total += filled
        print(f"{corpus.name}: {filled}/{len(ids)}")
    print(f"共 {total} 份" + ("（试运行，未写入）" if dry else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

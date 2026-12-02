"""把不在架的资料库从版本库移除（本地目录保留）。

    .venv/bin/python scripts/retire_corpora.py --dry-run
    .venv/bin/python scripts/retire_corpora.py

只做 `git rm --cached`：文件仍在磁盘上，`CORPORA_ENABLED` 决定它们是否在架。
需要彻底删除时再手动 `rm -rf .knowledge/<库名>`。
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RETAINED = {"自然科学基金-AI与机器人自动化", "自然科学基金-AI与医疗"}


def main() -> int:
    root = ROOT / ".knowledge"
    targets = [child for child in sorted(root.iterdir())
               if child.is_dir() and not child.name.startswith(".") and child.name not in RETAINED]
    if not targets:
        print("没有需要下架的库")
        return 0
    dry = "--dry-run" in sys.argv
    total = 0
    for child in targets:
        tracked = subprocess.run(["git", "ls-files", "--", str(child)], cwd=ROOT,
                                 capture_output=True, text=True, check=True).stdout.split()
        print(f"{child.name}: {len(tracked)} 个已跟踪文件")
        total += len(tracked)
        if not dry and tracked:
            subprocess.run(["git", "rm", "-r", "--cached", "--quiet", "--", str(child)], cwd=ROOT, check=True)
    print(f"共 {total} 个文件" + ("（试运行，未改动）" if dry else " 已从版本库移除，本地文件保留"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

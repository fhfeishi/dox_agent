"""Seed phase-1 access state: three admins, pilot accounts, document labels.

    python scripts/seed_access.py            # admins + pilots only
    python scripts/seed_access.py --labels   # also backfill department/section labels
    python scripts/seed_access.py --password 你的口令

Idempotent: accounts that already exist are left alone (their password is never reset),
and only documents without a label are written. ``launch.cmd`` / ``launch.sh`` call the same
logic through ``launcher.py seed`` on every start, so this script is for running it by hand —
after deleting ``.local/``, or on a machine where the launcher was not used.
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.access import seed  # noqa: E402
from src.agent.config import get_settings  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--labels", action="store_true",
                        help="also backfill document labels (default: only when missing)")
    parser.add_argument("--password", default=seed.DEFAULT_PASSWORD)
    parser.add_argument("--skip-labels", action="store_true", help="accounts only")
    args = parser.parse_args()

    settings = get_settings()
    root = Path(settings.corpora_root).parent
    result = seed.run(root, settings.user_dir, password=args.password,
                      with_labels=not args.skip_labels)
    lines = seed.summary(result)
    for line in lines:
        print(line)
    if not lines:
        print("已经是初始化过的状态，没有改动。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

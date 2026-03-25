import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app import refresh_daily_snapshots


def main():
    result = refresh_daily_snapshots()
    print(
        "daily_refresh",
        f"latest_date={result['latest_date']}",
        f"inserted_days={result['inserted_days']}",
        f"inserted_rows={result['inserted_rows']}",
        f"local_upserted_rows={result['local_upserted_rows']}",
    )


if __name__ == "__main__":
    main()

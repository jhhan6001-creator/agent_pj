from datetime import datetime, time, timedelta, timezone
from pathlib import Path
import logging
import json

KST = timezone(timedelta(hours=9))
_path = Path(__file__).resolve().parents[1]/"config/holidays_kr.yaml"
if not _path.exists():
    logging.getLogger(__name__).warning("공휴일 표 없음. 주말만 제외합니다.")
HOLIDAYS = set(json.loads(_path.read_text(encoding="utf8"))) if _path.exists() else set()


def hours(start, end):
    if end < start:
        return -hours(end,start)
    d = start.astimezone(KST).date()
    total = 0.
    while d <= end.astimezone(KST).date():
        if d.weekday() < 5 and d.isoformat() not in HOLIDAYS:
            for a,b in [(9,12),(13,18)]:
                left = max(start,datetime.combine(d,time(a),KST))
                right = min(end,datetime.combine(d,time(b),KST))
                total += max(0.,(right-left).total_seconds()/3600)
        d += timedelta(days=1)
    return total

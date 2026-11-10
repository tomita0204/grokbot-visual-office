"""会社台帳の必要な列だけを短い読み取り専用 SELECT で取得する。"""
import sqlite3
from contextlib import closing
from pathlib import Path


def read_ledger(path, timeout=2):
    uri = Path(path).resolve().as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True, timeout=timeout)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA query_only=1')
        conn.execute('PRAGMA busy_timeout=2000')
        cases = conn.execute('SELECT id,title,status,stage,owner,risk,due_at,updated_at FROM cases').fetchall()
        approvals = conn.execute("SELECT id,case_id,subject,requested_by,requested_at,state FROM approvals WHERE state='open'").fetchall()
        latest = conn.execute('SELECT e.case_id,e.event,e.actor,e.created_at FROM case_events e WHERE e.id IN (SELECT MAX(id) FROM case_events GROUP BY case_id)').fetchall()
        results = conn.execute("SELECT e.case_id,e.event,e.actor,e.created_at FROM case_events e WHERE e.id IN (SELECT MAX(id) FROM case_events WHERE event='RESULT' GROUP BY case_id)").fetchall()
    return {'cases': [dict(r) for r in cases], 'approvals': [dict(r) for r in approvals], 'latest': [dict(r) for r in latest], 'results': [dict(r) for r in results]}


def parse_ledger_time(value):
    """秒または小数秒の UTC 時刻のみを受け付ける。"""
    import re
    from datetime import datetime, timezone
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z', value):
        return None
    try:
        return datetime.fromisoformat(value[:-1] + '+00:00').astimezone(timezone.utc)
    except ValueError:
        return None


def normalize_ledger_time(value):
    parsed = parse_ledger_time(value)
    return parsed.strftime('%Y-%m-%dT%H:%M:%SZ') if parsed else None

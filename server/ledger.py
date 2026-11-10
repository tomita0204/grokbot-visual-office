"""会社台帳の必要な列だけを短い読み取り専用 SELECT で取得する。"""
import sqlite3
from pathlib import Path


def read_ledger(path, timeout=2):
    uri = Path(path).resolve().as_uri() + '?mode=ro'
    with sqlite3.connect(uri, uri=True, timeout=timeout) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA query_only=1')
        conn.execute('PRAGMA busy_timeout=2000')
        cases = conn.execute('SELECT id,title,status,stage,owner,risk,due_at,updated_at FROM cases').fetchall()
        approvals = conn.execute("SELECT id,case_id,subject,requested_by,requested_at,state FROM approvals WHERE state='open'").fetchall()
        latest = conn.execute('SELECT e.case_id,e.event,e.actor,e.created_at FROM case_events e WHERE e.id IN (SELECT MAX(id) FROM case_events GROUP BY case_id)').fetchall()
        results = conn.execute("SELECT e.case_id,e.event,e.actor,e.created_at FROM case_events e WHERE e.id IN (SELECT MAX(id) FROM case_events WHERE event='RESULT' GROUP BY case_id)").fetchall()
    return {'cases': [dict(r) for r in cases], 'approvals': [dict(r) for r in approvals], 'latest': [dict(r) for r in latest], 'results': [dict(r) for r in results]}

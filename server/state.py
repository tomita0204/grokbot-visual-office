"""状態 JSON v2 の固定対応、検証、原子的な保存。"""
import copy
import hashlib
import json
import os
import re
import uuid
from datetime import datetime
from pathlib import Path

FIXED = (
    ('aya', 'あや', '04d48c51-0568-4b62-8138-ff4a90ea6697', 'chief', '#F2F2F2', 1),
    ('miku', 'みく', '8683510a-3b6a-4689-8756-239bbe677b79', 'chief', '#7CC7E8', 2),
    ('kyoko', 'きょうこ', '7c22b734-c474-40bf-a8f9-0f351279fa92', 'chief', '#F2F2F2', 3),
    ('haruka', 'はるか', '87fba6f3-8c7c-4154-ba20-779c460c07b5', 'chief', '#EE7800', 4),
    ('yuki', 'ゆうき', '46058b23-4f01-4120-9afa-e0163fc85ec0', 'chief', '#E60012', 5),
    ('sakura', 'さくら', 'a10ac7a2-bd35-41db-804e-189b3bd81c62', 'chief', '#F19EC2', 6),
    ('yoko', 'ようこ', '1b03fc6d-8c1f-4d00-b207-8163c488396e', 'chief', '#FF0000', 7),
    ('mausbot', 'MausBot', 'ddc5df40-e543-4a41-919a-0bea98f42a8d', 'support', '#8A94A6', 8),
)
LABELS = frozenset(('調査中','設計中','実装中','QA中','公開準備中','運用中','承認待ち','停止中','停滞中','着手確認中','期限超過','提出済み・受理待ち','案件完了','引き継ぎ中','差戻し対応中'))
STATUSES = frozenset(('working','idle','stuck','waiting_approval','offline','done'))
ISO = re.compile(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$')
HASH = re.compile(r'^sha256:[0-9a-f]{64}$')


def content_hash(state):
    obj = copy.deepcopy(state)
    office = obj['office']
    for key in ('updatedAt', 'collectedAt', 'contentHash'):
        office.pop(key, None)
    for source in office.get('sources', {}).values():
        source.pop('at', None)
    for key in ('measuredAt', 'accountsAt', 'tokensAt'):
        obj.get('usage', {}).pop(key, None)
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')
    return 'sha256:' + hashlib.sha256(raw).hexdigest()


def _require(condition, reason):
    if not condition:
        raise ValueError('schema_invalid:' + reason)


def _iso(value):
    if not isinstance(value, str) or not ISO.fullmatch(value):
        return False
    try:
        datetime.strptime(value, '%Y-%m-%dT%H:%M:%SZ')
        return True
    except ValueError:
        return False


def _uuid(value):
    try:
        return isinstance(value, str) and str(uuid.UUID(value)) == value.lower()
    except (ValueError, AttributeError):
        return False


def validate(state):
    try:
        _require(set(state) <= {'schemaVersion', 'office', 'usage', 'agents', 'rooms'}, 'top_fields')
        _require(state['schemaVersion'] == 2 and type(state['schemaVersion']) is int, 'version')
        office = state['office']
        _require(set(office) == {'name','updatedAt','collectedAt','refreshSec','staleAfterSec','contentHash','sources'}, 'office_fields')
        _require(office['name'] == '坂道ワークス', 'office_name')
        _require(_iso(office['updatedAt']) and _iso(office['collectedAt']), 'office_time')
        _require(type(office['refreshSec']) is int and office['refreshSec'] >= 10 and type(office['staleAfterSec']) is int and office['staleAfterSec'] >= office['refreshSec'], 'refresh')
        _require(set(office['sources']) == {'platform','ledger'}, 'source_names')
        for key in ('platform', 'ledger'):
            source = office['sources'][key]
            _require(set(source) == {'ok','at','error'}, 'source_fields')
            _require(type(source['ok']) is bool and (source['at'] is None or _iso(source['at'])) and (source['error'] is None or isinstance(source['error'], str)), 'source')
            _require(not source['ok'] or source['at'] is not None and source['error'] is None, 'source_success')
        _require(isinstance(office['contentHash'], str) and bool(HASH.fullmatch(office['contentHash'])) and office['contentHash'] == content_hash(state), 'hash')
        agents = state['agents']
        _require(isinstance(agents, list) and len(agents) == len(FIXED), 'agents_count')
        for agent, (_, name, bot_id, role, color, seat) in zip(agents, FIXED):
            _require(set(agent) <= {'id','name','role','kind','color','seat','status','label','currentTask','caseId','mainThreadId','activity','waitingForTeammates','unread','threads','tasks'}, 'agent_fields')
            _require((agent['id'], agent['name'], agent['role'], agent['kind'], agent['color'], agent['seat']) == (bot_id, name, role, 'human', color, seat), 'fixed_agent')
            _require(type(agent['seat']) is int and all(k not in agent or isinstance(agent[k], str) for k in ('currentTask','caseId')), 'agent_types')
            _require(agent['status'] in STATUSES and ('label' not in agent or agent['label'] in LABELS), 'agent_status')
            _require(_uuid(agent['mainThreadId']), 'main_thread')
            _require('activity' not in agent or agent['activity'] in ('idle','working','command','fetch','web'), 'activity')
            _require(all(k not in agent or type(agent[k]) is bool for k in ('waitingForTeammates','unread')), 'agent_flags')
            threads = agent.get('threads', [])
            tasks = agent.get('tasks', [])
            _require(isinstance(threads, list) and len(threads) <= 3 and isinstance(tasks, list) and len(tasks) <= 5, 'item_count')
            for thread in threads:
                _require(set(thread) <= {'id','title','state','busy','unread','updatedAt'}, 'thread_fields')
                _require('unread' not in thread or type(thread['unread']) is bool, 'thread_unread')
                _require(_uuid(thread['id']) and isinstance(thread['title'], str) and thread['state'] in ('running','waiting','idle','error','cancelled') and type(thread['busy']) is bool and _iso(thread['updatedAt']), 'thread')
            confirms = 0
            for task in tasks:
                _require(set(task) <= {'id','title','status','stage','label','source','dueAt','updatedAt','confirms'}, 'task_fields')
                _require(isinstance(task['id'], str) and isinstance(task['title'], str) and task['status'] in ('running','done','queued','stuck','cancelled') and task['source'] == 'ledger' and ('label' not in task or task['label'] in LABELS), 'task')
                _require('stage' not in task or isinstance(task['stage'], str), 'task_stage')
                for field in ('dueAt', 'updatedAt'):
                    _require(field not in task or _iso(task[field]), 'task_time')
                _require(isinstance(task.get('confirms', []), list), 'confirms')
                for confirm in task.get('confirms', []):
                    _require(set(confirm) <= {'approvalId','caseId','question','requestedAt','requestedBy'}, 'confirm_fields')
                    _require(type(confirm['approvalId']) is int and isinstance(confirm['caseId'], str) and isinstance(confirm['question'], str) and _iso(confirm['requestedAt']), 'confirm')
                    _require('requestedBy' not in confirm or isinstance(confirm['requestedBy'], str), 'confirm_requester')
                    confirms += 1
            _require(agent['status'] != 'waiting_approval' or confirms > 0, 'waiting_approval')
            _require(agent['status'] != 'done' or any(t.get('label') == '案件完了' for t in tasks), 'done')
            _require(agent['status'] != 'offline' or not any(k in agent for k in ('currentTask','caseId','threads','tasks')), 'offline')
        _require(isinstance(state.get('rooms', []), list), 'rooms')
        for room in state.get('rooms', []):
            _require(set(room) <= {'id','name','threadId','memberIds'}, 'room_fields')
            _require('memberIds' not in room or isinstance(room['memberIds'], list) and all(isinstance(v, str) for v in room['memberIds']), 'room_members')
            _require(all(isinstance(room[k], str) for k in ('id','name','threadId')), 'room')
        if 'usage' in state:
            usage = state['usage']
            _require(set(usage) <= {'measuredAt','accountsAt','accountsOk','accountsError','accounts','tokensAt','tokensOk','tokensError','tokens','money'}, 'usage_fields')
            for key in ('measuredAt','accountsAt','tokensAt'):
                _require(key not in usage or _iso(usage[key]), 'usage_time')
            _require(type(usage['accountsOk']) is bool and type(usage['tokensOk']) is bool and isinstance(usage.get('accounts', []), list) and usage['money']['costUsd'] is None, 'usage')
            _require(usage['money'] == {'costUsd':None, 'currency':None, 'note':'エンジンが金額を返さない'}, 'money')
            for field in ('accountsError','tokensError'):
                _require(field not in usage or usage[field] is None or isinstance(usage[field], str), 'usage_error')
            for account in usage.get('accounts', []):
                _require(set(account) <= {'id','name','plan','ok','error','fiveHour','weekly','monthly'}, 'account_fields')
                _require(isinstance(account['id'], str) and isinstance(account['name'], str) and type(account['ok']) is bool, 'account')
                _require(account.get('plan') is None or isinstance(account['plan'], str), 'account_plan')
                _require(account.get('error') is None or isinstance(account['error'], str), 'account_error')
                for key in ('fiveHour','weekly','monthly'):
                    period = account.get(key)
                    if period is None: continue
                    _require(set(period) <= {'available','usedPercent','remainingPercent','resetsAt'} and type(period['available']) is bool, 'account_period')
                    for percent in ('usedPercent','remainingPercent'):
                        value = period.get(percent)
                        _require(value is None or (type(value) is int and 0 <= value <= 100), 'account_percent')
                    _require(period.get('resetsAt') is None or _iso(period['resetsAt']), 'account_reset')
            if 'tokens' in usage:
                _require(bool(re.fullmatch(r'\d{4}-\d{2}-\d{2}', usage['tokens']['from'])) and bool(re.fullmatch(r'\d{4}-\d{2}-\d{2}', usage['tokens']['to'])), 'token_dates')
                _require(all(key in usage['tokens']['total'] and type(usage['tokens']['total'][key]) in (int, float) and usage['tokens']['total'][key] >= 0 for key in ('turns','input','output','cachedInput')), 'tokens')
                by_agent = usage['tokens'].get('byAgent', [])
                _require(isinstance(by_agent, list), 'tokens_agents')
                for row in by_agent:
                    _require(row['agentId'] in {x[2] for x in FIXED} and all(key in row and type(row[key]) in (int,float) and row[key] >= 0 for key in ('turns','input','output','cachedInput')), 'tokens_agent')
        json.dumps(state, ensure_ascii=False, allow_nan=False)
    except (KeyError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError('schema_invalid:structure') from exc
    return True


def write_atomic(path, state):
    validate(state)
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as stream:
        os.fchmod(stream.fileno(), 0o600)
        json.dump(state, stream, ensure_ascii=False, allow_nan=False, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)

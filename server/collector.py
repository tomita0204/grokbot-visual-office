"""状態を読み取り専用で収集し、前回値を維持する。"""
import copy
import json
import logging
import math
import threading
import time
import urllib.parse
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from .config import ROOT
from .ledger import normalize_ledger_time, parse_ledger_time, read_ledger
from .state import FIXED, content_hash, validate, write_atomic
from .upstream import request_json

STAGES = dict(intake='あや', planning='みく', research='きょうこ', design='はるか', development='ゆうき', qa='さくら', release='みく', operations='ようこ')
STAGE_LABELS = dict(research='調査中', design='設計中', development='実装中', qa='QA中', release='公開準備中', operations='運用中')


def now_utc():
    return datetime.now(timezone.utc)


def iso(dt):
    return dt.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def event_owner(case, results):
    if case['status'] == 'Done':
        actor = results.get(case['id'], {}).get('actor', '')
        return actor.split('@')[0]
    return STAGES.get(case['stage'], (case['owner'] or '').split('@')[0]) if case['stage'] != 'closed' else None


def make_task(case, approvals, event, now, bot):
    status = case['status']
    changed = parse_ledger_time(case['updated_at'])
    due = parse_ledger_time(case['due_at'])
    relevant = [a for a in approvals if a['case_id'] == case['id']]
    stale = bool(changed and (now - changed).total_seconds() >= 1800)
    busy = bool(bot.get('busy') or bot.get('activity') in ('working', 'command', 'fetch', 'web'))
    label = None
    if status == 'Blocked': label = '停止中'
    elif relevant: label = '承認待ち'
    elif status == 'Done': label = '案件完了'
    elif stale and not busy and status not in ('InProgress', 'Review', 'WaitingApproval', 'Canceled'): label = '停滞中'
    elif changed and due and due < now and status not in ('Done', 'Canceled', 'WaitingApproval'): label = '期限超過'
    elif event.get('event') == 'RESULT': label = '提出済み・受理待ち'
    elif event.get('event') in ('RETURN', 'REJECT'): label = '差戻し対応中'
    elif status == 'Assigned' and changed and not stale and not busy: label = '着手確認中'
    elif bot.get('waitingForTeammates'): label = '引き継ぎ中'
    else: label = STAGE_LABELS.get(case['stage'])
    task = {'id': str(case['id']), 'title': case['title'], 'status': {'Blocked':'stuck', 'Done':'done', 'Assigned':'queued'}.get(status, 'running'), 'stage': case['stage'], 'source': 'ledger'}
    if label: task['label'] = label
    for source, dest in (('updated_at', 'updatedAt'), ('due_at', 'dueAt')):
        normalized = normalize_ledger_time(case[source])
        if normalized: task[dest] = normalized
    confirms = []
    for a in relevant:
        requested = normalize_ledger_time(a['requested_at'])
        if requested:
            confirms.append({'approvalId': a['id'], 'caseId': str(a['case_id']), 'question': a['subject'], 'requestedAt': requested, 'requestedBy': a['requested_by']})
    if confirms: task['confirms'] = confirms
    return task


def from_epoch(value):
    try: return iso(datetime.fromtimestamp(value / 1000, timezone.utc))
    except (ValueError, TypeError, OverflowError, OSError): return None


class Collector:
    def __init__(self, cfg):
        self.cfg = cfg
        self.path = ROOT / cfg['state']['path']
        self.lock = threading.RLock()
        self.state = None
        self.summary = {'generatedAt': None, 'openApprovals': 0, 'approvals': [], 'sources': {'ledger': {'ok': False, 'at': None, 'error': 'not_collected'}}}
        self.platform = None
        self.ledger = None
        self.missing = {x[2]: 0 for x in FIXED}
        self.sources = {s: {'ok': False, 'at': None, 'error': 'not_collected'} for s in ('platform', 'ledger')}
        self.usage = None
        self.usage_due = 0
        self.cycle_number = 0
        try:
            previous = json.loads(self.path.read_text(encoding='utf-8'))
            validate(previous)
            self.state = previous
            self.sources = copy.deepcopy(previous['office']['sources'])
            self.usage = previous.get('usage')
        except (OSError, ValueError, KeyError, TypeError): pass

    def fetch(self, path):
        return request_json(self.cfg['upstream']['baseUrl'], path, timeout=self.cfg['upstream']['timeoutSec'])

    def update_usage(self, now):
        if time.monotonic() < self.usage_due: return
        self.usage_due = time.monotonic() + 900
        usage = copy.deepcopy(self.usage or {'accountsOk': False, 'tokensOk': False, 'accounts': [], 'money': {'costUsd': None, 'currency': None, 'note': 'エンジンが金額を返さない'}})
        stamp = iso(now)
        try:
            data = self.fetch('/api/plan-usage')
            accounts = []
            if not isinstance(data['providers'], list): raise ValueError('providers_invalid')
            for item in data['providers']:
                if not isinstance(item.get('id'), str) or not isinstance(item.get('name'), str) or type(item.get('ok')) is not bool: raise ValueError('provider_invalid')
                a = {k: item.get(k) for k in ('id', 'name', 'plan', 'ok')}
                a['ok'] = item.get('ok') is True
                a['error'] = None if a['ok'] else 'fetch_failed'
                for field in ('fiveHour', 'weekly'):
                    period = item.get(field)
                    a[field] = {**{k:period.get(k) for k in ('available','usedPercent','remainingPercent')}, 'resetsAt':normalize_ledger_time(period.get('resetsAt'))} if isinstance(period, dict) else None
                extra = item.get('extra') or []
                monthly = next((x for x in extra if isinstance(x, dict) and str(x.get('label','')).lower() == 'monthly'), None) if isinstance(extra, list) else None
                a['monthly'] = {'available': monthly.get('usedPercent') is not None or monthly.get('remainingPercent') is not None, 'usedPercent': monthly.get('usedPercent'), 'remainingPercent': monthly.get('remainingPercent'), 'resetsAt':normalize_ledger_time(monthly.get('resetsAt'))} if monthly else None
                for field in ('fiveHour','weekly','monthly'):
                    period = a[field]
                    if period is None: continue
                    if type(period['available']) is not bool: raise ValueError('period_invalid')
                    for k in ('usedPercent','remainingPercent'):
                        n = period[k]
                        if n is not None and (type(n) is not int or not 0 <= n <= 100): raise ValueError('percent_invalid')
                accounts.append(a)
            usage.update(accounts=accounts, accountsOk=True, accountsAt=stamp, accountsError=None)
        except Exception:
            usage.update(accountsOk=False, accountsError='fetch_failed')
        try:
            today = now.astimezone(ZoneInfo('Asia/Tokyo')).date()
            start = today.replace(day=1).isoformat()
            end = today.isoformat()
            data = self.fetch('/api/usage?' + urllib.parse.urlencode({'from':start,'to':end,'groupBy':'bot'}))
            keys = ('turns','input','output','cachedInput')
            total = {k: data['total'][k] for k in keys}
            if any(type(value) not in (int,float) or not math.isfinite(value) or value < 0 for value in total.values()): raise ValueError('tokens_invalid')
            ids = {x[2] for x in FIXED}
            by_agent = [{'agentId': row['key'], **{k: row.get(k, 0) for k in keys}} for row in data.get('groups', []) if row.get('key') in ids]
            if any(type(row[k]) not in (int,float) or not math.isfinite(row[k]) or row[k] < 0 for row in by_agent for k in keys): raise ValueError('agent_tokens_invalid')
            usage.update(tokens={'from':start,'to':end,'total':total,'byAgent':by_agent}, tokensAt=stamp, tokensOk=True, tokensError=None)
        except Exception:
            usage.update(tokensOk=False, tokensError='fetch_failed')
        times = [usage.get('accountsAt'), usage.get('tokensAt')]
        if any(times):
            usage['measuredAt'] = max(x for x in times if x)
            self.usage = usage

    def cycle(self):
        now = now_utc(); stamp = iso(now)
        self.cycle_number += 1
        platform_ok = False
        try:
            data = self.fetch('/api/bots?messages=0')
            if not isinstance(data.get('bots'), list) or not isinstance(data.get('groups'), list): raise ValueError('bots_missing')
            bot_fields = ('id','mainThreadId','busy','activity','waitingForTeammates','unread')
            task_fields = ('threadId','title','busy','waitingForTeammates','updatedAt','unread')
            bots_clean = []
            for bot in data['bots']:
                if not isinstance(bot, dict): continue
                clean = {key:bot[key] for key in bot_fields if key in bot}
                clean['tasks'] = [{key:task[key] for key in task_fields if key in task} for task in bot.get('tasks', []) if isinstance(task, dict)]
                bots_clean.append(clean)
            groups_clean = [{key:group[key] for key in ('id','name','threadId','memberIds','dm') if key in group} for group in data['groups'] if isinstance(group, dict)]
            self.platform = {'bots': bots_clean, 'groups': groups_clean}
            found = {b.get('id') for b in bots_clean}
            for bot_id in self.missing:
                self.missing[bot_id] = 0 if bot_id in found else self.missing[bot_id] + 1
            self.sources['platform'] = {'ok': True, 'at': stamp, 'error': None}
            platform_ok = True
        except Exception:
            self.sources['platform'].update(ok=False, error='fetch_failed')
        try:
            self.ledger = read_ledger(self.cfg['ledger']['path'], self.cfg['ledger']['timeoutSec'])
            self.sources['ledger'] = {'ok': True, 'at': stamp, 'error': None}
        except Exception:
            self.sources['ledger'].update(ok=False, error='query_failed')
        self.update_usage(now)
        if self.platform is None and self.state is None:
            logging.warning('collection cycle=%d platform=failed ledger=%s state=unavailable', self.cycle_number, 'ok' if self.sources['ledger']['ok'] else 'failed')
            return False
        previous = {a['id']: a for a in (self.state or {}).get('agents', [])}
        bots = {b['id']: b for b in (self.platform or {}).get('bots', []) if isinstance(b, dict) and 'id' in b}
        led = self.ledger or {'cases':[], 'approvals':[], 'latest':[], 'results':[]}
        latest = {e['case_id']: e for e in led['latest']}
        results = {e['case_id']: e for e in led['results']}
        agents = []
        for key, name, bot_id, role, color, seat in FIXED:
            bot = bots.get(bot_id)
            old = previous.get(bot_id)
            freeze_status = bool(not platform_ok and old and self.platform is not None and self.sources['ledger']['ok'] and old['status'] in ('working','idle','stuck'))
            if not platform_ok and old and not freeze_status:
                agents.append(copy.deepcopy(old)); continue
            if not bot:
                if not old: return False
                agent = copy.deepcopy(old)
                if self.missing[bot_id] >= 2:
                    agent['status'] = 'offline'
                    for field in ('currentTask','caseId','threads','tasks','label'): agent.pop(field, None)
                agents.append(agent); continue
            main_thread = bot.get('mainThreadId')
            agent = {'id':bot_id, 'name':name, 'role':role, 'kind':'human', 'color':color, 'seat':seat, 'status':'idle', 'mainThreadId':main_thread}
            for f in ('activity','waitingForTeammates','unread'):
                if f in bot: agent[f] = bot[f]
            threads = []
            for t in sorted(bot.get('tasks', []), key=lambda x: x.get('updatedAt') or 0, reverse=True)[:3]:
                updated = from_epoch(t.get('updatedAt'))
                if not updated or not t.get('threadId'): continue
                threads.append({'id':t['threadId'], 'title':t.get('title') or '', 'state':'running' if t.get('busy') else 'waiting' if t.get('waitingForTeammates') else 'idle', 'busy':bool(t.get('busy')), 'updatedAt':updated, **({'unread': bool(t['unread'])} if 'unread' in t else {})})
            agent['threads'] = threads
            cases = []
            for case in led['cases']:
                changed = parse_ledger_time(case['updated_at'])
                if case['status'] not in ('Assigned','InProgress','Review','WaitingApproval','Blocked','Done'): continue
                if case['status'] == 'Done' and (not changed or now - changed > timedelta(days=7)): continue
                if event_owner(case, results) == name: cases.append(case)
            cases.sort(key=lambda c: parse_ledger_time(c['updated_at']) or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
            def important(c):
                if c['status'] == 'Blocked': return 0
                if any(a['case_id'] == c['id'] for a in led['approvals']): return 1
                changed = parse_ledger_time(c['updated_at'])
                if c['status'] == 'Done' and changed and 0 <= (now - changed).total_seconds() <= 1800: return 2
                return 3
            # 状態は全件から判定し、表示枠には優先度と更新順で案件を選ぶ。
            all_tasks = [make_task(c, led['approvals'], latest.get(c['id'], {}), now, bot) for c in cases]
            selected = []
            done_seen = 0
            for c in sorted(cases, key=important):
                if c['status'] == 'Done':
                    if done_seen >= 3: continue
                    done_seen += 1
                selected.append(c)
                if len(selected) == 5: break
            selected_ids = {c['id'] for c in selected}
            tasks = [task for case, task in zip(cases, all_tasks) if case['id'] in selected_ids]
            if self.ledger is None and old:
                all_tasks = tasks = copy.deepcopy(old.get('tasks', []))
            agent['tasks'] = tasks
            blocked = next((t for t in all_tasks if t.get('label') == '停止中'), None)
            approval = next((t for t in all_tasks if t.get('confirms')), None)
            if self.ledger is None and old:
                recent_done = next((t for t in all_tasks if t['status'] == 'done' and t.get('updatedAt') and 0 <= (now - parse_ledger_time(t['updatedAt'])).total_seconds() <= 1800), None)
            else:
                recent_done = next((task for case, task in zip(cases, all_tasks)
                                    if case['status'] == 'Done'
                                    and (changed := parse_ledger_time(case['updated_at'])) is not None
                                    and 0 <= (now - changed).total_seconds() <= 1800), None)
            active = next((t for t in all_tasks if t['status'] != 'done'), None)
            running = any(t['status'] == 'running' for t in all_tasks)
            recently_assigned = any(
                c['status'] == 'Assigned' and (changed := parse_ledger_time(c['updated_at'])) is not None
                and 0 <= (now - changed).total_seconds() < 1800 for c in cases
            ) if self.ledger is not None else any(t.get('label') == '着手確認中' for t in all_tasks)
            stale = any(t.get('label') == '停滞中' for t in all_tasks)
            primary = blocked or approval or recent_done or active
            if blocked: agent.update(status='stuck', label='停止中')
            elif approval: agent.update(status='waiting_approval', label='承認待ち')
            elif recent_done: agent.update(status='done', label='案件完了')
            elif bot.get('busy') or bot.get('activity') in ('working','command','fetch','web') or running or recently_assigned:
                agent['status'] = 'working'
                if not running and recently_assigned and not (bot.get('busy') or bot.get('activity') in ('working','command','fetch','web')): agent['label'] = '着手確認中'
                elif active and active.get('label'): agent['label'] = active['label']
                elif bot.get('waitingForTeammates'): agent['label'] = '引き継ぎ中'
            elif stale: agent.update(status='stuck', label='停滞中')
            elif bot.get('waitingForTeammates'): agent['label'] = '引き継ぎ中'
            if primary:
                agent['caseId'] = primary['id']
                agent['currentTask'] = primary['title']
            elif threads and (bot.get('busy') or bot.get('waitingForTeammates')): agent['currentTask'] = next((t['title'] for t in threads if t['state'] == 'running'), threads[0]['title'])
            if freeze_status:
                agent['status'] = old['status']
                if 'label' in old: agent['label'] = old['label']
                else: agent.pop('label', None)
            agents.append(agent)
        rooms = []
        for g in (self.platform or {}).get('groups', []):
            if not g.get('dm') and all(isinstance(g.get(k), str) for k in ('id','name','threadId')):
                rooms.append({k:g[k] for k in ('id','name','threadId','memberIds') if k in g})
        if self.platform is None and self.state: rooms = copy.deepcopy(self.state.get('rooms', []))
        state = {'schemaVersion':2, 'office':{'name':'坂道ワークス', 'updatedAt':stamp, 'collectedAt':stamp, 'refreshSec':self.cfg['state']['refreshSec'], 'staleAfterSec':self.cfg['state']['staleAfterSec'], 'sources':copy.deepcopy(self.sources)}, 'agents':agents, 'rooms':rooms}
        if self.usage: state['usage'] = copy.deepcopy(self.usage)
        state['office']['contentHash'] = content_hash(state)
        try: write_atomic(self.path, state)
        except (ValueError, OSError, TypeError):
            logging.warning('schema_invalid_or_write_failed'); return False
        logging.info('collection cycle=%d platform=%s ledger=%s agents=%d state=written', self.cycle_number, 'ok' if self.sources['platform']['ok'] else 'failed', 'ok' if self.sources['ledger']['ok'] else 'failed', len(agents))
        summary = self.make_summary(led, latest, results, stamp)
        with self.lock:
            self.state = state
            self.summary = summary
        return True

    def make_summary(self, led, latest, results, stamp):
        case_map = {c['id']:c for c in led['cases']}
        approvals = []
        for a in led['approvals']:
            case = case_map.get(a['case_id'])
            approvals.append({'approvalId':a['id'], 'caseId':str(a['case_id']), 'caseTitle':case['title'] if case else '', 'question':a['subject'], 'requestedAt':normalize_ledger_time(a['requested_at']), 'requestedBy':a['requested_by'], 'assignee':event_owner(case, results) if case else None})
        return {'generatedAt':stamp, 'openApprovals':len(approvals), 'approvals':approvals, 'sources':{'ledger':copy.deepcopy(self.sources['ledger'])}}

    def run(self):
        while True:
            start = time.monotonic()
            try: self.cycle()
            except Exception: logging.warning('collector_cycle_failed')
            time.sleep(max(1, self.cfg['state']['refreshSec'] - (time.monotonic() - start)))

/* オフィスの詳細と、1対1のチャット。 */
(function (PO) {
  var $ = function (id) { return document.getElementById(id); };
  var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]; }); };
  var t = function (key) { return PO.i18n.t(key); };
  var roles = {'あや':'チーフ／正式受付 · 社長室','みく':'チーフ／統括PM · PM部','きょうこ':'チーフ／企画・調査 · 企画調査部','はるか':'チーフ／設計 · 設計部','ゆうき':'チーフ／実装指揮 · 開発部','さくら':'チーフ／独立検証 · 品質管理部','ようこ':'チーフ／監視・障害対応 · 運用保守部','MausBot':'技術補助 · 社長室'};
  var stages = {intake:'受付',planning:'企画',research:'調査',design:'設計',development:'実装',qa:'QA',release:'公開準備',operations:'運用',closed:'完了'};
  function timeText(value) { var d = new Date(value); if (!value || isNaN(d)) return '不明'; return d.toLocaleString('ja-JP',{timeZone:'Asia/Tokyo',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'}); }
  function elapsed(value) { var age = Math.floor((Date.now()-Date.parse(value))/60000); if (!Number.isFinite(age) || age < 0) return ''; return age >= 60 ? Math.floor(age/60) + '時間' + (age%60) + '分経過' : age + '分経過'; }
  function question(c) { return '<details><summary><span class="question-preview">' + esc(c.question) + '</span></summary><p>' + esc(c.question) + '</p><p>' + esc(c.requestedBy || '') + ' · ' + esc(timeText(c.requestedAt)) + ' · ' + esc(elapsed(c.requestedAt)) + '</p></details><small>承認は あや のチャットで行ってください</small>'; }

  var UI = PO.ui = { state: {sel:null,tab:'now'}, chat:null, chats:new Map(), config:{} };
  function link(bot) {
    if (!UI.config.appUrl) return '<span>アプリで開いてください</span>';
    try {
      var url = new URL(UI.config.appUrl);
      if (!/^https?:$/.test(url.protocol)) return '<span>アプリで開いてください</span>';
      if (bot) url.searchParams.set('bot', bot);
      return '<a target="_blank" rel="noopener noreferrer" href="' + esc(url.href) + '">アプリで開く</a>';
    } catch (_) { return '<span>アプリで開いてください</span>'; }
  }
  UI.renderStatic = function () {
    $('b-team').textContent = '全員'; $('b-refresh').textContent = '更新'; $('b-fit').textContent = '全体';
    $('hint').textContent = 'ドラッグで移動 · タップで詳細';
    document.documentElement.lang = 'ja';
  };
  function usageLabel(data) {
    var usage = data && data.usage;
    var usable = usage && usage.accountsOk && usage.accountsAt && Date.now() - Date.parse(usage.accountsAt) <= 1800000;
    var primary = usable && (usage.accounts || []).find(function (a) { return a.id === 'opencodeGo' && a.ok; });
    var parts = [];
    if (primary) [['fiveHour','5h'],['weekly','週']].forEach(function (x) { var v = primary[x[0]]; if (v && v.available && typeof v.usedPercent === 'number') parts.push(x[1] + ' ' + v.usedPercent + '%'); });
    return usable ? '利用枠 ' + (parts.join(' / ') || '詳細') : '利用枠を取得できません';
  }
  UI.renderTop = function (data, summary) {
    $('title').textContent = '坂道ワークス';
    var count = {working:0,waiting_approval:0,stuck:0,idle:0,offline:0,done:0};
    (data.agents || []).forEach(function (a) { if (a.status in count) count[a.status]++; });
    var chips = [['working','作業','▶'],['stuck','停止','◆'],['idle','休憩','☕'],['offline','オフライン','◼'],['done','完了','✓']];
    var markup = chips.map(function (item) { return '<span class="chip c-' + item[0] + '" role="img" title="' + item[1] + '" aria-label="' + item[1] + ' ' + count[item[0]] + '"><span class="chip-icon" aria-hidden="true">' + item[2] + '</span><span class="chip-label">' + item[1] + '</span> <b>' + count[item[0]] + '</b></span>'; }).join('');
    if (summary && summary.openApprovals) markup += '<button class="chip approvals" title="承認待ち" aria-label="承認待ち ' + esc(summary.openApprovals) + '"><span class="chip-icon" aria-hidden="true">!</span><span class="chip-label">承認待ち</span> <b>' + esc(summary.openApprovals) + '</b></button>';
    var usageText = usageLabel(data);
    markup += '<button class="chip usage">' + esc(usageText) + '</button>';
    if ($('counts').dataset.markup !== markup) {
      $('counts').innerHTML = markup; $('counts').dataset.markup = markup;
      var approval = $('counts').querySelector('.approvals');
      if (approval) approval.onclick = function () { if (UI.chat) UI.closeChat(); UI.state.sel = {type:'approvals'}; UI.state.tab = 'conf'; $('panel').classList.add('open'); document.body.classList.add('panel-open'); positionCamera(); UI.renderPanel(true); };
      $('counts').querySelector('.usage').onclick = function () { UI.open({type:'usage'}); };
    }
    UI.fresh(data);
  };
  UI.fresh = function (data) {
    var usage = $('counts').querySelector('.usage'), label = usageLabel(data); if (usage && usage.textContent !== label) usage.textContent = label;
    if (!data || !data.office || !data.office.updatedAt) { $('stamp').classList.remove('stale'); document.body.classList.remove('top-warning'); $('stamp').textContent = '状態を取得できませんでした'; return; }
    var age = Math.max(0, Math.floor((Date.now() - Date.parse(data.office.updatedAt)) / 1000));
    var warn = Object.entries(data.office.sources || {}).filter(function (p) { return !p[1].ok; }).map(function (p) { return p[0] === 'ledger' ? '台帳の取得に失敗' : 'プラットフォームの取得に失敗'; });
    document.body.classList.toggle('top-warning', !!(PO.app && PO.app.connectionError) || warn.length > 0);
    var stale = age > (data.office.staleAfterSec || 180); $('stamp').classList.toggle('stale', stale);
    var updated = new Date(data.office.updatedAt).toLocaleTimeString('ja-JP', {timeZone:'Asia/Tokyo', hour:'2-digit', minute:'2-digit'});
    $('stamp').textContent = (PO.app && PO.app.connectionError ? '接続できません · ' : '') + (stale ? 'データが古い（最終更新 ' + updated + '）' : '更新 ' + Math.floor(age / 60) + '分前') + (warn.length ? ' · ' + warn.join(' · ') : '');
  };
  function positionCamera() { var panel = $('panel'); document.documentElement.style.setProperty('--panel-visible-height', (panel.getBoundingClientRect().height + Math.max(0, parseFloat(panel.style.bottom) || 0)) + 'px'); }
  UI.open = function (sel) { if (UI.chat) UI.closeChat(); UI.state.sel = sel; UI.state.tab = 'now'; $('panel').classList.add('open'); document.body.classList.add('panel-open'); positionCamera(); UI.renderPanel(true); };
  UI.close = function () { if (UI.chat) UI.closeChat(); UI.state.sel = null; $('panel').classList.remove('open'); document.body.classList.remove('panel-open'); if (PO.app) PO.app.engine.select(null); };
  function row(key, html) { return {key:key, html:html}; }
  function setMarkup(node, html) { if (node.dataset.markup !== html) { node.innerHTML = html; node.dataset.markup = html; } }
  function updateRows(rows, reset) {
    var body = $('p-body'), existing = new Map();
    if (reset) body.replaceChildren();
    Array.from(body.children).forEach(function (node) { existing.set(node.dataset.key, node); });
    var cursor = body.firstElementChild;
    rows.forEach(function (r) {
      var node = existing.get(r.key);
      if (!node) { node = document.createElement('div'); node.className = 'it panel-row'; node.dataset.key = r.key; node.innerHTML = r.html; }
      else { existing.delete(r.key); if (node.dataset.html !== r.html) node.innerHTML = r.html; }
      node.dataset.html = r.html;
      if (node !== cursor) body.insertBefore(node, cursor); else cursor = cursor.nextElementSibling;
    });
    existing.forEach(function (node) { node.remove(); });
  }
  UI.renderPanel = function (reset) {
    var selected = UI.state.sel, data = PO.app && PO.app.data;
    if (!selected || !data || UI.chat) return;
    var agent = selected.type === 'agent' ? data.agents.find(function (a) { return a.id === selected.id; }) : null;
    if (selected.type === 'agent' && !agent) { UI.close(); return; }
    var agents = agent ? [agent] : selected.type === 'desk' ? [] : data.agents;
    if (selected.type === 'usage' || selected.type === 'about') {
      setMarkup($('p-head'), '<div class="hd"><div class="nm">' + (selected.type === 'usage' ? '利用枠' : 'このアプリについて') + '</div></div><button class="x" aria-label="閉じる">✕</button>');
      $('p-head').querySelector('button').onclick = UI.close; setMarkup($('p-tabs'), '');
      var detail = [];
      if (selected.type === 'about') detail.push(row('about', '坂道ワークス<br>状態の出所: OpenMausBot・会社台帳<br>土台: Grokbot Visual Office · Apache-2.0'));
      else {
        var usage = data.usage, freshAccounts = usage && usage.accountsOk && usage.accountsAt && Date.now() - Date.parse(usage.accountsAt) <= 1800000;
        if (freshAccounts) (usage.accounts || []).filter(function (a) { return a.ok; }).forEach(function (a) {
          var values = [];
          [['fiveHour','5時間'],['weekly','週'],['monthly','月']].forEach(function (period) { var v = a[period[0]]; if (v && v.available && typeof v.usedPercent === 'number') values.push(period[1] + ' ' + v.usedPercent + '%'); });
          detail.push(row('account-' + a.id, '<strong>' + esc(a.name) + '</strong><div>' + esc(values.join(' / ') || '数値なし') + '</div>'));
        });
        else detail.push(row('accounts-error', '利用枠を取得できません'));
        if (usage && usage.tokensOk && usage.tokensAt && Date.now() - Date.parse(usage.tokensAt) <= 3600000 && usage.tokens) detail.push(row('tokens', '今月のトークン<br>入力 ' + esc(usage.tokens.total.input) + ' · 出力 ' + esc(usage.tokens.total.output)));
        detail.push(row('money', 'エンジンが金額を返さない'));
      }
      updateRows(detail, reset); return;
    }
    var headerHtml = '<div class="hd"><div class="nm">' + esc(agent ? agent.name : selected.type === 'desk' ? '空席' : selected.type === 'approvals' ? '承認待ち一覧' : '全員') + '</div><div class="sub">' + esc(agent ? (t('st_' + agent.status) + (agent.label ? ' · ' + agent.label : '') + ' · ' + (roles[agent.name] || (agent.role === 'chief' ? 'チーフ' : '技術補助'))) : '') + '</div></div><button class="x" aria-label="閉じる">✕</button>';
    setMarkup($('p-head'), headerHtml); $('p-head').querySelector('button').onclick = UI.close;
    var tabsHtml = [['now','現在'],['done','完了'],['conf','承認待ち']].map(function (x) { return '<button data-tab="' + x[0] + '" class="' + (UI.state.tab === x[0] ? 'on' : '') + '">' + x[1] + '</button>'; }).join('');
    setMarkup($('p-tabs'), tabsHtml); $('p-tabs').querySelectorAll('button').forEach(function (b) { b.onclick = function () { UI.state.tab = b.dataset.tab; UI.renderPanel(true); }; });
    var rows = [];
    if (agent && UI.state.tab === 'now') {
      rows.push(row('current', '<strong>いまの仕事</strong><p>' + esc(agent.currentTask || '現在の仕事はありません') + '</p><div class="meta">' + esc(({idle:'待機中',working:'作業中',command:'コマンド実行中',fetch:'取得中',web:'Web参照中'})[agent.activity] || '') + (agent.waitingForTeammates ? ' · 仲間の返事待ち' : '') + (agent.unread ? ' · 未読あり' : '') + '</div><button data-chat="' + esc(agent.id) + '" data-thread="' + esc(agent.mainThreadId) + '">チャットを開く</button>'));
    }
    agents.forEach(function (a) {
      (a.tasks || []).forEach(function (task) {
        if (UI.state.tab === 'conf') {
          (task.confirms || []).forEach(function (c) { var item = row('confirm-' + c.approvalId, '<strong>' + esc(task.id + ' ' + task.title) + '</strong> · ' + esc(a.name) + question(c)); item.requestedAt = c.requestedAt; rows.push(item); });
        } else if ((UI.state.tab === 'done') === (task.status === 'done')) {
          rows.push(row('task-' + a.id + '-' + task.id, '<details><summary><strong>' + esc(task.id + ' ' + task.title) + '</strong></summary><div class="meta">工程: ' + esc(stages[task.stage] || '不明') + ' · ' + esc(task.dueAt ? '期限 ' + timeText(task.dueAt) : '期限なし') + ' · 更新 ' + esc(timeText(task.updatedAt)) + '</div></details><div class="meta">' + esc(a.name) + ' · ' + esc(task.label || t('ts_' + task.status)) + '</div>' + (task.confirms || []).map(question).join('')));
        }
      });
      if (agent && UI.state.tab === 'now') (a.threads || []).forEach(function (thread) { rows.push(row('thread-' + thread.id, '<strong>会話</strong><div>' + esc(thread.title) + (thread.unread ? ' · 未読' : '') + '</div><div class="meta">' + esc(({running:'実行中',waiting:'返事待ち',idle:'待機',error:'エラー',cancelled:'取消'})[thread.state] || '待機') + ' · ' + esc(timeText(thread.updatedAt)) + '</div><button data-chat="' + esc(a.id) + '" data-thread="' + esc(thread.id) + '">開く</button>')); });
    });
    if (UI.state.tab === 'conf' && agent) rows = rows.sort(function (a,b) { return String(a.requestedAt).localeCompare(String(b.requestedAt)); }).slice(0,3);
    if (UI.state.tab === 'conf' && !agent && PO.app.summary) {
      rows = (PO.app.summary.approvals || []).slice().sort(function (a,b) { return String(a.requestedAt).localeCompare(String(b.requestedAt)); }).slice(0,10).map(function (c) { return row('approval-' + c.approvalId, '<strong>' + esc(c.caseId + ' ' + c.caseTitle) + '</strong> · ' + esc(c.assignee || '担当なし') + question(c)); }); if (PO.app.summary.openApprovals > 10) rows.push(row('other', '他 ' + (PO.app.summary.openApprovals - 10) + ' 件は台帳で確認してください'));
    }
    if (UI.state.tab === 'now' && selected.type !== 'desk') (data.rooms || []).filter(function (room) { return !agent || (room.memberIds || []).indexOf(agent.id) >= 0; }).slice(0,3).forEach(function (r) { rows.push(row('room-' + r.id, '<strong>ルーム · ' + esc(r.name) + '</strong><div>' + (r.memberIds || []).length + '人</div><div class="room-note">アプリのルーム一覧から開いてください · ' + link() + '</div>')); });
    if (UI.state.tab === 'conf' && data.office.sources && data.office.sources.ledger && !data.office.sources.ledger.ok) rows.unshift(row('ledger-warning', data.office.sources.ledger.at ? '台帳の取得に失敗しました。前回の情報を表示しています' : '台帳を取得できませんでした'));
    if (!rows.length) rows.push(row('empty', '<div class="emp">' + (UI.state.tab === 'conf' ? '承認待ちはありません' : UI.state.tab === 'done' ? '完了した案件はありません' : '現在の案件はありません') + '</div>'));
    updateRows(rows, reset);
    $('p-body').querySelectorAll('[data-chat]').forEach(function (b) { b.onclick = function () { UI.openChat(b.dataset.chat, b.dataset.thread); }; });
  };
  function renderMessages() {
    var chat = UI.chat; if (!chat) return;
    var box = $('chat-messages'), existing = new Map();
    Array.from(box.children).forEach(function (node) { existing.set(node.dataset.key, node); });
    var cursor = box.firstElementChild;
    function place(node, key) { node.dataset.key = key; existing.delete(key); if (node !== cursor) box.insertBefore(node, cursor); else cursor = cursor.nextElementSibling; }
    var previousDay = '';
    chat.messages.forEach(function (m) {
      if (m.kind === 'activity') return;
      var at = new Date(m.at), day = isNaN(at) ? '' : at.toLocaleDateString('ja-JP', {timeZone:'Asia/Tokyo', year:'numeric', month:'numeric', day:'numeric'});
      if (day && day !== previousDay) {
        var dayKey = 'day:' + m.id, separator = existing.get(dayKey) || document.createElement('div'); separator.className = 'message-day';
        var today = new Date().toLocaleDateString('ja-JP', {timeZone:'Asia/Tokyo', year:'numeric', month:'numeric', day:'numeric'}); var yesterday = new Date(Date.now()-86400000).toLocaleDateString('ja-JP', {timeZone:'Asia/Tokyo', year:'numeric', month:'numeric', day:'numeric'});
        if (!separator.textContent) separator.textContent = day === today ? '今日' : day === yesterday ? '昨日' : day;
        place(separator, dayKey); previousDay = day;
      }
      var key = 'message:' + m.id, node = existing.get(key);
      if (node) { place(node, key); return; }
      node = document.createElement('div'); node.className = 'message' + (m.role === 'user' ? ' mine' : '');
      if (m.kind === 'text') {
        var heading = document.createElement('strong'); heading.textContent = m.role === 'user' ? 'あなた' : chat.name;
        var body = document.createElement('div'); body.textContent = m.text || '';
        node.append(heading, body);
        var meta = document.createElement('small');
        var when = new Date(m.at); meta.textContent = (isNaN(when) ? '' : when.toLocaleString('ja-JP', {timeZone:'Asia/Tokyo', month:'numeric', day:'numeric', hour:'2-digit', minute:'2-digit'})) + (m.turnSucceeded === false ? ' · 応答に失敗' : ''); node.append(meta);
      } else { node.textContent = m.kind === 'digest' ? 'ツール実行の要約（アプリで開く）' : m.kind === 'options' ? 'カード（アプリで開く）' : 'この種類のメッセージはアプリで表示'; }
      place(node, key);
    });
    if (!chat.messages.length && !chat.pending && !chat.loading) { var empty = existing.get('empty') || document.createElement('div'); empty.className = 'emp'; empty.textContent = 'まだ会話がありません'; place(empty, 'empty'); }
    if (chat.pending) { var pending = existing.get('pending') || document.createElement('div'); pending.className = 'message mine'; var pendingText = chat.pending.text + '\n' + chat.pending.status; if (pending.textContent !== pendingText) pending.textContent = pendingText; place(pending, 'pending'); }
    existing.forEach(function (node) { node.remove(); });
    $('chat-more').hidden = !chat.hasMore || chat.messages.length >= 100;
    if (chat.messages.length >= 100) $('chat-note').innerHTML = 'これより前はアプリで見てください · ' + link(chat.bot);
  }
  async function history(older) {
    var chat = UI.chat; if (!chat || chat.loading || document.hidden || (chat.initialized && chat.draft && chat.draft.length)) return;
    chat.loading = true; var generation = chat.generation || 0, draftAtRequest = chat.draft || ''; var before = older && chat.messages.length ? chat.messages[0].id : '';
    var box = $('chat-messages');
    try {
      var q = new URLSearchParams({threadId:chat.thread, limit:'50'}); if (before) q.set('before', before);
      var resp = await fetch('/api/office/chat/' + encodeURIComponent(chat.bot) + '/messages?' + q, {cache:'no-store'});
      if (!resp.ok) throw new Error('history');
      var data = await resp.json(); if (UI.chat !== chat || (chat.generation || 0) !== generation || (chat.draft || '') !== draftAtRequest || (chat.initialized && chat.draft && chat.draft.length)) return;
      var oldHeight = box.scrollHeight, oldTop = box.scrollTop, nearBottom = oldHeight - oldTop - box.clientHeight <= 40;
      var anchors = !older && !nearBottom ? Array.from(box.children).filter(function (node) { return node.dataset.key && node.dataset.key.indexOf('message:') === 0; }).map(function (node) { return {node:node, top:node.getBoundingClientRect().top}; }) : [];
      function messageOrder(a, b) {
        var x = Date.parse(a.at), y = Date.parse(b.at);
        x = Number.isFinite(x) ? x : -Infinity; y = Number.isFinite(y) ? y : -Infinity;
        if (x < y) return -1; if (x > y) return 1;
        return String(a.id).localeCompare(String(b.id));
      }
      var incoming = (Array.isArray(data.messages) ? data.messages : []).filter(function (m) { return m && m.id && m.kind !== 'activity'; }).sort(messageOrder);
      var initiallyLimited = incoming.length > 20;
      var combined;
      if (older) combined = incoming.slice(-20).concat(chat.messages);
      else if (!chat.initialized) combined = incoming.slice(-20);
      else if (!chat.messages.length) { if (!incoming.length) return; combined = incoming; }
      else {
        var latest = chat.messages[chat.messages.length - 1], ids = new Set(chat.messages.map(function (m) { return m.id; }));
        var additions = incoming.filter(function (m) { return !ids.has(m.id) && messageOrder(m, latest) > 0; });
        if (!additions.length) return;
        combined = chat.messages.concat(additions);
      }
      combined.sort(messageOrder);
      var seen = new Set(); chat.messages = combined.filter(function (m) { if (seen.has(m.id)) return false; seen.add(m.id); return true; }).slice(-100);
      if (older) chat.hasMore = !!data.hasMore || initiallyLimited; else if (chat.messages.length <= 20) chat.hasMore = !!data.hasMore || initiallyLimited; chat.loading = false; renderMessages();
      if (older) box.scrollTop = oldTop + box.scrollHeight - oldHeight; else if (!chat.initialized || nearBottom) box.scrollTop = box.scrollHeight;
      else { var anchor = anchors.find(function (entry) { return entry.node.parentNode === box; }); if (anchor) box.scrollTop = oldTop + anchor.node.getBoundingClientRect().top - anchor.top; }
      chat.initialized = true;
      $('chat-note').innerHTML = (chat.messages.length >= 100 ? 'これより前はアプリで見てください · ' : !chat.hasMore ? '最初まで表示しました · ' : '') + link(chat.bot);
    } catch (_) { if (UI.chat === chat && (chat.generation || 0) === generation) { var note = $('chat-note'); note.textContent = '履歴を取得できませんでした '; var retry = document.createElement('button'); retry.textContent = 'もう一度'; retry.onclick = function () { history(older); }; note.append(retry); } }
    finally { if ((chat.generation || 0) === generation) chat.loading = false; }
  }
  UI.openChat = function (bot, thread) {
    var agent = PO.app.data.agents.find(function (a) { return a.id === bot; }); if (!agent || !thread) return;
    UI.closeChat(); var key = bot + ':' + thread; UI.chat = UI.chats.get(key) || {bot:bot, thread:thread, name:agent.name, messages:[], hasMore:false, loading:false, pending:null, timer:null, draft:''}; UI.chats.set(key, UI.chat);
    $('chat').hidden = false; $('panel').classList.add('open', 'chat-open'); document.body.classList.add('panel-open'); positionCamera(); $('chat-text').value = UI.chat.draft || ''; $('chat-note').textContent = '';
    $('chat-head').innerHTML = '<button class="chat-back">戻る</button><strong>' + esc(agent.name) + 'と話す<br><small>' + esc(t('st_' + agent.status)) + ' · ' + esc(agent.label || '') + '</small></strong><button class="chat-close" aria-label="閉じる">✕</button>';
    $('chat-head').querySelector('.chat-back').onclick = UI.closeChat; $('chat-head').querySelector('.chat-close').onclick = UI.close;
    $('chat-send').disabled = !UI.config.chatEnabled || !UI.chat.draft.trim() || !!(UI.chat.sending || UI.chat.denied || UI.chat.cooldown); $('chat-send').textContent = UI.chat.pending && !UI.chat.sending ? 'もう一度送る' : '送信'; $('chat-more').hidden = true; $('chat-messages').replaceChildren(); renderMessages();
    history(false); UI.chat.timer = setInterval(function () { if (!document.hidden) history(false); }, 10000);
  };
  UI.closeChat = function () { if (UI.chat) { clearInterval(UI.chat.timer); UI.chat.draft = $('chat-text').value; UI.chat.messages = []; UI.chat.hasMore = false; UI.chat.initialized = false; UI.chat.generation = (UI.chat.generation || 0) + 1; UI.chat.loading = false; } UI.chat = null; $('chat').hidden = true; $('panel').classList.remove('chat-open'); $('panel').style.bottom = ''; document.documentElement.style.setProperty('--keyboard-inset', '0px'); positionCamera(); $('chat-messages').replaceChildren(); if (UI.state.sel) UI.renderPanel(true); };
  $('chat-more').onclick = function () { history(true); };
  function newSendId() {
    if (crypto.randomUUID) return crypto.randomUUID();
    var bytes = crypto.getRandomValues(new Uint8Array(16)); bytes[6] = (bytes[6] & 15) | 64; bytes[8] = (bytes[8] & 63) | 128;
    var hex = Array.from(bytes, function (n) { return n.toString(16).padStart(2, '0'); }).join('');
    return hex.slice(0,8) + '-' + hex.slice(8,12) + '-' + hex.slice(12,16) + '-' + hex.slice(16,20) + '-' + hex.slice(20);
  }
  $('chat-form').onsubmit = async function (e) {
    e.preventDefault(); var chat = UI.chat, input = $('chat-text'); if (!chat || chat.sending || !input.value.trim() || !UI.config.chatEnabled) return;
    var pending = chat.pending && chat.pending.text === input.value ? chat.pending : {text:input.value, sendId:newSendId()};
    chat.pending = pending; pending.status = '送信中'; chat.sending = true; $('chat-send').disabled = true; renderMessages();
    var controller = new AbortController(), timeout = setTimeout(function () { controller.abort(); }, 15000);
    try {
      var token = document.querySelector('meta[name="office-csrf"]').content;
      var response = await fetch('/api/office/chat/' + encodeURIComponent(chat.bot) + '/messages', {method:'POST', headers:{'Content-Type':'application/json','X-Office-CSRF':token}, body:JSON.stringify({text:pending.text, threadId:chat.thread, sendId:pending.sendId}), signal:controller.signal});
      if (!response.ok) { var error = new Error('send'); error.status = response.status; throw error; }
      pending.status = '送信済み（返信待ち）'; if (chat.draft === pending.text) chat.draft = ''; if (UI.chat === chat) { $('chat-send').textContent = '送信'; if (input.value === pending.text) input.value = ''; }
      setTimeout(function () { if (UI.chat === chat) history(false); }, 3000); setTimeout(function () { if (UI.chat === chat) history(false); }, 10000);
      setTimeout(function () { if (chat.pending === pending) { chat.pending = null; if (UI.chat === chat) renderMessages(); } }, 10000);
    } catch (error) {
      pending.status = error.status === 403 ? '送信できません（権限）' : error.status === 429 ? '少し待ってから送ってください' : error.status === 409 ? '前のターンがまだ動いています。返信を待ってから送ってください' : '送信に失敗しました';
      chat.denied = error.status === 403; chat.cooldown = error.status === 429; if (UI.chat === chat) $('chat-send').textContent = chat.denied ? '送信' : 'もう一度送る';
      if (chat.cooldown) setTimeout(function () { chat.cooldown = false; if (UI.chat === chat) $('chat-send').disabled = !$('chat-text').value.trim(); }, 10000);
    } finally { clearTimeout(timeout); chat.sending = false; if (UI.chat === chat) { $('chat-send').disabled = !!(chat.denied || chat.cooldown || !input.value.trim()); renderMessages(); } }
  };
  $('chat-text').addEventListener('input', function () { var chat = UI.chat; if (chat) { chat.draft = this.value; $('chat-send').disabled = !this.value.trim() || !UI.config.chatEnabled || !!(chat.sending || chat.denied || chat.cooldown); if (this.value.length > 1800) $('chat-note').textContent = '残り ' + (2000 - this.value.length) + ' 文字'; } });
  $('chat-text').addEventListener('keydown', function (e) { if (e.key === 'Enter' && !e.shiftKey && !matchMedia('(pointer: coarse)').matches) { e.preventDefault(); $('chat-form').requestSubmit(); } });
  if (window.visualViewport) { var adjustViewport = function () { var c = $('panel'); if (UI.chat && matchMedia('(max-width:720px), (max-height:500px)').matches) { var inset = Math.max(0, window.innerHeight - window.visualViewport.height - window.visualViewport.offsetTop); c.style.bottom = inset + 'px'; document.documentElement.style.setProperty('--keyboard-inset', inset + 'px'); document.documentElement.style.setProperty('--panel-visible-height', (c.getBoundingClientRect().height + inset) + 'px'); } }; window.visualViewport.addEventListener('resize', adjustViewport); window.visualViewport.addEventListener('scroll', adjustViewport); }
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') { if (UI.chat) UI.closeChat(); else UI.close(); } });
})(window.VisualOffice = window.VisualOffice || {});

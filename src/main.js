/* 状態を60秒ごとに取得し、内容の変更時だけ描画を更新する。 */
(function (PO) {
  PO.i18n.set('ja');
  async function getJSON(path) { var r = await fetch(path, {cache:'no-store'}); if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); }
  async function boot() {
    var layout = await getJSON('/layouts/default.json'), theme = PO.themes.default;
    Object.keys(theme.css || {}).forEach(function (k) { document.documentElement.style.setProperty(k, theme.css[k]); });
    var app = PO.app = {data:{office:{},agents:[],rooms:[]},summary:null,meeting:null,hash:null,connectionError:false};
    app.engine = new PO.Engine(document.getElementById('stage'), layout, theme, {onSelect:function (hit) { if (hit) PO.ui.open(hit); else PO.ui.close(); }});
    PO.ui.renderStatic();
    var topSized = false;
    function sizeTop() {
      var cam = app.engine.cam, previous = topSized ? {x:cam.x, y:cam.y, P:cam.P} : null;
      var height = document.getElementById('top').getBoundingClientRect().height;
      document.documentElement.style.setProperty('--top-h', height + 'px');
      app.engine.resize(true);
      if (previous) { cam.x = previous.x; cam.y = previous.y; cam.P = previous.P; app.engine._resizeBuf(); app.engine._clamp(); }
      topSized = true;
    }
    if (window.ResizeObserver) {
      new ResizeObserver(sizeTop).observe(document.getElementById('top'));
      new ResizeObserver(function () { var p = document.getElementById('panel'); document.documentElement.style.setProperty('--panel-visible-height', (p.getBoundingClientRect().height + Math.max(0, parseFloat(p.style.bottom) || 0)) + 'px'); }).observe(document.getElementById('panel'));
    }
    window.addEventListener('resize', sizeTop); window.addEventListener('orientationchange', sizeTop); sizeTop();
    try { PO.ui.config = await getJSON('/api/office/config'); } catch (_) { PO.ui.config = {}; }
    var running = false, lastRequest = 0;
    async function refresh() {
      if (running) return; running = true; lastRequest = Date.now();
      try {
        var results = await Promise.allSettled([getJSON('/state/agents.json'), getJSON('/api/office/summary')]);
        function summaryContent(s) { if (!s) return ''; var ledger = s.sources && s.sources.ledger || {}; return JSON.stringify([s.openApprovals, s.approvals, ledger.ok, ledger.error]); }
        var previousSummary = summaryContent(app.summary); if (results[1].status === 'fulfilled') app.summary = results[1].value; var summaryChanged = previousSummary !== summaryContent(app.summary);
        if (results[0].status !== 'fulfilled') throw new Error('state');
        app.connectionError = false; document.getElementById('stage').style.visibility = 'visible'; var raw = results[0].value, changed = !/^sha256:[0-9a-f]{64}$/.test(raw.office.contentHash || '') || raw.office.contentHash !== app.hash;
        if (changed) {
          app.hash = raw.office.contentHash; app.data = PO.data.normalise(PO.adapters.openmausbot(raw));
          app.meeting = PO.data.meeting(app.data, Date.now()); app.engine.setData(app.data, app.meeting);
          if (PO.ui.state.sel) PO.ui.renderPanel(false);
          if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
            var seen = {}; try { seen = JSON.parse(localStorage.getItem('office.done') || '{}'); } catch (_) {}
            if (!seen || typeof seen !== 'object' || Array.isArray(seen)) seen = {};
            Object.keys(seen).forEach(function (key) { if (Date.now() - seen[key] > 7 * 86400000) delete seen[key]; });
            app.data.agents.forEach(function (a) {
              if (a.status !== 'done') return;
              (a.tasks || []).filter(function (task) { var age = Date.now() - Date.parse(task.updatedAt); return task.status === 'done' && task.updatedAt && age >= 0 && age <= 1800000; }).forEach(function (task) {
                var key = 'case:' + task.id + ':' + task.updatedAt;
                if (seen[key]) return; seen[key] = Date.now(); app.engine.celebrate(a.id);
              });
            });
            try { localStorage.setItem('office.done', JSON.stringify(seen)); } catch (_) {}
          }
        } else { app.data.office = raw.office; app.data.usage = raw.usage; if (summaryChanged && PO.ui.state.sel && PO.ui.state.tab === 'conf') PO.ui.renderPanel(false); }
        if (changed || summaryChanged) PO.ui.renderTop(app.data, app.summary); else PO.ui.fresh(app.data);
      } catch (_) { app.connectionError = true; if (!app.hash) { document.getElementById('stage').style.visibility = 'hidden'; document.getElementById('stamp').textContent = '状態を取得できませんでした'; } else PO.ui.fresh(app.data); }
      finally { running = false; }
    }
    app.refresh = refresh; await refresh(); setInterval(function () { if (!document.hidden && Date.now() - lastRequest >= 60000) refresh(); }, 5000);
    setInterval(function () { PO.ui.fresh(app.data); }, 10000);
    document.addEventListener('visibilitychange', function () { if (!document.hidden && Date.now() - lastRequest >= 60000) refresh(); });
    function bind(id, fn) { document.getElementById(id).onclick = fn; }
    bind('b-team', function () { PO.ui.open({type:'team'}); app.engine.select(null); });
    bind('b-refresh', refresh); bind('b-fit', function () { app.engine.fit(); });
    bind('b-in', function () { var c = app.engine.cv; app.engine.zoomAt(1, c.width/2, c.height/2); });
    bind('b-out', function () { var c = app.engine.cv; app.engine.zoomAt(-1, c.width/2, c.height/2); });
    var camera = document.createElement('div'); camera.className = 'camera';
    [['席',layout.zones.desks[3].seat], ['会議室',layout.zones.meeting.table], ['承認待ち',layout.zones.approval_queue[0]], ['休憩',layout.zones.idle_spots[0].at]].forEach(function (entry) {
      var button = document.createElement('button'); button.textContent = entry[0]; button.onclick = function () {
        var engine = app.engine, tile = entry[1];
        if (entry[0] === '席' && PO.ui.state.sel && PO.ui.state.sel.type === 'agent') {
          var character = engine.chars[PO.ui.state.sel.id]; if (character) tile = character.home.seat;
        }
        var pt = engine.iso.toWorld(tile[0] + 0.5, tile[1] + 0.5), targetP = engine.dpr;
        var targetX = pt.x - engine.cv.width / targetP / 2, targetY = pt.y - engine.cv.height / targetP / 2;
        var from = {x:engine.cam.x, y:engine.cam.y, p:engine.cam.P}, start = performance.now();
        function move(now) {
          var part = matchMedia('(prefers-reduced-motion: reduce)').matches ? 1 : Math.min(1, (now - start) / 300);
          engine.cam.P = from.p + (targetP - from.p) * part; engine.cam.x = from.x + (targetX - from.x) * part; engine.cam.y = from.y + (targetY - from.y) * part;
          engine._resizeBuf(); engine._clamp(); if (part < 1 && !document.hidden) requestAnimationFrame(move);
        }
        requestAnimationFrame(move);
      }; camera.append(button);
    });
    var all = document.createElement('button'); all.textContent = '全体'; all.onclick = function () { if (matchMedia('(max-width:720px), (max-height:500px)').matches) app.engine.fitMobile(); else app.engine.fit(); }; camera.append(all);
    document.body.append(camera); var about = document.createElement('button'); about.textContent = 'i'; about.setAttribute('aria-label', 'このアプリについて'); about.onclick = function () { PO.ui.open({type:'about'}); }; document.querySelector('#top nav').append(about);
    if (matchMedia('(max-width:720px), (max-height:500px)').matches) camera.querySelector('button').click();
    setTimeout(function () { document.getElementById('hint').classList.add('off'); }, 7000);
  }
  boot().catch(function () { document.getElementById('hint').textContent = '画面を読み込めませんでした'; });
})(window.VisualOffice = window.VisualOffice || {});

"""合成データで実画面のカメラと上部バーを検査する。

実行: python3 tests/visual/test_camera_overlap.py [--screenshots /tmp/office-shots]
Playwright とその Chromium が必要。ネットワークは専用のローカルサーバー以外を遮断する。
"""
import argparse
import functools
import json
import os
from pathlib import Path
import threading
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[2]
SIZES = [(1101, 768), (1152, 864), (1200, 800), (1280, 800), (1366, 768), (1400, 900), (1424, 900), (1425, 900), (390, 844), (844, 390), (1024, 768), (820, 1180), (1440, 900)]


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        now = datetime.now(timezone.utc).isoformat()
        if self.path == '/state/agents.json':
            sample = json.loads((ROOT / 'sample-data.json').read_text(encoding='utf-8'))
            sample['office'].update(updatedAt=now, staleAfterSec=180, sources={}, contentHash='sha256:' + 'a' * 64)
            sample['usage'] = {'accountsOk': True, 'accountsAt': now, 'accounts': [{'id': 'opencodeGo', 'ok': True, 'fiveHour': {'available': True, 'usedPercent': 12}, 'weekly': {'available': True, 'usedPercent': 26}}]}
            self.send_json(sample)
        elif self.path == '/api/office/summary':
            self.send_json({'openApprovals': 1, 'approvals': [], 'sources': {'ledger': {'ok': True}}})
        elif self.path == '/api/office/config':
            self.send_json({})
        elif self.path.startswith('/api/') or self.path.startswith('/state/'):
            self.send_error(404)
        else:
            super().do_GET()

    def send_json(self, value):
        body = json.dumps(value).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


MEASURE = r'''() => {
  const rect = e => { const r=e.getBoundingClientRect(); return {x:r.x,y:r.y,width:r.width,height:r.height,right:r.right,bottom:r.bottom}; };
  const hit = e => {const r=e.getBoundingClientRect(), x=r.x+r.width/2, y=r.y+r.height/2, h=document.elementFromPoint(x,y); return {x,y,tag:h?.tagName||null,id:h?.id||null,className:typeof h?.className==='string'?h.className:null,self:e===h,inside:!!h&&(e===h||e.contains(h))};};
  const area=(a,b)=>Math.max(0,Math.min(a.right,b.right)-Math.max(a.x,b.x))*Math.max(0,Math.min(a.bottom,b.bottom)-Math.max(a.y,b.y));
  const camera=document.querySelector('.camera'), cr=rect(camera);
  const targets=[document.querySelector('#stamp'),...document.querySelectorAll('#counts .chip')];
  const rows=targets.map((e,i)=>({name:i===0?'stamp':`chip-${i-1}`,text:e.textContent,rect:rect(e),intersection:area(cr,rect(e)),hit:hit(e)}));
  const buttons=[...camera.querySelectorAll('button')].map(e=>({text:e.textContent,rect:rect(e),hit:hit(e),visible:!!(e.offsetWidth&&e.offsetHeight)&&getComputedStyle(e).visibility==='visible'}));
  return {camera:cr,targets:rows,buttons,top:rect(document.querySelector('#top')),nav:rect(document.querySelector('nav')),navIntersection:area(cr,rect(document.querySelector('nav'))),stampColor:getComputedStyle(targets[0]).color,stampScrollWidth:targets[0].scrollWidth,stampClientWidth:targets[0].clientWidth,scrollWidth:document.documentElement.scrollWidth,clientWidth:document.documentElement.clientWidth};
}'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshots', type=Path, help='最終画面の保存先（リポジトリ外）')
    args = parser.parse_args()
    if args.screenshots:
        target = args.screenshots.resolve()
        if target == ROOT or ROOT in target.parents:
            parser.error('スクリーンショットはリポジトリ外に保存してください')
        target.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Handler, directory=str(ROOT)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    results, errors = [], []
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(headless=True)
            except Exception:
                chrome = '/usr/bin/google-chrome'
                if not os.path.isfile(chrome):
                    raise
                browser = p.chromium.launch(headless=True, executable_path=chrome)
            context = browser.new_context()
            origin = f'http://127.0.0.1:{server.server_port}'
            context.route('**/*', lambda route: route.continue_() if route.request.url.startswith(origin + '/') else route.abort())
            page = context.new_page()
            for width, height in SIZES:
                page.set_viewport_size({'width': width, 'height': height})
                page.goto(origin + '/', wait_until='load')
                page.wait_for_selector('.camera button')
                page.wait_for_function("document.querySelectorAll('#counts .chip').length >= 7")
                states = ('normal', 'stale', 'connection', 'sources') if width >= 1101 else ('normal', 'stale')
                for state in states:
                    expected = page.evaluate('''state => {
                      const app=VisualOffice.app, stale=state !== 'normal';
                      app.data.office.updatedAt=new Date(Date.now()-(stale?600000:0)).toISOString();
                      app.connectionError=state === 'connection' || state === 'sources';
                      app.data.office.sources=state === 'sources' ? {platform:{ok:false},ledger:{ok:false}} : {};
                      VisualOffice.ui.fresh(app.data);
                      const time=new Date(app.data.office.updatedAt).toLocaleTimeString('ja-JP',{timeZone:'Asia/Tokyo',hour:'2-digit',minute:'2-digit'});
                      return (app.connectionError?'接続できません · ':'')+(stale?'データが古い（最終更新 '+time+'）':'更新 0分前')+(state === 'sources'?' · プラットフォームの取得に失敗 · 台帳の取得に失敗':'');
                    }''', state)
                    page.wait_for_timeout(100)
                    result = page.evaluate(MEASURE)
                    result.update(width=width, height=height, state=state, expected=expected)
                    if args.screenshots:
                        page.screenshot(path=str(target / f'{width}x{height}-{state}.png'))
                    failures = []
                    if len(result['buttons']) != 5 or any(not b['visible'] or not b['hit']['self'] for b in result['buttons']): failures.append('camera buttons')
                    if any(t['intersection'] > 0 or not t['hit']['inside'] for t in result['targets']): failures.append('target overlap or center hit')
                    if result['navIntersection'] > 0: failures.append('navigation overlap')
                    if result['scrollWidth'] > result['clientWidth']: failures.append('horizontal scroll')
                    if state != 'normal' and result['stampColor'] != 'rgb(196, 82, 28)': failures.append('stale color')
                    if width >= 1101 and (result['stampScrollWidth'] > result['stampClientWidth'] or result['targets'][0]['text'] != expected or result['targets'][0]['hit']['id'] != 'stamp'): failures.append('stamp text or visibility')
                    if width == 1440 and state in ('normal', 'stale') and not 52 <= result['top']['height'] <= 54: failures.append('desktop top height')
                    result['failures'] = failures
                    results.append(result)
            browser.close()
    except Exception as exc:
        errors.append(f'{type(exc).__name__}: {exc}')
    finally:
        server.shutdown()
        server.server_close()
    print(json.dumps({'results': results, 'errors': errors}, ensure_ascii=False, indent=2))
    return 1 if errors or any(r['failures'] for r in results) else 0


if __name__ == '__main__':
    raise SystemExit(main())

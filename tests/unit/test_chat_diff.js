/* 合成 DOM でチャット履歴の差分・位置維持を確認する。描画座標は検証しない。 */
const assert = require('assert');
const vm = require('vm');
const fs = require('fs');
let mutations = 0, scrollWrites = 0;
class Element {
  constructor() { this.children = []; this.dataset = {}; this.style = {}; this.value = ''; this.hidden = false; this._scrollTop = 0; this.clientHeight = 40; this._text = ''; this.events = {}; this.classList = {add(){}, remove(){}, toggle(){}}; }
  set scrollTop(v) { scrollWrites++; this._scrollTop = v; } get scrollTop() { return this._scrollTop; }
  set textContent(v) { mutations++; this._text = v; } get textContent() { return this._text; }
  set innerHTML(v) { mutations++; this._html = v; } get innerHTML() { return this._html || ''; }
  get parentNode() { return this.parent || null; }
  getBoundingClientRect() { return {top:this.parent ? this.parent.children.indexOf(this) * 20 - this.parent.scrollTop : 0}; }
  get scrollHeight() { return this.children.length * 20; }
  get firstElementChild() { return this.children[0] || null; }
  get nextElementSibling() { if (!this.parent) return null; const a = this.parent.children; return a[a.indexOf(this) + 1] || null; }
  append(...nodes) { nodes.forEach(n => this.insertBefore(n, null)); }
  insertBefore(n, before) { mutations++; if (n.parent) n.remove(); const i = before ? this.children.indexOf(before) : this.children.length; this.children.splice(i < 0 ? this.children.length : i, 0, n); n.parent = this; }
  remove() { mutations++; if (this.parent) { const a = this.parent.children; a.splice(a.indexOf(this), 1); this.parent = null; } }
  replaceChildren(...nodes) { mutations++; this.children.forEach(n => {n.parent = null;}); this.children = []; this.append(...nodes); }
  querySelector() { return new Element(); } querySelectorAll() { return []; }
  addEventListener(name, fn) { this.events[name] = fn; }
}
const ids = {}; const get = id => ids[id] || (ids[id] = new Element());
const document = {getElementById:get, createElement:() => new Element(), hidden:false, body:new Element(), documentElement:new Element(), addEventListener(){}, querySelector(){return {content:'test'};}};
document.documentElement.style.setProperty = () => {};
let tick, calls = 0, lastUrl = '', posts = 0;
const older = [{id:'old',kind:'text',role:'assistant',text:'過去',at:'2026-11-09T12:00:00Z'}];
let items = Array.from({length:20}, (_, i) => ({id:String(i), kind:'text', role:'assistant', text:'架空', at:`2026-11-10T12:${String(i).padStart(2,'0')}:00Z`}));
const context = {document, window:{visualViewport:null, VisualOffice:{i18n:{t:()=> '作業'}, app:{data:{agents:[{id:'bot',name:'架空',status:'working'}]},engine:{select(){}}}}}, URL, URLSearchParams, Map, Set, Date, crypto:{randomUUID:()=> '00000000-0000-4000-8000-000000000001'}, AbortController, matchMedia:()=>({matches:false}), setInterval:fn => (tick=fn,1), clearInterval(){}, setTimeout(){}, clearTimeout(){}, fetch:async(url, options)=>{calls++; lastUrl = String(url); if (options && options.method === 'POST') { posts++; return {ok:true}; } const page = lastUrl.includes('before=') ? older : items; return {ok:true,json:async()=>({messages:page,hasMore:true})};}};
vm.runInNewContext(fs.readFileSync('src/ui.js', 'utf8'), context);
const ui = context.window.VisualOffice.ui; ui.config = {chatEnabled:true};
const flush = () => new Promise(resolve => setImmediate(resolve));
(async () => {
  const original = items;
  items = Array.from({length:50}, (_, i) => ({id:'m' + String(i + 11).padStart(4,'0'), kind:'text', role:'assistant', text:'架空', at:new Date(Date.UTC(2026,10,10,12,i)).toISOString()}));
  ui.openChat('bot', 'thread'); await flush();
  const historyBox = get('chat-messages'); assert.strictEqual(ui.chat.messages.length, 20); assert.strictEqual(ui.chat.messages[0].id, 'm0041');
  historyBox.scrollTop = 0; const beforeNodes = historyBox.children.slice(), beforeMutations = mutations, beforeScrollWrites = scrollWrites;
  tick(); await flush();
  assert.strictEqual(ui.chat.messages.length, 20); assert.strictEqual(ui.chat.messages[0].id, 'm0041');
  assert.strictEqual(historyBox.scrollTop, 0); assert.strictEqual(scrollWrites, beforeScrollWrites); assert.strictEqual(mutations, beforeMutations); assert.deepStrictEqual(historyBox.children, beforeNodes);
  items = items.concat({id:'m0061',kind:'text',role:'assistant',text:'同時刻の新着',at:items[49].at});
  tick(); await flush();
  assert.strictEqual(ui.chat.messages.length, 21); assert.strictEqual(ui.chat.messages[20].id, 'm0061'); assert.strictEqual(historyBox.scrollTop, 0);
  assert(!historyBox.children.some(n => n.dataset.key === 'message:m0011'));
  historyBox.scrollTop = historyBox.scrollHeight - historyBox.clientHeight; const bottomWrites = scrollWrites, bottomMutations = mutations;
  tick(); await flush(); assert.strictEqual(scrollWrites, bottomWrites); assert.strictEqual(mutations, bottomMutations);
  ui.closeChat(); items = [];
  ui.openChat('bot', 'thread'); await flush(); assert.strictEqual(ui.chat.messages.length, 0);
  items = Array.from({length:25}, (_, i) => ({id:'fresh'+i,kind:'text',role:'assistant',text:'新着',at:new Date(Date.UTC(2026,10,10,15,i)).toISOString()}));
  tick(); await flush(); assert.strictEqual(ui.chat.messages.length, 25);
  ui.closeChat(); items = original;
  ui.openChat('bot', 'thread'); await flush();
  const box = get('chat-messages'), first = box.children.find(n => n.dataset.key === 'message:0');
  assert(first); box.scrollTop = 0; tick(); await flush();
  assert.strictEqual(box.scrollTop, 0); assert.strictEqual(box.children.find(n => n.dataset.key === 'message:0'), first);
  const oldHeight = box.scrollHeight; get('chat-more').onclick(); await flush();
  assert(lastUrl.includes('before=0')); assert.strictEqual(box.scrollTop, box.scrollHeight - oldHeight); assert(box.children.some(n => n.dataset.key === 'message:old'));
  box.scrollTop = box.scrollHeight - box.clientHeight;
  items = items.concat({id:'new',kind:'text',role:'assistant',text:'新着',at:'2026-11-10T13:00:00Z'});
  tick(); await flush(); assert.strictEqual(box.scrollTop, box.scrollHeight); assert(box.children.some(n => n.dataset.key === 'message:new'));
  get('chat-text').value = '入力中'; get('chat-text').events.input.call(get('chat-text')); const before = calls; tick(); await flush(); assert.strictEqual(calls, before);
  get('chat-text').value = ''; get('chat-text').events.input.call(get('chat-text'));
  items = Array.from({length:100}, (_, i) => ({id:'bulk'+i, kind:'text', role:'assistant', text:'架空', at:new Date(Date.UTC(2026,10,10,13,i)).toISOString()}));
  tick(); await flush(); box.scrollTop = 300;
  items = items.concat({id:'bulk-new',kind:'text',role:'assistant',text:'新着',at:'2026-11-10T16:00:00Z'});
  tick(); await flush(); assert.strictEqual(box.scrollTop, 280);
  get('chat-text').value = '保存下書き'; get('chat-text').events.input.call(get('chat-text')); ui.closeChat(); ui.openChat('bot','thread'); await flush();
  assert(box.children.some(n => n.dataset.key === 'message:bulk-new'));
  await get('chat-form').onsubmit({preventDefault(){}}); assert.strictEqual(posts, 1); assert.strictEqual(get('chat-text').value, ''); assert.strictEqual(ui.chat.pending.status, '送信済み（返信待ち）');
  console.log('合成 DOM: 同一 ID、上端維持、過去取得、末尾追従、入力中の停止、100件上限、下書き復帰、模擬送信を確認');
})().catch(e => { console.error(e); process.exitCode=1; });

"""案件1004の差し戻しに対する構造上の回帰検査。画面実測の代替ではない。"""
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

class Tree(HTMLParser):
    def __init__(self):
        super().__init__(); self.stack = []; self.parents = {}
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if 'id' in attrs: self.parents[attrs['id']] = tuple(self.stack)
        if tag not in ('meta', 'link', 'input', 'br', 'img', 'hr'): self.stack.append(attrs.get('id', tag))
    def handle_endtag(self, tag):
        if self.stack: self.stack.pop()

class QaRegressionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / 'index.html').read_text(encoding='utf-8')
        cls.css = (ROOT / 'styles.css').read_text(encoding='utf-8')
        cls.main = (ROOT / 'src/main.js').read_text(encoding='utf-8')
        cls.ui = (ROOT / 'src/ui.js').read_text(encoding='utf-8')
        cls.engine = (ROOT / 'src/engine.js').read_text(encoding='utf-8')

    def test_f1_camera_and_full_fit(self):
        self.assertIn('document.body.append(camera)', self.main)
        for label in ('席', '会議室', '承認待ち', '休憩', '全体'): self.assertIn("'" + label + "'", self.main)
        fit = self.engine.split('E.fitMobile = function', 1)[1].split('E.zoomAt', 1)[0]
        self.assertIn('dw / (this.W - 30)', fit); self.assertIn('dh / (this.H - 40)', fit)
        self.assertNotIn('Math.max', fit)
        self.assertIn('--panel-visible-height', self.css)

    def test_f2_compact_status_labels(self):
        self.assertIn('grid-template-columns:auto minmax(0,1fr) auto', self.css)
        self.assertIn('.chip-label{display:none}', self.css)
        self.assertIn('aria-label=', self.ui); self.assertIn('利用枠を取得できません', self.ui)
        self.assertIn('summary && summary.openApprovals', self.ui)

    def test_tablet_top_bar_does_not_change_panel_or_camera_breakpoints(self):
        compact = self.css.split('@media (max-width:1424px), (max-height:500px){', 1)[1].split('\n}', 1)[0]
        self.assertIn('#top{display:grid;', compact)
        self.assertIn('.chip-label{display:none}', compact)
        self.assertIn('nav button{min-height:28px', compact)
        self.assertNotIn('#panel{', compact)
        self.assertNotIn('.camera{', compact)
        self.assertNotIn('nav .zoom{display:none}', compact)
        self.assertIn('id="b-fit"', self.html)
        mobile = self.css.split('@media (max-width:720px), (max-height:500px){', 1)[1].split('\n}', 1)[0]
        self.assertIn('#panel{top:auto;', mobile)
        self.assertIn('.camera{position:fixed;top:auto;', mobile)
        self.assertIn('nav .zoom{display:none}', mobile)
        self.assertNotIn('@media (min-width:721px) and (min-height:501px){.camera{display:none}}', self.css)
        self.assertIn('.camera{right:270px;flex-wrap:nowrap}', self.css)
        self.assertIn('.camera{top:36px;right:6px}', self.css)
        self.assertIn('@media (min-width:721px) and (max-width:1424px) and (min-height:501px)', self.css)
        self.assertNotIn('padding-right:290px', self.css)
        self.assertRegex(self.css, r'#wrap\{[^}]*top:var\(--top-h,58px\)')

    def test_f3_measured_top_and_landscape(self):
        self.assertRegex(self.css, r'#wrap\{[^}]*top:var\(--top-h,58px\)')
        for value in ('ResizeObserver(sizeTop)', "'resize', sizeTop", "'orientationchange', sizeTop", 'app.engine.resize(true)'): self.assertIn(value, self.main)
        self.assertIn('height:70dvh', self.css)

    def test_f4_stale_class(self):
        self.assertIn('#stamp.stale{color:#c4521c}', self.css)
        self.assertIn("classList.toggle('stale', stale)", self.ui)
        self.assertIn("classList.remove('stale')", self.ui)

    def test_f5_chat_in_panel(self):
        tree = Tree(); tree.feed(self.html)
        self.assertIn('panel', tree.parents['chat']); self.assertIn('chat', tree.parents['chat-form'])
        self.assertNotRegex(self.css, r'#chat\{position:fixed')
        self.assertIn('height:78dvh', self.css); self.assertIn("'chat-open'", self.ui)
        self.assertIn('chat-back', self.ui); self.assertIn('visualViewport', self.ui)

    def test_f6_incremental_history(self):
        render = self.ui.split('function renderMessages()', 1)[1].split('async function history', 1)[0]
        self.assertNotIn('replaceChildren', render)
        for value in ("'message:' + m.id", 'existing.get(key)', 'insertBefore', 'node.remove()'): self.assertIn(value, render)
        for value in ('<= 40', 'oldTop + box.scrollHeight - oldHeight', 'chat.initialized', 'chat.draft.length', '.slice(-100)'): self.assertIn(value, self.ui)

    def test_f7_unchanged_top_skipped(self):
        self.assertIn('if (changed || summaryChanged) PO.ui.renderTop', self.main)
        self.assertIn("$('counts').dataset.markup !== markup", self.ui)
        self.assertIn('setInterval(function () { PO.ui.fresh(app.data); }, 10000)', self.main)

if __name__ == '__main__': unittest.main()

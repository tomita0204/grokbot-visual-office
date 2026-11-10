import unittest
import re
from html.parser import HTMLParser
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]

class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(); self.ids=set(); self.scripts=[]; self.lang=None
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if 'id' in attrs: self.ids.add(attrs['id'])
        if tag == 'html': self.lang=attrs.get('lang')
        if tag == 'script': self.scripts.append(attrs.get('src'))

class StaticTest(unittest.TestCase):
    def test_page_structure_and_local_scripts(self):
        parser=PageParser(); parser.feed((ROOT/'index.html').read_text(encoding='utf-8'))
        self.assertEqual(parser.lang,'ja')
        self.assertTrue({'stage','panel','p-body','chat','chat-form','chat-text','chat-send'}.issubset(parser.ids))
        self.assertIn('adapters/openmausbot.js',parser.scripts)
        self.assertNotIn('src/replies.js',parser.scripts)
        self.assertNotIn('src/demo.js',parser.scripts)
        for path in parser.scripts:
            self.assertIsNotNone(path)
            self.assertTrue((ROOT/path).is_file())
    def test_messages_are_text_and_no_approval_action(self):
        ui=(ROOT/'src/ui.js').read_text(encoding='utf-8')
        self.assertIn('body.textContent = m.text',ui)
        self.assertNotIn('/allow',ui)
        self.assertNotIn('/deny',ui)
        self.assertNotIn('/answer',ui)
        self.assertNotIn('/api/groups/',ui)

    def test_ui_references_existing_static_ids(self):
        parser=PageParser(); parser.feed((ROOT/'index.html').read_text(encoding='utf-8'))
        ui=(ROOT/'src/ui.js').read_text(encoding='utf-8')
        main=(ROOT/'src/main.js').read_text(encoding='utf-8')
        required=set(re.findall(r"\$\('([^']+)'\)",ui))
        required.update(re.findall(r"getElementById\('([^']+)'\)",main))
        self.assertEqual(required - parser.ids, set())
        self.assertNotIn('/api/bots/',ui)

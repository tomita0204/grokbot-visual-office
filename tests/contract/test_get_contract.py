"""本番上流に対する本文を出力しない GET 契約検証。"""
import json
import os
import unittest
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo
from server.state import FIXED
from server.upstream import request_json


@unittest.skipUnless(os.environ.get('OFFICE_CONTRACT_LIVE') == '1', '明示指定がないため実上流の GET は実行しない')
class GetContractTest(unittest.TestCase):
    def test_bots_without_messages(self):
        data = request_json('http://127.0.0.1:8802', '/api/bots?messages=0')
        self.assertTrue({x[2] for x in FIXED}.issubset({b['id'] for b in data['bots']}))
        self.assertTrue(all(not b.get('messages') for b in data['bots']))
        self.assertTrue(all(not g.get('messages') for g in data['groups']))
        self.assertTrue(all(isinstance(b.get('mainThreadId'),str) for b in data['bots']))

    def test_usage_shapes(self):
        today = datetime.now(ZoneInfo('Asia/Tokyo')).date()
        start, end = today.replace(day=1).isoformat(), today.isoformat()
        data = request_json('http://127.0.0.1:8802', '/api/usage?from='+start+'&to='+end+'&groupBy=bot')
        self.assertIsInstance(data['total'],dict)
        self.assertIsInstance(data['groups'],list)
        data = request_json('http://127.0.0.1:8802', '/api/plan-usage')
        self.assertIsInstance(data['providers'],list)
        for item in data['providers']:
            self.assertIsInstance(item['id'],str)
            self.assertIsInstance(item['name'],str)

    def test_collect_in_memory_without_real_state_write(self):
        import uuid
        from unittest.mock import patch
        from server.collector import Collector
        from server.config import load_config
        from server.state import validate
        config = load_config()
        config['state']['path'] = 'tmp/contract-' + str(uuid.uuid4()) + '.json'
        collector = Collector(config)
        with patch('server.collector.write_atomic', side_effect=lambda path, state: validate(state)):
            self.assertTrue(collector.cycle())
        self.assertTrue(collector.sources['platform']['ok'])
        self.assertTrue(collector.sources['ledger']['ok'])
        self.assertEqual(len(collector.state['agents']),8)
        self.assertFalse(collector.path.exists())

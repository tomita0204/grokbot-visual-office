import copy
import json
import tempfile
import unittest
from pathlib import Path
from server.state import FIXED, content_hash, validate, write_atomic

ROOT = Path(__file__).resolve().parents[2]
TIME = '2026-11-10T00:00:00Z'


def fixture():
    state = {'schemaVersion': 2, 'office': {'name': '坂道ワークス', 'updatedAt': TIME, 'collectedAt': TIME, 'refreshSec': 60, 'staleAfterSec': 180, 'sources': {k: {'ok': True, 'at': TIME, 'error': None} for k in ('platform', 'ledger')}}, 'agents': []}
    for _, name, bot_id, role, color, seat in FIXED:
        state['agents'].append({'id': bot_id, 'name': name, 'role': role, 'kind': 'human', 'color': color, 'seat': seat, 'status': 'idle', 'mainThreadId': bot_id})
    state['office']['contentHash'] = content_hash(state)
    return state


class StateTest(unittest.TestCase):
    def test_seats_follow_layout(self):
        layout = json.loads((ROOT / 'layouts/default.json').read_text(encoding='utf-8'))
        self.assertEqual([(d['id'], d['seat']) for d in layout['zones']['desks'][:8]], [(1,[3,2]),(2,[3,4]),(3,[3,6]),(4,[3,8]),(5,[3,10]),(6,[7,2]),(7,[7,4]),(8,[7,6])])
        self.assertEqual([row[-1] for row in FIXED], list(range(1,9)))

    def test_hash_ignores_collection_times_but_not_content(self):
        state = fixture()
        old = content_hash(state)
        state['office']['updatedAt'] = '2026-11-10T01:00:00Z'
        state['office']['sources']['ledger']['at'] = state['office']['updatedAt']
        self.assertEqual(old, content_hash(state))
        state['office']['sources']['ledger']['ok'] = False
        self.assertNotEqual(old, content_hash(state))

    def test_fixed_agents_and_atomic_write(self):
        state = fixture()
        self.assertTrue(validate(state))
        with tempfile.TemporaryDirectory(dir=ROOT / 'tmp') as tmp:
            path = Path(tmp) / 'state.json'
            write_atomic(path, state)
            self.assertEqual(json.loads(path.read_text(encoding='utf-8')), state)
            bad = copy.deepcopy(state)
            bad['agents'][0]['id'] = 'unknown'
            bad['office']['contentHash'] = content_hash(bad)
            with self.assertRaises(ValueError):
                write_atomic(path, bad)
            self.assertEqual(json.loads(path.read_text(encoding='utf-8')), state)


if __name__ == '__main__':
    unittest.main()

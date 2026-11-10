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
        self.assertEqual(layout['zones']['meeting']['table'], [17, 3.5])
        self.assertEqual(layout['zones']['approval_queue'], [[13,8],[13,9],[14,8],[14,9],[13,11],[14,11]])
        self.assertEqual([x['at'] for x in layout['zones']['idle_spots']], [[20,12],[19,9],[19,11],[20,15],[16,15],[18,15],[9,1],[10,1],[4,13],[16,10]])
        self.assertEqual(layout['zones']['pods'], [[2,15],[4,15],[6,15],[8,15]])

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

class FixedMappingTest(unittest.TestCase):
    def test_fixed_names_ids_colors_roles_and_seats(self):
        expected = [
            ('aya','あや','04d48c51-0568-4b62-8138-ff4a90ea6697','chief','#F2F2F2',1),
            ('miku','みく','8683510a-3b6a-4689-8756-239bbe677b79','chief','#7CC7E8',2),
            ('kyoko','きょうこ','7c22b734-c474-40bf-a8f9-0f351279fa92','chief','#F2F2F2',3),
            ('haruka','はるか','87fba6f3-8c7c-4154-ba20-779c460c07b5','chief','#EE7800',4),
            ('yuki','ゆうき','46058b23-4f01-4120-9afa-e0163fc85ec0','chief','#E60012',5),
            ('sakura','さくら','a10ac7a2-bd35-41db-804e-189b3bd81c62','chief','#F19EC2',6),
            ('yoko','ようこ','1b03fc6d-8c1f-4d00-b207-8163c488396e','chief','#FF0000',7),
            ('mausbot','MausBot','ddc5df40-e543-4a41-919a-0bea98f42a8d','support','#8A94A6',8),
        ]
        self.assertEqual(list(FIXED),expected)

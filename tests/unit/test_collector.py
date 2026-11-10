import unittest
from datetime import datetime, timezone, timedelta
from server.collector import event_owner, make_task

NOW=datetime(2026,11,10,12,0,0,tzinfo=timezone.utc)

def case(status='InProgress', stage='development', changed='2026-11-10T11:55:00.000Z', due=None):
    return {'id':1,'title':'架空案件','status':status,'stage':stage,'owner':'あや@受付','risk':None,'due_at':due,'updated_at':changed}

class MappingTest(unittest.TestCase):
    def test_owner_is_stage_or_result_actor(self):
        self.assertEqual(event_owner(case(stage='design'),{}),'はるか')
        self.assertEqual(event_owner(case(status='Done',stage='closed'),{1:{'actor':'ゆうき@開発'}}),'ゆうき')
        self.assertEqual(event_owner(case(stage='unknown'),{}),'あや')

    def test_label_priorities_and_events(self):
        approval={'id':1,'case_id':1,'subject':'架空質問','requested_by':'担当','requested_at':'2026-11-10T11:00:00.123Z'}
        blocked=make_task(case(status='Blocked'),[approval],{'event':'RESULT'},NOW,{})
        self.assertEqual(blocked['label'],'停止中')
        waiting=make_task(case(status='WaitingApproval',due='2020-01-01T00:00:00Z'),[approval],{},NOW,{})
        self.assertEqual(waiting['label'],'承認待ち'); self.assertEqual(waiting['confirms'][0]['requestedAt'],'2026-11-10T11:00:00Z')
        done=make_task(case(status='Done'),[],{},NOW,{})
        self.assertEqual(done['label'],'案件完了')
        overdue=make_task(case(due='2026-11-10T11:00:00.100Z'),[],{},NOW,{})
        self.assertEqual(overdue['label'],'期限超過')
        for event, label in [('RESULT','提出済み・受理待ち'),('RETURN','差戻し対応中'),('REJECT','差戻し対応中')]:
            self.assertEqual(make_task(case(),[],{'event':event},NOW,{})['label'],label)
        self.assertEqual(make_task(case(),[],{},NOW,{'waitingForTeammates':True})['label'],'引き継ぎ中')
        self.assertEqual(make_task(case(stage='design'),[],{},NOW,{})['label'],'設計中')

    def test_stale_and_invalid_timestamp(self):
        old='2026-11-10T11:00:00Z'
        self.assertEqual(make_task(case(status='Assigned',changed=old),[],{},NOW,{})['label'],'停滞中')
        invalid=make_task(case(status='Assigned',changed='invalid',due=old),[],{},NOW,{})
        self.assertNotIn('updatedAt',invalid)
        self.assertNotEqual(invalid.get('label'),'期限超過')
        self.assertNotEqual(invalid.get('label'),'停滞中')

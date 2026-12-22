# see work-bucket.C13 -- queue selected: exactly the checked ids at the chosen tier, per-outcome tally, routes registered
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from Features.WorkBucket.Domain.BucketKey import BucketKey
from Features.WorkBucket.Services.QueueAdmissionAppService import QueueAdmissionAppService


class TestWorkBucketQueueFiles(unittest.TestCase):

    def test_routes_registered_on_blueprint(self):
        from flask import Flask
        from Features.WorkBucket.WorkBucketController import WorkBucketController
        App = Flask(__name__)
        App.register_blueprint(WorkBucketController().Blueprint)
        Rules = {str(R): sorted(R.methods) for R in App.url_map.iter_rules()}
        self.assertIn('GET', Rules['/api/Work/<url_key>/Files'])
        self.assertIn('POST', Rules['/api/Work/<url_key>/QueueFiles'])

    def test_admit_many_passes_tier_per_file_and_tallies(self):
        Calls = []
        import Features.TranscodeQueue.QueueManagementBusinessService as QmbsMod
        Real = QmbsMod.QueueManagementBusinessService
        Outcomes = {1: {'Success': True, 'ItemId': 10}, 2: {'AlreadyQueued': True}, 3: {'Skipped': True}, 4: {'AdmissionDeferred': True}, 5: {'Success': False}}
        try:
            class _Stub:
                def AddJobToQueue(self, MediaFileId, ProcessingMode, ForceAdd, QualityTier=None):
                    Calls.append((MediaFileId, ProcessingMode, ForceAdd, QualityTier))
                    return Outcomes[MediaFileId]
            QmbsMod.QueueManagementBusinessService = _Stub
            Result = QueueAdmissionAppService(Db=MagicMock()).AdmitMany(BucketKey.FromUrlKey('Transcode'), [1, 2, 3, 4, 5], QualityTier=6)
        finally:
            QmbsMod.QueueManagementBusinessService = Real
        self.assertEqual([C[0] for C in Calls], [1, 2, 3, 4, 5])
        self.assertTrue(all(C[1] == 'Transcode' and C[2] is True and C[3] == 6 for C in Calls))
        self.assertEqual((Result.Total, Result.Inserted, Result.AlreadyQueued, Result.Skipped, Result.AdmissionDeferred, Result.Errored), (5, 1, 1, 1, 1, 1))

    def test_queue_files_rejects_empty_oversized_and_non_integer_ids(self):
        from flask import Flask
        from Features.WorkBucket.WorkBucketController import WorkBucketController
        Controller = WorkBucketController()
        Controller.QueueService = MagicMock()
        App = Flask(__name__)
        App.register_blueprint(Controller.Blueprint)
        Client = App.test_client()
        self.assertEqual(Client.post('/api/Work/Transcode/QueueFiles', json={'MediaFileIds': []}).status_code, 400)
        self.assertEqual(Client.post('/api/Work/Transcode/QueueFiles', json={'MediaFileIds': ['x']}).status_code, 400)
        self.assertEqual(Client.post('/api/Work/Transcode/QueueFiles', json={'MediaFileIds': list(range(501))}).status_code, 400)
        self.assertEqual(Client.post('/api/Work/Compliant/QueueFiles', json={'MediaFileIds': [1]}).status_code, 400)
        Controller.QueueService.AdmitMany.assert_not_called()

    def test_queue_files_calls_admit_many_with_ids_and_tier(self):
        from flask import Flask
        from Features.WorkBucket.Domain.AdmissionResult import AdmissionResult
        from Features.WorkBucket.WorkBucketController import WorkBucketController
        Controller = WorkBucketController()
        Controller.QueueService = MagicMock()
        Controller.QueueService.AdmitMany.return_value = AdmissionResult(Inserted=2, AlreadyQueued=0, Total=2, Skipped=0, AdmissionDeferred=0, Errored=0)
        App = Flask(__name__)
        App.register_blueprint(Controller.Blueprint)
        Resp = App.test_client().post('/api/Work/Transcode/QueueFiles', json={'MediaFileIds': [11, 12], 'QualityTier': 6})
        self.assertEqual(Resp.status_code, 200, Resp.get_json())
        Args, Kw = Controller.QueueService.AdmitMany.call_args
        self.assertEqual(Args[0].BucketName, 'Transcode')
        self.assertEqual(Args[1], [11, 12])
        self.assertEqual(Kw.get('QualityTier'), 6)
        self.assertEqual(Resp.get_json()['Data']['Inserted'], 2)


if __name__ == '__main__':
    unittest.main()

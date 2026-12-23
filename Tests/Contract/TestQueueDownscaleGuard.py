# see transcodequeue.C15 -- a Transcode job never encodes below the file's policy resolution
import os
import unittest

from Core.Database.DatabaseService import DatabaseService
from Features.TranscodeQueue.QueueManagementBusinessService import QueueManagementBusinessService, _ResolutionLines


class TestResolutionLines(unittest.TestCase):

    def test_labels_compare_by_line_count(self):
        self.assertEqual((_ResolutionLines('2160p'), _ResolutionLines('720p')), (2160, 720))

    def test_non_label_is_not_comparable(self):
        self.assertIsNone(_ResolutionLines('source'))
        self.assertIsNone(_ResolutionLines(None))


class TestQueueDownscaleGuardLive(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('MEDIAVORTEX_DB_HOST', '10.0.0.15')
        Rows = DatabaseService().ExecuteQuery(
            "SELECT mf.Id FROM MediaFiles mf JOIN MediaFileTargets t ON t.MediaFileId = mf.Id "
            "WHERE mf.StorageRootId = 3 AND mf.WorkBucket = 'Transcode' AND t.Undecided IS NULL "
            "AND t.Tier = 6 AND t.TargetResolution = '2160p' AND t.SourceResolution = '2160p' LIMIT 1"
        )
        if not Rows:
            raise unittest.SkipTest("no tier-6 2160p xxx file in the Transcode bucket")
        cls.Service = QueueManagementBusinessService()
        cls.MediaFile = cls.Service.DatabaseManager.GetMediaFileById(int(Rows[0]['Id']))

    def test_tier_1_is_refused_for_a_4k_tier_6_file(self):
        Error = self.Service._DownscaleBelowTargetError(self.MediaFile, 'AV1 Tier 1 Efficient')
        self.assertIsNotNone(Error)
        self.assertIn('below its policy resolution 2160p', Error)

    def test_the_files_own_tier_is_allowed(self):
        self.assertIsNone(self.Service._DownscaleBelowTargetError(self.MediaFile, 'AV1 Tier 6 ICQ'))

    def test_a_higher_tier_is_allowed(self):
        self.assertIsNone(self.Service._DownscaleBelowTargetError(self.MediaFile, 'AV1 Tier 7 ICQ Plus'))


if __name__ == '__main__':
    unittest.main()

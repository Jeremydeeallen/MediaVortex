# see policy.C12 -- a library's low-frame-rate tier, and the queue's chosen tier as a floor (read-only against the live DB)
import os
import unittest

from Core.Database.DatabaseService import DatabaseService
from Features.TranscodeQueue.QueueManagementBusinessService import QueueManagementBusinessService

_PICK = (
    "SELECT mf.Id FROM MediaFiles mf JOIN MediaFileTargets t ON t.MediaFileId = mf.Id "
    "WHERE mf.StorageRootId = 3 AND t.Undecided IS NULL AND t.TierOrigin = %s AND round(mf.FrameRate) = %s LIMIT 1"
)


class TestLowFpsTierLive(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('MEDIAVORTEX_DB_HOST', '10.0.0.15')
        cls.Db = DatabaseService()
        Low = cls.Db.ExecuteQuery(_PICK, ('library_low_fps', 24))
        High = cls.Db.ExecuteQuery(_PICK, ('library', 30))
        if not Low or not High:
            raise unittest.SkipTest("need a 24 fps and a 30 fps decided xxx file")
        cls.Service = QueueManagementBusinessService()
        cls.Low = cls.Service.DatabaseManager.GetMediaFileById(int(Low[0]['Id']))
        cls.High = cls.Service.DatabaseManager.GetMediaFileById(int(High[0]['Id']))

    def test_24_fps_xxx_resolves_to_the_low_fps_tier_and_30_fps_to_the_default(self):
        Rows = self.Db.ExecuteQuery(
            "SELECT MediaFileId, TierOrigin, Tier FROM MediaFileTargets WHERE MediaFileId IN (%s, %s)", (self.Low.Id, self.High.Id)
        )
        Seen = {int(R['MediaFileId']): (R['TierOrigin'], int(R['Tier'])) for R in Rows}
        self.assertEqual(Seen[self.Low.Id], ('library_low_fps', 7))
        self.assertEqual(Seen[self.High.Id], ('library', 6))

    def test_libraries_without_the_rule_never_use_it(self):
        Rows = self.Db.ExecuteQuery("SELECT COUNT(*) AS n FROM MediaFileTargets WHERE StorageRootId IN (1, 2) AND TierOrigin = 'library_low_fps'")
        self.assertEqual(Rows[0]['n'], 0)

    def test_queueing_a_24_fps_file_at_tier_6_is_raised_to_tier_7(self):
        Raised = self.Service._PolicyTierProfileIdIfHigher(self.Low, 'AV1 Tier 6 ICQ')
        Tier7 = self.Db.ExecuteQuery("SELECT Id FROM Profiles WHERE ProfileName = 'AV1 Tier 7 ICQ Plus'")[0]['Id']
        self.assertEqual(Raised, int(Tier7))

    def test_a_chosen_tier_at_or_above_the_files_tier_is_kept(self):
        self.assertIsNone(self.Service._PolicyTierProfileIdIfHigher(self.Low, 'AV1 Tier 7 ICQ Plus'))
        self.assertIsNone(self.Service._PolicyTierProfileIdIfHigher(self.High, 'AV1 Tier 6 ICQ'))


if __name__ == '__main__':
    unittest.main()

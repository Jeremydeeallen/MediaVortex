# see scan.C18 -- an excluded directory is outside MediaVortex on every worker: scan walk, bucket, queue admission
import os
import tempfile
import unittest
from unittest.mock import patch

from Core.Database.DatabaseService import DatabaseService, EscapeLikePattern
from Core.Path.LocalPath import LocalJoin
from Core.Path.Path import Path, PathError
from Features.FileScanning.ExcludedDirectoriesRepository import ExcludedDirectoriesRepository, ParseExcludedDirectory


class _FakeWorker:
    def __init__(self, Mounts, Platform):
        self.Name = '_test-excluded'
        self.Platform = Platform
        self._Mounts = Mounts

    def ResolveStorageRoot(self, StorageRootId):
        return self._Mounts.get(StorageRootId)


class TestExcludedDirectoriesUnit(unittest.TestCase):

    def test_canonical_entry_parses_to_typed_path(self):
        self.assertEqual(ParseExcludedDirectory('X:\\Videos\\VR'), Path(3, 'Videos/VR'))

    def test_entry_outside_every_storage_root_is_refused(self):
        with self.assertRaises(PathError):
            ParseExcludedDirectory('Q:\\Nowhere')

    def test_predicate_matches_the_directory_and_its_subtree_with_escaping(self):
        Sql, Params = ExcludedDirectoriesRepository(Db=object())._Predicate([Path(3, 'Videos/a_b%c')])
        self.assertIn("ESCAPE '!'", Sql)
        self.assertEqual(Params, (3, 'Videos/a_b%c', EscapeLikePattern('Videos/a_b%c') + '/%'))

    def test_root_entry_excludes_the_whole_root_and_empty_list_excludes_nothing(self):
        Repo = ExcludedDirectoriesRepository(Db=object())
        self.assertEqual(Repo._Predicate([Path(3, '')]), ("StorageRootId = %s", (3,)))
        self.assertEqual(Repo._Predicate([]), ("FALSE", ()))

    def test_local_prefixes_resolve_to_this_workers_mount_and_skip_unmounted_roots(self):
        Repo = ExcludedDirectoriesRepository(Db=object())
        with patch.object(ExcludedDirectoriesRepository, 'ListPaths', return_value=[Path(3, 'Videos/VR'), Path(1, 'TV')]):
            self.assertEqual(Repo.LocalPrefixes(_FakeWorker({3: '/mnt/xxx/'}, 'linux')), ['/mnt/xxx/Videos/VR'])
            self.assertEqual(Repo.LocalPrefixes(_FakeWorker({3: 'X:\\'}, 'windows')), ['X:\\Videos\\VR'])

    def test_scan_walk_skips_an_excluded_directory(self):
        from Services.FileManagerService import FileManagerService
        with tempfile.TemporaryDirectory() as Tmp:
            for Sub in ('Keep', 'VR'):
                os.makedirs(LocalJoin(Tmp, 'Videos', Sub))
                open(LocalJoin(Tmp, 'Videos', Sub, 'a.mp4'), 'w').close()
            Worker = _FakeWorker({3: Tmp}, 'windows' if os.name == 'nt' else 'linux')
            with patch('Core.Path.Worker.Worker.Current', return_value=Worker), \
                 patch.object(ExcludedDirectoriesRepository, 'ListPaths', return_value=[Path(3, 'Videos/VR')]):
                Found = FileManagerService().ScanDirectory(Tmp, True)
            self.assertEqual(len(Found), 1)
            self.assertIn('Keep', Found[0])


class TestExcludedDirectoriesLive(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('MEDIAVORTEX_DB_HOST', '10.0.0.15')
        cls.Db = DatabaseService()
        cls.Repo = ExcludedDirectoriesRepository(cls.Db)

    def test_every_row_under_a_listed_directory_is_in_the_excluded_bucket_and_no_other(self):
        Sql, Params = self.Repo._Predicate(self.Repo.ListPaths())
        Wrong = self.Db.ExecuteQuery(
            f"SELECT COUNT(*) AS n FROM MediaFiles WHERE ({Sql}) <> (WorkBucket = 'Excluded')", Params
        )
        self.assertEqual(Wrong[0]['n'], 0)

    def test_force_add_of_an_excluded_file_is_refused(self):
        Rows = self.Db.ExecuteQuery("SELECT Id FROM MediaFiles WHERE Excluded LIMIT 1")
        if not Rows:
            self.skipTest("no excluded MediaFiles row in the live library")
        MediaFileId = int(Rows[0]['Id'])
        from Features.TranscodeQueue.QueueManagementBusinessService import QueueManagementBusinessService
        try:
            Result = QueueManagementBusinessService().AddJobToQueue(MediaFileId=MediaFileId, ForceAdd=True, ProcessingMode='Transcode')
            self.assertFalse(Result['Success'])
            self.assertIn('excluded directory', Result['ErrorMessage'])
        finally:
            self.Db.ExecuteNonQuery("DELETE FROM TranscodeQueue WHERE MediaFileId = %s AND Status = 'Pending'", (MediaFileId,))


if __name__ == '__main__':
    unittest.main()

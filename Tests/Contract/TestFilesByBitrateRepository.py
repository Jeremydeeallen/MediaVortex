# see work-bucket.C12 -- files view: bucket rows only, ordered by VideoBitrateKbps desc, narrowed by resolution and minimum kbps
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from werkzeug.datastructures import MultiDict

from Core.Querying import PagedQuery
from Features.WorkBucket.Domain.BucketKey import BucketKey
from Features.WorkBucket.Domain.FileListRequest import FileListRequest
from Features.WorkBucket.Domain.FilterSpec import FilterSpec
from Features.WorkBucket.Repositories.FilesByBitrateRepository import FilesByBitrateRepository


def _Row(**Over):
    Base = {'id': 7, 'filename': 'a.mp4', 'serieskey': 'Videos', 'storagerootid': 3, 'videobitratekbps': 84529, 'resolution': '3840x2160',
            'resolutioncategory': '2160p', 'framerate': 59.94, 'sizegb': 4.78, 'codec': 'h264', 'assignedprofile': 'AV1 Tier 6 ICQ', 'qualitytier': 6,
            'inqueue': False, 'lastdisposition': 'Requeue', 'lastvmaf': 88.2, '__totalcount': 1}
    Base.update(Over)
    return Base


class TestFilesByBitrateRepository(unittest.TestCase):

    def _Run(self, Rows, **Kw):
        Db = MagicMock()
        Db.ExecuteQuery.return_value = Rows
        Result = FilesByBitrateRepository(Db).List(
            BucketKey.FromUrlKey('Transcode'),
            Kw.get('Filter', FilterSpec(StorageRootIds=(3,), SearchTerm='')),
            Kw.get('Res', '2160p'), Kw.get('MinKbps', 30000),
            Kw.get('Query', PagedQuery(Page=2, PageSize=50)),
        )
        Sql, Params = Db.ExecuteQuery.call_args[0]
        return Result, Sql, Params

    def test_sql_filters_bucket_root_resolution_minkbps_and_orders_by_bitrate(self):
        Result, Sql, Params = self._Run([_Row()])
        self.assertIn("mf.WorkBucket = %s", Sql)
        self.assertIn("mf.StorageRootId IN (%s)", Sql)
        self.assertIn("mf.ResolutionCategory = %s", Sql)
        self.assertIn("mf.VideoBitrateKbps >= %s", Sql)
        self.assertIn("ORDER BY mf.VideoBitrateKbps DESC NULLS LAST", Sql)
        self.assertEqual(Params, ('Transcode', 3, '2160p', 30000, 50, 50))
        self.assertEqual(Result.TotalCount, 1)
        Row = Result.Rows[0]
        self.assertEqual((Row.Id, Row.VideoBitrateKbps, Row.QualityTier, Row.LastDisposition, Row.LastVmaf), (7, 84529, 6, 'Requeue', 88.2))
        self.assertEqual(Row.ToJson()['SeriesKey'], 'Videos')

    def test_no_resolution_or_minkbps_omits_those_clauses(self):
        _, Sql, Params = self._Run([], Res=None, MinKbps=None, Filter=FilterSpec())
        self.assertNotIn("ResolutionCategory = %s", Sql)
        self.assertNotIn("VideoBitrateKbps >= %s", Sql)
        self.assertEqual(Params, ('Transcode', 50, 50))

    def test_page_size_is_capped_at_200(self):
        _, Sql, Params = self._Run([], Query=PagedQuery(Page=1, PageSize=200))
        self.assertEqual(Params[-2:], (200, 0))

    def test_request_parses_filters_and_rejects_bad_values(self):
        Req = FileListRequest.FromQueryArgs(MultiDict([('drive', '3'), ('res', '2160p'), ('minkbps', '30000'), ('page', '2'), ('pageSize', '500')]))
        self.assertEqual(Req.Filter.StorageRootIds, (3,))
        self.assertEqual((Req.ResolutionCategory, Req.MinKbps, Req.PagedQuery.Page, Req.PagedQuery.PageSize), ('2160p', 30000, 2, 200))
        with self.assertRaises(ValueError):
            FileListRequest.FromQueryArgs(MultiDict([('res', '4k')]))
        with self.assertRaises(ValueError):
            FileListRequest.FromQueryArgs(MultiDict([('minkbps', 'lots')]))
        Blank = FileListRequest.FromQueryArgs(MultiDict([]))
        self.assertIsNone(Blank.ResolutionCategory)
        self.assertIsNone(Blank.MinKbps)


if __name__ == '__main__':
    unittest.main()

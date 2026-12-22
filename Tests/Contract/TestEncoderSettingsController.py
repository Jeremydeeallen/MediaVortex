# see policy.W4 -- GET/PUT /api/Policy/EncoderSettings is the one editor of encoder rows; GET /api/Policy/Tiers feeds every tier picker
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from flask import Flask

from Features.Policy.EncoderSettingsController import EncoderSettingsController
from Features.Policy.EncoderSettingsRepository import EncoderSettings


def _Row(**Over):
    Base = dict(Id=1, Encoder='av1_qsv', QualityTier=6, Preset='1', Tune=None, Multipass=None, RateControl='icq',
                MaxRateMultiplier=None, BufSizeMultiplier=None, SpatialAq=None, TemporalAq=None, PixelFormat='p010le',
                Gop=None, RcLookahead=None, BFrames=None, BRefMode=None, QsvExtBrc=None, QsvAdaptiveI=None, QsvAdaptiveB=None,
                QsvLookAheadDepth=None, QsvBStrategy=None, QsvTileCols=None, QsvTileRows=None, Crf=30, FilmGrain=None)
    Base.update(Over)
    return EncoderSettings(**Base)


class TestEncoderSettingsController(unittest.TestCase):

    def setUp(self):
        self.Repo = MagicMock()
        self.Repo.ListAll.return_value = [_Row(), _Row(Id=2, Encoder='av1_nvenc', Preset='4', Tune='hq', RateControl='cq', Crf=45, RcLookahead=16)]
        self.Repo.Update.return_value = 1
        self.Ladder = MagicMock()
        self.Ladder.ListTierProfiles.return_value = [{'QualityTier': 6, 'QualityLabel': 'ICQ', 'ProfileName': 'AV1 Tier 6 ICQ', 'ProfileId': 710}]
        self.Libraries = MagicMock()
        self.Libraries.ListLibraries.return_value = [SimpleNamespace(StorageRootId=3, DefaultQualityTier=6)]
        App = Flask(__name__)
        App.register_blueprint(EncoderSettingsController(Repository=self.Repo, Ladder=self.Ladder, Libraries=self.Libraries).Blueprint)
        self.Client = App.test_client()

    def test_get_lists_rows_with_quality_in_place_of_crf(self):
        Body = self.Client.get('/api/Policy/EncoderSettings').get_json()
        self.assertTrue(Body['Success'])
        Rows = Body['Data']['Rows']
        self.assertEqual(len(Rows), 2)
        self.assertEqual(Rows[0]['Quality'], 30)
        self.assertNotIn('Crf', Rows[0])
        self.assertEqual(Rows[1]['RateControl'], 'cq')
        self.assertEqual(Body['Data']['RateControls'], ['vbr', 'icq', 'cq', 'crf'])

    def test_put_valid_row_updates_repository_with_crf_column(self):
        Resp = self.Client.put('/api/Policy/EncoderSettings', json={'Rows': [{'Encoder': 'av1_qsv', 'QualityTier': 6, 'Quality': '28', 'Preset': '1', 'Tune': ''}]})
        self.assertEqual(Resp.status_code, 200, Resp.get_json())
        self.Repo.Update.assert_called_once_with('av1_qsv', 6, {'Preset': '1', 'Tune': None, 'Crf': 28})

    def test_put_non_numeric_quality_is_400_and_writes_nothing(self):
        Resp = self.Client.put('/api/Policy/EncoderSettings', json={'Rows': [{'Encoder': 'av1_qsv', 'QualityTier': 6, 'Quality': 'x'}]})
        self.assertEqual(Resp.status_code, 400)
        self.Repo.Update.assert_not_called()

    def test_put_unknown_rate_control_is_400(self):
        Resp = self.Client.put('/api/Policy/EncoderSettings', json={'Rows': [{'Encoder': 'av1_qsv', 'QualityTier': 6, 'RateControl': 'cbr'}]})
        self.assertEqual(Resp.status_code, 400)
        self.Repo.Update.assert_not_called()

    def test_put_unknown_column_is_400(self):
        Resp = self.Client.put('/api/Policy/EncoderSettings', json={'Rows': [{'Encoder': 'av1_qsv', 'QualityTier': 6, 'Bogus': 1}]})
        self.assertEqual(Resp.status_code, 400)
        self.Repo.Update.assert_not_called()

    def test_put_without_rows_is_400(self):
        self.assertEqual(self.Client.put('/api/Policy/EncoderSettings', json={}).status_code, 400)

    def test_put_all_or_nothing_when_one_row_is_bad(self):
        Resp = self.Client.put('/api/Policy/EncoderSettings', json={'Rows': [
            {'Encoder': 'av1_qsv', 'QualityTier': 6, 'Quality': 28},
            {'Encoder': 'av1_nvenc', 'QualityTier': 6, 'Quality': 'bad'},
        ]})
        self.assertEqual(Resp.status_code, 400)
        self.Repo.Update.assert_not_called()

    def test_tiers_lists_ladder_tiers_and_library_defaults(self):
        Body = self.Client.get('/api/Policy/Tiers').get_json()
        self.assertTrue(Body['Success'])
        self.assertEqual(Body['Data']['Tiers'][0]['QualityTier'], 6)
        self.assertEqual(Body['Data']['LibraryDefaults'], {'3': 6})


if __name__ == '__main__':
    unittest.main()

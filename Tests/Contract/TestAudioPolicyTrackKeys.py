# see audio-normalization.C45 -- the per-track contract is Label / TargetLufs / TargetLra / IsDefaultTrack; codec and bitrate live only on the global Audio Rules
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from Features.AudioNormalization.AudioPolicyTracks import TRACK_KEYS, AudioPolicyTracksError, ValidateEmitTracks

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


class TestAudioPolicyTrackKeys(unittest.TestCase):

    def test_contract_keys_are_exactly_the_four_read_keys(self):
        self.assertEqual(TRACK_KEYS, ('Label', 'TargetLufs', 'TargetLra', 'IsDefaultTrack'))

    def test_valid_original_only_and_two_track_lists_pass(self):
        ValidateEmitTracks([{'Label': 'Original', 'TargetLufs': -25, 'TargetLra': None, 'IsDefaultTrack': True}])
        ValidateEmitTracks([{'Label': 'Original', 'TargetLufs': -23, 'IsDefaultTrack': False}, {'Label': 'Dialog Boost', 'TargetLufs': -23, 'TargetLra': 11, 'IsDefaultTrack': True}])

    def test_codec_or_bitrate_on_a_track_is_refused(self):
        for Bad in ({'Codec': 'aac'}, {'Bitrate': 128}, {'SampleRateHz': 48000}, {'LanguageFilter': 'keep-all'}):
            Track = dict({'Label': 'Original', 'TargetLufs': -25, 'IsDefaultTrack': True}, **Bad)
            with self.assertRaises(AudioPolicyTracksError, msg=str(Bad)):
                ValidateEmitTracks([Track])

    def test_missing_or_duplicate_original_and_unknown_label_are_refused(self):
        with self.assertRaises(AudioPolicyTracksError):
            ValidateEmitTracks([{'Label': 'Dialog Boost', 'TargetLufs': -14}])
        with self.assertRaises(AudioPolicyTracksError):
            ValidateEmitTracks([{'Label': 'Original', 'TargetLufs': -23}, {'Label': 'Original', 'TargetLufs': -25}])
        with self.assertRaises(AudioPolicyTracksError):
            ValidateEmitTracks([{'Label': 'Commentary', 'TargetLufs': -23}])
        with self.assertRaises(AudioPolicyTracksError):
            ValidateEmitTracks([])

    def test_no_production_code_reads_a_track_codec_or_bitrate(self):
        Pattern = re.compile(r"""(?:T|Track|Original|Boost)(?:\.get\(|\[)\s*['"](Codec|Bitrate)['"]""")
        Hits = []
        for Py in (REPO_ROOT / 'Features' / 'AudioNormalization').rglob('*.py'):
            for No, Line in enumerate(Py.read_text(encoding='utf-8', errors='replace').splitlines(), start=1):
                if Pattern.search(Line):
                    Hits.append(f"{Py.relative_to(REPO_ROOT)}:{No}: {Line.strip()[:120]}")
        self.assertEqual([], Hits, "A track Codec/Bitrate reader exists; the contract says the global Audio Rules own codec and bitrate:\n" + '\n'.join(Hits))


if __name__ == '__main__':
    unittest.main()

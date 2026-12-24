# see audio-normalization.C47 -- turn_down_only never raises a file, cuts loud ones with one fixed gain, and passes quiet ones as they are
import unittest
from types import SimpleNamespace

from Features.AudioNormalization.AudioFilterEmitter import _BuildTrack0Chain, _BuildTurnDownChain
from Features.AudioNormalization.AudioPolicyTracks import AudioPolicyTracksError, LoudnessMode
from Features.AudioNormalization.AudioVertical import AudioVertical
from Features.AudioNormalization.Services.AudioStateService import AudioStateService


def _Mf(Lufs):
    return SimpleNamespace(SourceIntegratedLufs=Lufs, SourceLoudnessRangeLU=18.0, SourceTruePeakDbtp=-1.0, SourceIntegratedThresholdLufs=-40.0)


class TestTurnDownChain(unittest.TestCase):

    def test_loud_file_gets_one_fixed_cut_to_the_target(self):
        self.assertTrue(_BuildTurnDownChain(_Mf(-18.0), -25, -2.0, 3.0).startswith('volume=-7.00dB,alimiter='))

    def test_quiet_file_is_never_raised(self):
        self.assertTrue(_BuildTurnDownChain(_Mf(-29.0), -25, -2.0, 3.0).startswith('volume=0.00dB,alimiter='))

    def test_no_loudnorm_so_no_level_riding(self):
        self.assertNotIn('loudnorm', _BuildTurnDownChain(_Mf(-18.0), -25, -2.0, 3.0))

    def test_normalize_chain_is_unchanged(self):
        self.assertTrue(_BuildTrack0Chain(_Mf(-18.0), -23, -2.0, 3.0).startswith('loudnorm=I=-23.00'))


class TestTurnDownCompliance(unittest.TestCase):

    def setUp(self):
        self.Vertical = AudioVertical.__new__(AudioVertical)

    def test_quiet_file_passes_as_it_is(self):
        self.assertEqual(self.Vertical._EvaluateLoudness(_Mf(-29.0), -25.0, 1.0, 'turn_down_only'), (True, None))

    def test_file_within_tolerance_above_target_passes(self):
        self.assertEqual(self.Vertical._EvaluateLoudness(_Mf(-24.2), -25.0, 1.0, 'turn_down_only'), (True, None))

    def test_loud_file_needs_an_audio_job(self):
        Compliant, Reason = self.Vertical._EvaluateLoudness(_Mf(-23.3), -25.0, 1.0, 'turn_down_only')
        self.assertFalse(Compliant)
        self.assertEqual(Reason, 'loudness:-23.3>-25.0+1.0')

    def test_normalize_still_flags_a_quiet_file(self):
        Compliant, _ = self.Vertical._EvaluateLoudness(_Mf(-29.0), -25.0, 1.0, 'normalize')
        self.assertFalse(Compliant)


class TestLoudnessModeContract(unittest.TestCase):

    def test_missing_or_unknown_mode_is_refused(self):
        with self.assertRaises(AudioPolicyTracksError):
            LoudnessMode({'Scope': 'library', 'ScopeKey': '3'})
        with self.assertRaises(AudioPolicyTracksError):
            LoudnessMode({'Scope': 'library', 'ScopeKey': '3', 'LoudnessMode': 'louder'})

    def test_turn_down_command_counts_as_normalized_linear_audio(self):
        Command = '-filter:a:0 "volume=-7.00dB,alimiter=level_in=1:level_out=1:limit=0.5623:attack=1:release=50:level=false"'
        self.assertTrue(AudioStateService.DetectNormalizationInCommand(Command))
        self.assertEqual(AudioStateService.DetectNormalizationMode(Command), 'linear')


if __name__ == '__main__':
    unittest.main()

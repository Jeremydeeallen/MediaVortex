# see audio-normalization.C44 -- a library policy with only an Original track: one normalized default track, no Demucs, compliance by measured loudness
import json
import sys
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from Features.AudioNormalization.AudioFilterEmitter import AudioFilterEmitter
from Features.AudioNormalization.AudioPolicyAdmissionGate import ADMITTED, AdmissionDecision
from Features.AudioNormalization.AudioPolicyTracks import AudioPolicyTracksError, EmitsDialogBoost, OriginalTargetLufs
from Features.AudioNormalization.AudioVertical import AudioVertical
from Features.AudioNormalization.Services.PreEncodeAudioPipeline import PreEncodeAudioPipeline

_ORIGINAL_ONLY = {'Scope': 'library', 'ScopeKey': '3', 'LoudnessTolerance': 3.0, 'LoudnessMode': 'normalize', 'LanguageDefault': 'eng', 'EnableSpeechLanguageDetection': False,
                  'EmitTracks': [{'Label': 'Original', 'TargetLufs': -25, 'IsDefaultTrack': True}]}
_WITH_BOOST = {'Scope': 'global', 'ScopeKey': None, 'LoudnessTolerance': 3.0, 'LoudnessMode': 'normalize', 'LanguageDefault': 'eng', 'EnableSpeechLanguageDetection': False,
               'EmitTracks': [{'Label': 'Original', 'TargetLufs': -23}, {'Label': 'Dialog Boost', 'TargetLufs': -23}]}


@dataclass
class _Mf:
    Id: int = 1
    AudioCodec: Optional[str] = 'aac'
    Resolution: Optional[str] = '3840x2160'
    ContainerFormat: Optional[str] = 'mp4'
    SourceIntegratedLufs: Optional[float] = None
    SourceLoudnessRangeLU: Optional[float] = 12.0
    SourceTruePeakDbtp: Optional[float] = -6.0
    SourceIntegratedThresholdLufs: Optional[float] = -36.0
    HasDialogBoostTrack: Optional[bool] = False
    AudioChannels: Optional[int] = 2


class _Gate:
    def __init__(self, Policy):
        self.Policy = Policy

    def AdmitOrDefer(self, _Mf, IntendedProcessingMode=None):
        return AdmissionDecision(Outcome=ADMITTED, DeferReason=None, PolicyJson=json.dumps(self.Policy))


def _Rules():
    return {'TargetIntegratedLufs': -23.0, 'TargetTruePeakDbtp': -2.0, 'SampleLimitHeadroomDb': 3.0, 'AcceptableAudioCodecsCsv': 'aac,opus',
            'Track0BitratePerChannelKbps': 48, 'Track0MinPerChannelKbps': 48, 'Track0Codec': 'opus', 'Track1Codec': 'opus',
            'Track1StereoBitrateKbps': 64, 'Track1VocalsRmsFallbackDbfs': -50.0, 'DialogBoostTargetLufs': -14.0, 'DialogBoostTargetLra': 9.0}


class TestPolicyTracks(unittest.TestCase):

    def test_track_list_decides_boost_and_target(self):
        self.assertFalse(EmitsDialogBoost(_ORIGINAL_ONLY))
        self.assertTrue(EmitsDialogBoost(_WITH_BOOST))
        self.assertEqual(OriginalTargetLufs(_ORIGINAL_ONLY), -25.0)

    def test_policy_without_tracks_fails_loud(self):
        with self.assertRaises(AudioPolicyTracksError):
            EmitsDialogBoost({'Scope': 'library', 'ScopeKey': '3', 'EmitTracks': []})
        with self.assertRaises(AudioPolicyTracksError):
            OriginalTargetLufs({'Scope': 'library', 'ScopeKey': '3', 'EmitTracks': [{'Label': 'Dialog Boost', 'TargetLufs': -14}]})


class TestOriginalOnlyEmit(unittest.TestCase):

    def test_one_default_original_track_at_the_library_target_even_with_a_premix(self):
        Emitter = AudioFilterEmitter(RulesRepo=MagicMock())
        Blocks = Emitter.EmitTracks(_Mf(SourceIntegratedLufs=-26.0), _ORIGINAL_ONLY, AudioStreams=[{'index': 0, 'channels': 2, 'tags': {'language': 'eng'}, 'disposition': {'default': 1}}],
                                    Rules=_Rules(), DemucsPremixPath='/tmp/premix.wav', VocalsRmsDbfs=-20.0,
                                    PremixMeasuredI=-20.0, PremixMeasuredLra=10.0, PremixMeasuredTp=-3.0, PremixMeasuredThresh=-30.0)
        self.assertEqual([B.Label for B in Blocks], ['Original'])
        Argv = ' '.join(str(A) for B in Blocks for A in (B.FilterArgs + B.DispositionArgs))
        self.assertIn('I=-25.00', Argv)
        self.assertIn('-disposition:a:0 1', Argv)


class TestOriginalOnlyPreEncode(unittest.TestCase):

    def test_no_premix_means_no_demucs(self):
        Demucs = MagicMock()
        Demucs.MeasureSourceLoudnorm.return_value = (-26.9, 17.4, 0.9, -39.2)
        Rules = MagicMock()
        Rules.GetRules.return_value = {'TargetIntegratedLufs': -23.0, 'TargetTruePeakDbtp': -2.0, 'SampleLimitHeadroomDb': 3.0}
        Result = PreEncodeAudioPipeline(FfmpegPath='ffmpeg', PythonExe='python', DemucsService=Demucs, RulesRepo=Rules).Run('/src/a.mp4', JobId=7, NeedsPremix=False)
        Demucs.IsolateVocals.assert_not_called()
        Demucs.MixBoostedPremix.assert_not_called()
        Demucs.MeasurePremixLoudnorm.assert_not_called()
        self.assertIsNone(Result['DemucsPremixPath'])
        self.assertIsNone(Result['ScratchDir'])
        self.assertEqual(Result['SourceMeasuredI'], -26.9)


class TestOriginalOnlyCompliance(unittest.TestCase):

    def _Evaluate(self, Policy, Mf):
        Db = MagicMock()
        Db.ExecuteQuery.return_value = [{'TargetIntegratedLufs': -23.0, 'TargetTruePeakDbtp': -2.0, 'AcceptableAudioCodecsCsv': 'aac,opus'}]
        return AudioVertical(Gate=_Gate(Policy), Db=Db, RepoMgr=MagicMock()).Evaluate(Mf)

    def test_within_tolerance_is_compliant_without_a_boost_track(self):
        self.assertEqual(self._Evaluate(_ORIGINAL_ONLY, _Mf(SourceIntegratedLufs=-23.5)), (True, None))

    def test_off_target_names_the_measurement(self):
        Compliant, Reason = self._Evaluate(_ORIGINAL_ONLY, _Mf(SourceIntegratedLufs=-18.0))
        self.assertFalse(Compliant)
        self.assertEqual(Reason, 'loudness:-18.0!=-25.0+-3.0')

    def test_unmeasured_is_undecided(self):
        self.assertEqual(self._Evaluate(_ORIGINAL_ONLY, _Mf(SourceIntegratedLufs=None)), (None, 'missing_input:SourceIntegratedLufs'))

    def test_boost_policy_still_requires_the_boost_track(self):
        self.assertEqual(self._Evaluate(_WITH_BOOST, _Mf(SourceIntegratedLufs=-23.0)), (False, 'no_dialog_boost'))


if __name__ == '__main__':
    unittest.main()

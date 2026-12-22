# see policy.C6 -- an EncoderSettings row is the only source of av1 command knobs
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from Features.Policy.EncoderSettingsRepository import EncoderSettings


def _Row(**Over):
    Base = dict(Id=1, Encoder='av1_qsv', QualityTier=6, Preset='1', Tune=None, Multipass=None, RateControl='icq',
                MaxRateMultiplier=None, BufSizeMultiplier=None, SpatialAq=None, TemporalAq=None, PixelFormat='p010le',
                Gop=None, RcLookahead=None, BFrames=None, BRefMode=None, QsvExtBrc=None, QsvAdaptiveI=None, QsvAdaptiveB=None,
                QsvLookAheadDepth=None, QsvBStrategy=None, QsvTileCols=None, QsvTileRows=None, Crf=30, FilmGrain=None)
    Base.update(Over)
    return EncoderSettings(**Base)


def test_qsv_icq_row_maps_to_quality_and_intel_flags():
    O = _Row().ToProfileOverrides()
    assert O['Codec'] == 'av1_qsv' and O['UseIntelHardware'] == 1 and O['UseNvidiaHardware'] == 0
    assert O['RateControlMode'] == 'icq' and O['Quality'] == 30 and O['PixelFormat'] == 'p010le'
    assert O['QsvLookaheadDepth'] is None and O['QsvExtBrc'] is None and O['Preset'] == 1


def test_nvenc_cq_row_maps_preset_lookahead_and_nvidia_flag():
    O = _Row(Encoder='av1_nvenc', Preset='4', Tune='hq', RateControl='cq', SpatialAq=1, TemporalAq=1, RcLookahead=16, Crf=45).ToProfileOverrides()
    assert O['Codec'] == 'av1_nvenc' and O['UseNvidiaHardware'] == 1 and O['UseIntelHardware'] == 0
    assert O['Preset'] == 4 and O['Tune'] == 'hq' and O['Multipass'] is None
    assert O['RateControlMode'] == 'cq' and O['Quality'] == 45 and O['RcLookahead'] == 16


def test_vbr_row_carries_multiplier_and_qsv_lookahead_key_spelling():
    O = _Row(Encoder='av1_qsv', Preset='1', RateControl='vbr', MaxRateMultiplier=2.0, QsvExtBrc=1, QsvLookAheadDepth=8, Crf=None).ToProfileOverrides()
    assert O['RateControlMode'] == 'vbr' and O['MaxBitrateMultiplier'] == 2.0 and O['Quality'] is None
    assert O['QsvExtBrc'] == 1 and O['QsvLookaheadDepth'] == 8


def test_svt_row_maps_crf_and_film_grain_without_hardware_flags():
    O = _Row(Encoder='libsvtav1', Preset='6', RateControl='crf', PixelFormat=None, Crf=30, FilmGrain=10).ToProfileOverrides()
    assert O['Codec'] == 'libsvtav1' and O['UseNvidiaHardware'] == 0 and O['UseIntelHardware'] == 0
    assert O['Quality'] == 30 and O['FilmGrain'] == 10

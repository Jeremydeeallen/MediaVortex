import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from Features.AudioNormalization.AudioStrategyResult import AudioPolicyUnresolvedError
from Features.TranscodeJob.Emit.CommandComposer import CommandComposer
from Features.TranscodeJob.Emit.CommandSpec import CommandSpec
from Features.TranscodeJob.Emit.Plan import Plan, PlanFactory
from Features.TranscodeJob.Emit.Slots.AudioSlot import AudioEmission, AudioSlot
from Features.TranscodeJob.Emit.Slots.ContainerSlot import ContainerSlot
from Features.TranscodeJob.Emit.Slots.SubtitleSlot import SubtitleSlot
from Features.TranscodeJob.Emit.Slots.VideoSlot import VideoSlot


# directive: plan-factory-driven-by-compliance-flags | # see transcode.D2 -- default is fully non-compliant (Reencode+Reencode+Mp4) to preserve legacy test intent
def _MediaFile(**Overrides):
    Mf = MagicMock()
    Mf.Id = 1
    Mf.FileName = 'Test.mkv'
    Mf.Codec = Overrides.get('Codec', 'h264')
    Mf.AudioCodec = 'aac'
    Mf.AudioChannels = 2
    Mf.Resolution = '1920x1080'
    Mf.SubtitleFormats = Overrides.get('SubtitleFormats', 'subrip')
    Mf.IsInterlaced = None
    Mf.VideoCompliant = Overrides.get('VideoCompliant', False)
    Mf.AudioCompliant = Overrides.get('AudioCompliant', False)
    Mf.ContainerCompliant = Overrides.get('ContainerCompliant', False)
    return Mf


# directive: transcode-flow-canonical | # see transcode.ST5
def _Job(ProcessingMode='Transcode'):
    J = MagicMock()
    J.Id = 42
    J.ProcessingMode = ProcessingMode
    J.FilePath = 'T:/Test.mkv'
    return J


# directive: transcode-flow-canonical | # see transcode.ST5
def _Context(**Overrides):
    Ctx = {
        'FFmpegPath': 'C:/ffmpeg.exe',
        'FfmpegLogLevel': 'warning',
        'InputPath': 'T:/Test.mkv',
        'ProfileSettings': {
            'ContainerType': 'mp4',
            'Codec': 'av1_nvenc',
            'UseNvidiaHardware': 1,
            'RateControlMode': 'vbr',
            'TargetKbps': 2400,
            'MaxBitrateMultiplier': 1.5,
            'Preset': 7,
        },
        'CodecParameters': [],
        'MaxCpuThreads': 4,
        'SourceResolution': '1920x1080',
    }
    Ctx.update(Overrides)
    return Ctx


# directive: label-decides-command | # see transcode.ST6
class TestPlanFactory(unittest.TestCase):

    # directive: label-decides-command | # see transcode.ST6
    def test_label_decides_every_op(self):
        Expected = {'Transcode': ('Reencode', 'Copy'), 'Remux': ('Copy', 'Copy'), 'AudioFix': ('Copy', 'Reencode')}
        for Mode, (VideoOp, AudioOp) in Expected.items():
            self.assertEqual(
                PlanFactory().FromProcessingMode(Mode),
                Plan(VideoOp=VideoOp, AudioOp=AudioOp, SubtitleOp='Preserve', ContainerOp='Mp4'),
            )

    # directive: label-decides-command | # see transcode.ST6
    def test_unknown_label_raises(self):
        for Mode in (None, 'Weird'):
            with self.assertRaises(ValueError):
                PlanFactory().FromProcessingMode(Mode)


# directive: transcode-flow-canonical | # see transcode.ST5
class TestVideoSlot(unittest.TestCase):

    def test_copy_emits_map_and_stream_copy(self):
        Argv = VideoSlot().Emit('Copy', _MediaFile(), {}, [], None, None)
        self.assertEqual(Argv[:4], ['-map', '0:v:0', '-c:v', 'copy'])

    def test_copy_tags_hvc1_on_hevc_source(self):
        Argv = VideoSlot().Emit('Copy', _MediaFile(Codec='hevc'), {}, [], None, None)
        self.assertIn('-tag:v', Argv)
        self.assertIn('hvc1', Argv)

    def test_copy_omits_hvc1_tag_on_non_hevc(self):
        Argv = VideoSlot().Emit('Copy', _MediaFile(Codec='h264'), {}, [], None, None)
        self.assertNotIn('-tag:v', Argv)

    def test_reencode_nvenc_vbr_emits_target_kbps(self):
        Argv = VideoSlot().Emit(
            'Reencode', _MediaFile(),
            {'Codec': 'av1_nvenc', 'UseNvidiaHardware': 1, 'RateControlMode': 'vbr',
             'TargetKbps': 2400, 'MaxBitrateMultiplier': 1.5, 'Preset': 7},
            [], None, 4,
        )
        self.assertIn('-c:v', Argv)
        self.assertIn('av1_nvenc', Argv)
        self.assertIn('-b:v', Argv)
        self.assertIn('2400k', Argv)
        self.assertIn('-threads', Argv)

    def test_reencode_nvenc_vbr_raises_without_target_kbps(self):
        with self.assertRaises(ValueError):
            VideoSlot().Emit(
                'Reencode', _MediaFile(),
                {'Codec': 'av1_nvenc', 'UseNvidiaHardware': 1, 'RateControlMode': 'vbr',
                 'MaxBitrateMultiplier': 1.5},
                [], None, None,
            )

    # directive: label-decides-command | # see transcode.ST6
    def test_reencode_qsv_as_resolved_for_a_qsv_worker_emits_the_tier_bitrate(self):
        from Features.Policy.EncoderSettingsRepository import EncoderSettings
        QsvTier2 = EncoderSettings(Id=10, Encoder='av1_qsv', QualityTier=2, Preset='1', Tune=None, Multipass=None, RateControl='vbr',
                                   MaxRateMultiplier=2.0, BufSizeMultiplier=2.0, SpatialAq=None, TemporalAq=None, PixelFormat='p010le',
                                   Gop=None, RcLookahead=None, BFrames=None, BRefMode=None, QsvExtBrc=1, QsvAdaptiveI=None, QsvAdaptiveB=None,
                                   QsvLookAheadDepth=8, QsvBStrategy=None, QsvTileCols=None, QsvTileRows=None, Crf=None, FilmGrain=None)
        Settings = dict(QsvTier2.ToProfileOverrides(), TargetKbps=1000)
        Argv = VideoSlot().Emit('Reencode', _MediaFile(), Settings, [], None, None)
        self.assertIn('av1_qsv', Argv)
        self.assertEqual(Argv[Argv.index('-b:v') + 1], '1000k')
        self.assertEqual(Argv[Argv.index('-maxrate:v') + 1], '2000k')
        self.assertNotIn('-global_quality:v', Argv)

    # directive: label-decides-command | # see transcode.ST6
    def test_reencode_qsv_icq_emits_global_quality(self):
        Argv = VideoSlot().Emit(
            'Reencode', _MediaFile(),
            {'Codec': 'av1_qsv', 'UseNvidiaHardware': 0, 'RateControlMode': 'icq', 'Quality': 30},
            [], None, None,
        )
        self.assertIn('av1_qsv', Argv)
        self.assertEqual(Argv[Argv.index('-global_quality:v') + 1], '30')
        self.assertNotIn('-rc', Argv)
        self.assertNotIn('-b:v', Argv)

    def test_reencode_qsv_icq_raises_without_quality(self):
        with self.assertRaises(ValueError):
            VideoSlot().Emit(
                'Reencode', _MediaFile(),
                {'Codec': 'av1_qsv', 'UseNvidiaHardware': 0, 'RateControlMode': 'icq'},
                [], None, None,
            )

    # see encode-emit.C4 -- D-D: a 10-bit row under qsv hwaccel reaches the encoder through scale_qsv format=p010
    def test_reencode_qsv_icq_under_hwaccel_emits_p010_scale_and_no_pix_fmt(self):
        from Features.TranscodeJob.Emit.VideoFilterBuilder import VideoFilterBuilder
        Settings = {'Codec': 'av1_qsv', 'UseIntelHardware': 1, 'Preset': 1, 'RateControlMode': 'icq', 'Quality': 30, 'PixelFormat': 'p010le'}
        Argv = VideoSlot(VideoFilterBuilder=VideoFilterBuilder()).Emit('Reencode', _MediaFile(), Settings, [], None, None, HwAccelActive=True)
        self.assertEqual(Argv[Argv.index('-vf') + 1], '"scale_qsv=format=p010"')
        self.assertNotIn('-pix_fmt', Argv)
        self.assertNotIn('-maxrate:v', Argv)

    def test_reencode_qsv_icq_under_hwaccel_appends_p010_to_existing_scale_qsv(self):
        from Features.TranscodeJob.Emit.VideoFilterBuilder import VideoFilterBuilder
        Settings = {'Codec': 'av1_qsv', 'UseIntelHardware': 1, 'Preset': 1, 'RateControlMode': 'icq', 'Quality': 30, 'PixelFormat': 'p010le'}
        Argv = VideoSlot(VideoFilterBuilder=VideoFilterBuilder()).Emit('Reencode', _MediaFile(), Settings, [], 'scale_qsv=w=1280:h=-1', None, HwAccelActive=True)
        self.assertEqual(Argv[Argv.index('-vf') + 1], '"scale_qsv=w=1280:h=-1:format=p010"')

    # see encode-emit.C4 -- D-D: NVENC cq row under cuda hwaccel: -rc vbr -b:v 0 -cq Q -highbitdepth 1, no multipass, no pix_fmt
    def test_reencode_nvenc_cq_under_hwaccel_emits_cq_highbitdepth_lookahead(self):
        Settings = {'Codec': 'av1_nvenc', 'UseNvidiaHardware': 1, 'Preset': 4, 'Tune': 'hq', 'Multipass': None, 'RateControlMode': 'cq',
                    'Quality': 45, 'SpatialAq': 1, 'TemporalAq': 1, 'RcLookahead': 16, 'PixelFormat': 'p010le'}
        Argv = VideoSlot().Emit('Reencode', _MediaFile(), Settings, [], None, None, HwAccelActive=True)
        self.assertEqual(Argv[Argv.index('-preset') + 1], 'p4')
        self.assertEqual(Argv[Argv.index('-rc') + 1], 'vbr')
        self.assertEqual(Argv[Argv.index('-b:v') + 1], '0')
        self.assertEqual(Argv[Argv.index('-cq') + 1], '45')
        self.assertEqual(Argv[Argv.index('-highbitdepth') + 1], '1')
        self.assertEqual(Argv[Argv.index('-rc-lookahead') + 1], '16')
        self.assertNotIn('-multipass', Argv)
        self.assertNotIn('-pix_fmt', Argv)

    def test_reencode_nvenc_cq_raises_without_quality(self):
        with self.assertRaises(ValueError):
            VideoSlot().Emit('Reencode', _MediaFile(), {'Codec': 'av1_nvenc', 'UseNvidiaHardware': 1, 'RateControlMode': 'cq'}, [], None, None)

    def test_reencode_eight_bit_row_under_hwaccel_emits_no_depth_args(self):
        Settings = {'Codec': 'av1_nvenc', 'UseNvidiaHardware': 1, 'Preset': 7, 'RateControlMode': 'vbr', 'TargetKbps': 5500, 'MaxBitrateMultiplier': 2.0, 'PixelFormat': 'nv12'}
        Argv = VideoSlot().Emit('Reencode', _MediaFile(), Settings, [], None, None, HwAccelActive=True)
        self.assertNotIn('-highbitdepth', Argv)
        self.assertNotIn('-pix_fmt', Argv)

    def test_reencode_ten_bit_row_without_hwaccel_keeps_pix_fmt_only(self):
        Settings = {'Codec': 'av1_nvenc', 'UseNvidiaHardware': 1, 'Preset': 7, 'RateControlMode': 'vbr', 'TargetKbps': 5500, 'MaxBitrateMultiplier': 2.0, 'PixelFormat': 'p010le'}
        Argv = VideoSlot().Emit('Reencode', _MediaFile(), Settings, [], None, None, HwAccelActive=False)
        self.assertEqual(Argv[Argv.index('-pix_fmt') + 1], 'p010le')
        self.assertNotIn('-highbitdepth', Argv)

    def test_unknown_op_raises(self):
        with self.assertRaises(ValueError):
            VideoSlot().Emit('Weird', _MediaFile(), {}, [], None, None)


# directive: transcode-flow-canonical | # see transcode.ST5
class TestAudioSlot(unittest.TestCase):

    def test_reencode_raises_on_missing_policy(self):
        Resolver = MagicMock()
        Resolver.GetEffectivePolicy = lambda Mf: None
        Slot = AudioSlot(Resolver=Resolver, Emitter=MagicMock(), StreamProbe=MagicMock())
        with self.assertRaises(AudioPolicyUnresolvedError):
            Slot.Emit('Reencode', _MediaFile(), {'InputPath': 'x'})

    def test_reencode_raises_on_empty_blocks(self):
        Resolver = MagicMock()
        Resolver.GetEffectivePolicy = lambda Mf: MagicMock()
        Emitter = MagicMock()
        Emitter.EmitTracks.return_value = []
        Probe = MagicMock()
        Probe.Probe = lambda P: []
        Slot = AudioSlot(Resolver=Resolver, Emitter=Emitter, StreamProbe=Probe)
        with self.assertRaises(AudioPolicyUnresolvedError):
            Slot.Emit('Reencode', _MediaFile(), {'InputPath': 'x'})

    def test_reencode_folds_blocks_into_input_and_stream_args(self):
        Block = MagicMock()
        Block.InputArgs = ['-i', 'C:/premix.wav']
        Block.MapArgs = ['-map', '1:a:0']
        Block.CodecArgs = ['-c:a:0', 'libopus', '-b:a:0', '128k']
        Block.FilterArgs = []
        Block.MetadataArgs = ['-metadata:s:a:0', 'title=Original']
        Block.DispositionArgs = ['-disposition:a:0', 'default']
        Resolver = MagicMock()
        Resolver.GetEffectivePolicy = lambda Mf: MagicMock()
        Emitter = MagicMock()
        Emitter.EmitTracks.return_value = [Block]
        Probe = MagicMock()
        Probe.Probe = lambda P: []
        Slot = AudioSlot(Resolver=Resolver, Emitter=Emitter, StreamProbe=Probe)
        Emission = Slot.Emit('Reencode', _MediaFile(), {'InputPath': 'x'})
        self.assertIn('-i', Emission.InputArgs)
        self.assertEqual(Emission.InputArgs[0], '-i')
        self.assertTrue(Emission.InputArgs[1].startswith('"'))
        self.assertIn('-map', Emission.StreamArgs)
        self.assertIn('libopus', Emission.StreamArgs)

    def test_copy_emits_stream_copy_no_inputs(self):
        Emission = AudioSlot().Emit('Copy', _MediaFile(), {})
        self.assertEqual(Emission.InputArgs, [])
        self.assertIn('-c:a', Emission.StreamArgs)
        self.assertIn('copy', Emission.StreamArgs)

    def test_unknown_op_raises(self):
        with self.assertRaises(ValueError):
            AudioSlot().Emit('Weird', _MediaFile(), {})


# directive: transcode-flow-canonical | # see transcode.ST5
class TestContainerSlot(unittest.TestCase):

    def test_mp4_emits_f_mp4_and_faststart(self):
        Argv = ContainerSlot().Emit('Mp4')
        self.assertEqual(Argv, ['-f', 'mp4', '-movflags', '+faststart+use_metadata_tags'])

    # directive: plan-factory-driven-by-compliance-flags | # see transcode.D2 -- 'Preserve' emits same args as 'Mp4' (D5: output is mp4 always)
    def test_preserve_emits_same_as_mp4(self):
        self.assertEqual(ContainerSlot().Emit('Preserve'), ContainerSlot().Emit('Mp4'))

    def test_unknown_op_raises(self):
        with self.assertRaises(ValueError):
            ContainerSlot().Emit('Mkv')


# directive: transcode-flow-canonical | # see transcode.ST5
def _MakeComposer(AudioSlotOverride=None):
    Video = VideoSlot()
    Audio = AudioSlotOverride or _StubAudioSlot()
    Subtitle = SubtitleSlot()
    Container = ContainerSlot()
    Resolution = MagicMock()
    Resolution.CalculateTargetResolution = lambda Ps, Src: '1280x720'
    Resolution.CalculateScaleFilter = lambda Src, Tgt, Mf, Ps: None
    Filename = MagicMock()
    Filename.NormalizeFfmpegPath = lambda P: (P or '').strip().strip('"')
    Filename.GenerateOutputFileName = lambda Fn, Sr, Tr, Ct, Crf: 'Test-mv.mp4.ip'
    Filename.CollapseMvSuffix = lambda B: B
    Probe = MagicMock()
    Probe.RunAnalysis = lambda P: None
    return CommandComposer(
        VideoSlotInstance=Video,
        AudioSlotInstance=Audio,
        SubtitleSlotInstance=Subtitle,
        ContainerSlotInstance=Container,
        ResolutionCalculatorInstance=Resolution,
        OutputFilenameBuilderInstance=Filename,
        MediaProbeAdapterInstance=Probe,
        PlanFactoryInstance=PlanFactory(),
    )


# directive: transcode-flow-canonical | # see transcode.ST5
def _StubAudioSlot():
    Slot = MagicMock(spec=AudioSlot)
    Slot.Emit = lambda Op, Mf, Ctx: AudioEmission(
        InputArgs=[],
        StreamArgs=['-map', '0:a:0', '-c:a:0', 'libopus', '-b:a:0', '96k'],
    )
    return Slot


# directive: transcode-flow-canonical | # see transcode.ST5
class TestCommandComposer(unittest.TestCase):

    # directive: label-decides-command | # see transcode.ST6
    def test_transcode_label_produces_reencode_argv(self):
        Composer = _MakeComposer()
        Spec = Composer.Build(_MediaFile(), _Job('Transcode'), _Context())
        self.assertIsInstance(Spec, CommandSpec)
        self.assertIn('av1_nvenc', Spec.Command)
        self.assertIn('-b:v', Spec.Command)
        self.assertIn('2400k', Spec.Command)

    # directive: label-decides-command | # see transcode.ST6
    def test_copy_video_labels_produce_stream_copy_argv(self):
        Composer = _MakeComposer()
        for Mode in ('Remux', 'AudioFix'):
            Spec = Composer.Build(_MediaFile(), _Job(Mode), _Context())
            self.assertIn('-c:v copy', Spec.Command, Mode)

    # directive: label-decides-command | # see transcode.ST6
    def test_compliance_flags_do_not_change_the_command_shape(self):
        Composer = _MakeComposer()
        Flagged = Composer.Build(_MediaFile(VideoCompliant=True, AudioCompliant=True, ContainerCompliant=True), _Job('Transcode'), _Context())
        self.assertIn('av1_nvenc', Flagged.Command)
        self.assertNotIn('-c:v copy', Flagged.Command)

    # directive: label-decides-command | # see transcode.ST6
    def test_container_slot_always_emits_faststart(self):
        Composer = _MakeComposer()
        for Mode in ('Transcode', 'Remux', 'AudioFix'):
            Spec = Composer.Build(_MediaFile(), _Job(Mode), _Context())
            self.assertIn('-f mp4', Spec.Command)
            self.assertIn('-movflags +faststart', Spec.Command)

    # directive: label-decides-command | # see transcode.ST6
    def test_subtitle_slot_always_fires_mov_text_on_mp4(self):
        Composer = _MakeComposer()
        for Mode in ('Transcode', 'Remux', 'AudioFix'):
            Spec = Composer.Build(_MediaFile(SubtitleFormats='subrip'), _Job(Mode), _Context())
            self.assertIn('-map 0:s?', Spec.Command, f"SubtitleSlot missing on {Mode}")
            self.assertIn('-c:s mov_text', Spec.Command, f"mov_text codec missing on {Mode}")

    def test_subtitle_slot_drops_pgs_with_warn_on_mp4(self):
        Composer = _MakeComposer()
        Spec = Composer.Build(_MediaFile(SubtitleFormats='hdmv_pgs_subtitle'), _Job('Transcode'), _Context())
        self.assertNotIn('-c:s mov_text', Spec.Command)
        self.assertNotIn('-c:s copy', Spec.Command)

    def test_missing_ffmpeg_path_returns_none(self):
        Composer = _MakeComposer()
        Spec = Composer.Build(_MediaFile(), _Job('Transcode'), _Context(FFmpegPath=None))
        self.assertIsNone(Spec)

    def test_start_time_prepends_ss(self):
        Composer = _MakeComposer()
        Ctx = _Context(StartTime='00:00:30')
        Spec = Composer.Build(_MediaFile(), _Job('Transcode'), Ctx)
        self.assertIn('-ss 00:00:30', Spec.Command)

    # directive: label-decides-command | # see transcode.ST6
    def test_output_path_is_inprogress_side_by_side_for_streamcopy(self):
        Composer = _MakeComposer()
        Spec = Composer.Build(_MediaFile(), _Job('Remux'), _Context())
        self.assertTrue(Spec.OutputPath.endswith('-mv.mp4.ip'))

    # directive: label-decides-command | # see transcode.ST6
    def test_transcode_label_copies_audio_with_no_demucs_input(self):
        Rules = MagicMock()
        Rules.GetRules.return_value = {'AcceptableAudioCodecsCsv': 'aac,ac3,eac3,mp3,opus'}
        Composer = _MakeComposer(AudioSlotOverride=AudioSlot(RulesRepository=Rules))
        Spec = Composer.Build(_MediaFile(), _Job('Transcode'), _Context())
        self.assertIn('-c:a copy', Spec.Command)
        self.assertEqual(Spec.Command.count(' -i '), 1)


if __name__ == '__main__':
    unittest.main()

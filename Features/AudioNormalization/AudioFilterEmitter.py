# directive: audio-dialog-boost-real | # see audio-normalization.ST3
from typing import List, Optional

from Core.Logging.LoggingService import LoggingService
from Features.AudioNormalization.AudioDispositionResolver import AudioDispositionResolver
from Features.AudioNormalization.AudioPolicyTracks import EmitsDialogBoost, LoudnessMode, OriginalTargetLufs
from Features.AudioNormalization.LanguageDetector import LanguageDetector
from Features.AudioNormalization.Repositories.AudioComplianceRulesRepository import AudioComplianceRulesRepository


# directive: audio-dialog-boost-real | # see audio-normalization.ST3
def _DbToLinear(Db):
    return 10.0 ** (float(Db) / 20.0)


# directive: transcode-flow-canonical | # see audio-normalization.ST3
_ALIMITER_LIMIT_MIN = 0.0625
_ALIMITER_LIMIT_MAX = 1.0


# directive: transcode-flow-canonical | # see audio-normalization.ST3
def _AlimiterArg(LimitLinear):
    Value = float(LimitLinear)
    if not (_ALIMITER_LIMIT_MIN <= Value <= _ALIMITER_LIMIT_MAX):
        raise ValueError(
            f"alimiter limit {Value:.6f} out of range [{_ALIMITER_LIMIT_MIN}, {_ALIMITER_LIMIT_MAX}]"
        )
    return f"alimiter=level_in=1:level_out=1:limit={Value:.4f}:attack=1:release=50:level=false"


# directive: audio-dialog-boost-real | # see audio-normalization.ST3
def _ResolveFfmpegCodec(CodecName):
    Normalized = str(CodecName or 'aac').strip().lower()
    return {'opus': 'libopus', 'aac': 'aac', 'libopus': 'libopus'}.get(Normalized, 'aac')


# directive: audio-dialog-boost-real | # see audio-normalization.ST3
MIN_TRANSPARENT_KBPS_PER_CH = 48


# directive: audio-dialog-boost-real | # see audio-normalization.ST3
class TrackBlock:

    # directive: audio-dialog-boost-real | # see audio-normalization.ST3
    def __init__(self, Label, Language, Strategy):
        self.Label = Label
        self.Language = Language
        self.Strategy = Strategy
        self.InputArgs = []
        self.MapArgs = []
        self.CodecArgs = []
        self.FilterArgs = []
        self.MetadataArgs = []
        self.DispositionArgs = []


# directive: audio-dialog-boost-real | # see audio-normalization.ST3
def _GetField(Obj, Name):
    if hasattr(Obj, Name):
        return getattr(Obj, Name)
    if hasattr(Obj, 'get'):
        Val = Obj.get(Name)
        if Val is not None:
            return Val
        return Obj.get(Name.lower())
    return None


# directive: transcode-flow-canonical | # see audio-normalization.ST3
def _BuildTrack0Chain(MediaFile, TargetLufs, TargetTruePeakDbtp, SampleLimitHeadroomDb):
    SrcI = float(_GetField(MediaFile, 'SourceIntegratedLufs'))
    SrcLra = float(_GetField(MediaFile, 'SourceLoudnessRangeLU'))
    SrcTp = float(_GetField(MediaFile, 'SourceTruePeakDbtp'))
    SrcThresh = float(_GetField(MediaFile, 'SourceIntegratedThresholdLufs'))
    EffectiveTargetTp = float(TargetTruePeakDbtp) - float(SampleLimitHeadroomDb)
    SampleLimit = _DbToLinear(EffectiveTargetTp)
    return (
        f"loudnorm=I={float(TargetLufs):.2f}"
        f":LRA={max(SrcLra, 1.0):.2f}"
        f":TP={EffectiveTargetTp:.2f}"
        f":measured_I={SrcI:.2f}"
        f":measured_LRA={SrcLra:.2f}"
        f":measured_TP={SrcTp:.2f}"
        f":measured_thresh={SrcThresh:.2f}"
        f":linear=true"
        f",{_AlimiterArg(SampleLimit)}"
    )


# see audio-normalization.C47 -- one fixed cut to the target, never a boost, no level riding; the same peak limiter as the normalize chain
def _BuildTurnDownChain(MediaFile, TargetLufs, TargetTruePeakDbtp, SampleLimitHeadroomDb):
    GainDb = min(0.0, float(TargetLufs) - float(_GetField(MediaFile, 'SourceIntegratedLufs')))
    SampleLimit = _DbToLinear(float(TargetTruePeakDbtp) - float(SampleLimitHeadroomDb))
    return f"volume={GainDb:.2f}dB,{_AlimiterArg(SampleLimit)}"


# directive: audio-dialog-boost-real | # see audio-normalization.ST3
def _BuildDialogBoostLoudnormFilter(TargetLufs, TargetLra, TargetTruePeakDbtp, MeasuredI=None, MeasuredLra=None, MeasuredTp=None, MeasuredThresh=None):
    Base = (
        f"loudnorm=I={float(TargetLufs):.2f}"
        f":LRA={float(TargetLra):.2f}"
        f":TP={float(TargetTruePeakDbtp):.2f}"
    )
    if MeasuredI is not None and MeasuredLra is not None and MeasuredTp is not None and MeasuredThresh is not None:
        Base += (
            f":measured_I={float(MeasuredI):.2f}"
            f":measured_LRA={float(MeasuredLra):.2f}"
            f":measured_TP={float(MeasuredTp):.2f}"
            f":measured_thresh={float(MeasuredThresh):.2f}"
            f":linear=true"
        )
    return Base


# directive: audio-dialog-boost-real | # see audio-normalization.ST3
class AudioFilterEmitter:

    # directive: audio-dialog-boost-real | # see audio-normalization.ST3
    def __init__(self, LanguageDetectorInstance=None, DispositionResolver=None, RulesRepo=None):
        self.LanguageDetector = LanguageDetectorInstance or LanguageDetector()
        self.DispositionResolver = DispositionResolver or AudioDispositionResolver()
        self._RulesRepo = RulesRepo or AudioComplianceRulesRepository()

    # directive: audio-dialog-boost-real | # see audio-normalization.ST3
    def EmitTracks(self, MediaFile, Policy, AudioStreams=None, LibraryDefault=None, DemucsPremixPath=None, VocalsRmsDbfs=None, Rules=None, PremixMeasuredI=None, PremixMeasuredLra=None, PremixMeasuredTp=None, PremixMeasuredThresh=None):
        R = Rules or self._RulesRepo.GetRules()
        if AudioStreams is None:
            AudioStreams = [{'index': 0, 'tags': {}, 'disposition': {}}]
        EffectiveDefault = LibraryDefault or _GetField(Policy, 'LanguageDefault')
        SpeechCache = None
        EnableSpeech = bool(_GetField(Policy, 'EnableSpeechLanguageDetection'))
        if EnableSpeech:
            try:
                from Features.AudioNormalization.Repositories.MediaFileLanguageDetectionsRepository import MediaFileLanguageDetectionsRepository
                Mid = _GetField(MediaFile, 'Id') or _GetField(MediaFile, 'MediaFileId')
                if Mid is not None:
                    SpeechCache = MediaFileLanguageDetectionsRepository().GetDetectionsMap(int(Mid))
            except Exception:
                SpeechCache = None
        Detection = self.LanguageDetector.Detect(
            AudioStreams,
            LibraryDefault=EffectiveDefault,
            SpeechCache=SpeechCache,
            EnableSpeechLayer=EnableSpeech,
        )
        StreamLanguageMap = {Sl.StreamIndex: Sl.Language for Sl in Detection.StreamLanguages}
        DefaultLanguage = self._PickDefaultLanguage(AudioStreams, StreamLanguageMap, EffectiveDefault)
        EmitDialogBoost = EmitsDialogBoost(Policy) and self._ShouldEmitDialogBoost(DemucsPremixPath, VocalsRmsDbfs, R['Track1VocalsRmsFallbackDbfs'])
        OriginalLufs = OriginalTargetLufs(Policy)
        Mode = LoudnessMode(Policy)
        Blocks = []
        OutputIndex = 0
        # directive: dialog-boost-emission-integrity | # see .claude/directive.md C1 -- boost is per-file, emit once before per-stream Original loop.
        if EmitDialogBoost:
            Blocks.append(self._BuildDialogBoostBlock(DefaultLanguage, OutputIndex, DemucsPremixPath, R, PremixMeasuredI, PremixMeasuredLra, PremixMeasuredTp, PremixMeasuredThresh))
            OutputIndex += 1
        for Stream in AudioStreams:
            StreamIdx = Stream.get('index', 0)
            Language = StreamLanguageMap.get(StreamIdx, 'und')
            IsDefault = (Language == DefaultLanguage) and not EmitDialogBoost
            Blocks.append(self._BuildOriginalBlock(MediaFile, Stream, Language, StreamIdx, OutputIndex, IsDefault, R, OriginalLufs, Mode))
            OutputIndex += 1
        return Blocks

    # directive: audio-dialog-boost-real | # see audio-normalization.ST3
    def _ShouldEmitDialogBoost(self, DemucsPremixPath, VocalsRmsDbfs, VocalsFallbackDbfs):
        Emit = bool(DemucsPremixPath) and not (VocalsRmsDbfs is not None and float(VocalsRmsDbfs) <= float(VocalsFallbackDbfs))
        LoggingService.LogInfo(f"Dialog Boost gate: premix={DemucsPremixPath!r} vocals_rms={VocalsRmsDbfs} fallback={VocalsFallbackDbfs} -> emit={Emit}", "AudioFilterEmitter", "_ShouldEmitDialogBoost")
        return Emit

    # directive: bug-0087-audio-per-stream-channels | # see audio-normalization.ST3
    def _BuildOriginalBlock(self, MediaFile, Stream, Language, StreamIdx, OutputIndex, IsDefault, R, TargetLufs, Mode):
        Channels = max(1, min(8, int(Stream.get('channels') or 2)))
        Bitrate = max(MIN_TRANSPARENT_KBPS_PER_CH, int(R['Track0BitratePerChannelKbps']), int(R['Track0MinPerChannelKbps'])) * Channels
        TargetTp = float(R['TargetTruePeakDbtp'])
        CodecName = _ResolveFfmpegCodec(R.get('Track0Codec', 'aac'))
        Block = TrackBlock(Label='Original', Language=Language, Strategy='turn_down_only' if Mode == 'turn_down_only' else 'linear_loudnorm')
        Block.MapArgs = ['-map', f'0:a:{StreamIdx}']
        Block.CodecArgs = [
            f'-c:a:{OutputIndex}', CodecName,
            f'-b:a:{OutputIndex}', f'{Bitrate}k',
            f'-ar:{OutputIndex}', '48000',
        ]
        if CodecName == 'libopus' and Channels > 2:
            Block.CodecArgs.extend([f'-mapping_family:a:{OutputIndex}', '1'])
        ChainBuilder = _BuildTurnDownChain if Mode == 'turn_down_only' else _BuildTrack0Chain
        Filter = ChainBuilder(MediaFile, TargetLufs, TargetTp, float(R['SampleLimitHeadroomDb']))
        if CodecName == 'libopus' and Channels > 2:
            Filter = f"aformat=channel_layouts=5.1|7.1,{Filter}"
        Block.FilterArgs = [f'-filter:a:{OutputIndex}', Filter]
        Block.MetadataArgs = self._BuildMetadataArgs(Language, 'Original', OutputIndex)
        Block.DispositionArgs = [f'-disposition:a:{OutputIndex}', '1' if IsDefault else '0']
        return Block

    # directive: audio-dialog-boost-real | # see audio-normalization.ST3
    def _BuildDialogBoostBlock(self, Language, OutputIndex, DemucsPremixPath, R, MeasuredI=None, MeasuredLra=None, MeasuredTp=None, MeasuredThresh=None):
        TargetTp = float(R['TargetTruePeakDbtp'])
        EffectiveTp = TargetTp - float(R['SampleLimitHeadroomDb'])
        SampleLimit = _DbToLinear(EffectiveTp)
        CodecName = _ResolveFfmpegCodec(R.get('Track1Codec', 'aac'))
        Block = TrackBlock(Label='Dialog Boost', Language=Language, Strategy='demucs_boost')
        Block.InputArgs = ['-i', DemucsPremixPath]
        Block.MapArgs = ['-map', '1:a:0']
        Block.CodecArgs = [
            f'-c:a:{OutputIndex}', CodecName,
            f'-b:a:{OutputIndex}', f"{int(R['Track1StereoBitrateKbps'])}k",
            f'-ar:{OutputIndex}', '48000',
        ]
        Filter = _BuildDialogBoostLoudnormFilter(R['DialogBoostTargetLufs'], R['DialogBoostTargetLra'], EffectiveTp, MeasuredI, MeasuredLra, MeasuredTp, MeasuredThresh) + f",{_AlimiterArg(SampleLimit)}"
        Block.FilterArgs = [f'-filter:a:{OutputIndex}', Filter]
        Block.MetadataArgs = self._BuildMetadataArgs(Language, 'Dialog Boost', OutputIndex)
        Block.DispositionArgs = [f'-disposition:a:{OutputIndex}', '1']
        return Block

    # directive: audio-dialog-boost-real | # see audio-normalization.ST3
    def _BuildMetadataArgs(self, Language, Label, OutputIndex):
        return [
            f'-metadata:s:a:{OutputIndex}', f'"language={Language}"',
            f'-metadata:s:a:{OutputIndex}', f'"title={Label}"',
            f'-metadata:s:a:{OutputIndex}', f'"handler_name={Label} ({Language})"',
        ]

    # directive: audio-dialog-boost-real | # see audio-normalization.ST3
    def _PickDefaultLanguage(self, AudioStreams, StreamLanguageMap, LibraryDefault):
        Present = [StreamLanguageMap.get(S.get('index'), 'und') for S in AudioStreams]
        Result = self.DispositionResolver.PickDefaultLanguage(Present, LibraryDefault)
        if hasattr(Result, 'Plan'):
            Plan = Result.Plan
            return Plan.get('Language')
        return None

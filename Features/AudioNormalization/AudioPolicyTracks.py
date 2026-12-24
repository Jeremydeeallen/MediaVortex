# see audio-normalization.C44 -- the resolved policy's EmitTracks is the one authority for which tracks an Audio-stage output carries and at what loudness
import json

DIALOG_BOOST_LABEL = 'Dialog Boost'
ORIGINAL_LABEL = 'Original'
TRACK_LABELS = (ORIGINAL_LABEL, DIALOG_BOOST_LABEL)
# see audio-normalization.C45 -- the whole per-track contract; codec and bitrate are the global Audio Rules, never a track field
TRACK_KEYS = ('Label', 'TargetLufs', 'TargetLra', 'IsDefaultTrack')


# see audio-normalization.C44
class AudioPolicyTracksError(ValueError):
    pass


# see audio-normalization.C44
def _Field(Policy, Name):
    if Policy is None:
        raise AudioPolicyTracksError("no effective audio policy")
    if hasattr(Policy, 'get'):
        Value = Policy.get(Name)
        return Policy.get(Name.lower()) if Value is None else Value
    return getattr(Policy, Name, None)


# see audio-normalization.C44
def Tracks(Policy):
    Raw = _Field(Policy, 'EmitTracks')
    if isinstance(Raw, str):
        Raw = json.loads(Raw)
    if not Raw:
        raise AudioPolicyTracksError(f"audio policy {_Field(Policy, 'Scope')}/{_Field(Policy, 'ScopeKey')} has no EmitTracks")
    return Raw


# see audio-normalization.C44
def EmitsDialogBoost(Policy):
    return any(T.get('Label') == DIALOG_BOOST_LABEL for T in Tracks(Policy))


# see audio-normalization.C44
def OriginalTargetLufs(Policy):
    for T in Tracks(Policy):
        if T.get('Label') == ORIGINAL_LABEL:
            if T.get('TargetLufs') is None:
                raise AudioPolicyTracksError(f"audio policy {_Field(Policy, 'Scope')}/{_Field(Policy, 'ScopeKey')} Original track has no TargetLufs")
            return float(T['TargetLufs'])
    raise AudioPolicyTracksError(f"audio policy {_Field(Policy, 'Scope')}/{_Field(Policy, 'ScopeKey')} has no Original track")


# see audio-normalization.C45 -- a POSTed track list must carry only TRACK_KEYS and exactly one Original; unknown keys are refused, not stored
def ValidateEmitTracks(Raw):
    if not isinstance(Raw, list) or not Raw:
        raise AudioPolicyTracksError("EmitTracks must be a non-empty list")
    Labels = []
    for T in Raw:
        if not isinstance(T, dict):
            raise AudioPolicyTracksError(f"EmitTracks entry is not an object: {T!r}")
        Unknown = sorted(set(T) - set(TRACK_KEYS))
        if Unknown:
            raise AudioPolicyTracksError(f"EmitTracks[{T.get('Label')!r}] has unknown key(s) {Unknown}; allowed: {list(TRACK_KEYS)}")
        if T.get('Label') not in TRACK_LABELS:
            raise AudioPolicyTracksError(f"EmitTracks Label must be one of {TRACK_LABELS}; got {T.get('Label')!r}")
        Labels.append(T['Label'])
    if Labels.count(ORIGINAL_LABEL) != 1:
        raise AudioPolicyTracksError(f"EmitTracks needs exactly one {ORIGINAL_LABEL} track; got {Labels.count(ORIGINAL_LABEL)}")
    if len(Labels) != len(set(Labels)):
        raise AudioPolicyTracksError(f"EmitTracks repeats a label: {Labels}")
    return Raw


# see audio-normalization.C44
def LoudnessTolerance(Policy):
    Value = _Field(Policy, 'LoudnessTolerance')
    if Value is None:
        raise AudioPolicyTracksError(f"audio policy {_Field(Policy, 'Scope')}/{_Field(Policy, 'ScopeKey')} has no LoudnessTolerance")
    return float(Value)


# see audio-normalization.C47 -- 'normalize' (up or down to target) or 'turn_down_only' (one fixed cut, never a boost)
LOUDNESS_MODES = ('normalize', 'turn_down_only')


# see audio-normalization.C47
def LoudnessMode(Policy):
    Value = _Field(Policy, 'LoudnessMode')
    if Value not in LOUDNESS_MODES:
        raise AudioPolicyTracksError(f"audio policy {_Field(Policy, 'Scope')}/{_Field(Policy, 'ScopeKey')} has LoudnessMode {Value!r}; allowed: {list(LOUDNESS_MODES)}")
    return Value


# see audio-normalization.C44
def EmitsDialogBoostFor(MediaFile):
    from Features.AudioNormalization.AudioPolicyResolver import AudioPolicyResolver
    return EmitsDialogBoost(AudioPolicyResolver().GetEffectivePolicy(MediaFile))

# see audio-normalization.C44 -- the resolved policy's EmitTracks is the one authority for which tracks an Audio-stage output carries and at what loudness
import json

DIALOG_BOOST_LABEL = 'Dialog Boost'
ORIGINAL_LABEL = 'Original'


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


# see audio-normalization.C44
def LoudnessTolerance(Policy):
    Value = _Field(Policy, 'LoudnessTolerance')
    if Value is None:
        raise AudioPolicyTracksError(f"audio policy {_Field(Policy, 'Scope')}/{_Field(Policy, 'ScopeKey')} has no LoudnessTolerance")
    return float(Value)


# see audio-normalization.C44
def EmitsDialogBoostFor(MediaFile):
    from Features.AudioNormalization.AudioPolicyResolver import AudioPolicyResolver
    return EmitsDialogBoost(AudioPolicyResolver().GetEffectivePolicy(MediaFile))

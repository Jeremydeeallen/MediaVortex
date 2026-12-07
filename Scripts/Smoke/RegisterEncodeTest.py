# see vmaf-comparison-slider.C19 -- registers an encode A/B test into EncodeTests so /VmafCompare Test Bench lists it
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from Core.Path.LocalPath import LocalBasename
from Features.QualityTesting.EncodeTestRepository import EncodeTestRepository

LegacyPrefixes = (('Z:\\', 'X:\\'),)


# see vmaf-comparison-slider.C19 -- xxx StorageRoot canonical prefix moved Z:\ -> X:\ after the 2026-05 sidecars were written
def _Canonical(Value):
    if not Value:
        return Value
    for Old, New in LegacyPrefixes:
        if Value.startswith(Old):
            return New + Value[len(Old):]
    return Value


# see vmaf-comparison-slider.C19 -- legacy Scripts/Smoke/*.results.json shape -> (Test, Variants)
def FromSidecar(Data: dict, Name: str):
    Info = Data.get('source_info') or {}
    Enc = Data.get('encoder') or {}
    Desc = ', '.join(X for X in (
        f"{Info['Width']}x{Info['Height']}" if Info.get('Width') else '',
        f"{Info['Fps']:g}fps" if Info.get('Fps') else '',
        f"{Info['DurationSeconds'] / 60:.1f} min" if Info.get('DurationSeconds') else '',
        f"VMAF model {Data['vmaf_model']} at {Data.get('comparison_resolution')}" if Data.get('vmaf_model') else '',
    ) if X)
    Test = {
        'Name': Name,
        'Purpose': f"{Enc.get('name', 'encoder')} sweep (imported from {Name}.results.json)",
        'SourcePath': _Canonical(Data['source']),
        'SourceSizeBytes': Data.get('source_size_bytes'),
        'SourceKbps': round(Info['BitrateKbps']) if Info.get('BitrateKbps') else None,
        'SourceFps': Info.get('Fps'),
        'SourceDescription': Desc,
        'KeyMoments': [],
    }
    Variants = []
    for V in Data.get('variants') or []:
        M = V.get('Vmaf_Metrics') or {}
        Knobs = ', '.join(f"{K} {V[K]}" for K in ('scale', 'crf', 'film_grain', 'preset') if V.get(K) is not None)
        Variants.append({
            'Label': V.get('label') or V.get('name'),
            'Settings': f"{Enc.get('name', '')} {Knobs}".strip(),
            'OutPath': _Canonical(V.get('out_path')),
            'SizeBytes': V.get('size_bytes'),
            'Kbps': round(V['bitrate_kbps']) if V.get('bitrate_kbps') else None,
            'EncodeSeconds': V.get('encode_seconds'),
            'VmafMean': M.get('Mean', V.get('vmaf')),
            'VmafP10': M.get('P10'),
            'VmafP1': M.get('P1'),
            'VmafMin': M.get('Min'),
        })
    return Test, Variants


# see vmaf-comparison-slider.C19
def RegisterSidecarFile(SidecarFile: str) -> int:
    with open(SidecarFile, 'r', encoding='utf-8') as F:
        Data = json.load(F)
    Name = Data.get('test_name') or LocalBasename(SidecarFile).replace('.results.json', '')
    return EncodeTestRepository().Save(*FromSidecar(Data, Name))


# see vmaf-comparison-slider.C19 -- spec JSON: test fields + "Variants": [...] (EncodeTestRepository column names)
def RegisterSpecFile(SpecFile: str) -> int:
    with open(SpecFile, 'r', encoding='utf-8') as F:
        Spec = json.load(F)
    Variants = Spec.pop('Variants')
    return EncodeTestRepository().Save(Spec, Variants)


# see vmaf-comparison-slider.C19
def Main():
    Parser = argparse.ArgumentParser(description="Register encode A/B tests for the /VmafCompare Test Bench")
    Parser.add_argument('--spec', nargs='*', default=[], help="Spec JSON file(s)")
    Parser.add_argument('--sidecar', nargs='*', default=[], help="Legacy Scripts/Smoke/*.results.json file(s)")
    Args = Parser.parse_args()
    for F in Args.spec:
        print(f"  spec    {LocalBasename(F)} -> EncodeTests.Id {RegisterSpecFile(F)}")
    for F in Args.sidecar:
        print(f"  sidecar {LocalBasename(F)} -> EncodeTests.Id {RegisterSidecarFile(F)}")
    return 0


if __name__ == '__main__':
    raise SystemExit(Main())

import sys
import uuid
from pathlib import Path as _FsPath

sys.path.append(str(_FsPath(__file__).resolve().parents[2]))

from Features.QualityTesting.EncodeTestRepository import EncodeTestRepository
from Scripts.Smoke.RegisterEncodeTest import FromSidecar


# see vmaf-comparison-slider.C19 -- EncodeTests round-trip: save, list, detail, re-save replaces variants
class TestEncodeTestRepository:

    # see vmaf-comparison-slider.C19
    def test_save_list_detail_resave(self):
        Repo = EncodeTestRepository()
        Name = f"_test-encode-{uuid.uuid4().hex[:8]}"
        Test = {'Name': Name, 'Purpose': 'contract', 'Findings': 'ICQ30 softens lace', 'SourcePath': 'X:\\Videos\\Test\\src.mp4', 'SourceSizeBytes': 1000,
                'KeyMoments': [{'Label': 'Worst', 'Seconds': 57.167}]}
        try:
            TestId = Repo.Save(Test, [{'Label': 'B', 'SizeBytes': 100, 'VmafMean': 80.5}, {'Label': 'A', 'OutPath': None}])
            assert any(R['Id'] == TestId and R['VariantCount'] == 2 for R in Repo.ListRecent(500))
            D = Repo.GetDetail(TestId)
            assert [V['Label'] for V in D['Variants']] == ['B', 'A']
            assert float(D['Variants'][0]['VmafMean']) == 80.5
            assert D['KeyMoments'] == [{'Label': 'Worst', 'Seconds': 57.167}]
            assert D['Findings'] == 'ICQ30 softens lace'
            assert Repo.Save(Test, [{'Label': 'C'}]) == TestId
            assert [V['Label'] for V in Repo.GetDetail(TestId)['Variants']] == ['C']
        finally:
            Repo.ExecuteNonQuery("DELETE FROM EncodeTests WHERE Name = %s", (Name,))
        assert Repo.GetDetail(TestId) is None

    # see vmaf-comparison-slider.C19 -- legacy sidecars written under the old Z:\ xxx prefix land on X:\
    def test_sidecar_import_maps_legacy_prefix(self):
        Data = {'source': 'Z:\\Videos\\a.mp4', 'source_size_bytes': 10, 'source_info': {'Width': 3840, 'Height': 2160, 'Fps': 60.0},
                'encoder': {'name': 'libsvtav1'}, 'variants': [{'label': 'A', 'out_path': 'Z:\\Videos\\a-A.mp4', 'crf': 32,
                                                                'Vmaf_Metrics': {'Mean': 97.0, 'P10': 96.0, 'P1': 95.0, 'Min': 90.0}}]}
        Test, Variants = FromSidecar(Data, 'legacy')
        assert Test['SourcePath'] == 'X:\\Videos\\a.mp4'
        assert Variants[0]['OutPath'] == 'X:\\Videos\\a-A.mp4'
        assert (Variants[0]['VmafMean'], Variants[0]['VmafP10'], Variants[0]['VmafP1'], Variants[0]['VmafMin']) == (97.0, 96.0, 95.0, 90.0)

import re
import sys
from pathlib import Path as _FsPath

sys.path.append(str(_FsPath(__file__).resolve().parents[2]))

from Core.Database.DatabaseService import DatabaseService

Repo = _FsPath(__file__).resolve().parents[2]


# see qt-queue-visibility-and-override.C3 -- every ForceDisposition the Override endpoint accepts must pass the DB CHECK
def test_endpoint_values_match_db_check():
    Source = (Repo / 'Features' / 'QualityTesting' / 'QualityTestController.py').read_text(encoding='utf-8')
    Accepted = set(re.findall(r"'(\w+)'", re.search(r"ForceDisposition not in \(([^)]*)\)", Source).group(1)))
    Def = DatabaseService().ExecuteQuery(
        "SELECT pg_get_constraintdef(oid) AS Def FROM pg_constraint WHERE conname = 'qtq_forcedisp_check'")[0]['Def']
    Allowed = set(re.findall(r"'(\w+)'::text", Def))
    assert Accepted == Allowed, f"endpoint accepts {sorted(Accepted)}, DB CHECK allows {sorted(Allowed)}"

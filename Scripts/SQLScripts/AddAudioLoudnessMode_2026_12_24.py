# see audio-normalization.C47 -- per-policy LoudnessMode: 'normalize' (TV/Movies, unchanged) or 'turn_down_only' (xxx: one fixed cut, never a boost, no level riding). Idempotent.
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from Core.Database.DatabaseService import DatabaseService
from Features.TranscodeQueue.QueueManagementBusinessService import QueueManagementBusinessService

XXX_STORAGE_ROOT_ID = '3'


# see audio-normalization.C47
def Main():
    Db = DatabaseService()
    Db.ExecuteNonQuery("ALTER TABLE AudioNormalizationConfig ADD COLUMN IF NOT EXISTS LoudnessMode TEXT NOT NULL DEFAULT 'normalize'")
    Db.ExecuteNonQuery("ALTER TABLE AudioNormalizationConfig DROP CONSTRAINT IF EXISTS audionormalizationconfig_loudnessmode_check")
    Db.ExecuteNonQuery("ALTER TABLE AudioNormalizationConfig ADD CONSTRAINT audionormalizationconfig_loudnessmode_check CHECK (LoudnessMode IN ('normalize', 'turn_down_only'))")
    Changed = Db.ExecuteNonQuery(
        "UPDATE AudioNormalizationConfig SET LoudnessMode = 'turn_down_only', LastUpdated = NOW() "
        "WHERE Scope = 'library' AND ScopeKey = %s AND LoudnessMode <> 'turn_down_only'",
        (XXX_STORAGE_ROOT_ID,),
    )
    print(f"xxx library policy set to turn_down_only ({Changed} row changed)")
    for R in Db.ExecuteQuery("SELECT Scope, ScopeKey, LoudnessMode FROM AudioNormalizationConfig ORDER BY Id"):
        print(f"  {R['Scope']}/{R['ScopeKey']}: {R['LoudnessMode']}")
    Ids = [int(R['Id']) for R in Db.ExecuteQuery("SELECT Id FROM MediaFiles WHERE StorageRootId = %s ORDER BY Id", (int(XXX_STORAGE_ROOT_ID),))]
    Service = QueueManagementBusinessService()
    for I in range(0, len(Ids), 500):
        Service.RecomputeForFiles(Ids[I:I + 500])
    print(f"Recomputed compliance for {len(Ids)} xxx files")
    for R in Db.ExecuteQuery("SELECT WorkBucket, COUNT(*) AS n FROM MediaFiles WHERE StorageRootId = %s GROUP BY 1 ORDER BY 2 DESC", (int(XXX_STORAGE_ROOT_ID),)):
        print(f"  {R['WorkBucket']}: {R['n']}")


if __name__ == '__main__':
    Main()

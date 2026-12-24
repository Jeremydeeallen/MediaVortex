# see policy.C12 -- per-library low-frame-rate tier: files at or below StorageRoots.LowFpsMaxFps take LowFpsQualityTier (between genre tier and library default). xxx: <= 25.5 fps -> Tier 7. Idempotent.
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from Core.Database.DatabaseService import DatabaseService
from Features.TranscodeQueue.QueueManagementBusinessService import QueueManagementBusinessService

OLD_TIER = "COALESCE(fo.qualitytier, so.qualitytier, ga.genretier, sr.defaultqualitytier) AS tier"
NEW_TIER = ("COALESCE(fo.qualitytier, so.qualitytier, ga.genretier, "
            "CASE WHEN mf.framerate <= sr.lowfpsmaxfps::double precision THEN sr.lowfpsqualitytier ELSE NULL::integer END, "
            "sr.defaultqualitytier) AS tier")
OLD_ORIGIN = "WHEN sr.defaultqualitytier IS NOT NULL THEN 'library'::text"
NEW_ORIGIN = ("WHEN sr.lowfpsqualitytier IS NOT NULL AND mf.framerate <= sr.lowfpsmaxfps::double precision THEN 'library_low_fps'::text\n"
              "                    WHEN sr.defaultqualitytier IS NOT NULL THEN 'library'::text")
XXX_STORAGE_ROOT_ID = 3


# see policy.C12
def Main():
    Db = DatabaseService()
    Db.ExecuteNonQuery("ALTER TABLE StorageRoots ADD COLUMN IF NOT EXISTS LowFpsMaxFps NUMERIC NULL")
    Db.ExecuteNonQuery("ALTER TABLE StorageRoots ADD COLUMN IF NOT EXISTS LowFpsQualityTier INTEGER NULL")
    Db.ExecuteNonQuery("ALTER TABLE StorageRoots DROP CONSTRAINT IF EXISTS storageroots_lowfpsqualitytier_range")
    Db.ExecuteNonQuery("ALTER TABLE StorageRoots ADD CONSTRAINT storageroots_lowfpsqualitytier_range CHECK (LowFpsQualityTier IS NULL OR LowFpsQualityTier BETWEEN 1 AND 9)")
    View = Db.ExecuteQuery("SELECT pg_get_viewdef('mediafiletargets'::regclass, true) AS v")[0]['v']
    if 'library_low_fps' in View:
        print("MediaFileTargets already carries the low-fps tier")
    else:
        if View.count(OLD_TIER) != 1 or View.count(OLD_ORIGIN) != 1:
            raise RuntimeError("MediaFileTargets tier expression not found exactly once; view changed since this migration was written")
        Db.ExecuteNonQuery("CREATE OR REPLACE VIEW MediaFileTargets AS " + View.replace(OLD_TIER, NEW_TIER).replace(OLD_ORIGIN, NEW_ORIGIN).rstrip().rstrip(';'))
        print("MediaFileTargets: low-fps tier inserted between genre tier and library default")
    Db.ExecuteNonQuery(
        "UPDATE StorageRoots SET LowFpsMaxFps = 25.5, LowFpsQualityTier = 7 WHERE Id = %s AND LowFpsQualityTier IS DISTINCT FROM 7",
        (XXX_STORAGE_ROOT_ID,),
    )
    for R in Db.ExecuteQuery("SELECT Id, Name, DefaultQualityTier, LowFpsMaxFps, LowFpsQualityTier FROM StorageRoots ORDER BY Id"):
        print(f"  {R['Name']}: default tier {R['DefaultQualityTier']}, <= {R['LowFpsMaxFps']} fps -> tier {R['LowFpsQualityTier']}")
    Ids = [int(R['Id']) for R in Db.ExecuteQuery("SELECT Id FROM MediaFiles WHERE StorageRootId = %s ORDER BY Id", (XXX_STORAGE_ROOT_ID,))]
    Service = QueueManagementBusinessService()
    for I in range(0, len(Ids), 500):
        Service.RecomputeForFiles(Ids[I:I + 500])
    print(f"Recomputed {len(Ids)} xxx files")
    for R in Db.ExecuteQuery("SELECT TierOrigin, Tier, COUNT(*) AS n FROM MediaFileTargets WHERE StorageRootId = %s GROUP BY 1, 2 ORDER BY 3 DESC", (XXX_STORAGE_ROOT_ID,)):
        print(f"  {R['TierOrigin']} tier {R['Tier']}: {R['n']}")


if __name__ == '__main__':
    Main()

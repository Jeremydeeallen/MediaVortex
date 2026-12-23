# see scan.C18, transcode.flow.md D4 -- MediaFiles.Excluded + WorkBucket 'Excluded' branch first; applies the current /settings exclusion list. Idempotent.
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from Core.Database.DatabaseService import DatabaseService
from Features.FileScanning.ExcludedDirectoriesRepository import ExcludedDirectoriesRepository

WORKBUCKET_EXPR = (
    "CASE "
    "WHEN Excluded THEN 'Excluded' "
    "WHEN TranscodedByMediaVortex = TRUE AND HasDialogBoostTrack = TRUE THEN 'Compliant' "
    "WHEN VideoCompliant IS NULL OR ContainerCompliant IS NULL OR AudioCompliant IS NULL THEN 'Unclassified' "
    "WHEN VideoCompliant AND ContainerCompliant AND AudioCompliant THEN 'Compliant' "
    "WHEN NOT VideoCompliant THEN 'Transcode' "
    "WHEN NOT ContainerCompliant THEN 'Remux' "
    "ELSE 'AudioFix' "
    "END"
)


# see scan.C18
def Main():
    Db = DatabaseService()
    Db.ExecuteNonQuery("ALTER TABLE MediaFiles ADD COLUMN IF NOT EXISTS Excluded BOOLEAN NOT NULL DEFAULT FALSE")
    Current = Db.ExecuteQuery(
        "SELECT generation_expression FROM information_schema.columns WHERE table_name = 'mediafiles' AND column_name = 'workbucket'"
    )
    if 'excluded' in Current[0]['generation_expression'].lower():
        print("WorkBucket already carries the Excluded branch")
    else:
        Db.ExecuteNonQuery(
            f"ALTER TABLE MediaFiles DROP COLUMN WorkBucket, ADD COLUMN WorkBucket TEXT GENERATED ALWAYS AS ({WORKBUCKET_EXPR}) STORED"
        )
        print("WorkBucket rewritten with the Excluded branch first")
    Changed, Dequeued = ExcludedDirectoriesRepository(Db).ApplyToMediaFiles()
    print(f"Exclusions applied: {Changed} rows changed, {Dequeued} pending queue rows removed")
    for R in Db.ExecuteQuery("SELECT WorkBucket, COUNT(*) AS n FROM MediaFiles GROUP BY WorkBucket ORDER BY n DESC"):
        print(f"  {R['WorkBucket']}: {R['n']}")


if __name__ == '__main__':
    Main()

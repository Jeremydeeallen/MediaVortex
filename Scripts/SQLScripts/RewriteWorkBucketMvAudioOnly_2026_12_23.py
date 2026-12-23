# see transcode.flow.md D4 + D7 -- a MediaVortex output is judged on audio only (Compliant / AudioFix / Unclassified), never Transcode or Remux; we never re-encode our own output. Idempotent.
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from Core.Database.DatabaseService import DatabaseService

WORKBUCKET_EXPR = (
    "CASE "
    "WHEN Excluded THEN 'Excluded' "
    "WHEN TranscodedByMediaVortex AND (HasDialogBoostTrack OR AudioCompliant) THEN 'Compliant' "
    "WHEN TranscodedByMediaVortex AND AudioCompliant IS NULL THEN 'Unclassified' "
    "WHEN TranscodedByMediaVortex THEN 'AudioFix' "
    "WHEN VideoCompliant IS NULL OR ContainerCompliant IS NULL OR AudioCompliant IS NULL THEN 'Unclassified' "
    "WHEN VideoCompliant AND ContainerCompliant AND AudioCompliant THEN 'Compliant' "
    "WHEN NOT VideoCompliant THEN 'Transcode' "
    "WHEN NOT ContainerCompliant THEN 'Remux' "
    "ELSE 'AudioFix' "
    "END"
)


# see transcode.flow.md D7
def Main():
    Db = DatabaseService()
    Current = Db.ExecuteQuery(
        "SELECT generation_expression FROM information_schema.columns WHERE table_name = 'mediafiles' AND column_name = 'workbucket'"
    )
    if 'or audiocompliant' in Current[0]['generation_expression'].lower():
        print("WorkBucket already judges MediaVortex outputs on audio only")
    else:
        Db.ExecuteNonQuery(
            f"ALTER TABLE MediaFiles DROP COLUMN WorkBucket, ADD COLUMN WorkBucket TEXT GENERATED ALWAYS AS ({WORKBUCKET_EXPR}) STORED"
        )
        print("WorkBucket rewritten: MediaVortex outputs judged on audio only")
    for R in Db.ExecuteQuery(
        "SELECT WorkBucket, COUNT(*) AS n FROM MediaFiles WHERE TranscodedByMediaVortex GROUP BY WorkBucket ORDER BY n DESC"
    ):
        print(f"  MV outputs in {R['WorkBucket']}: {R['n']}")


if __name__ == '__main__':
    Main()

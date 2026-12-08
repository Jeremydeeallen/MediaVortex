# see vmaf-comparison-slider.C19 -- encode A/B tests live in the DB so the farm WebService Test Bench can list them (the gitignored Scripts/Smoke sidecars never reach the server)
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from Core.Database.DatabaseService import DatabaseService

CreateTests = (
    "CREATE TABLE IF NOT EXISTS EncodeTests ("
    " Id BIGSERIAL PRIMARY KEY,"
    " Name TEXT NOT NULL UNIQUE,"
    " Purpose TEXT NULL,"
    " SourcePath TEXT NOT NULL,"
    " SourceSizeBytes BIGINT NULL,"
    " SourceKbps INTEGER NULL,"
    " SourceFps NUMERIC NULL,"
    " SourceDescription TEXT NULL,"
    " KeyMoments JSONB NOT NULL DEFAULT '[]'::jsonb,"
    " CreatedAt TIMESTAMPTZ NOT NULL DEFAULT NOW(),"
    " UpdatedAt TIMESTAMPTZ NOT NULL DEFAULT NOW())"
)
CreateVariants = (
    "CREATE TABLE IF NOT EXISTS EncodeTestVariants ("
    " Id BIGSERIAL PRIMARY KEY,"
    " EncodeTestId BIGINT NOT NULL REFERENCES EncodeTests(Id) ON DELETE CASCADE,"
    " SortOrder INTEGER NOT NULL,"
    " Label TEXT NOT NULL,"
    " Settings TEXT NULL,"
    " OutPath TEXT NULL,"
    " SizeBytes BIGINT NULL,"
    " Kbps INTEGER NULL,"
    " EncodeSeconds NUMERIC NULL,"
    " VmafMean NUMERIC NULL,"
    " VmafP10 NUMERIC NULL,"
    " VmafP1 NUMERIC NULL,"
    " VmafMin NUMERIC NULL,"
    " Verdict TEXT NULL,"
    " UNIQUE (EncodeTestId, Label))"
)


# see vmaf-comparison-slider.C19
def Run():
    Db = DatabaseService()
    Db.ExecuteNonQuery(CreateTests)
    Db.ExecuteNonQuery(CreateVariants)
    Db.ExecuteNonQuery("CREATE INDEX IF NOT EXISTS ix_encodetests_createdat ON EncodeTests (CreatedAt DESC)")
    Db.ExecuteNonQuery("ALTER TABLE EncodeTests ADD COLUMN IF NOT EXISTS Findings TEXT NULL")
    print("  EncodeTests + EncodeTestVariants: present")
    return 0


if __name__ == '__main__':
    raise SystemExit(Run())

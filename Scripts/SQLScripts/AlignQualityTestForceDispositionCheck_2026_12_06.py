# see qt-queue-visibility-and-override.C3 -- d0e57f91 folded Discard into Reject in code; the CHECK still said Discard, so /api/QualityTest/Override Reject hit a constraint violation
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from Core.Database.DatabaseService import DatabaseService

Target = "CHECK (ForceDisposition IS NULL OR ForceDisposition IN ('Replace','Reject'))"


# see qt-queue-visibility-and-override.C3
def Run():
    Db = DatabaseService()
    Rows = Db.ExecuteQuery("SELECT pg_get_constraintdef(oid) AS Def FROM pg_constraint WHERE conname = 'qtq_forcedisp_check'")
    if Rows and "'Reject'" in Rows[0]['Def'] and "'Discard'" not in Rows[0]['Def']:
        print("  qtq_forcedisp_check: already Replace/Reject")
        return 0
    Moved = Db.ExecuteNonQuery("UPDATE QualityTestingQueue SET ForceDisposition = 'Reject' WHERE ForceDisposition = 'Discard'") if Rows else 0
    print(f"  Discard -> Reject rows: {Moved}")
    Db.ExecuteNonQuery("ALTER TABLE QualityTestingQueue DROP CONSTRAINT IF EXISTS qtq_forcedisp_check")
    Db.ExecuteNonQuery(f"ALTER TABLE QualityTestingQueue ADD CONSTRAINT qtq_forcedisp_check {Target}")
    print("  qtq_forcedisp_check: Replace/Reject")
    return 0


if __name__ == '__main__':
    raise SystemExit(Run())

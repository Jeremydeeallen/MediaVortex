# see policy.C10 -- the VMAF ceiling moves onto the ladder cell; seeded once from the global ceiling, 2160p source cells at the operator's 99 (2026-12-03); NULL = no ceiling
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from Core.Database.DatabaseService import DatabaseService

FourKCeiling = 99.0


# see policy.C10 -- add + seed in one statement so a rerun never overwrites an operator's edit (a NULL is a choice: no ceiling)
def AddCeiling(Db):
    Db.ExecuteNonQuery(
        "DO $$ BEGIN "
        "IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name = 'laddercells' AND column_name = 'vmafmax') THEN "
        " ALTER TABLE LadderCells ADD COLUMN VmafMax NUMERIC NULL CONSTRAINT laddercells_vmafmax_range CHECK (VmafMax > 0 AND VmafMax <= 100); "
        f" UPDATE LadderCells lc SET VmafMax = CASE WHEN lc.SourceResolution = '2160p' THEN {FourKCeiling} ELSE g.VmafAutoReplaceMaxThreshold END "
        " FROM PostTranscodeGateConfig g WHERE g.Id = 1; "
        "END IF; END $$;"
    )
    Db.ExecuteNonQuery("ALTER TABLE PostTranscodeGateConfig DROP CONSTRAINT IF EXISTS posttranscodegateconfig_min_le_max")


# see policy.C10
def Run():
    from Scripts.SQLScripts.AddTargetPolicyTables_2026_11_27 import CreateView
    Db = DatabaseService()
    AddCeiling(Db)
    CreateView(Db)
    for R in Db.ExecuteQuery("SELECT SourceResolution, VmafMax, COUNT(*) AS Cells FROM LadderCells GROUP BY 1, 2 ORDER BY 1, 2"):
        print(f"  LadderCells {R.get('SourceResolution')}: VmafMax={R.get('VmafMax')} x {R.get('Cells')}")
    return 0


if __name__ == '__main__':
    raise SystemExit(Run())

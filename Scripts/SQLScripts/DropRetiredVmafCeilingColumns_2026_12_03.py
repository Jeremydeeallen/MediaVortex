# see policy.C10 -- the ceiling lives on LadderCells.VmafMax; Profiles.VmafMax and PostTranscodeGateConfig.VmafAutoReplaceMaxThreshold have no reader since e853227a (operator go 2026-12-03); no CASCADE so a dependent view refuses the drop
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from Core.Database.DatabaseService import DatabaseService

Retired = (('profiles', 'vmafmax'), ('posttranscodegateconfig', 'vmafautoreplacemaxthreshold'))


# see policy.C10
def _Exists(Db, Table, Column) -> bool:
    return bool(Db.ExecuteQuery(
        "SELECT 1 FROM information_schema.columns WHERE table_name = %s AND column_name = %s", (Table, Column)))


# see policy.C10 -- prints every value before it goes, so the drop is auditable from the run log
def Run():
    Db = DatabaseService()
    for Table, Column in Retired:
        if not _Exists(Db, Table, Column):
            print(f"  {Table}.{Column}: already dropped")
            continue
        for R in Db.ExecuteQuery(f"SELECT Id, {Column} AS Value FROM {Table} WHERE {Column} IS NOT NULL ORDER BY Id"):
            print(f"  {Table}.{Column} Id={R.get('Id')}: {R.get('Value')}")
        Db.ExecuteNonQuery(f"ALTER TABLE {Table} DROP COLUMN {Column}")
        print(f"  {Table}.{Column}: dropped")
    return 0


if __name__ == '__main__':
    raise SystemExit(Run())

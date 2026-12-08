import json
from typing import List, Optional
from Core.Database.BaseRepository import BaseRepository

VariantColumns = ('SortOrder', 'Label', 'Settings', 'OutPath', 'SizeBytes', 'Kbps', 'EncodeSeconds', 'VmafMean', 'VmafP10', 'VmafP1', 'VmafMin', 'Verdict')


# see vmaf-comparison-slider.C19 -- one owner for EncodeTests + EncodeTestVariants reads and writes
class EncodeTestRepository(BaseRepository):

    # see vmaf-comparison-slider.C19 -- upsert by Name; variants replaced in the same transaction
    def Save(self, Test: dict, Variants: List[dict]) -> int:
        Conn = self.DatabaseService.GetConnection()
        try:
            Cur = Conn.cursor()
            Cur.execute(
                "INSERT INTO EncodeTests (Name, Purpose, Findings, SourcePath, SourceSizeBytes, SourceKbps, SourceFps, SourceDescription, KeyMoments) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb) "
                "ON CONFLICT (Name) DO UPDATE SET Purpose = EXCLUDED.Purpose, Findings = EXCLUDED.Findings, SourcePath = EXCLUDED.SourcePath, "
                "SourceSizeBytes = EXCLUDED.SourceSizeBytes, SourceKbps = EXCLUDED.SourceKbps, SourceFps = EXCLUDED.SourceFps, "
                "SourceDescription = EXCLUDED.SourceDescription, KeyMoments = EXCLUDED.KeyMoments, UpdatedAt = NOW() "
                "RETURNING Id",
                (Test['Name'], Test.get('Purpose'), Test.get('Findings'), Test['SourcePath'], Test.get('SourceSizeBytes'), Test.get('SourceKbps'),
                 Test.get('SourceFps'), Test.get('SourceDescription'), json.dumps(Test.get('KeyMoments') or [])),
            )
            TestId = Cur.fetchone()[0]
            Cur.execute("DELETE FROM EncodeTestVariants WHERE EncodeTestId = %s", (TestId,))
            for Order, V in enumerate(Variants):
                Row = dict(V, SortOrder=V.get('SortOrder', Order))
                Cur.execute(
                    "INSERT INTO EncodeTestVariants (EncodeTestId, " + ", ".join(VariantColumns) + ") "
                    "VALUES (%s, " + ", ".join(['%s'] * len(VariantColumns)) + ")",
                    (TestId,) + tuple(Row.get(C) for C in VariantColumns),
                )
            Conn.commit()
            return TestId
        except Exception:
            Conn.rollback()
            raise
        finally:
            self.DatabaseService.CloseConnection(Conn)

    # see vmaf-comparison-slider.C19
    def ListRecent(self, Limit: int = 50) -> list:
        return self.ExecuteQuery(
            "SELECT t.Id, t.Name, t.Purpose, t.Findings, t.SourcePath, t.SourceDescription, t.CreatedAt, t.UpdatedAt, "
            "COUNT(v.Id) AS VariantCount "
            "FROM EncodeTests t LEFT JOIN EncodeTestVariants v ON v.EncodeTestId = t.Id "
            "GROUP BY t.Id ORDER BY t.UpdatedAt DESC, t.Id DESC LIMIT %s",
            (Limit,),
        )

    # see vmaf-comparison-slider.C19
    def GetDetail(self, TestId: int) -> Optional[dict]:
        Rows = self.ExecuteQuery(
            "SELECT Id, Name, Purpose, Findings, SourcePath, SourceSizeBytes, SourceKbps, SourceFps, SourceDescription, KeyMoments, CreatedAt, UpdatedAt "
            "FROM EncodeTests WHERE Id = %s",
            (TestId,),
        )
        if not Rows:
            return None
        Test = dict(Rows[0])
        Test['Variants'] = [dict(R) for R in self.ExecuteQuery(
            "SELECT Id, SortOrder, Label, Settings, OutPath, SizeBytes, Kbps, EncodeSeconds, VmafMean, VmafP10, VmafP1, VmafMin, Verdict "
            "FROM EncodeTestVariants WHERE EncodeTestId = %s ORDER BY SortOrder, Id",
            (TestId,),
        )]
        return Test

# see scan.C18 -- the operator's excluded directories (SystemSettings 'ExcludedDirectories', canonical X:\ shape) as typed paths; read fresh per call
from typing import List, Optional, Tuple

from Core.Database.DatabaseService import DatabaseService, EscapeLikePattern
from Core.Path.Path import Path
from Core.Path.PathStorageRoots import GetStorageRoots

SETTING_KEY = 'ExcludedDirectories'


# see scan.C18
def ParseExcludedDirectory(Canonical: str) -> Path:
    return Path.FromLegacyString(Canonical.strip(), GetStorageRoots())


# see scan.C18
class ExcludedDirectoriesRepository:

    # see scan.C18
    def __init__(self, Db: Optional[DatabaseService] = None):
        self.Db = Db or DatabaseService()

    # see scan.C18 -- an entry outside every storage root raises PathError (fail loud); the /settings Add route refuses such entries at the boundary
    def ListPaths(self) -> List[Path]:
        Rows = self.Db.ExecuteQuery("SELECT SettingValue FROM SystemSettings WHERE SettingKey = %s", (SETTING_KEY,))
        if len(Rows) > 1:
            raise LookupError(f"SystemSettings holds {len(Rows)} '{SETTING_KEY}' rows (want at most 1)")
        Raw = Rows[0]['SettingValue'] if Rows else None
        if not Raw:
            return []
        return [ParseExcludedDirectory(E) for E in Raw.split(',') if E.strip()]

    # see scan.C18 -- worker-local prefixes for the scanner's directory walk; a root this worker does not mount cannot be walked by it
    def LocalPrefixes(self, Worker) -> List[str]:
        return [P.Resolve(Worker) for P in self.ListPaths() if Worker.ResolveStorageRoot(P.StorageRootId) is not None]

    # see scan.C18 -- MediaFiles.Excluded is written here only; WorkBucket regenerates to 'Excluded'; Pending queue rows of excluded files leave the queue
    def ApplyToMediaFiles(self) -> Tuple[int, int]:
        Predicate, Params = self._Predicate(self.ListPaths())
        Changed = self.Db.ExecuteNonQuery(
            f"UPDATE MediaFiles SET Excluded = ({Predicate}) WHERE Excluded IS DISTINCT FROM ({Predicate})",
            Params + Params,
        )
        Dequeued = self.Db.ExecuteNonQuery(
            "DELETE FROM TranscodeQueue WHERE Status = 'Pending' "
            "AND MediaFileId IN (SELECT Id FROM MediaFiles WHERE Excluded)"
        )
        return int(Changed), int(Dequeued)

    # see scan.C18
    def _Predicate(self, Paths: List[Path]) -> Tuple[str, tuple]:
        if not Paths:
            return "FALSE", ()
        Clauses, Params = [], []
        for P in Paths:
            if P.RelativePath == '':
                Clauses.append("StorageRootId = %s")
                Params.append(P.StorageRootId)
            else:
                Clauses.append("(StorageRootId = %s AND (RelativePath = %s OR RelativePath LIKE %s ESCAPE '!'))")
                Params.extend([P.StorageRootId, P.RelativePath, EscapeLikePattern(P.RelativePath) + '/%'])
        return " OR ".join(Clauses), tuple(Params)

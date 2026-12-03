import ntpath
import os
import re
from typing import Optional, List, Dict, Any
from Core.Database.BaseRepository import BaseRepository
from Core.Database.DatabaseService import EscapeLikePattern
from Core.Logging.LoggingService import LoggingService
from Core.Models.MediaFileModel import MediaFileModel
from Core.Path.Path import Path, PathError
from Core.Path.PathStorageRoots import GetStorageRoots, GetPrefixMap
from Core.Path.LocalPath import LocalSplitExt, LocalExists, LocalIsDir
from Features.FileScanning.Models.RootFolderModel import RootFolderModel
from Features.FileScanning.Models.SeasonModel import SeasonModel


# directive: path-schema-migration | # see path.S8
def LookupTypedPair(CanonicalString: str):
    """Parse a legacy FilePath into (StorageRootId, RelativePath); returns (None, None) on failure."""
    if not CanonicalString:
        return (None, None)
    try:
        P = Path.FromLegacyString(CanonicalString, GetStorageRoots())
        return (P.StorageRootId, P.RelativePath)
    except PathError:
        return (None, None)


# directive: path-schema-migration | # see path.S8
def SynthesizeFilePath(StorageRootId, RelativePath) -> str:
    """Render canonical FilePath via Path.CanonicalDisplay."""
    if StorageRootId is None:
        return ""
    try:
        return Path(StorageRootId, RelativePath or "").CanonicalDisplay(GetPrefixMap())
    except PathError:
        return ""


# directive: path-schema-migration | # see path.S8
def SynthesizeFilePathInRows(Rows):
    """No-op kept for migration transition; models compute FilePath via @property."""
    return Rows


# directive: path-class-perfection | # see path.C18
def _GetStorageRoots(Db=None) -> list:
    """Fresh-per-call StorageRoots prefix list; delegates to Core.Path.PathStorageRoots (Db arg ignored; kept for back-compat with existing call sites; no module cache; db-is-authority)."""
    from Core.Path.PathStorageRoots import GetStorageRoots
    return GetStorageRoots()


class FileScanningRepository(BaseRepository):
    """Repository for FileScanning-related database operations."""

    # ─── ScanJobs Queries ──────────────────────────────────────────────

    # directive: path-perfect-implementation | # see path-storage.S1
    def GetRunningScans(self, RootFolderPath: Optional[str] = None) -> List[Dict[str, Any]]:
        try:
            Cols = (
                "Id, JobId, StorageRootId, RelativePath, Recursive, Status, ProcessId, "
                "StartTime, EndTime, Progress, CurrentDirectory, "
                "TotalFiles, ProcessedFiles, SkippedFiles, EncodingErrors, "
                "NewFiles, UpdatedFiles, DeletedFiles, ErrorMessage, "
                "LastUpdated, WorkerName"
            )
            if RootFolderPath:
                Parsed = LookupTypedPair(RootFolderPath)
                if Parsed[0] is None:
                    return []
                query = (
                    f"SELECT {Cols} FROM ScanJobs "
                    "WHERE StorageRootId = %s AND RelativePath = %s AND Status IN ('Pending', 'Running') "
                    "ORDER BY StartTime ASC"
                )
                rows = self.ExecuteQuery(query, (Parsed[0], Parsed[1]))
            else:
                query = (
                    f"SELECT {Cols} FROM ScanJobs "
                    "WHERE Status IN ('Pending', 'Running') "
                    "ORDER BY StartTime ASC"
                )
                rows = self.ExecuteQuery(query)
            return rows or []
        except Exception as e:
            LoggingService.LogException("Error querying running scans", e, "FileScanningRepository", "GetRunningScans")
            return []

    # directive: scan-new-subtrees-first
    def GetKnownLevel1SubdirNames(self, StorageRootId: int, RootFolderRelPath: str) -> set:
        """Lowercased level-1 subdir names known to DB under this RootFolder."""
        Prefix = (RootFolderRelPath or "").strip('/')
        if not Prefix:
            Query = (
                "SELECT DISTINCT LOWER(split_part(RelativePath, '/', 1)) AS L1 "
                "FROM MediaFiles "
                "WHERE StorageRootId = %s AND RelativePath IS NOT NULL AND RelativePath <> ''"
            )
            Rows = self.ExecuteQuery(Query, (StorageRootId,))
        else:
            Escaped = EscapeLikePattern(Prefix)
            Query = (
                "SELECT DISTINCT LOWER(split_part(substring(RelativePath, %s), '/', 1)) AS L1 "
                "FROM MediaFiles "
                "WHERE StorageRootId = %s AND RelativePath LIKE %s ESCAPE '!'"
            )
            Rows = self.ExecuteQuery(Query, (len(Prefix) + 2, StorageRootId, Escaped + '/%'))
        return {R['L1'] for R in (Rows or []) if R.get('L1')}

    # ─── Root Folder Methods ───────────────────────────────────────────

    # directive: path-perfect-implementation | # see path-storage.S1
    def GetAllRootFolders(self, SortColumn='RelativePath', SortOrder='ASC') -> List[RootFolderModel]:
        ValidColumns = ['Id', 'RelativePath', 'StorageRootId', 'LastScannedDate', 'TotalSizeGB', 'PreferredWorkerName']
        if SortColumn == 'RootFolder':
            SortColumn = 'RelativePath'
        if SortColumn not in ValidColumns:
            SortColumn = 'RelativePath'
        if SortOrder.upper() not in ['ASC', 'DESC']:
            SortOrder = 'ASC'
        query = (
            "SELECT Id, StorageRootId, RelativePath, LastScannedDate, TotalSizeGB, PreferredWorkerName "
            f"FROM RootFolders ORDER BY {SortColumn} {SortOrder.upper()}"
        )
        rows = self.ExecuteQuery(query)
        rootFolders = []
        for row in rows:
            rootFolder = RootFolderModel(
                Id=row['Id'],
                StorageRootId=row.get('StorageRootId'),
                RelativePath=row.get('RelativePath') or '',
                LastScannedDate=row['LastScannedDate'],
                TotalSizeGB=row['TotalSizeGB'],
                PreferredWorkerName=row.get('PreferredWorkerName'),
            )
            rootFolders.append(rootFolder)
        return rootFolders

    # directive: path-perfect-implementation | # see path-storage.S1
    def GetRootFolderById(self, RootFolderId: int) -> Optional[RootFolderModel]:
        query = (
            "SELECT Id, StorageRootId, RelativePath, LastScannedDate, TotalSizeGB, PreferredWorkerName "
            "FROM RootFolders WHERE Id = %s"
        )
        rows = self.ExecuteQuery(query, (RootFolderId,))
        if not rows:
            return None
        row = rows[0]
        return RootFolderModel(
            Id=row['Id'],
            StorageRootId=row.get('StorageRootId'),
            RelativePath=row.get('RelativePath') or '',
            LastScannedDate=row['LastScannedDate'],
            TotalSizeGB=row['TotalSizeGB'],
            PreferredWorkerName=row.get('PreferredWorkerName'),
        )

    # directive: path-class-perfection | # see path.C23
    def SaveRootFolder(self, RootFolder: RootFolderModel) -> int:
        try:
            _CurrentDisplay = str(RootFolder.Path) if RootFolder.Path is not None else ''
            _NormDisplay = self.NormalizePathToFilesystemCase(_CurrentDisplay)
            if _NormDisplay != _CurrentDisplay:
                _Parsed = Path.FromLegacyString(_NormDisplay, GetStorageRoots())
                RootFolder.StorageRootId = _Parsed.StorageRootId
                RootFolder.RelativePath = _Parsed.RelativePath
            if RootFolder.StorageRootId is None:
                raise ValueError(f"SaveRootFolder: RootFolder {_NormDisplay!r} did not parse to a StorageRoot prefix")
            LoggingService.LogFunctionEntry("SaveRootFolder", 'FileScanningRepository', f"RootFolder: {_NormDisplay}, Size: {RootFolder.TotalSizeGB}GB")
            connection = self.DatabaseService.GetConnection()
            try:
                cursor = connection.cursor()
                if RootFolder.Id is None:
                    LoggingService.LogInfo("Inserting new root folder...")
                    query = (
                        "INSERT INTO RootFolders (StorageRootId, RelativePath, LastScannedDate, TotalSizeGB) "
                        "VALUES (%s, %s, %s, %s) RETURNING Id"
                    )
                    parameters = (RootFolder.StorageRootId, RootFolder.RelativePath, RootFolder.LastScannedDate, RootFolder.TotalSizeGB)
                    cursor.execute(query, parameters)
                    rootFolderId = cursor.fetchone()[0]
                    connection.commit()
                    LoggingService.LogInfo("Root folder inserted with ID: {}", "FileScanningRepository", "SaveRootFolder", rootFolderId)
                    return rootFolderId
                else:
                    LoggingService.LogInfo("Updating existing root folder with ID: {}", "FileScanningRepository", "SaveRootFolder", RootFolder.Id)
                    query = (
                        "UPDATE RootFolders "
                        "SET StorageRootId = %s, RelativePath = %s, LastScannedDate = %s, TotalSizeGB = %s "
                        "WHERE Id = %s"
                    )
                    parameters = (RootFolder.StorageRootId, RootFolder.RelativePath, RootFolder.LastScannedDate, RootFolder.TotalSizeGB, RootFolder.Id)
                    cursor.execute(query, parameters)
                    connection.commit()
                    affectedRows = cursor.rowcount
                    LoggingService.LogInfo("Root folder update affected {} rows", "FileScanningRepository", "SaveRootFolder", affectedRows)
                    return RootFolder.Id
            finally:
                self.DatabaseService.CloseConnection(connection)
        except Exception as e:
            LoggingService.LogException("Exception in SaveRootFolder", e, "FileScanningRepository", "SaveRootFolder")
            raise

    # directive: path-schema-migration | # see path.S7
    def DeleteRootFolder(self, RootFolderId: int) -> bool:
        try:
            rfRows = self.ExecuteQuery("SELECT StorageRootId, RelativePath FROM RootFolders WHERE Id = %s", (RootFolderId,))
            if rfRows:
                Sid = rfRows[0].get('StorageRootId') if 'StorageRootId' in rfRows[0] else rfRows[0].get('storagerootid')
                RelPrefix = rfRows[0].get('RelativePath') if 'RelativePath' in rfRows[0] else rfRows[0].get('relativepath')
                if Sid is not None:
                    EscapedPrefix = EscapeLikePattern((RelPrefix or '').rstrip('/') + '/')
                    self.ExecuteNonQuery(
                        "DELETE FROM MediaFiles WHERE StorageRootId = %s "
                        "AND (LOWER(RelativePath) = LOWER(%s) "
                        "OR LOWER(RelativePath) LIKE LOWER(%s) || '%%' ESCAPE '!')",
                        (Sid, RelPrefix, EscapedPrefix)
                    )
            affectedRows = self.ExecuteNonQuery("DELETE FROM RootFolders WHERE Id = %s", (RootFolderId,))
            return affectedRows > 0
        except Exception:
            return False

    # directive: path-schema-migration | # see path.S8
    def GetSubfoldersByRootFolder(self, RootFolderPath: str, Page: int = 1, PageSize: int = 25,
                                  Search: str = '', SortColumn: str = 'TotalSizeMB',
                                  SortOrder: str = 'DESC', ExcludedDirectories: List[str] = None) -> Dict[str, Any]:
        """Subfolders under a root folder with aggregated stats; operates on typed pair (StorageRootId, RelativePath)."""
        valid_sort = {'SubfolderName': 'SubfolderName', 'TotalSizeMB': 'TotalSizeMB',
                      'FileCount': 'FileCount', 'MkvCount': 'MkvCount'}
        sort_col = valid_sort.get(SortColumn, 'TotalSizeMB')
        order = 'DESC' if SortOrder.upper() == 'DESC' else 'ASC'

        # Parse the canonical Windows-shape root path to typed pair.
        Sid, RelRoot = LookupTypedPair(RootFolderPath)
        if Sid is None:
            return {'Subfolders': [], 'TotalCount': 0, 'TotalPages': 0}
        # RelativePath stored with forward slashes; ensure trailing '/' for prefix matching.
        rel_prefix = (RelRoot or '').rstrip('/') + '/'
        rel_prefix_len = len(rel_prefix)

        # For SubfolderPath display, keep the canonical Windows-shape display root with trailing backslash.
        root_display = RootFolderPath.rstrip('\\') + '\\'

        # Search filter on subfolder name
        search_condition = ""
        search_params = []
        if Search:
            search_condition = "AND LOWER(SubfolderName) LIKE LOWER(%s)"
            search_params = [f"%{Search}%"]

        # CTE walks RelativePath using forward-slash split for subfolder extraction.
        cte = (
            "WITH subfolders AS ( "
            "    SELECT "
            "        SPLIT_PART(SUBSTRING(mf.RelativePath FROM %s + 1), '/', 1) AS SubfolderName, "
            "        COUNT(*) AS FileCount, "
            "        ROUND(SUM(mf.SizeMB)::numeric, 2) AS TotalSizeMB, "
            "        SUM(CASE WHEN LOWER(mf.FileName) LIKE '%%.mkv' THEN 1 ELSE 0 END) AS MkvCount "
            "    FROM MediaFiles mf "
            "    WHERE mf.StorageRootId = %s "
            "      AND LEFT(mf.RelativePath, %s) = %s "
            "      AND LENGTH(mf.RelativePath) > %s "
            "    GROUP BY SPLIT_PART(SUBSTRING(mf.RelativePath FROM %s + 1), '/', 1) "
            ") "
        )
        cte_params = [rel_prefix_len, Sid, rel_prefix_len, rel_prefix, rel_prefix_len, rel_prefix_len]

        # Count query
        count_query = cte + f"SELECT COUNT(*) AS Count FROM subfolders WHERE SubfolderName != '' {search_condition}"
        count_rows = self.ExecuteQuery(count_query, tuple(cte_params + search_params))
        total_count = count_rows[0]['Count'] if count_rows else 0

        # Data query
        offset = (Page - 1) * PageSize
        data_query = cte + (
            "SELECT SubfolderName, FileCount, TotalSizeMB, MkvCount "
            "FROM subfolders "
            "WHERE SubfolderName != '' "
            f"{search_condition} "
            f"ORDER BY {sort_col} {order} "
            "LIMIT %s OFFSET %s"
        )
        rows = self.ExecuteQuery(data_query, tuple(cte_params + search_params + [PageSize, offset]))

        subfolders = []
        for row in rows:
            subfolders.append({
                'SubfolderName': row['SubfolderName'],
                'SubfolderPath': root_display + row['SubfolderName'],
                'FileCount': row['FileCount'],
                'TotalSizeMB': float(row['TotalSizeMB']),
                'MkvCount': row['MkvCount']
            })

        return {
            'Subfolders': subfolders,
            'TotalCount': total_count,
            'TotalPages': (total_count + PageSize - 1) // PageSize
        }

    def GetRootFoldersPaginated(self, Page: int, PageSize: int, Search: str = '',
                                SortColumn: str = 'RelativePath', SortOrder: str = 'ASC') -> Dict[str, Any]:
        ValidColumns = ['Id', 'RelativePath', 'StorageRootId', 'LastScannedDate', 'TotalSizeGB']
        if SortColumn == 'RootFolder':
            SortColumn = 'RelativePath'
        if SortColumn not in ValidColumns:
            SortColumn = 'RelativePath'
        if SortOrder.upper() not in ['ASC', 'DESC']:
            SortOrder = 'ASC'

        params = []
        where_clause = ""
        if Search:
            where_clause = "WHERE LOWER(RelativePath) LIKE LOWER(%s)"
            params.append(f"%{Search}%")

        count_query = f"SELECT COUNT(*) as Count FROM RootFolders {where_clause}"
        count_rows = self.ExecuteQuery(count_query, tuple(params) if params else None)
        total_count = count_rows[0]['Count'] if count_rows else 0

        offset = (Page - 1) * PageSize
        if SortColumn == 'RootFolder':
            SortColumn = 'RelativePath'
        data_query = (
            "SELECT Id, StorageRootId, RelativePath, LastScannedDate, TotalSizeGB "
            f"FROM RootFolders {where_clause} "
            f"ORDER BY {SortColumn} {SortOrder.upper()} "
            "LIMIT %s OFFSET %s"
        )
        data_params = params + [PageSize, offset]
        rows = self.ExecuteQuery(data_query, tuple(data_params))

        root_folders = []
        for row in rows:
            root_folders.append(RootFolderModel(
                Id=row['Id'],
                StorageRootId=row.get('StorageRootId'),
                RelativePath=row.get('RelativePath') or '',
                LastScannedDate=row['LastScannedDate'], TotalSizeGB=row['TotalSizeGB'],
            ))

        return {
            'RootFolders': root_folders,
            'TotalCount': total_count,
            'TotalPages': (total_count + PageSize - 1) // PageSize
        }

    # directive: path-perfect-implementation | # see path-storage.S1
    def GetMkvCountsByRootFolder(self) -> Dict[str, int]:
        try:
            # directive: path-class-perfection | # see path.C23
            _Pm = GetPrefixMap()
            RfRows = self.ExecuteQuery("SELECT StorageRootId, RelativePath FROM RootFolders")
            counts: Dict[str, int] = {}
            for RfRow in RfRows:
                Sid = RfRow.get('StorageRootId') if 'StorageRootId' in RfRow else RfRow.get('storagerootid')
                RelRoot = RfRow.get('RelativePath') if 'RelativePath' in RfRow else RfRow.get('relativepath')
                try:
                    folder_display = Path(Sid, RelRoot or '').CanonicalDisplay(_Pm) if Sid is not None else ""
                except PathError:
                    folder_display = ""
                folder_key = folder_display.replace('/', '\\').rstrip('\\').lower()
                if Sid is None:
                    counts[folder_key] = 0
                    continue
                RelPrefix = (RelRoot or '').rstrip('/') + '/'
                EscapedPrefix = EscapeLikePattern(RelPrefix)
                Rows = self.ExecuteQuery(
                    "SELECT COUNT(Id) AS MkvCount FROM MediaFiles "
                    "WHERE StorageRootId = %s "
                    "AND LOWER(RelativePath) LIKE LOWER(%s) || '%%' ESCAPE '!' "
                    "AND LOWER(FileName) LIKE '%%.mkv'",
                    (Sid, EscapedPrefix)
                )
                counts[folder_key] = Rows[0]['MkvCount'] if Rows else 0
            return counts
        except Exception as e:
            LoggingService.LogException("Error getting MKV counts", e, "FileScanningRepository", "GetMkvCountsByRootFolder")
            return {}

    MediaFilesSortWhitelist = {
        'SizeMB': 'SizeMB',
        'FileName': 'FileName',
        'LastScannedDate': 'LastScannedDate',
        'Codec': 'Codec',
        'Resolution': 'Resolution',
        'DurationMinutes': 'DurationMinutes',
    }

    # directive: paged-query-core | # see paged-query.C11
    def BuildMediaFileSearchFilter(self, Search: str):
        """Translate operator search text into a LikeFilter / NotLikeFilter; ! prefix means exclude."""
        from Core.Querying import LikeFilter, NotLikeFilter
        if not Search:
            return None
        if Search.startswith('!'):
            ExcludeTerm = Search[1:]
            if not ExcludeTerm:
                return None
            return NotLikeFilter('FileName', ExcludeTerm, MatchMode='contains')
        return LikeFilter('FileName', Search, MatchMode='contains')

    # directive: paged-query-core | # see paged-query.C11
    def BuildRootFolderScopeFilter(self, RootFolderPath: str):
        """Translate a legacy root-folder path into a typed-pair filter; returns False sentinel if path cannot be resolved."""
        from Core.Querying import EqualsFilter, LikeFilter, AndComposer
        if not RootFolderPath:
            return None
        Sid, RelRoot = LookupTypedPair(RootFolderPath)
        if Sid is None:
            return False
        RelPrefix = (RelRoot or '').rstrip('/') + '/' if RelRoot else ''
        if RelPrefix:
            return AndComposer([
                EqualsFilter('StorageRootId', Sid),
                LikeFilter('RelativePath', RelPrefix, MatchMode='prefix'),
            ])
        return EqualsFilter('StorageRootId', Sid)

    # directive: paged-query-core | # see paged-query.C11
    def GetMediaFilesPaginated(self, Query: "PagedQuery") -> "PagedQueryResult":
        """Paginated media files via PagedQuery; rows post-processed with synthesized canonical FilePath."""
        from Core.Querying import PagedQueryBuilder, CountStrategy
        Builder = PagedQueryBuilder(self.DatabaseService)
        Result = Builder.Execute(
            RowsSelect=(
                "SELECT Id, StorageRootId, RelativePath, FileName, SizeMB, LastScannedDate, "
                "Codec, Resolution, DurationMinutes, AssignedProfile, "
                "COUNT(*) OVER () AS __TotalCount "
                "FROM MediaFiles"
            ),
            Query=Query,
            CountStrategyChoice=CountStrategy.WINDOW,
        )
        SynthesizeFilePathInRows(Result.Rows)
        return Result

    # ─── Media File Methods ────────────────────────────────────────────

    # directive: path-schema-migration | # see path.S8
    def GetTotalMediaFileCount(self) -> int:
        query = "SELECT COUNT(*) as Count FROM MediaFiles"
        rows = self.ExecuteQuery(query)
        return rows[0]['Count'] if rows else 0

    # directive: path-schema-migration | # see path.S7
    def GetHistoricalReductionRates(self) -> Dict[str, float]:
        """Get average size reduction percentages grouped by source codec + resolution category.
        Returns dict like {("h264", "1080p"): 93.5, ...}"""
        try:
            query = """
                SELECT LOWER(m.Codec) AS Codec, LOWER(COALESCE(m.ResolutionCategory, 'unknown')) AS ResolutionCategory,
                       AVG(t.SizeReductionPercent) AS AvgReduction
                FROM TranscodeAttempts t
                JOIN MediaFiles m ON t.MediaFileId = m.Id
                WHERE t.Success = true AND t.SizeReductionPercent > 0
                GROUP BY LOWER(m.Codec), LOWER(COALESCE(m.ResolutionCategory, 'unknown'))
            """
            rows = self.ExecuteQuery(query)
            rates = {}
            for row in rows:
                rates[(row['codec'], row['resolutioncategory'])] = float(row['avgreduction'])
            return rates
        except Exception as e:
            LoggingService.LogException("Error getting historical reduction rates", e, "FileScanningRepository", "GetHistoricalReductionRates")
            return {}

    # directive: path-schema-migration | # see path.S8
    def GetTranscodeCandidatesByRootFolder(self, RootFolderPath: str, Page: int = 1, PageSize: int = 25,
                                            Search: str = '', SortColumn: str = 'HistoricalShrinkForecastMB',
                                            SortOrder: str = 'DESC') -> Dict[str, Any]:
        """Subfolders with untranscoded files; operates on typed pair (StorageRootId, RelativePath)."""
        valid_sort = {'SubfolderName': 'SubfolderName', 'TotalSizeMB': 'TotalSizeMB',
                      'FileCount': 'FileCount', 'HistoricalShrinkForecastMB': 'HistoricalShrinkForecastMB',
                      'AvgBitrateKbps': 'AvgBitrateKbps'}
        sort_col = valid_sort.get(SortColumn, 'HistoricalShrinkForecastMB')
        order = 'DESC' if SortOrder.upper() == 'DESC' else 'ASC'

        Sid, RelRoot = LookupTypedPair(RootFolderPath)
        if Sid is None:
            return {'Subfolders': [], 'TotalCount': 0, 'TotalPages': 0}
        rel_prefix = (RelRoot or '').rstrip('/') + '/'
        rel_prefix_len = len(rel_prefix)
        root_display = RootFolderPath.rstrip('\\') + '\\'

        search_condition = ""
        search_params = []
        if Search:
            search_condition = "AND LOWER(SubfolderName) LIKE LOWER(%s)"
            search_params = [f"%{Search}%"]

        # Get historical reduction rates for estimation
        reduction_rates = self.GetHistoricalReductionRates()
        if reduction_rates:
            global_avg = sum(reduction_rates.values()) / len(reduction_rates)
        else:
            global_avg = 85.0

        cte = (
            "WITH candidates AS ( "
            "    SELECT "
            "        SPLIT_PART(SUBSTRING(mf.RelativePath FROM %s + 1), '/', 1) AS SubfolderName, "
            "        mf.SizeMB, "
            "        COALESCE(mf.VideoBitrateKbps, 0) AS VideoBitrateKbps, "
            "        LOWER(COALESCE(mf.Codec, 'unknown')) AS Codec, "
            "        LOWER(COALESCE(mf.ResolutionCategory, 'unknown')) AS ResolutionCategory "
            "    FROM MediaFiles mf "
            "    WHERE mf.StorageRootId = %s "
            "      AND LEFT(mf.RelativePath, %s) = %s "
            "      AND LENGTH(mf.RelativePath) > %s "
            "      AND (mf.TranscodedByMediaVortex IS DISTINCT FROM true) "
            "      AND LOWER(COALESCE(mf.Codec, '')) NOT IN ('hevc', 'av1', 'h265') "
            "), "
            "subfolder_stats AS ( "
            "    SELECT "
            "        SubfolderName, "
            "        COUNT(*) AS FileCount, "
            "        ROUND(SUM(SizeMB)::numeric, 2) AS TotalSizeMB, "
            "        ROUND(AVG(NULLIF(VideoBitrateKbps, 0))::numeric, 0) AS AvgBitrateKbps, "
            "        STRING_AGG(Codec || ':' || SizeMB::text || ':' || ResolutionCategory, '|') AS FileDetails "
            "    FROM candidates "
            "    WHERE SubfolderName != '' "
            "    GROUP BY SubfolderName "
            ") "
        )
        cte_params = [rel_prefix_len, Sid, rel_prefix_len, rel_prefix, rel_prefix_len]

        # Count query
        count_query = cte + f"SELECT COUNT(*) AS Count FROM subfolder_stats WHERE 1=1 {search_condition}"
        count_rows = self.ExecuteQuery(count_query, tuple(cte_params + search_params))
        total_count = count_rows[0]['Count'] if count_rows else 0

        # SQL-sortable columns can paginate at DB level; Python-computed columns need all rows.
        sql_sortable = ('SubfolderName', 'FileCount', 'TotalSizeMB', 'AvgBitrateKbps')
        data_query = cte + (
            "SELECT SubfolderName, FileCount, TotalSizeMB, AvgBitrateKbps, FileDetails "
            "FROM subfolder_stats "
            "WHERE 1=1 "
            f"{search_condition} "
            f"ORDER BY {sort_col if sort_col in sql_sortable else 'TotalSizeMB'} {order if sort_col in sql_sortable else 'DESC'} "
        )

        if sort_col in sql_sortable:
            paginated_query = data_query + " LIMIT %s OFFSET %s"
            offset = (Page - 1) * PageSize
            all_rows = self.ExecuteQuery(paginated_query, tuple(cte_params + search_params + [PageSize, offset]))
        else:
            # HistoricalShrinkForecastMB is computed in Python; fetch all and sort/paginate below.
            all_rows = self.ExecuteQuery(data_query, tuple(cte_params + search_params))

        subfolders = []
        for row in all_rows:
            file_details_str = row['filedetails'] or ''
            codec_breakdown = {}
            resolution_breakdown = {}
            forecast_mb = 0.0

            if file_details_str:
                for entry in file_details_str.split('|'):
                    parts = entry.split(':')
                    if len(parts) >= 3:
                        codec = parts[0]
                        size_mb = float(parts[1]) if parts[1] else 0
                        res_cat = parts[2]

                        codec_breakdown[codec] = codec_breakdown.get(codec, 0) + 1
                        resolution_breakdown[res_cat] = resolution_breakdown.get(res_cat, 0) + 1

                        rate = reduction_rates.get((codec, res_cat))
                        if rate is None:
                            rate = reduction_rates.get((codec, 'unknown'), global_avg)
                        forecast_mb += size_mb * (rate / 100.0)

            subfolders.append({
                'SubfolderName': row['subfoldername'],
                'SubfolderPath': root_display + row['subfoldername'],
                'FileCount': row['filecount'],
                'TotalSizeMB': float(row['totalsizemb']),
                'AvgBitrateKbps': int(row['avgbitratekbps']) if row['avgbitratekbps'] else 0,
                'CodecBreakdown': codec_breakdown,
                'ResolutionBreakdown': resolution_breakdown,
                'HistoricalShrinkForecastMB': round(forecast_mb, 2)
            })

        # If sorting by HistoricalShrinkForecastMB, sort and paginate in Python
        if sort_col == 'HistoricalShrinkForecastMB':
            reverse = (order == 'DESC')
            subfolders.sort(key=lambda x: x['HistoricalShrinkForecastMB'], reverse=reverse)
            offset = (Page - 1) * PageSize
            subfolders = subfolders[offset:offset + PageSize]

        return {
            'Subfolders': subfolders,
            'TotalCount': total_count,
            'TotalPages': (total_count + PageSize - 1) // PageSize
        }

    # directive: path-schema-migration | # see path.S8
    def GetTranscodeCandidateFiles(self, SubfolderPath: str, Page: int = 1, PageSize: int = 25) -> Dict[str, Any]:
        """Individual untranscoded files in a subfolder; typed-pair prefix match."""
        Sid, RelRoot = LookupTypedPair(SubfolderPath)
        if Sid is None:
            return {'Files': [], 'TotalCount': 0, 'TotalPages': 0}
        rel_prefix = (RelRoot or '').rstrip('/') + '/'
        conditions = [
            "mf.StorageRootId = %s",
            "LEFT(mf.RelativePath, %s) = %s",
            "(mf.TranscodedByMediaVortex IS DISTINCT FROM true)",
            "LOWER(COALESCE(mf.Codec, '')) NOT IN ('hevc', 'av1', 'h265')"
        ]
        params = [Sid, len(rel_prefix), rel_prefix]

        where_clause = "WHERE " + " AND ".join(conditions)

        # Count
        count_query = f"SELECT COUNT(*) AS Count FROM MediaFiles mf {where_clause}"
        count_rows = self.ExecuteQuery(count_query, tuple(params))
        total_count = count_rows[0]['Count'] if count_rows else 0

        # Data
        offset = (Page - 1) * PageSize
        data_query = (
            "SELECT mf.Id, mf.FileName, mf.SizeMB, mf.Codec, mf.ResolutionCategory, mf.AssignedProfile "
            "FROM MediaFiles mf "
            f"{where_clause} "
            "ORDER BY mf.SizeMB DESC NULLS LAST "
            "LIMIT %s OFFSET %s"
        )
        rows = self.ExecuteQuery(data_query, tuple(params + [PageSize, offset]))

        files = []
        for row in rows:
            files.append({
                'Id': row['id'],
                'FileName': row['filename'],
                'SizeMB': float(row['sizemb']) if row['sizemb'] else 0,
                'Codec': row['codec'] or 'Unknown',
                'ResolutionCategory': row['resolutioncategory'] or 'Unknown',
                'AssignedProfile': row['assignedprofile']
            })

        return {
            'Files': files,
            'TotalCount': total_count,
            'TotalPages': (total_count + PageSize - 1) // PageSize
        }

    # directive: path-schema-migration | # see path.S8
    def GetAllTranscodeCandidateFiles(self, RootFolderPath: str, Page: int = 1, PageSize: int = 25,
                                       Search: str = '', SortColumn: str = 'VideoBitrateKbps',
                                       SortOrder: str = 'DESC') -> Dict[str, Any]:
        """Individual untranscoded files under a root; typed-pair prefix match; folder name derived from RelativePath."""
        ValidSortColumns = {
            'FileName': 'mf.FileName',
            'SizeMB': 'mf.SizeMB',
            'VideoBitrateKbps': 'mf.VideoBitrateKbps',
            'ResolutionCategory': 'mf.ResolutionCategory',
            'Codec': 'mf.Codec'
        }
        SortCol = ValidSortColumns.get(SortColumn, 'mf.VideoBitrateKbps')
        Order = 'DESC' if SortOrder.upper() == 'DESC' else 'ASC'

        Sid, RelRoot = LookupTypedPair(RootFolderPath)
        if Sid is None:
            return {'Files': [], 'TotalCount': 0, 'TotalPages': 0}
        RelPrefix = (RelRoot or '').rstrip('/') + '/'
        Conditions = [
            "mf.StorageRootId = %s",
            "LEFT(mf.RelativePath, %s) = %s",
            "(mf.TranscodedByMediaVortex IS DISTINCT FROM true)",
            "LOWER(COALESCE(mf.Codec, '')) NOT IN ('hevc', 'av1', 'h265')"
        ]
        Params = [Sid, len(RelPrefix), RelPrefix]

        if Search:
            Conditions.append("LOWER(mf.FileName) LIKE LOWER(%s) ESCAPE '!'")
            Params.append(f"%{EscapeLikePattern(Search)}%")

        WhereClause = "WHERE " + " AND ".join(Conditions)

        CountQuery = f"SELECT COUNT(*) AS Count FROM MediaFiles mf {WhereClause}"
        CountRows = self.ExecuteQuery(CountQuery, tuple(Params))
        TotalCount = CountRows[0]['Count'] if CountRows else 0

        Offset = (Page - 1) * PageSize
        DataQuery = (
            "SELECT mf.Id, mf.FileName, mf.RelativePath, mf.SizeMB, mf.Codec, "
            "       mf.ResolutionCategory, mf.VideoBitrateKbps, mf.AssignedProfile, "
            "       mf.AudioLanguages, mf.HasExplicitEnglishAudio "
            "FROM MediaFiles mf "
            f"{WhereClause} "
            f"ORDER BY {SortCol} {Order} NULLS LAST "
            "LIMIT %s OFFSET %s"
        )
        Rows = self.ExecuteQuery(DataQuery, tuple(Params + [PageSize, Offset]))

        Files = []
        for Row in Rows:
            # Folder name extracted from RelativePath after the root prefix; '/' separator stays in stored form.
            Rel = Row['relativepath'] or ''
            Trail = Rel[len(RelPrefix):] if Rel.startswith(RelPrefix) else Rel
            FolderParts = Trail.rsplit('/', 1)
            FolderName = FolderParts[0].replace('/', '\\') if len(FolderParts) > 1 else ''

            Files.append({
                'Id': Row['id'],
                'FileName': Row['filename'],
                'FolderName': FolderName,
                'SizeMB': float(Row['sizemb']) if Row['sizemb'] else 0,
                'Codec': Row['codec'] or 'Unknown',
                'ResolutionCategory': Row['resolutioncategory'] or 'Unknown',
                'VideoBitrateKbps': int(Row['videobitratekbps']) if Row['videobitratekbps'] else 0,
                'AssignedProfile': Row['assignedprofile'],
                'AudioLanguages': Row['audiolanguages'],
                'HasExplicitEnglishAudio': Row['hasexplicitenglishaudio']
            })

        return {
            'Files': Files,
            'TotalCount': TotalCount,
            'TotalPages': (TotalCount + PageSize - 1) // PageSize
        }

    # ─── Season Methods ────────────────────────────────────────────────

    def NormalizePathToFilesystemCase(self, Path: str) -> str:
        """Walk path components using os.listdir to find actual filesystem case."""
        try:
            if not Path:
                return Path
            # directive: ingest-pipeline-kiss -- case-fixup is a Windows-only concern (case-insensitive fs); Linux workers refuse canonical drive-letter paths via LocalPath _AssertLocalShape
            import platform
            if platform.system() != 'Windows':
                return Path
            normalized_path = ntpath.normpath(Path or "")
            if not LocalExists(normalized_path):
                LoggingService.LogWarning(f"Path does not exist, cannot normalize: {Path}", "FileScanningRepository", "NormalizePathToFilesystemCase")
                return normalized_path
            # normalized_path is canonical display (Windows backslash) -- literal "\\" + ntpath.join so splitting works on Linux too
            if len(normalized_path) >= 2 and normalized_path[1] == ':':
                drive = normalized_path[0:2]
                remainder = normalized_path[2:].lstrip("\\")
                result_path = drive + "\\"
                if remainder:
                    parts = remainder.split("\\")
                else:
                    parts = []
            else:
                parts = normalized_path.split("\\")
                result_path = parts[0] if parts else ''
                parts = parts[1:] if parts else []
            current_path = result_path
            for part in parts:
                if not part:
                    continue
                try:
                    if LocalIsDir(current_path):
                        dir_contents = os.listdir(current_path)
                        actual_name = None
                        for item in dir_contents:
                            if item.upper() == part.upper():
                                actual_name = item
                                break
                        if actual_name:
                            current_path = ntpath.join(current_path, actual_name)
                        else:
                            current_path = ntpath.join(current_path, part)
                    else:
                        current_path = ntpath.join(current_path, part)
                except Exception as e:
                    LoggingService.LogWarning(f"Could not list directory '{current_path}' to get actual case, using: {part}", "FileScanningRepository", "NormalizePathToFilesystemCase")
                    current_path = ntpath.join(current_path, part)
            if current_path != normalized_path:
                LoggingService.LogInfo(f"Normalized path case: '{normalized_path}' -> '{current_path}'", "FileScanningRepository", "NormalizePathToFilesystemCase")
            return current_path
        except Exception as e:
            LoggingService.LogException("Error normalizing path to filesystem case", e, "FileScanningRepository", "NormalizePathToFilesystemCase")
            return Path

    # directive: path-schema-migration | # see path.S8
    def GetMediaFileByFileName(self, FileName: str) -> Optional[Dict[str, Any]]:
        """Look up a MediaFile by filename for mitigation; FilePath synthesized from typed pair."""
        try:
            selectCols = "Id, StorageRootId, RelativePath, FileName, ContainerFormat, Codec, AudioCodec, TranscodedByMediaVortex, SubtitleFormats"

            # 1. Exact match
            query = f"SELECT {selectCols} FROM MediaFiles WHERE LOWER(FileName) = LOWER(%s) LIMIT 1"
            rows = self.ExecuteQuery(query, (FileName,))
            if rows:
                SynthesizeFilePathInRows(rows)
                return self._MapMediaFileSummaryRow(rows[0], "exact")

            # 2. Match without extension (handles container change: .mkv -> .mp4)
            nameNoExt = LocalSplitExt(FileName)[0]
            query = f"SELECT {selectCols} FROM MediaFiles WHERE LOWER(FileName) LIKE LOWER(%s) ESCAPE '!' LIMIT 1"
            rows = self.ExecuteQuery(query, (nameNoExt + '%',))
            if rows:
                SynthesizeFilePathInRows(rows)
                return self._MapMediaFileSummaryRow(rows[0], "no_ext")

            # 3. Fuzzy match by episode prefix (handles resolution/quality change)
            episodePrefix = self._ExtractEpisodePrefix(FileName)
            if episodePrefix and episodePrefix != nameNoExt:
                rows = self.ExecuteQuery(query, (episodePrefix + '%',))
                if rows:
                    SynthesizeFilePathInRows(rows)
                    return self._MapMediaFileSummaryRow(rows[0], "fuzzy")

            return None
        except Exception as e:
            LoggingService.LogException("Error getting media file by filename", e, "FileScanningRepository", "GetMediaFileByFileName")
            return None

    def GetFullMediaFileByFileName(self, FileName: str) -> Optional[MediaFileModel]:
        """Get full MediaFile model by filename (case-insensitive) for re-analysis.
        Uses same 3-tier fuzzy matching as GetMediaFileByFileName."""
        try:
            # 1. Exact match
            query = f"SELECT {self._MEDIA_FILE_SELECT_COLS} FROM MediaFiles WHERE LOWER(FileName) = LOWER(%s) LIMIT 1"
            rows = self.ExecuteQuery(query, (FileName,))

            # 2. Match without extension (handles container change: .mkv -> .mp4)
            if not rows:
                nameNoExt = LocalSplitExt(FileName)[0]
                likeQuery = f"SELECT {self._MEDIA_FILE_SELECT_COLS} FROM MediaFiles WHERE LOWER(FileName) LIKE LOWER(%s) ESCAPE '!' LIMIT 1"
                rows = self.ExecuteQuery(likeQuery, (EscapeLikePattern(nameNoExt) + '%',))

                # 3. Fuzzy match by episode prefix (handles resolution/quality change)
                if not rows:
                    episodePrefix = self._ExtractEpisodePrefix(FileName)
                    if episodePrefix and episodePrefix != nameNoExt:
                        rows = self.ExecuteQuery(likeQuery, (EscapeLikePattern(episodePrefix) + '%',))

            if not rows:
                return None
            return self._MapRowToMediaFile(rows[0])
        except Exception as e:
            LoggingService.LogException("Error getting full media file by filename", e, "FileScanningRepository", "GetFullMediaFileByFileName")
            return None

    # directive: path-schema-migration | # see path.S8
    def _MapMediaFileSummaryRow(self, row, matchType: str = "exact") -> Dict[str, Any]:
        """Map a summary row to a dict for mitigation checking; FilePath synthesized from typed pair."""
        return {
            "Id": row['id'], "FileName": row['filename'],
            "FilePath": SynthesizeFilePath(row.get('storagerootid'), row.get('relativepath')),
            "ContainerFormat": row['containerformat'], "Codec": row['codec'],
            "AudioCodec": row['audiocodec'], "TranscodedByMediaVortex": row['transcodedbymediavortex'],
            "SubtitleFormats": row['subtitleformats'], "MatchType": matchType
        }

    def _ExtractEpisodePrefix(self, FileName: str) -> Optional[str]:
        """Extract the show name + episode identifier from a filename for fuzzy matching.
        E.g. 'Psych - S06E01 - Shawn Rescues Darth Vader WEBRip-480p.mkv'
          -> 'Psych - S06E01'
        """
        # Match patterns like S01E05, S1E5, s01e05
        match = re.search(r'(.*\bS\d{1,2}E\d{1,2})', FileName, re.IGNORECASE)
        if match:
            return match.group(1).strip(' -_.')
        # Match patterns like "1x05", "01x05"
        match = re.search(r'(.*\b\d{1,2}x\d{2})', FileName, re.IGNORECASE)
        if match:
            return match.group(1).strip(' -_.')
        return None

    # directive: path-schema-migration | # see path.S7
    def SaveMediaFileArchive(self, MediaFileId: int, TranscodeAttemptId: int) -> int:
        """Archive original file details via INSERT SELECT; typed pair only (FilePath dropped)."""
        try:
            LoggingService.LogFunctionEntry("SaveMediaFileArchive", "FileScanningRepository", MediaFileId, TranscodeAttemptId)

            query = (
                "INSERT INTO MediaFilesArchive "
                "(Id, SeasonId, StorageRootId, RelativePath, FileName, SizeMB, VideoBitrateKbps, AudioBitrateKbps, "
                " Resolution, Codec, DurationMinutes, FrameRate, LastScannedDate, "
                " CompressionPotential, AssignedProfile, IsInterlaced, ResolutionCategory, "
                " FileModificationTime, KeepSource, TotalFrames, CodecProfile, ColorRange, "
                " FieldOrder, HasBFrames, RefFrames, PixelFormat, Level, AudioChannels, "
                " AudioSampleRate, AudioSampleFormat, AudioChannelLayout, ContainerFormat, "
                " OverallBitrate, TranscodedByMediaVortex, ArchiveDate, TranscodeAttemptId) "
                "SELECT Id, SeasonId, StorageRootId, RelativePath, FileName, SizeMB, VideoBitrateKbps, AudioBitrateKbps, "
                "       Resolution, Codec, DurationMinutes, FrameRate, LastScannedDate, "
                "       CompressionPotential, AssignedProfile, IsInterlaced, ResolutionCategory, "
                "       FileModificationTime, KeepSource, TotalFrames, CodecProfile, ColorRange, "
                "       FieldOrder, HasBFrames, RefFrames, PixelFormat, Level, AudioChannels, "
                "       AudioSampleRate, AudioSampleFormat, AudioChannelLayout, ContainerFormat, "
                "       OverallBitrate, TranscodedByMediaVortex, NOW(), %s "
                "FROM MediaFiles "
                "WHERE Id = %s"
            )

            parameters = (TranscodeAttemptId, MediaFileId)

            result = self.ExecuteNonQuery(query, parameters)

            if result:
                LoggingService.LogInfo(f"Successfully archived original file details for MediaFile {MediaFileId}, Archive ID: {result}",
                                     "FileScanningRepository", "SaveMediaFileArchive")
                return result
            else:
                LoggingService.LogError(f"Failed to archive original file details for MediaFile {MediaFileId}",
                                      "FileScanningRepository", "SaveMediaFileArchive")
                return 0

        except Exception as e:
            LoggingService.LogException("Exception saving media file archive", e, "FileScanningRepository", "SaveMediaFileArchive")
            return 0

    # directive: ingest-pipeline-kiss
    def UpdateRootFolderPostScan(self, RootFolderId: int) -> None:
        Query = (
            "UPDATE RootFolders "
            "   SET LastScannedDate = NOW(), "
            "       TotalSizeGB = COALESCE(( "
            "           SELECT SUM(FileSize)::double precision / 1073741824.0 "
            "           FROM MediaFiles "
            "           WHERE StorageRootId = (SELECT StorageRootId FROM RootFolders WHERE Id = %s) "
            "             AND RelativePath LIKE ( "
            "                   (SELECT RelativePath FROM RootFolders WHERE Id = %s) || '%%' "
            "                 ) "
            "       ), 0) "
            " WHERE Id = %s"
        )
        self.ExecuteNonQuery(Query, (RootFolderId, RootFolderId, RootFolderId))

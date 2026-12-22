from typing import Optional

from Core.Database.DatabaseService import DatabaseService
from Core.Logging.LoggingService import LoggingService
from Core.Querying import PagedQuery, PagedQueryResult
from Features.WorkBucket.Domain.BitrateFileRow import BitrateFileRow
from Features.WorkBucket.Domain.BucketKey import BucketKey
from Features.WorkBucket.Domain.FilterSpec import FilterSpec


# see work-bucket.W9, work-bucket.C12 -- the bucket's files flat, highest video bitrate first, with the tier they would encode at and their last attempt
class FilesByBitrateRepository:

    # see work-bucket.W9
    def __init__(self, Db: DatabaseService = None):
        self.Db = Db or DatabaseService()

    # see work-bucket.C12
    def List(self, Bucket: BucketKey, Filter: FilterSpec, ResolutionCategory: Optional[str], MinKbps: Optional[int],
             Query: PagedQuery) -> PagedQueryResult:
        FilterClause, FilterParams = Filter.ToSqlFragments()
        Params = [Bucket.BucketName] + list(FilterParams)
        ResolutionClause = ''
        if ResolutionCategory:
            ResolutionClause = 'AND mf.ResolutionCategory = %s '
            Params.append(ResolutionCategory)
        MinKbpsClause = ''
        if MinKbps is not None:
            MinKbpsClause = 'AND mf.VideoBitrateKbps >= %s '
            Params.append(int(MinKbps))
        Limit = min(Query.Limit(), 200)
        if Query.Limit() > 200:
            LoggingService.LogWarning(f"PageSize {Query.Limit()} exceeds cap; clamped to 200", "FilesByBitrateRepository", "List")
        Params.extend([Limit, Query.Offset()])
        Sql = (
            "SELECT mf.Id, mf.FileName, split_part(mf.RelativePath, '/', 1) AS SeriesKey, mf.StorageRootId, "
            "       mf.VideoBitrateKbps, mf.Resolution, mf.ResolutionCategory, mf.FrameRate, "
            "       ROUND(mf.SizeMB::numeric / 1024, 2)::float AS SizeGB, mf.Codec, mf.AssignedProfile, p.QualityTier, "
            "       EXISTS (SELECT 1 FROM TranscodeQueue tq WHERE tq.MediaFileId = mf.Id AND tq.Status = 'Pending') AS InQueue, "
            "       la.Disposition AS LastDisposition, la.Vmaf AS LastVmaf, "
            "       COUNT(*) OVER () AS __TotalCount "
            "  FROM MediaFiles mf "
            "  LEFT JOIN Profiles p ON p.ProfileName = mf.AssignedProfile "
            "  LEFT JOIN LATERAL (SELECT ta.Disposition, ta.Vmaf FROM TranscodeAttempts ta WHERE ta.MediaFileId = mf.Id ORDER BY ta.Id DESC LIMIT 1) la ON TRUE "
            " WHERE mf.WorkBucket = %s "
            f" {FilterClause} {ResolutionClause}{MinKbpsClause}"
            " ORDER BY mf.VideoBitrateKbps DESC NULLS LAST, mf.SizeMB DESC NULLS LAST, mf.Id "
            " LIMIT %s OFFSET %s"
        )
        Rows = self.Db.ExecuteQuery(Sql, tuple(Params))
        TotalCount = int(Rows[0]['__totalcount']) if Rows else 0
        Files = [
            BitrateFileRow(
                Id=int(R['id']),
                FileName=R['filename'],
                SeriesKey=R.get('serieskey') or '',
                StorageRootId=int(R['storagerootid']),
                VideoBitrateKbps=int(R['videobitratekbps']) if R.get('videobitratekbps') is not None else None,
                Resolution=R.get('resolution'),
                ResolutionCategory=R.get('resolutioncategory'),
                FrameRate=float(R['framerate']) if R.get('framerate') is not None else None,
                SizeGB=float(R['sizegb']) if R.get('sizegb') is not None else 0.0,
                Codec=R.get('codec'),
                AssignedProfile=R.get('assignedprofile'),
                QualityTier=int(R['qualitytier']) if R.get('qualitytier') is not None else None,
                InQueue=bool(R.get('inqueue')),
                LastDisposition=R.get('lastdisposition'),
                LastVmaf=float(R['lastvmaf']) if R.get('lastvmaf') is not None else None,
            )
            for R in Rows
        ]
        return PagedQueryResult(Rows=Files, TotalCount=TotalCount, Page=Query.Page, PageSize=Query.PageSize)

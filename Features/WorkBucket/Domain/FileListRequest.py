from dataclasses import dataclass
from typing import Optional

from Core.Querying import PagedQuery
from Features.WorkBucket.Domain.FilterSpec import FilterSpec

RESOLUTION_CATEGORIES = ('480p', '720p', '1080p', '2160p')


@dataclass(frozen=True)
# see work-bucket.W9 -- parsed query string of GET /api/Work/<bucket>/Files
class FileListRequest:
    PagedQuery: PagedQuery
    Filter: FilterSpec
    ResolutionCategory: Optional[str]
    MinKbps: Optional[int]

    @classmethod
    # see work-bucket.W9
    def FromQueryArgs(cls, Args) -> "FileListRequest":
        Page = max(1, int(Args.get('page', 1) or 1))
        PageSize = max(1, min(200, int(Args.get('pageSize', 50) or 50)))
        Drives = tuple(int(D) for D in Args.getlist('drive') if D.strip().isdigit())
        SearchTerm = Args.get('search', '') or ''
        Res = (Args.get('res', '') or '').strip()
        if Res and Res not in RESOLUTION_CATEGORIES:
            raise ValueError(f"res must be one of {RESOLUTION_CATEGORIES}; got {Res!r}")
        RawMin = (Args.get('minkbps', '') or '').strip()
        MinKbps = None
        if RawMin:
            if not RawMin.isdigit():
                raise ValueError(f"minkbps must be a whole number of kbps; got {RawMin!r}")
            MinKbps = int(RawMin)
        return cls(
            PagedQuery=PagedQuery(Page=Page, PageSize=PageSize),
            Filter=FilterSpec(StorageRootIds=Drives, SearchTerm=SearchTerm),
            ResolutionCategory=Res or None,
            MinKbps=MinKbps,
        )

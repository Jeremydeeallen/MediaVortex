from dataclasses import dataclass
from typing import List, Optional

from Core.Database.DatabaseService import DatabaseService


@dataclass(frozen=True)
# directive: profile-row-lookup, target-policy-1a-tables | # see profile-tier-ladder.S4, policy.W6
class LibraryDefaultTier:
    StorageRootId: int
    Name: str
    DefaultQualityTier: Optional[int]
    DefaultContentClass: Optional[str]
    ReviewBeforeReplace: bool
    LowFpsMaxFps: Optional[float]
    LowFpsQualityTier: Optional[int]


# directive: tv-video-rule-tier1, target-policy-1a-tables | # see transcode.ST4, policy.W6
class LibraryPolicyRepository:

    # directive: tv-video-rule-tier1 | # see policy.W6
    def __init__(self, Db: Optional[DatabaseService] = None):
        self.Db = Db or DatabaseService()

    # directive: tv-video-rule-tier1, profile-row-lookup, target-policy-1a-tables | # see profile-tier-ladder.S4, policy.W6
    def ListLibraries(self) -> List[LibraryDefaultTier]:
        Rows = self.Db.ExecuteQuery(
            "SELECT Id, Name, DefaultQualityTier, DefaultContentClass, ReviewBeforeReplace, LowFpsMaxFps, LowFpsQualityTier FROM StorageRoots ORDER BY Id"
        )
        return [
            LibraryDefaultTier(
                StorageRootId=int(R.get('Id')),
                Name=R.get('Name'),
                DefaultQualityTier=int(R.get('DefaultQualityTier')) if R.get('DefaultQualityTier') is not None else None,
                DefaultContentClass=R.get('DefaultContentClass'),
                ReviewBeforeReplace=bool(R.get('ReviewBeforeReplace')),
                LowFpsMaxFps=None if R['LowFpsMaxFps'] is None else float(R['LowFpsMaxFps']),
                LowFpsQualityTier=None if R['LowFpsQualityTier'] is None else int(R['LowFpsQualityTier']),
            )
            for R in Rows
        ]

    # directive: target-policy-1a-tables | # see policy.W6
    def SetReviewBeforeReplace(self, StorageRootId: int, ReviewBeforeReplace: bool) -> int:
        return int(self.Db.ExecuteNonQuery(
            "UPDATE StorageRoots SET ReviewBeforeReplace = %s WHERE Id = %s",
            (bool(ReviewBeforeReplace), int(StorageRootId)),
        ) or 0)

    # directive: profile-row-lookup | # see profile-tier-ladder.S4
    def SetDefaultContentClass(self, StorageRootId: int, ContentClass: Optional[str]) -> int:
        if ContentClass is not None and ContentClass not in ('live_action', 'animation'):
            raise ValueError(f"DefaultContentClass must be live_action, animation or None, got {ContentClass!r}")
        return int(self.Db.ExecuteNonQuery(
            "UPDATE StorageRoots SET DefaultContentClass = %s WHERE Id = %s",
            (ContentClass, int(StorageRootId)),
        ) or 0)

    # directive: movies-video-rule | # see video-encoding.C4
    def ListGenreSourcedLibraryIds(self) -> List[int]:
        Rows = self.Db.ExecuteQuery("SELECT Id FROM StorageRoots WHERE GenreSource IS NOT NULL ORDER BY Id")
        return [int(R.get('Id')) for R in Rows]

    # see policy.C12 -- files at or below MaxFps take Tier (both None clears the rule)
    def SetLowFpsTier(self, StorageRootId: int, MaxFps: Optional[float], Tier: Optional[int]) -> int:
        if (MaxFps is None) != (Tier is None):
            raise ValueError("LowFpsMaxFps and LowFpsQualityTier are set together or cleared together")
        if Tier is not None:
            from Features.Policy.TierLadderRepository import TierLadderRepository
            TierLadderRepository(self.Db).AssertLadderTier(Tier)
            if not 1.0 <= float(MaxFps) <= 120.0:
                raise ValueError(f"LowFpsMaxFps must be between 1 and 120, got {MaxFps!r}")
        return int(self.Db.ExecuteNonQuery(
            "UPDATE StorageRoots SET LowFpsMaxFps = %s, LowFpsQualityTier = %s WHERE Id = %s",
            (None if MaxFps is None else float(MaxFps), None if Tier is None else int(Tier), int(StorageRootId)),
        ))

    # directive: tv-video-rule-tier1
    def SetDefaultQualityTier(self, StorageRootId: int, Tier: Optional[int]) -> int:
        from Features.Policy.TierLadderRepository import TierLadderRepository
        TierLadderRepository(self.Db).AssertLadderTier(Tier)
        return int(self.Db.ExecuteNonQuery(
            "UPDATE StorageRoots SET DefaultQualityTier = %s WHERE Id = %s",
            (int(Tier) if Tier is not None else None, int(StorageRootId)),
        ) or 0)

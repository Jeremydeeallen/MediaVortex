# see policy.C6, transcode.ST6 -- tier 6/7 quality-constant profiles for the 4K rule; EncoderSettings rows carry the per-encoder quality index (QSV ICQ / NVENC cq)
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from Core.Database.DatabaseService import DatabaseService

TIERS = (
    (6, 'AV1 Tier 6 ICQ', 'ICQ', 30, 45, 30),
    (7, 'AV1 Tier 7 ICQ Plus', 'ICQ Plus', 26, 40, 26),
)
LADDER_KBPS = {'2160p': 3000, '1080p': 1800, '720p': 1000, '480p': 500}
FLOOR_KBPS = {6: {'2160p': 3000}, 7: {}}
CHECKS = (
    ('EncoderSettings', 'encodersettings_qualitytier_check', 'QualityTier', False),
    ('LadderCells', 'laddercells_qualitytier_check', 'QualityTier', False),
    ('TargetOverrides', 'targetoverrides_qualitytier_check', 'QualityTier', False),
    ('Profiles', 'profiles_qualitytier_range', 'QualityTier', True),
    ('StorageRoots', 'storageroots_defaultqualitytier_range', 'DefaultQualityTier', True),
    ('GenreQualityTiers', 'genrequalitytiers_qualitytier_check', 'QualityTier', True),
)


# see policy.C6 -- every tier-range CHECK widens from 1-5 to 1-9 so the ICQ tiers (6, 7) are storable wherever a tier is
def WidenCheck(Db, Table, Name, Column, Nullable):
    Db.ExecuteNonQuery(f"ALTER TABLE {Table} DROP CONSTRAINT IF EXISTS {Name}")
    Expr = f"{Column} IS NULL OR {Column} BETWEEN 1 AND 9" if Nullable else f"{Column} BETWEEN 1 AND 9"
    Db.ExecuteNonQuery(f"ALTER TABLE {Table} ADD CONSTRAINT {Name} CHECK ({Expr})")


# see policy.C6
def EnsureProfile(Db, Tier, Name, Label):
    Db.ExecuteNonQuery(
        "INSERT INTO Profiles (ProfileName, Description, Codec, Preset, FilmGrain, YadifMode, YadifParity, YadifDeint, "
        " RateControlMode, Container, FastStart, QualityTestRequired, Draft, Active, Family, QualityTier, ContentClass, QualityLabel, VmafMin) "
        "SELECT %s, %s, Codec, Preset, FilmGrain, YadifMode, YadifParity, YadifDeint, 'icq', Container, FastStart, QualityTestRequired, "
        " FALSE, TRUE, Family, %s, ContentClass, %s, VmafMin FROM Profiles WHERE ProfileName = 'AV1 Tier 2 Good' "
        "AND NOT EXISTS (SELECT 1 FROM Profiles WHERE ProfileName = %s)",
        (Name, f"Quality-constant AV1 tier (QSV ICQ / NVENC cq from EncoderSettings). Quality label: {Label}.", Tier, Label, Name),
    )
    return int(Db.ExecuteScalar("SELECT Id FROM Profiles WHERE ProfileName = %s", (Name,)))


# see policy.C6 -- TargetKbps is the compliance-ceiling basis only; the encode reads Quality from EncoderSettings
def EnsureThresholds(Db, ProfileId, Tier, IcqQ):
    for ContentClass in ('live_action', 'animation'):
        for Resolution, Kbps in LADDER_KBPS.items():
            Db.ExecuteNonQuery(
                "INSERT INTO ProfileThresholds (ProfileId, Resolution, ContentClass, TranscodeDownTo, TargetKbps, IcqQ, MinBitrateKbps, Quality, MaxBitrateMultiplier) "
                "SELECT %s, %s, %s, %s, %s, %s, %s, 0, 2.0 "
                "WHERE NOT EXISTS (SELECT 1 FROM ProfileThresholds WHERE ProfileId = %s AND Resolution = %s AND ContentClass = %s)",
                (ProfileId, Resolution, ContentClass, Resolution, Kbps, IcqQ, FLOOR_KBPS[Tier].get(Resolution), ProfileId, Resolution, ContentClass),
            )


# see policy.C10 -- every tier needs a ladder cell per class x source resolution x frame-rate class or dispositions fail; constant-quality tiers carry no VMAF ceiling
def EnsureLadderCells(Db, Tier, IcqQ):
    for ContentClass in ('live_action', 'animation'):
        for FrameRateClass in ('standard', 'high'):
            for Resolution, Kbps in LADDER_KBPS.items():
                Db.ExecuteNonQuery(
                    "INSERT INTO LadderCells (QualityTier, ContentClass, SourceResolution, FrameRateClass, TargetResolution, TargetKbps, IcqQ, VmafMax) "
                    "SELECT %s, %s, %s, %s, %s, %s, %s, NULL "
                    "WHERE NOT EXISTS (SELECT 1 FROM LadderCells WHERE QualityTier = %s AND ContentClass = %s AND SourceResolution = %s AND FrameRateClass = %s)",
                    (Tier, ContentClass, Resolution, FrameRateClass, Resolution, Kbps, IcqQ, Tier, ContentClass, Resolution, FrameRateClass),
                )


# see policy.C6 -- calibrated 2026-12-08 (QSV preset 1 ICQ30 p010) and 2026-12-11 (NVENC p4 hq cq45 highbitdepth rc-lookahead 16)
def EnsureEncoderRows(Db, Tier, QsvQ, NvencQ, SvtCrf):
    Rows = (
        ('av1_qsv', '1', None, None, 'icq', None, None, None, 'p010le', None, None, None, QsvQ, None),
        ('av1_nvenc', '4', 'hq', None, 'cq', None, 1, 1, 'p010le', 16, None, None, NvencQ, None),
        ('libsvtav1', '6', None, None, 'crf', None, None, None, None, None, None, None, SvtCrf, 10),
    )
    for Encoder, Preset, Tune, Multipass, Rc, MaxRate, SpatialAq, TemporalAq, PixFmt, Lookahead, ExtBrc, QsvLookahead, Quality, Grain in Rows:
        Db.ExecuteNonQuery(
            "INSERT INTO EncoderSettings (Encoder, QualityTier, Preset, Tune, Multipass, RateControl, MaxRateMultiplier, BufSizeMultiplier, "
            " SpatialAq, TemporalAq, PixelFormat, RcLookahead, QsvExtBrc, QsvLookAheadDepth, Crf, FilmGrain) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (Encoder, QualityTier) DO NOTHING",
            (Encoder, Tier, Preset, Tune, Multipass, Rc, MaxRate, MaxRate, SpatialAq, TemporalAq, PixFmt, Lookahead, ExtBrc, QsvLookahead, Quality, Grain),
        )


# see policy.C6
def Main():
    Db = DatabaseService()
    for Table, Name, Column, Nullable in CHECKS:
        WidenCheck(Db, Table, Name, Column, Nullable)
    for Tier, Name, Label, QsvQ, NvencQ, SvtCrf in TIERS:
        ProfileId = EnsureProfile(Db, Tier, Name, Label)
        EnsureThresholds(Db, ProfileId, Tier, QsvQ)
        EnsureLadderCells(Db, Tier, QsvQ)
        EnsureEncoderRows(Db, Tier, QsvQ, NvencQ, SvtCrf)
        print(f"tier {Tier}: profile {ProfileId} ({Name}) ready")
    print("EncoderSettings rows:", Db.ExecuteScalar("SELECT COUNT(*) FROM EncoderSettings"))
    print("LadderCells rows:", Db.ExecuteScalar("SELECT COUNT(*) FROM LadderCells"))


if __name__ == '__main__':
    Main()

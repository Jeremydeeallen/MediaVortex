# see audio-normalization.C45 -- AudioNormalizationConfig.EmitTracks carries only Label / TargetLufs / TargetLra / IsDefaultTrack; codec, bitrate, depth, rate, channels and language filter were seed noise nothing read
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from Core.Database.DatabaseService import DatabaseService

DEAD_KEYS = ('Codec', 'Bitrate', 'BitDepth', 'Channels', 'SampleRateHz', 'LanguageFilter')


# see audio-normalization.C45
def Main():
    Db = DatabaseService()
    Before = int(Db.ExecuteScalar(
        "SELECT COUNT(*) FROM AudioNormalizationConfig c WHERE EXISTS (SELECT 1 FROM jsonb_array_elements(c.EmitTracks) t WHERE t ?| %s)",
        (list(DEAD_KEYS),),
    ) or 0)
    Db.ExecuteNonQuery(
        "UPDATE AudioNormalizationConfig c SET EmitTracks = ("
        "  SELECT COALESCE(jsonb_agg(t - %s::text[] ORDER BY o), '[]'::jsonb)"
        "  FROM jsonb_array_elements(c.EmitTracks) WITH ORDINALITY AS e(t, o)"
        ") WHERE EXISTS (SELECT 1 FROM jsonb_array_elements(c.EmitTracks) t WHERE t ?| %s)",
        (list(DEAD_KEYS), list(DEAD_KEYS)),
    )
    After = int(Db.ExecuteScalar(
        "SELECT COUNT(*) FROM AudioNormalizationConfig c WHERE EXISTS (SELECT 1 FROM jsonb_array_elements(c.EmitTracks) t WHERE t ?| %s)",
        (list(DEAD_KEYS),),
    ) or 0)
    print(f"rows with dead track keys: before={Before} after={After}")
    for R in Db.ExecuteQuery("SELECT Scope, ScopeKey, EmitTracks::text AS Tracks FROM AudioNormalizationConfig ORDER BY Scope, ScopeKey"):
        print(R['Scope'], R['ScopeKey'], R['Tracks'])


if __name__ == '__main__':
    Main()

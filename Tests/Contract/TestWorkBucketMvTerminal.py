# directive: mediavortex-output-terminal
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from Core.Database.DatabaseService import DatabaseService


# see transcode.flow.md D7 -- our own output is never re-encoded; only its audio can still route it
class TestWorkBucketMvTerminal(unittest.TestCase):

    def test_generated_column_short_circuits_on_mv_flag(self):
        Db = DatabaseService()
        Row = Db.ExecuteQuery(
            "SELECT generation_expression FROM information_schema.columns "
            "WHERE table_name = 'mediafiles' AND column_name = 'workbucket'"
        )
        self.assertTrue(Row, "WorkBucket generated column not found")
        Expr = Row[0].get('generation_expression', '')
        self.assertIn('transcodedbymediavortex', Expr.lower(),
                      f'WorkBucket generation expression must reference TranscodedByMediaVortex; got: {Expr}')

    def test_no_mv_output_lands_in_a_video_or_container_bucket(self):
        Rows = DatabaseService().ExecuteQuery(
            "SELECT COUNT(*) AS n FROM MediaFiles "
            "WHERE TranscodedByMediaVortex = TRUE AND WorkBucket IN ('Transcode', 'Remux')"
        )
        self.assertEqual(Rows[0]['n'], 0,
                         f"{Rows[0]['n']} MediaVortex outputs sit in Transcode/Remux; D7 says we never re-encode our own output")

    def test_mv_output_with_failing_audio_routes_to_audiofix(self):
        Rows = DatabaseService().ExecuteQuery(
            "SELECT COUNT(*) AS n FROM MediaFiles WHERE TranscodedByMediaVortex = TRUE AND NOT Excluded "
            "AND HasDialogBoostTrack = FALSE AND AudioCompliant = FALSE AND WorkBucket <> 'AudioFix'"
        )
        self.assertEqual(Rows[0]['n'], 0)


if __name__ == '__main__':
    unittest.main()

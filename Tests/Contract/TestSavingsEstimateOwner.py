# see policy.C11 -- the formula, and no second implementation of projected output / savings anywhere in production code
import os
import re
import unittest

from Features.Policy.SavingsEstimate import EstimateSavings

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_SCAN_ROOTS = ('Features', 'Core', 'Repositories', 'Services', 'WorkerService', 'WebService', 'Scripts')
_OWNER = os.path.join('Features', 'Policy', 'SavingsEstimate.py')
_SECOND_COPY = re.compile(r"EstimateTargetSizeMB|_EstimateSavings\b|CrfBitrateEstimate|Kbps[^\n]*\*[^\n]*60[^\n]*/\s*\(?\s*8\b|/\s*\(?\s*8(\.0)?\s*\*\s*1024")


# see policy.C11
class TestSavingsEstimateOwner(unittest.TestCase):

    # see policy.C11 -- 10 min at 5000 + 192 kbps = 389,400,000 bytes; a 1 GB source frees the rest
    def test_projection_and_savings_in_bytes(self):
        E = EstimateSavings(1_000_000_000, 10, 5000, 192)
        self.assertEqual((E.ProjectedBytes, E.SavedBytes), (389_400_000, 610_600_000))

    # see policy.C11
    def test_growth_is_negative(self):
        self.assertLess(EstimateSavings(100_000_000, 10, 5000, 192).SavedBytes, 0)

    # see policy.C11 -- missing input is no estimate, never a default
    def test_missing_input_is_no_estimate(self):
        for Args in ((None, 10, 5000, 192), (1_000_000_000, None, 5000, 192), (1_000_000_000, 10, None, 192),
                     (1_000_000_000, 10, 5000, None), (0, 10, 5000, 192), (1_000_000_000, 0, 5000, 192)):
            self.assertIsNone(EstimateSavings(*Args), Args)

    # see policy.C11 -- silent audio is a value (0 kbps), not a missing input
    def test_zero_audio_is_a_value(self):
        self.assertEqual(EstimateSavings(1_000_000_000, 10, 5000, 0).ProjectedBytes, 375_000_000)

    # see policy.C11
    def test_no_second_implementation(self):
        Offenders = []
        for Root in _SCAN_ROOTS:
            for DirName, _Dirs, Files in os.walk(os.path.join(_REPO_ROOT, Root)):
                if 'venv' in DirName or '__pycache__' in DirName or 'SQLScripts' in DirName:
                    continue
                for F in Files:
                    Rel = os.path.relpath(os.path.join(DirName, F), _REPO_ROOT)
                    if not F.endswith('.py') or Rel == _OWNER:
                        continue
                    with open(os.path.join(DirName, F), encoding='utf-8', errors='ignore') as Fh:
                        for N, Line in enumerate(Fh, 1):
                            if _SECOND_COPY.search(Line):
                                Offenders.append(f"  {Rel}:{N}: {Line.strip()}")
        self.assertEqual(Offenders, [], "Savings math outside Features/Policy/SavingsEstimate.py:\n" + '\n'.join(Offenders))


if __name__ == '__main__':
    unittest.main()

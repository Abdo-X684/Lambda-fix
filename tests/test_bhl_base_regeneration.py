"""Run the full BHL base generator and verify it reproduces bhl-op4.

This catches broken or stale patch sequences that `--check` cannot see, because
`--check` only verifies recorded hashes against the existing tree.
"""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
COMMITTED = ROOT / 'bhl-op4'


class BhlBaseRegenerationTests(unittest.TestCase):
    def test_full_generator_reproduces_committed_tree(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'bhl-op4'
            result = subprocess.run(
                [sys.executable, '-m', 'merge.bhl_base', '--out', str(out)],
                cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)

            committed_files = {}
            for p in COMMITTED.rglob('*'):
                if not p.is_file():
                    continue
                rel = p.relative_to(COMMITTED)
                if rel.as_posix() == 'PROVENANCE.json' or '__pycache__' in rel.parts:
                    continue
                committed_files[rel.as_posix()] = p.read_text(errors='surrogateescape')

            generated_files = {}
            for p in out.rglob('*'):
                if not p.is_file():
                    continue
                rel = p.relative_to(out)
                if rel.as_posix() == 'PROVENANCE.json' or '__pycache__' in rel.parts:
                    continue
                generated_files[rel.as_posix()] = p.read_text(errors='surrogateescape')

            self.assertEqual(set(generated_files), set(committed_files))
            for rel in sorted(committed_files):
                self.assertEqual(generated_files[rel], committed_files[rel], rel)


if __name__ == '__main__':
    unittest.main()

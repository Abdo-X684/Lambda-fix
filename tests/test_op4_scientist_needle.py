from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

class ScientistNeedleTest(unittest.TestCase):
    def test_op4_six_head_model_needle_encoding(self):
        s = (ROOT / 'bhl-op4/src/game/server/scientist.cpp').read_text()
        self.assertIn('#define NUM_SCIENTIST_HEADS 4 ', s)
        self.assertIn('#define NUM_SCIENTIST_HEADS_TOTAL 6 ', s)
        self.assertIn('(oldBody % NUM_SCIENTIST_HEADS_TOTAL) + NUM_SCIENTIST_HEADS_TOTAL * 1', s)
        self.assertIn('(oldBody % NUM_SCIENTIST_HEADS_TOTAL) + NUM_SCIENTIST_HEADS_TOTAL * 0', s)
        self.assertIn('switch (pev->body % NUM_SCIENTIST_HEADS)', s)
        for head in range(6):
            self.assertEqual((head + 6) % 6, head)
        self.assertIn('RANDOM_LONG(0, NUM_SCIENTIST_HEADS - 1)', s)

if __name__ == '__main__':
    unittest.main()

import copy
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import fix_header as f
import merge_rio as m

QUIT = json.loads(next((HERE / "fixtures").glob("quit.decode.20261220*")).read_text(encoding="utf-8"))


class FixHeader(unittest.TestCase):
    def test_real_game(self):
        fixed, _ = f.restore_header(QUIT)
        self.assertEqual([fixed[k] for k in ("Away Score", "Home Score", "Innings Selected", "Innings Played")], [5, 4, 7, 9])
        self.assertEqual({k: v for k, v in fixed.items() if QUIT[k] != v}.keys(),
                         {"Away Score", "Home Score", "Innings Selected", "Innings Played"})

    def test_box_score_matches_play_log(self):
        """Rio logged the final strikeout, with the runner caught stealing, without a result. Everything else agrees."""
        fixed, _ = f.restore_header(QUIT)
        fixed["Events"][-1].update({"Result of AB": "Strikeout", "Num Outs During Play": 2})
        self.assertGreater(m.validate_counters(fixed)[0], 200)

    def test_refuses_unfinished_or_wrong(self):
        cut = copy.deepcopy(QUIT)
        cut["Character Game Stats"]["Away Roster 8"]["Defensive Stats"]["Outs Pitched"] -= 2
        runs = copy.deepcopy(QUIT)
        runs["Character Game Stats"]["Away Roster 8"]["Defensive Stats"]["Runs Allowed"] += 1
        scored = copy.deepcopy(QUIT)
        scored["Away Score"] = 5
        for game in (cut, runs, scored):
            with self.assertRaises(m.MergeError):
                f.restore_header(game)


if __name__ == "__main__":
    unittest.main()

"""Run from the merge folder:  python -m unittest discover -s tests"""
import copy
import json
import sys
import unittest
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
import merge_rio as m  # noqa: E402


def load(pattern):
    return json.loads(next((HERE / "fixtures").glob(pattern)).read_text(encoding="utf-8"))


CODED = load("crash.2*"), load("2026*")
DECODED = load("crash.decode.20260909*"), load("decoded.20260909*")
CEZARITO = load("crash.decode.20260930*"), load("decoded.20260930*")   # crashed during the third pitch, duplicates on one team


def recast(game, team, old, new):
    """Turn character `old` into a copy of character `new` on one team, everywhere in the file."""
    game = copy.deepcopy(game)
    entries = [e for e in game["Character Game Stats"].values() if e["Team"] == str(team)]
    twin = next(e for e in entries if e["CharID"] == new)
    for e in entries:
        if e["CharID"] == old:
            e.update({k: twin[k] for k in m.IDENTITY})
    for e in game["Events"]:
        if e["Half Inning"] == team:
            for k in m.RUNNERS:
                if k in e and e[k]["Runner Char Id"] == old:
                    e[k]["Runner Char Id"] = new
        else:
            if e.get("Pitch", {}).get("Pitcher Char Id") == old:
                e["Pitch"]["Pitcher Char Id"] = new
            f = m.first_fielder(e)
            if f and f["Fielder Character"] == old:
                f["Fielder Character"] = new
    return game


def split(full, cut, turns):
    """Cut a full game in two at event `cut`, listing the second part's teams from a different batter, as a restart does.
    Every counter the merger checks is divided by the play log; the rest all go to the second part."""
    before, after = copy.deepcopy(full), copy.deepcopy(full)
    before.update({"Quitter Team": 2, "Loaded from HUD": 0, "Date - End": full["Date - Start"],
                   "Away Score": full["Events"][cut]["Away Score"], "Home Score": full["Events"][cut]["Home Score"]})
    after.update({"Quitter Team": 255, "Loaded from HUD": 1})
    before["Events"], after["Events"] = before["Events"][:cut], after["Events"][cut:]
    first = m.count_events(before["Events"])
    for (team, slot), groups in first.items():
        a, b = m.roster(before, team, slot), m.roster(after, team, slot)
        for group, fields in (("Offensive Stats", m.OFFENSE), ("Defensive Stats", m.DEFENSE_COUNTS)):
            for f in fields:
                a[group][f] = groups[group][f]
                b[group][f] -= groups[group][f]
        for f in m.POSITION_COUNTS:
            a["Defensive Stats"][f] = []
        a["Defensive Stats"]["Was Pitcher"] = 0
    new = {t: {(s + turns[t]) % 9: s for s in range(9)} for t in range(2)}      # original slot -> restart slot
    stats = after["Character Game Stats"]
    turned = {}
    for t in range(2):
        for s in range(9):
            e = stats[m.roster_key(t, (s + turns[t]) % 9)]
            e["RosterID"] = s
            turned[m.roster_key(t, s)] = e
            new[t][(s + turns[t]) % 9] = s
    after["Character Game Stats"] = turned
    for i, e in enumerate(after["Events"]):
        e["Event Num"] = i
        bat, fld = e["Half Inning"], 1 - e["Half Inning"]
        e["Batter Roster Loc"] = new[bat][e["Batter Roster Loc"]]
        for k in ("Pitcher Roster Loc", "Catcher Roster Loc"):
            e[k] = new[fld][e[k]]
        for k in m.RUNNERS:
            if k in e:
                e[k]["Runner Roster Loc"] = new[bat][e[k]["Runner Roster Loc"]]
        f = m.first_fielder(e)
        if f:
            f["Fielder Roster Location"] = new[fld][f["Fielder Roster Location"]]
    return before, after


class RealCrash(unittest.TestCase):
    def test_totals(self):
        for pair in (CODED, DECODED):
            before, after = copy.deepcopy(pair)
            full, report = m.merge_games(before, after)
            self.assertEqual((before, after), pair)              # inputs untouched
            self.assertEqual((full["Away Score"], full["Home Score"], len(full["Events"])), (18, 8, 186))
            self.assertEqual(report["boundary"]["kept_original_events"], 118)
            total = Counter()
            for e in full["Character Game Stats"].values():
                for g in ("Offensive Stats", "Defensive Stats"):
                    for f in ("At Bats", "Hits", "Pitches Thrown", "Outs Pitched"):
                        total[e["Team"], f] += e[g].get(f, 0)
            self.assertEqual([total["0", f] for f in ("At Bats", "Hits", "Pitches Thrown", "Outs Pitched")], [42, 23, 80, 21])
            self.assertEqual([total["1", f] for f in ("At Bats", "Hits", "Pitches Thrown", "Outs Pitched")], [30, 10, 106, 21])

    def test_duplicates_give_the_same_stats(self):
        """Making two characters identical must change nothing except their name and hands."""
        plain, _ = m.merge_games(*CODED)
        for team in range(2):
            ids = [m.character(CODED[0], team, s) for s in range(9) if not m.roster(CODED[0], team, s)["Captain"]]
            for old in ids:
                for new in ids:
                    if old != new:
                        with self.subTest(team=team, old=old, new=new):
                            got, _ = m.merge_games(*(recast(g, team, old, new) for g in CODED))
                            self.assertEqual(got, recast(plain, team, old, new))

    def test_duplicates_in_another_order_are_refused(self):
        before, after = (recast(g, 0, 35, 14) for g in CODED)
        a, b = m.roster(after, 0, 0), m.roster(after, 0, 4)
        for k in m.IDENTITY:
            a[k], b[k] = b[k], a[k]
        with self.assertRaisesRegex(m.MergeError, "duplicate characters"):
            m.match_slots(before, after)

    def test_last_at_bat_missing_from_summary(self):
        """Rio before 2.3.0 often leaves a finished game's last at-bat out of the box score."""
        before, after = copy.deepcopy(CODED)
        last = after["Events"][-1]
        pitcher = m.roster(after, 1 - last["Half Inning"], last["Pitcher Roster Loc"])["Defensive Stats"]
        pitcher["Outs Pitched"] -= last["Num Outs During Play"]
        _, report = m.merge_games(before, after)
        self.assertEqual(len(report["summary_fields_missing_last_at_bat"]), 1)
        pitcher["Outs Pitched"] -= 1
        with self.assertRaisesRegex(m.MergeError, "disagreement"):
            m.merge_games(before, after)

    def test_2_3_game_id(self):
        pair = copy.deepcopy(CODED)
        for g, i in zip(pair, ("a1b2c3d4e5f60", "0f")):
            g.update({"Version": "2.3.0", "GameID": i})
        self.assertEqual(m.merge_games(*pair)[0]["GameID"], "a1b2c3d4e5f60")
        pair[0]["GameID"] = "NOT HEX"
        with self.assertRaisesRegex(m.MergeError, "GameID"):
            m.merge_games(*pair)


class CrashDuringAPitch(unittest.TestCase):
    def test_real_game(self):
        full, report = m.merge_games(*CEZARITO)
        self.assertEqual((full["Away Score"], full["Home Score"], len(full["Events"])), (2, 11, 155))
        self.assertEqual(report["boundary"]["mode"], "append_during_at_bat")
        # the pitch in progress and the out it had credited at third base are gone; the two logged pitches count
        third = [m.position_map(g["Character Game Stats"]["Home Roster 2"]["Defensive Stats"]["Outs Per Position"]).get("3B", 0)
                 for g in (CEZARITO[1], full)]
        self.assertEqual(third[0], third[1])
        boo = [g["Character Game Stats"]["Home Roster 0"]["Defensive Stats"]["Pitches Thrown"] for g in (CEZARITO[1], full)]
        self.assertEqual(boo[1] - boo[0], 2)

    def test_every_pitch(self):
        """Cut the real game after each pitch, with one more pitch counted but not logged. Right or refused, never wrong."""
        full, _ = m.merge_games(*CODED)
        full = recast(recast(full, 0, 35, 14), 1, 24, 25)
        merged, refused = 0, Counter()
        for cut in range(1, len(full["Events"])):
            before, after = split(full, cut, (cut % 9, (cut * 2) % 9))
            e = full["Events"][cut]
            for f, n in (("Pitches Thrown", 1), ("Star Pitches Thrown", int(bool(e["Pitch"]["Star Pitch"])))):
                m.roster(before, 1 - e["Half Inning"], e["Pitcher Roster Loc"])["Defensive Stats"][f] += n
            for slot in range(9):
                for team in range(2):       # split() leaves these out of the first part; the tool needs them there
                    a, b = (m.roster(g, team, s)["Defensive Stats"] for g, s in ((before, slot), (after, (slot - (cut * (team + 1)) % 9) % 9)))
                    faced = sum(m.ab_code(x["Result of AB"]) != 0 and x["Half Inning"] == 1 - team and x["Pitcher Roster Loc"] == slot
                                for x in full["Events"][:cut])
                    a["Batters Faced"] += faced
                    b["Batters Faced"] -= faced
            try:
                got, _ = m.merge_games(before, after)
            except m.MergeError as error:
                refused[str(error)[:90]] += 1
                continue
            merged += 1
            self.assertEqual(got, full, f"cut at {cut}")
        print(f"\ncrashes during a pitch: {merged} merged exactly, refused {dict(refused)}")
        self.assertGreaterEqual(merged, 120)


class SimulatedCrash(unittest.TestCase):
    def test_every_at_bat(self):
        """Cut the real game after each at-bat, with a duplicate on each team. A merge is right or refused, never wrong."""
        full, _ = m.merge_games(*CODED)
        full = recast(recast(full, 0, 35, 14), 1, 24, 25)
        merged, refused = 0, Counter()
        for cut in range(1, len(full["Events"])):
            if m.ab_code(full["Events"][cut - 1]["Result of AB"]) == 0:
                continue
            before, after = split(full, cut, (cut % 9, (cut * 2) % 9))
            try:
                got, _ = m.merge_games(before, after)
            except m.MergeError as error:
                refused[str(error)[:90]] += 1
                continue
            merged += 1
            self.assertEqual(got, full, f"cut at {cut}")
        print(f"\nsimulated crashes: {merged} merged exactly, refused {dict(refused)}")
        self.assertGreaterEqual(merged, 50)


if __name__ == "__main__":
    unittest.main()

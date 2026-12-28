"""Restore the final score and innings in a finished game's Rio stat file whose header was wiped.

Sometimes a finished game is saved as a "quit" file: the box score and play log are complete, but the
score and innings in the header are 0. This fills them in from the play log. Nothing else is changed.
It refuses a game that was not finished, or whose box score and play log disagree on the score.

    python fix_header.py quit.json -o fixed.json
"""
import argparse
import copy
import sys
from pathlib import Path

from merge_rio import RUNNERS, MergeError, load_json, require, write_outputs

SIDES = ("Away", "Home")


def restore_header(game, innings=7):
    """Return (game with its header filled in, report)."""
    events = game.get("Events") or []
    require(events, "The file has no play log.")
    header = {k: game[k] for k in ("Away Score", "Home Score", "Innings Selected", "Innings Played")}
    require(not any(header.values()), f"The header is not blank: {header}.")

    last = events[-1]
    batting, inning = last["Half Inning"], last["Inning"]
    score = [last["Away Score"], last["Home Score"]]      # each event holds the score before its play
    if last["Outs"] + last["Num Outs During Play"] < 3:
        score[batting] += sum(last[k]["Runner Result Base"] == 4 for k in RUNNERS if k in last)

    box = game["Character Game Stats"].values()
    outs, allowed = [0, 0], [0, 0]                         # outs made by, and runs charged against, each batting team
    for c in box:
        outs[1 - int(c["Team"])] += c["Defensive Stats"]["Outs Pitched"]
        allowed[1 - int(c["Team"])] += c["Defensive Stats"]["Runs Allowed"]
    require(score == allowed, f"The play log ends {score[0]}-{score[1]} but the pitchers allowed {allowed[0]}-{allowed[1]}.")

    # The box score's outs show whether the last half inning was finished.
    away, home = score
    walked_off = batting == 1 and home > away and outs[0] == 3 * inning
    home_out = batting == 1 and away > home and outs == [3 * inning, 3 * inning]
    not_needed = batting == 0 and home > away and outs == [3 * inning, 3 * (inning - 1)]
    require(inning >= innings and (walked_off or home_out or not_needed),
            f"The game does not look finished: inning {inning}, {away}-{home}, outs {outs[0]} and {outs[1]}.")

    fixed = copy.deepcopy(game)
    fixed.update({"Away Score": away, "Home Score": home, "Innings Selected": innings, "Innings Played": inning})
    report = {"status": "header restored", "players": [game["Away Player"], game["Home Player"]],
              "changed": {k: {"was": v, "now": fixed[k]} for k, v in header.items()},
              "events": len(events), "outs": dict(zip(SIDES, outs)),
              "notes": ["Box score, play log, GameID and Quitter Team are exactly as Rio wrote them.",
                        f"Innings Selected is not in the play log; {innings} was assumed."]}
    return fixed, report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("game")
    p.add_argument("-o", "--output", type=Path, required=True)
    p.add_argument("--report", type=Path, help="report path; defaults to OUTPUT.header-report.json")
    p.add_argument("--innings", type=int, default=7, help="innings the game was set to (default 7)")
    a = p.parse_args(argv)
    try:
        fixed, report = restore_header(load_json(a.game), a.innings)
        write_outputs(a.output, a.report or a.output.with_suffix(".header-report.json"), fixed, report)
    except (MergeError, KeyError, TypeError, OSError) as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 2
    print(f"{fixed['Away Player']} {fixed['Away Score']} at {fixed['Home Player']} {fixed['Home Score']}, {fixed['Innings Played']} innings")
    return 0


if __name__ == "__main__":
    sys.exit(main())

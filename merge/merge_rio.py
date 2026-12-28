#!/usr/bin/env python3
"""Merge a Project Rio crash (client 2.2.0 or later) and its completed HUD restart.

Standard library only. Originals are never modified. An audit report is kept
outside the statfile so the output retains Rio's existing JSON schema.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path


class MergeError(ValueError):
    """The inputs cannot be reconciled without guessing gameplay statistics."""


SIDES = ("Away", "Home")
RUNNERS = ("Runner Batter", "Runner 1B", "Runner 2B", "Runner 3B")
POSITIONS = ("P", "C", "1B", "2B", "3B", "SS", "LF", "CF", "RF")
AB_LABELS = {
    0: "None", 1: "Strikeout", 2: "Walk (BB)", 3: "Walk (HBP)",
    4: "Out", 5: "Caught", 6: "Caught line-drive", 7: "Single",
    8: "Double", 9: "Triple", 10: "HR", 11: "Error - Input",
    12: "Error - Chem", 13: "Bunt", 14: "SacFly",
    15: "Ground ball double Play", 16: "Foul catch",
}
OFFENSE = {
    "At Bats", "Hits", "Singles", "Doubles", "Triples", "Homeruns",
    "Successful Bunts", "Sac Flys", "Strikeouts", "Walks (4 Balls)",
    "Walks (Hit)", "RBI", "Bases Stolen", "Star Hits",
}
DEFENSE_COUNTS = {
    "Batters Faced", "Runs Allowed", "Earned Runs", "Batters Walked",
    "Batters Hit", "Hits Allowed", "HRs Allowed", "Pitches Thrown",
    "Strikeouts", "Star Pitches Thrown", "Big Plays", "Outs Pitched",
}
POSITION_COUNTS = (
    "Batters Per Position", "Batter Outs Per Position", "Outs Per Position",
)
DEFENSE = DEFENSE_COUNTS | set(POSITION_COUNTS) | {"Stamina", "Was Pitcher"}
TOP_FIELDS = {
    "GameID", "Date - Start", "Date - End", "TagSetID", "Netplay",
    "Loaded from HUD", "StadiumID", "Away Player", "Home Player",
    "Away Score", "Home Score", "Innings Selected", "Innings Played",
    "Quitter Team", "Average Ping", "Lag Spikes", "Version",
    "Character Game Stats", "Events",
}


def require(condition, message):
    if not condition:
        raise MergeError(message)


def ab_code(value):
    if type(value) is int and value in AB_LABELS:
        return value
    for code, label in AB_LABELS.items():
        if value == label:
            return code
    raise MergeError(f"Unrecognized Result of AB: {value!r}")


def position_name(value):
    if type(value) is int and 0 <= value < len(POSITIONS):
        return POSITIONS[value]
    require(value in POSITIONS, f"Unrecognized fielding position: {value!r}")
    return value


def position_map(value):
    require(isinstance(value, list) and len(value) <= 1,
            "Position statistics must be an empty array or an array of one object.")
    result = dict(value[0]) if value else {}
    require(all(p in POSITIONS and type(n) is int and n > 0
                for p, n in result.items()), "Invalid position statistic.")
    return result


def position_array(value):
    ordered = {p: value[p] for p in POSITIONS if value.get(p, 0) > 0}
    return [ordered] if ordered else []


def roster_key(team, slot):
    return f"{SIDES[team]} Roster {slot}"


def roster(game, team, slot):
    require(type(team) is int and team in (0, 1)
            and type(slot) is int and slot in range(9),
            f"Invalid team/roster reference: {team}/{slot}")
    return game["Character Game Stats"][roster_key(team, slot)]


def character(game, team, slot):
    return roster(game, team, slot)["CharID"]


def first_fielder(event):
    return event.get("Pitch", {}).get("Contact", {}).get("First Fielder")


def valid_game_id(value, version):
    """2.2 writes a 32-bit decimal ID with commas; 2.3 writes a 52-bit lowercase hex ID."""
    if version.startswith("2.2."):
        digits = value.replace(",", "")
        return digits.isdigit() and int(digits) <= 0xFFFFFFFF
    return bool(re.fullmatch(r"(0x)?[0-9a-f]{1,13}", value))


def validate_game(game):
    require(isinstance(game, dict), "Expected a Rio statfile.")
    require(set(game) == TOP_FIELDS, "Unexpected top-level fields: "
            + ", ".join(sorted(map(str, set(game) ^ TOP_FIELDS))) + ".")
    require(re.fullmatch(r"2\.[23]\.\d+", str(game["Version"])),
            f"This merger supports Rio 2.2 and 2.3, not {game['Version']}.")
    require(isinstance(game["GameID"], str) and valid_game_id(game["GameID"], game["Version"]), "Invalid GameID.")
    for field in ("Away Score", "Home Score", "Innings Selected", "Innings Played", "Average Ping", "Lag Spikes"):
        require(type(game[field]) is int and game[field] >= 0, f"Invalid {field}.")
    require(type(game["Loaded from HUD"]) is int and game["Loaded from HUD"] in (0, 1),
            "Invalid Loaded from HUD flag.")
    require(isinstance(game["Events"], list) and game["Events"], "Empty event history.")
    keys = {roster_key(t, s) for t in range(2) for s in range(9)}
    require(set(game["Character Game Stats"]) == keys, "Expected nine roster slots per team.")
    for team in range(2):
        for slot in range(9):
            entry = roster(game, team, slot)
            require(entry["Team"] == str(team) and entry["RosterID"] == slot,
                    f"Inconsistent roster identity in {roster_key(team, slot)}.")
            require(set(entry["Offensive Stats"]) == OFFENSE
                    and set(entry["Defensive Stats"]) == DEFENSE,
                    "Unrecognized character-stat fields; refusing to guess how to merge them.")
            for group, fields in (("Offensive Stats", OFFENSE),
                                  ("Defensive Stats", DEFENSE_COUNTS | {"Stamina", "Was Pitcher"})):
                for field in fields:
                    value = entry[group][field]
                    require(type(value) is int and value >= 0,
                            f"Invalid {group}/{field} for {entry['CharID']}.")
            for field in POSITION_COUNTS:
                position_map(entry["Defensive Stats"][field])
    for index, event in enumerate(game["Events"]):
        require(event["Event Num"] == index, "Input event numbers must start at zero and be contiguous.")
        team = event["Half Inning"]
        require(type(team) is int and team in (0, 1), "Invalid Half Inning.")
        require(event["Inning"] >= 1 and event["Outs"] in range(3)
                and event["Balls"] in range(4) and event["Strikes"] in range(3),
                f"Invalid pre-play state at event {index}.")
        ab_code(event["Result of AB"])
        require(event["Runner Batter"]["Runner Roster Loc"] == event["Batter Roster Loc"],
                f"Batter slot disagreement at event {index}.")
        for field in RUNNERS:
            if field in event:
                runner = event[field]
                require(character(game, team, runner["Runner Roster Loc"]) == runner["Runner Char Id"],
                        f"Runner character/slot disagreement at event {index}.")
        roster(game, 1 - team, event["Pitcher Roster Loc"])
        roster(game, 1 - team, event["Catcher Roster Loc"])
        pitch = event.get("Pitch")
        if pitch:
            require(pitch["Pitcher Team Id"] == 1 - team
                    and pitch["Pitcher Char Id"] == character(game, 1 - team, event["Pitcher Roster Loc"]),
                    f"Pitcher character/slot disagreement at event {index}.")
        fielder = first_fielder(event)
        if fielder:
            require(character(game, 1 - team, fielder["Fielder Roster Location"]) == fielder["Fielder Character"],
                    f"Fielder character/slot disagreement at event {index}.")
            position_name(fielder["Fielder Position"])


IDENTITY = ("CharID", "Superstar", "Captain", "Fielding Hand", "Batting Hand")


def match_slots(before, after):
    """Map each resumed roster slot to its original slot, per team.

    A HUD restart lists each team from its next batter, so the resumed roster is the
    original batting order rotated. Matching the whole order tells duplicates apart
    (NNL teams may use a character twice), which a character ID alone cannot.
    """
    maps = {}
    for team in range(2):
        old, new = ([tuple(roster(g, team, s)[f] for f in IDENTITY) for s in range(9)] for g in (before, after))
        turns = [t for t in range(9) if all(new[s] == old[(s + t) % 9] for s in range(9))]
        require(len(turns) <= 1, f"{SIDES[team]} batting order repeats itself; duplicate characters cannot be told apart.")
        if turns:
            maps[team] = {s: (s + turns[0]) % 9 for s in range(9)}
            continue
        # Not a rotation: characters can still be matched by ID when each appears once.
        old_ids, new_ids = [x[0] for x in old], [x[0] for x in new]
        require(sorted(map(str, old_ids)) == sorted(map(str, new_ids)), f"{SIDES[team]} character sets differ.")
        require(len(set(old_ids)) == 9,
                f"{SIDES[team]} has duplicate characters and the restart's batting order does not match the original.")
        maps[team] = {s: old_ids.index(new_ids[s]) for s in range(9)}
    return maps


NO_REMAP = {team: {slot: slot for slot in range(9)} for team in range(2)}


def state_signature(event, maps=NO_REMAP):
    """Identify pre-play state by original roster slots."""
    batting = event["Half Inning"]
    fields = ("Inning", "Half Inning", "Away Score", "Home Score",
              "Balls", "Strikes", "Outs")
    runners = tuple((key, maps[batting][event[key]["Runner Roster Loc"]], event[key]["Runner Initial Base"])
                    for key in RUNNERS if key in event)
    return (tuple(event[key] for key in fields),
            maps[batting][event["Batter Roster Loc"]],
            maps[1 - batting][event["Pitcher Roster Loc"]],
            maps[1 - batting][event["Catcher Roster Loc"]], runners)


def after_terminal_state(game, event):
    require(ab_code(event["Result of AB"]) != 0, "Cannot infer a clean boundary after an unfinished at-bat.")
    inning, half = event["Inning"], event["Half Inning"]
    outs = event["Outs"] + event["Num Outs During Play"]
    if outs >= 3:
        inning += half
        half = 1 - half
        outs = 0
    return (inning, half, game["Away Score"], game["Home Score"], 0, 0, outs)


def after_pitch_state(event):
    """State after a logged pitch that did not end the at-bat."""
    balls, strikes = event["Balls"], event["Strikes"]
    pitch = event["Pitch"]
    if pitch["Type of Swing"] in (0, "None") and "Contact" not in pitch and not pitch["In Strikezone"]:
        balls += 1
    elif strikes < 2:   # a taken strike, a miss or a foul; a two-strike foul leaves the count alone
        strikes += 1
    return tuple(event[k] for k in ("Inning", "Half Inning", "Away Score", "Home Score")) + (balls, strikes, event["Outs"])


def find_boundary(before, after, maps, resume_event=None):
    target = state_signature(after["Events"][0], maps)
    matches = [i for i, event in enumerate(before["Events"]) if state_signature(event) == target]
    if resume_event is not None:
        require(resume_event in matches, f"--resume-event {resume_event} does not match the restart. "
                f"Matching original events: {matches or 'none'}.")
        return resume_event, "replace_overlap"
    if len(matches) > 1:   # repeated two-strike fouls: a star swing or a tired pitcher can still separate them
        extra = ("Away Stars", "Home Stars", "Pitcher Stamina")
        closer = [i for i in matches if all(before["Events"][i][k] == after["Events"][0][k] for k in extra)]
        matches = closer if len(closer) == 1 else matches
    require(len(matches) <= 1,
            f"The restart matches several pitches with the same count: original events {matches}. "
            "Choose the one the restart began on with --resume-event.")
    if matches:
        return matches[0], "replace_overlap"
    last, start = before["Events"][-1], after["Events"][0]
    state = tuple(start[k] for k in ("Inning", "Half Inning", "Away Score", "Home Score", "Balls", "Strikes", "Outs"))
    if ab_code(last["Result of AB"]) != 0 and state == after_terminal_state(before, last):
        prior_batting = [e for e in before["Events"] if e["Half Inning"] == start["Half Inning"]]
        if prior_batting:
            prior = prior_batting[-1]
            next_slot = (prior["Batter Roster Loc"] + int(ab_code(prior["Result of AB"]) != 0)) % 9
            require(maps[start["Half Inning"]][start["Batter Roster Loc"]] == next_slot,
                    "The scores match, but the resumed batter is not the next batter.")
        expected_runners = []
        if last["Outs"] + last["Num Outs During Play"] < 3:
            for key in RUNNERS:
                if key in last:
                    runner = last[key]
                    base = runner["Runner Result Base"]
                    if runner["Out Type"] in (0, "None") and base in (1, 2, 3):
                        expected_runners.append((f"Runner {base}B", runner["Runner Roster Loc"], base))
        actual_runners = [(key, maps[start["Half Inning"]][start[key]["Runner Roster Loc"]], start[key]["Runner Initial Base"])
                          for key in RUNNERS[1:] if key in start]
        require(sorted(expected_runners) == sorted(actual_runners),
                "The scores match, but the surviving base runners do not.")
        return len(before["Events"]), "append_after_completed_at_bat"
    if ab_code(last["Result of AB"]) == 0 and last.get("Pitch") and state == after_pitch_state(last):
        batting = start["Half Inning"]
        people = [last[f"{role} Roster Loc"] == maps[team][start[f"{role} Roster Loc"]]
                  for role, team in (("Batter", batting), ("Pitcher", 1 - batting), ("Catcher", 1 - batting))]
        require(all(people), "The count matches, but the batter, pitcher or catcher does not.")
        held = sorted((last[k]["Runner Roster Loc"], last[k]["Runner Result Base"]) for k in RUNNERS[1:] if k in last)
        now = sorted((maps[batting][start[k]["Runner Roster Loc"]], start[k]["Runner Initial Base"])
                     for k in RUNNERS[1:] if k in start)
        require(held == now, "The count matches, but the base runners do not.")
        return len(before["Events"]), "append_during_at_bat"
    raise MergeError("Could not establish a unique overlap or a clean continuation. No merged file was written.")


def infer_positions(before, after, removed, overrides, maps):
    """Constrain positions using summaries, both boundary pitchers/catchers and fielders.

    Position history is not serialized completely. The default explicitly assumes
    the HUD restart retained defensive positions; ambiguous assignments are rejected.
    A caller may instead provide the exact positions from the retained HUD.
    """
    team = 1 - removed[0]["Half Inning"]
    candidates = {}
    resumed_slot = {old: new for new, old in maps[team].items()}
    for slot in range(9):
        entry = roster(before, team, slot)
        char = entry["CharID"]
        later = roster(after, team, resumed_slot[slot])
        old_positions = set(position_map(entry["Defensive Stats"]["Batters Per Position"]))
        new_positions = set(position_map(later["Defensive Stats"]["Batters Per Position"]))
        candidates[slot] = old_positions & new_positions
        require(candidates[slot], f"No shared boundary position for {SIDES[team]} character {char!r}.")
    for event in removed:
        for slot, pos in ((event["Pitcher Roster Loc"], "P"), (event["Catcher Roster Loc"], "C")):
            candidates[slot] &= {pos}
        fielder = first_fielder(event)
        if fielder:
            candidates[fielder["Fielder Roster Location"]] &= {position_name(fielder["Fielder Position"])}
    manual = overrides.get(SIDES[team], {}) if overrides else {}
    for slot, position in manual.items():
        require(str(slot).isdigit() and int(slot) in range(9), "Position overrides use original roster slots 0-8.")
        require(position in candidates[int(slot)], "Position override disagrees with recorded boundary evidence.")
        candidates[int(slot)] = {position}
    order = sorted(candidates, key=lambda s: len(candidates[s]))
    solutions = []

    def solve(index, chosen, used):
        if len(solutions) > 1:
            return
        if index == len(order):
            solutions.append(dict(chosen))
            return
        slot = order[index]
        for pos in sorted(candidates[slot] - used):
            chosen[slot] = pos
            solve(index + 1, chosen, used | {pos})
        chosen.pop(slot, None)

    solve(0, {}, set())
    require(len(solutions) == 1,
            "Boundary defensive positions are ambiguous. Supply --positions with the original roster slots and positions from the HUD.")
    return team, solutions[0], "manual_constraints" if manual else "inferred_assuming_restored_positions"


def subtract(entry, group, field, amount, corrections, label):
    if not amount:
        return
    require(entry[group][field] >= amount, f"Cannot subtract {amount} from {label}/{group}/{field}.")
    entry[group][field] -= amount
    corrections.append({"roster": label, "group": group, "field": field, "subtract": amount})


def subtract_position(entry, field, pos, amount, corrections, label):
    if not amount:
        return
    values = position_map(entry["Defensive Stats"][field])
    require(values.get(pos, 0) >= amount, f"Position counter underflow: {label}/{field}/{pos}.")
    values[pos] -= amount
    entry["Defensive Stats"][field] = position_array(values)
    corrections.append({"roster": label, "group": "Defensive Stats", "field": field,
                        "position": pos, "subtract": amount})


def rollback(before, after, boundary, overrides, maps):
    result = copy.deepcopy(before)
    removed = before["Events"][boundary:]
    corrections, position_info = [], None
    if not removed:
        return result, corrections, position_info
    first = removed[0]
    batting, defending = first["Half Inning"], 1 - first["Half Inning"]
    require(all((e["Inning"], e["Half Inning"], e["Batter Roster Loc"], e["Pitcher Roster Loc"])
                == (first["Inning"], batting, first["Batter Roster Loc"], first["Pitcher Roster Loc"])
                for e in removed),
            "Automatic rollback currently supports pitches within one at-bat with one pitcher. Multiple at-bats/pitchers need a richer HUD snapshot.")
    terminal_events = [e for e in removed if ab_code(e["Result of AB"]) != 0]
    require(len(terminal_events) <= 1 and (not terminal_events or terminal_events[0] is removed[-1]),
            "Unexpected terminal events in the discarded suffix.")
    if terminal_events:
        _, positions, method = infer_positions(before, after, removed, overrides, maps)
        position_info = {"team": SIDES[defending], "original_slots": positions, "method": method}
        completed = sum(ab_code(e["Result of AB"]) != 0
                        for e in before["Events"] if e["Half Inning"] == batting)
        counted = [sum(position_map(roster(before, defending, s)["Defensive Stats"]["Batters Per Position"]).values())
                   for s in range(9)]
        require(all(n == completed for n in counted),
                "Cannot establish whether the crash tracker included its final batter in position counters.")
    for event in removed:
        require(event["RBI"] == 0 and not any(event[k]["Runner Result Base"] == 4 for k in RUNNERS if k in event),
                "A discarded play scored runs; pitcher responsibility cannot be reconstructed safely from these two statfiles.")
        require(all(event[k]["Steal"] in (0, "None") for k in RUNNERS if k in event),
                "A discarded play contains a steal; an exact counter snapshot is needed.")
        require(all(event[k]["Out Type"] in (0, "None") for k in RUNNERS[1:] if k in event),
                "A discarded play records an out on a base runner; automatic rollback is not supported.")
        code = ab_code(event["Result of AB"])
        require(code in (0, 1, 5, 6, 16),
                f"Rollback of {AB_LABELS[code]!r} needs additional stat-update rules; no output was written.")
        require(event["Num Outs During Play"] == (1 if code else 0), "Unexpected out count in discarded play.")
        batter_slot, pitcher_slot = event["Batter Roster Loc"], event["Pitcher Roster Loc"]
        batter = roster(result, batting, batter_slot)
        pitcher = roster(result, defending, pitcher_slot)
        batter_label, pitcher_label = roster_key(batting, batter_slot), roster_key(defending, pitcher_slot)
        pitch = event.get("Pitch")
        require(pitch is not None, "Rollback of an event without a pitch needs a HUD snapshot.")
        require(pitch["Type of Swing"] not in (3, "Star"),
                "A discarded star swing has counters not fully specified by the log; automatic rollback is not supported.")
        subtract(pitcher, "Defensive Stats", "Pitches Thrown", 1, corrections, pitcher_label)
        subtract(pitcher, "Defensive Stats", "Star Pitches Thrown", int(bool(pitch["Star Pitch"])), corrections, pitcher_label)
        if code:
            subtract(batter, "Offensive Stats", "At Bats", 1, corrections, batter_label)
            subtract(pitcher, "Defensive Stats", "Batters Faced", 1, corrections, pitcher_label)
            subtract(pitcher, "Defensive Stats", "Outs Pitched", 1, corrections, pitcher_label)
            if code == 1:
                subtract(batter, "Offensive Stats", "Strikeouts", 1, corrections, batter_label)
                subtract(pitcher, "Defensive Stats", "Strikeouts", 1, corrections, pitcher_label)
            for slot, pos in positions.items():
                entry, label = roster(result, defending, slot), roster_key(defending, slot)
                subtract_position(entry, "Batters Per Position", pos, 1, corrections, label)
                subtract_position(entry, "Batter Outs Per Position", pos, 1, corrections, label)
            if code in (5, 6, 16):
                fielder = first_fielder(event)
                require(fielder is not None, "The discarded catch has no recorded fielder.")
                slot = fielder["Fielder Roster Location"]
                entry, label = roster(result, defending, slot), roster_key(defending, slot)
                require(entry["Defensive Stats"]["Big Plays"] == 0,
                        "The discarded catcher's Big Plays contribution is not recoverable from the event; use an exact HUD stat snapshot.")
                subtract_position(entry, "Outs Per Position", position_name(fielder["Fielder Position"]), 1, corrections, label)
    return result, corrections, position_info


def remap_events(after, maps):
    events = copy.deepcopy(after["Events"])
    for event in events:
        batting, defending = event["Half Inning"], 1 - event["Half Inning"]
        event["Batter Roster Loc"] = maps[batting][event["Batter Roster Loc"]]
        for field in ("Pitcher Roster Loc", "Catcher Roster Loc"):
            event[field] = maps[defending][event[field]]
        for key in RUNNERS:
            if key in event:
                event[key]["Runner Roster Loc"] = maps[batting][event[key]["Runner Roster Loc"]]
        fielder = first_fielder(event)
        if fielder:
            fielder["Fielder Roster Location"] = maps[defending][fielder["Fielder Roster Location"]]
    return events


def count_events(events):
    calculated = {}
    for team in range(2):
        for slot in range(9):
            calculated[(team, slot)] = {"Offensive Stats": Counter(), "Defensive Stats": Counter()}
    for event in events:
        batting, defending = event["Half Inning"], 1 - event["Half Inning"]
        offense = calculated[(batting, event["Batter Roster Loc"])]["Offensive Stats"]
        defense = calculated[(defending, event["Pitcher Roster Loc"])]["Defensive Stats"]
        code = ab_code(event["Result of AB"])
        offense["RBI"] += event["RBI"]
        if code in range(7, 11):
            offense["Hits"] += 1
            offense[{7: "Singles", 8: "Doubles", 9: "Triples", 10: "Homeruns"}[code]] += 1
            defense["Hits Allowed"] += 1
            defense["HRs Allowed"] += code == 10
        if code in (1, 2, 3):
            offense[{1: "Strikeouts", 2: "Walks (4 Balls)", 3: "Walks (Hit)"}[code]] += 1
            defense[{1: "Strikeouts", 2: "Batters Walked", 3: "Batters Hit"}[code]] += 1
        defense["Outs Pitched"] += event["Num Outs During Play"]
        if event.get("Pitch"):
            defense["Pitches Thrown"] += 1
            defense["Star Pitches Thrown"] += int(bool(event["Pitch"]["Star Pitch"]))
    return calculated


def validate_counters(game, finished=False):
    """Cross-check independently countable statistics against the event log.

    Before Rio 2.3.0 the last at-bat of a finished game was often left out of the summary
    (24 of 100 complete NNL Season 10 games). That one gap is accepted for a finished game.
    Returns the number of checks and the fields missing the last at-bat.
    """
    calculated = count_events(game["Events"])
    last = count_events(game["Events"][-1:])
    short = []
    checks = {"Offensive Stats": ("Hits", "Singles", "Doubles", "Triples", "Homeruns", "RBI", "Strikeouts", "Walks (4 Balls)", "Walks (Hit)"),
              "Defensive Stats": ("Pitches Thrown", "Star Pitches Thrown", "Outs Pitched", "Strikeouts", "Batters Walked", "Batters Hit")}
    for (team, slot), groups in calculated.items():
        entry = roster(game, team, slot)
        for group, fields in checks.items():
            for field in fields:
                missing = groups[group][field] - entry[group][field]
                if finished and missing > 0 and missing == last[(team, slot)][group][field]:
                    short.append(f"{roster_key(team, slot)}/{group}/{field}")
                    continue
                require(missing == 0,
                        f"Event/counter disagreement: {roster_key(team, slot)}/{group}/{field}: summary {entry[group][field]}, events {groups[group][field]}.")
        require(entry["Offensive Stats"]["Hits"] == sum(entry["Offensive Stats"][k] for k in ("Singles", "Doubles", "Triples", "Homeruns")), "Hit breakdown mismatch.")
    return sum(len(fields) for fields in checks.values()) * 18 + 18, short


def drop_unlogged_pitch(before):
    """Remove a pitch that was in progress at the crash from the crash summary.

    Rio counts a pitch when it is thrown but logs it when the play ends, so a crash during a play
    leaves the summary one pitch ahead of the log. The restart replays that pitch.
    Returns (game, corrections, warning); the game is unchanged when there is no such pitch.
    """
    logged = count_events(before["Events"])
    ahead = [(key, roster(before, *key)["Defensive Stats"]["Pitches Thrown"] - groups["Defensive Stats"]["Pitches Thrown"])
             for key, groups in logged.items()]
    ahead = [(key, n) for key, n in ahead if n]
    if len(ahead) != 1 or ahead[0][1] != 1:
        return before, [], None         # validate_counters accepts or reports it
    (team, slot), _ = ahead[0]
    game, corrections = copy.deepcopy(before), []
    label = roster_key(team, slot)
    pitcher = roster(game, team, slot)
    subtract(pitcher, "Defensive Stats", "Pitches Thrown", 1, corrections, label)
    star = pitcher["Defensive Stats"]["Star Pitches Thrown"] - logged[team, slot]["Defensive Stats"]["Star Pitches Thrown"]
    require(star in (0, 1), "The crash summary has star pitches the play log does not.")
    subtract(pitcher, "Defensive Stats", "Star Pitches Thrown", star, corrections, label)
    # At-bat totals must match the log, which shows that the play's result had not been counted yet.
    completed = sum(ab_code(e["Result of AB"]) != 0 for e in before["Events"] if e["Half Inning"] == 1 - team)
    entries = [(roster_key(team, s), roster(game, team, s)) for s in range(9)]
    require(sum(e["Defensive Stats"]["Batters Faced"] for _, e in entries) == completed,
            "The crash summary counted part of a play that the log does not have.")
    # Fielding outs are credited during the play. They can only be told apart when no out was logged before it.
    if any(e["Num Outs During Play"] for e in before["Events"] if e["Half Inning"] == 1 - team):
        return game, corrections, ("The crash happened during a play. If that play had already credited a fielder with an out "
                                   "or a big play, it is still counted; the files cannot show it.")
    for name, entry in entries:
        subtract(entry, "Defensive Stats", "Big Plays", entry["Defensive Stats"]["Big Plays"], corrections, name)
        for pos, n in position_map(entry["Defensive Stats"]["Outs Per Position"]).items():
            subtract_position(entry, "Outs Per Position", pos, n, corrections, name)
    return game, corrections, None


def merge_games(before, after, *, positions=None, game_id=None, resume_event=None):
    """Return (Rio JSON object, audit JSON object). Does not modify either input."""
    validate_game(before)
    validate_game(after)
    if positions is not None:
        require(isinstance(positions, dict) and set(positions) <= set(SIDES)
                and all(isinstance(v, dict) for v in positions.values()),
                'Position overrides must be an object such as {"Away": {"7": "RF", "8": "LF"}}.')
        for values in positions.values():
            require(all(str(k).isdigit() and int(k) in range(9) and v in POSITIONS
                        for k, v in values.items()), "Invalid position override.")
    def session_time(value):
        require(isinstance(value, str), "Date values must be strings.")
        try:
            return int(value) if value.isdigit() else datetime.strptime(value, "%a %b %d %H:%M:%S %Y").timestamp()
        except (ValueError, OverflowError, OSError) as exc:
            raise MergeError(f"Invalid session date {value!r}.") from exc
    times = [session_time(g[k]) for g, k in ((before, "Date - Start"), (before, "Date - End"),
                                            (after, "Date - Start"), (after, "Date - End"))]
    require(times == sorted(times), "The two sessions' start/end dates are out of order.")
    require(type(before["StadiumID"]) == type(after["StadiumID"]),
            "Use two coded files or two decoded files, not one of each.")
    for field in ("Away Player", "Home Player", "StadiumID", "TagSetID", "Netplay", "Version", "Innings Selected"):
        require(before[field] == after[field], f"The sessions differ in {field}; they cannot be merged.")
    require(before["Quitter Team"] in (2, "Crash"), "The first input must be the crash file.")
    require(after["Quitter Team"] in (255, "None"), "The second input must be the completed resumed file.")
    require(before["Loaded from HUD"] == 0 and after["Loaded from HUD"] == 1,
            "Expected an original crash followed by a HUD-loaded completion.")
    start = before["Events"][0]
    require((start["Inning"], start["Half Inning"], start["Away Score"], start["Home Score"]) == (1, 0, 0, 0),
            "The first file does not contain the beginning of the game.")
    maps = match_slots(before, after)
    for team in range(2):
        for slot, original in maps[team].items():
            old, new = roster(before, team, original), roster(after, team, slot)
            for field in IDENTITY:
                require(old[field] == new[field], f"{SIDES[team]} {old['CharID']!r} differs in {field}.")
    before, unlogged, warning = drop_unlogged_pitch(before)
    validate_counters(before)
    validate_counters(after, finished=True)
    boundary, mode = find_boundary(before, after, maps, resume_event)
    result, corrections, position_info = rollback(before, after, boundary, positions, maps)
    events = remap_events(after, maps)
    for team in range(2):
        for slot in range(9):
            dest = roster(result, team, maps[team][slot])
            source = roster(after, team, slot)
            for field in OFFENSE:
                dest["Offensive Stats"][field] += source["Offensive Stats"][field]
            for field in DEFENSE_COUNTS:
                dest["Defensive Stats"][field] += source["Defensive Stats"][field]
            dest["Defensive Stats"]["Stamina"] = source["Defensive Stats"]["Stamina"]
            dest["Defensive Stats"]["Was Pitcher"] = max(dest["Defensive Stats"]["Was Pitcher"], source["Defensive Stats"]["Was Pitcher"])
            for field in POSITION_COUNTS:
                values = Counter(position_map(dest["Defensive Stats"][field]))
                values.update(position_map(source["Defensive Stats"][field]))
                dest["Defensive Stats"][field] = position_array(values)
    result["Events"] = copy.deepcopy(before["Events"][:boundary]) + events
    for index, event in enumerate(result["Events"]):
        event["Event Num"] = index
    for field in ("Date - End", "Away Score", "Home Score", "Innings Played", "Average Ping", "Lag Spikes", "Quitter Team"):
        result[field] = after[field]
    result["Loaded from HUD"] = 0
    if game_id is not None:
        new_id = str(game_id).replace(",", "")
        require(valid_game_id(new_id, before["Version"]), "Game ID must be 32-bit decimal for Rio 2.2 or 52-bit lowercase hex for 2.3.")
        result["GameID"] = f"{int(new_id):,}" if before["Version"].startswith("2.2.") else new_id
    validate_game(result)
    count, short = validate_counters(result, finished=True)
    final = result["Events"][-1]
    last_runs = sum(final[k]["Runner Result Base"] == 4 for k in RUNNERS if k in final)
    for team in range(2):
        allowed = sum(roster(result, team, s)["Defensive Stats"]["Runs Allowed"] for s in range(9))
        gap = result[f"{SIDES[1-team]} Score"] - allowed
        require(gap == 0 or (gap == last_runs and final["Half Inning"] == 1 - team), "Pitcher runs allowed disagree with the full-game score.")
    report = {
        "status": "merged", "format": "coded" if type(result["StadiumID"]) is int else "decoded",
        "original_game_id": before["GameID"], "resumed_game_id": after["GameID"],
        "output_game_id": result["GameID"], "players": [result["Away Player"], result["Home Player"]],
        "final_score": {side: result[f"{side} Score"] for side in SIDES},
        "boundary": {"mode": mode, "original_events": len(before["Events"]),
                     "resumed_events": len(after["Events"]), "kept_original_events": boundary,
                     "discarded_original_event_numbers": list(range(boundary, len(before["Events"]))),
                     "merged_events": len(result["Events"]),
                     "discarded_results": [e["Result of AB"] for e in before["Events"][boundary:]],
                     "resumed_first_result": after["Events"][0]["Result of AB"]},
        "resumed_to_original_roster_slots": {SIDES[t]: maps[t] for t in range(2)},
        "unlogged_pitch_at_crash": unlogged,
        "subtracted_statistics": corrections, "boundary_positions": position_info,
        "independent_counter_checks": count,
        "summary_fields_missing_last_at_bat": short,
        "metadata_policy": {"GameID": "original ID, unless explicitly overridden",
                            "Date - Start": "original session", "Date - End": "resumed session",
                            "Stamina": "latest value per character", "Was Pitcher": "true if either session says true",
                            "Loaded from HUD": "0, because the combined history starts at the beginning",
                            "Average Ping and Lag Spikes": "copied from resumed session; whole-game measurements are unavailable"},
        "review_notes": [
            "For rollback, boundary defensive positions are inferred assuming the HUD restart retained positions; full position history is not in these statfiles. Use --positions to constrain them from the HUD when available.",
            "Network metrics are retained from the resumed session, not reconstructed for the whole game.",
            "The output has been validated locally; website/database acceptance is outside this tool's scope.",
        ] + ([warning] if warning else []),
    }
    return result, report


def load_json(path):
    try:
        def reject_nonfinite(value):
            raise MergeError(f"Non-finite JSON number: {value}")
        return json.loads(Path(path).read_text(encoding="utf-8-sig"), parse_constant=reject_nonfinite)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise MergeError(f"Cannot read {path}: {exc}") from exc


def default_output(before, after):
    try:
        date = after["Date - End"]
        stamp = (datetime.fromtimestamp(int(date)) if date.isdigit()
                 else datetime.strptime(date, "%a %b %d %H:%M:%S %Y")).strftime("%Y%m%dT%H%M%S")
    except (ValueError, OverflowError, OSError):
        stamp = "merged"
    players = ["".join(c for c in before[f"{side} Player"] if c.isalnum() or c in "_-.") for side in SIDES]
    prefix = "" if type(before["StadiumID"]) is int else "decoded."
    return Path(f"{prefix}{stamp}_{players[0]}-Vs-{players[1]}_{before['GameID'].replace(',', '')}.json")


def write_outputs(output, report_path, result, report):
    require(output.resolve() != report_path.resolve(), "Output and report paths must differ.")
    require(not output.exists() and not report_path.exists(),
            "Output/report already exists. Choose a new filename; this tool never overwrites files.")
    for path in (output, report_path):
        path.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation protects against accidental replacement even if a file
    # appears between the existence check and the actual write.
    payload = json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    report["output_sha256"] = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    with report_path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False, allow_nan=False)
        handle.write("\n")
    with output.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(payload)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", metavar="JSON", help="crash file, then completed resumed file")
    parser.add_argument("-o", "--output", type=Path, help="merged JSON path; defaults to a normal Rio filename in the current folder")
    parser.add_argument("--report", type=Path, help="audit JSON path; defaults to OUTPUT.merge-report.json")
    parser.add_argument("--positions", type=Path, help='optional JSON such as {"Away": {"7": "RF", "8": "LF"}}, using original slots')
    parser.add_argument("--resume-event", type=int, help="original event number the restart began on, when several match")
    parser.add_argument("--game-id", help="override the preserved original game ID")
    args = parser.parse_args(argv)
    try:
        files = args.files
        if not files and sys.stdin.isatty():
            print("Project Rio crash merger — enter or paste the two file paths.")
            files = [input("Crash JSON: ").strip().strip('"'), input("Completed resumed JSON: ").strip().strip('"')]
        require(len(files) == 2, "Provide exactly two paths: crash.json resumed.json.")
        before, after = (load_json(p) for p in files)
        result, report = merge_games(before, after, positions=load_json(args.positions) if args.positions else None, game_id=args.game_id,
                                     resume_event=args.resume_event)
        output = args.output or default_output(result, after)
        report_path = args.report or output.with_suffix(".merge-report.json")
        source_paths = {Path(p).resolve() for p in files}
        require(output.resolve() not in source_paths and report_path.resolve() not in source_paths, "Output cannot replace an input file.")
        report["inputs"] = [{"path": str(Path(p).resolve()), "sha256": hashlib.sha256(Path(p).read_bytes()).hexdigest()} for p in files]
        write_outputs(output, report_path, result, report)
        score = f"{result['Away Score']}-{result['Home Score']}"
        print(f"Merged {result['Away Player']} vs {result['Home Player']}: {score}; {len(result['Events'])} events.")
        print(f"Replaced {len(before['Events']) - report['boundary']['kept_original_events']} overlapping original event(s).")
        print(f"Statfile: {output.resolve()}")
        print(f"Review report: {report_path.resolve()}")
        if report["unlogged_pitch_at_crash"]:
            print("The crash came during a pitch Rio had not logged; it was removed, since the restart replays it.")
        if report["summary_fields_missing_last_at_bat"]:
            print("Rio left the last at-bat out of the box score; it is kept as Rio wrote it (see the report).")
        if report["boundary_positions"]:
            print("Review the report's boundary-position assumptions before uploading.")
        return 0
    except (MergeError, KeyError, TypeError, OSError) as exc:
        print(f"Merge stopped: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

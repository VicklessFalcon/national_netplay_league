# Project Rio crash merger

This standalone Python tool merges an original crash statfile and its completed HUD restart into one Rio-format JSON file. It was built against a real Project Rio 2.2.0 game: VicklessFalcon versus Buffcat70, final score **18–8**. It accepts Rio 2.2 and 2.3 files, but no real 2.3 crash has been tried.

It needs Python 3.10 or later and uses only the standard library. No packages, database, website connection, or uploads are required.

## Use it

Keep `merge_rio.py` wherever convenient. In a terminal in that folder, run:

```powershell
python merge_rio.py "C:\path\crash.json" "C:\path\resumed.json" -o "C:\path\merged.json"
```

Alternatively, run `python merge_rio.py` with no arguments in an interactive terminal. It prompts for the two paths. A normal Rio filename is generated in the current folder when `-o` is omitted.

The **first** input is the original file with `Quitter Team: 2` (`Crash` in decoded form). The **second** is the completed restart with `Loaded from HUD: 1` and `Quitter Team: 255` (`None` in decoded form). The restart filename may look like an ordinary completed game; it does not need a `crash.` prefix.

Use two coded files, or two decoded files. Mixing the two representations is rejected. Coded output preserves the machine-readable values used in the original coded statfiles.

You receive two files:

- `merged.json`: the game statfile, with the same 19 top-level fields and 18 roster entries as the examples. This is the file to supply to your league's upload process.
- `merged.merge-report.json`: a separate audit of the boundary, removed counters, roster mapping, assumptions, and source/output hashes. Review this locally; it is not a statfile.

Neither input is changed. Existing outputs are never overwritten; use a new output filename when rerunning.

## Supplied game

The four input files are in `tests/fixtures`.

The crash recorded 119 events. The restart recorded 68. Both contain the pitch beginning in the bottom of the fifth inning, at 8–6, with two outs and two strikes. The crash version records a foul catch; the completed restart records a strikeout. The merger keeps original events 0–117, replaces original event 118 with the restart's first pitch, and appends the remaining restart events. The final log contains **186 events**, numbered 0–185.

| Full-game total | Away: VicklessFalcon | Home: Buffcat70 |
| --- | ---: | ---: |
| Runs | 18 | 8 |
| At-bats | 42 | 30 |
| Hits | 23 | 10 |
| Pitches thrown | 80 | 106 |
| Outs pitched | 21 | 21 |

These totals include the boundary correction. Simply adding the two summaries would count the replayed pitch, at-bat, batter faced, and out twice. It would also leave a putout credited to Bowser for the discarded foul catch.

## Merge rules

- Match characters by **team and place in the batting order**, preserving the original roster order. A restart lists each team from its next batter, so its order is the original order rotated. This tells apart duplicate characters on one team, as NNL allows.
- Remap every resumed batter, pitcher, catcher, runner, and first-fielder roster reference to that original order.
- Find the restart boundary using inning, half, score, count, outs, and character identities. Play outcomes are deliberately excluded because a desync can give the same starting state two different outcomes.
- Use the restart's play history at an overlapping boundary. Correct the original summary counters for supported discarded plays before adding the restart's counters.
- Add cumulative offense, pitching and position statistics. Keep the latest stamina value and retain `Was Pitcher` if either segment marks the character as a pitcher.
- Preserve the original game ID/start time. Use the restart's end time, final score and innings played. Set `Loaded from HUD` to zero because the combined log now begins at the game's start, and retain the restart's completed-game quitter value.
- Keep the restart's ping and lag metrics. These are session measurements; exact whole-game network measurements are not available in the files.
- Validate character references, sequential events, hit breakdowns, pitch/out/strikeout/walk/RBI counters and total runs allowed. Inputs with inconsistent independently checked counters are rejected, with one exception: before Rio 2.3.0 a finished game's last at-bat was often left out of the box score. It is kept as Rio wrote it and listed in the report.

If the restart matches several identical pitches (repeated two-strike fouls), the merger lists them; choose one with `--resume-event N`.

The original ID can be changed explicitly with `--game-id 123456789`. Changing the ID is optional and does not change the game statistics.

## Position evidence and supported cases

The statfiles do not contain the complete defensive-position history. For the supplied pair, intersecting both segments' position summaries with the recorded boundary pitcher, catcher and fielder gives one possible assignment. The default assumes the HUD restart retained those defensive positions. This assumption is recorded explicitly in the audit, rather than presented as a directly recorded full-field snapshot.

If you retained the HUD, you can provide position constraints with `--positions positions.json`. Use the **original file's roster slots**, for example:

```json
{
  "Away": {
    "7": "RF",
    "8": "LF"
  }
}
```

The merger verifies these constraints against the recorded evidence. This option supplies positions only; it cannot restore missing gameplay statistics.

This version supports a uniquely matched replay boundary within one at-bat with one pitcher: ordinary nonterminal pitches, strikeouts and simple non-scoring catches, including the supplied foul catch. It also supports a clean continuation after a completed at-bat when the post-play state, batter and surviving runners agree.

It stops with an explanation for uncertain or unsupported cases: ambiguous positions, missing beginning of the game, mixed formats, changed rosters/settings, unsupported Rio versions, counter inconsistencies, or rollback involving scoring, steals, star swings, multiple at-bats/pitchers, or an uncertain Big Plays award. Those cases need a retained HUD snapshot or additional reconciliation rules. It does not write a speculative completed statfile.

This is a local reconstruction for the league. Uploading a merged file to the Rio database has not been tested; NNL stats read it from `data/merged_games/`.

## Verification and source

Run the regression suite from the tool's folder:

```powershell
python -m unittest discover -s tests -v
```

The tests cover the real crash in both representations, every pair of characters turned into duplicates, a missing last at-bat, 2.3 game IDs, and a simulated crash after every at-bat of the real game with duplicates on both teams (72 of 74 merge back exactly; the other 2 are refused). They also cover a second real crash, described below, and a simulated crash during every pitch (181 of 185 merge back exactly; the other 4 are refused).

## A crash during a pitch

In Buffcat70 at Cezarito (2–11), the game crashed during its third pitch and restarted on that same pitch. Rio had already counted the pitch, and an out for the third baseman, in the crash file's box score, but had not logged the play. The merger removes what that unfinished pitch added, keeps the two logged pitches, and appends the restart's 153 events. The report lists each removal under `unlogged_pitch_at_crash`.

If an earlier play in the crash file already recorded an out, the files can't show whether the unfinished play credited a fielder. The merger then leaves the fielding outs alone and says so in the report.

The original implementation was informed by Project Rio's exact 2.2.0 release, commit `24154dd7b362fb215e1f8756e70a2821d4073825`: [stat tracker](https://github.com/ProjectRio/ProjectRio/blob/24154dd7b362fb215e1f8756e70a2821d4073825/Source/Core/Core/MSB_StatTracker.cpp), [tracker types and counters](https://github.com/ProjectRio/ProjectRio/blob/24154dd7b362fb215e1f8756e70a2821d4073825/Source/Core/Core/MSB_StatTracker.h), and [HUD state loader](https://github.com/ProjectRio/ProjectRio/blob/24154dd7b362fb215e1f8756e70a2821d4073825/Source/Core/Core/MSB_HUDStateLoader.cpp). This tool is independent Python code and does not require that source checkout or the local Pyrio package.

# National Netplay League (NNL)

League recap for the National Netplay League, a Mario Superstar Baseball netplay league on Project Rio (Superstars On, auction-drafted rosters with duplicate characters, MLB-style rules).

- `index.html`: the recap page (standings, run value, clutch, approach, star swings, pitching, characters, greatest seasons and awards, stadiums, rivalries, fielding, season trends, training, player reports). Open it through a web server or GitHub Pages; it loads `data/data.json`.
- `stats.html`: Season 10 stats page (league leaders and a sortable table of every character season, Alex's spreadsheet columns). Loads `data/stats.json`, built by `analysis/season_stats.py` (`python -I analysis/season_stats.py 233 S10`, reads the clean Rio layer).
- `merge/`: merges a crashed game's two stat files into one (see `merge/README.md`).
- `data/merged_games/<season>/`: merged games, one Rio stat file each. `season_stats.py` adds them to that season's stats page through `analysis/stat_files.py`, which refuses a file whose box score, play log and score don't agree, or that the database may already have. The recap page (`data.json`) doesn't include them yet.
- `data/data.json`: everything the recap page shows, built by the analysis scripts.
- `analysis/`: Python scripts that build the data from a Project Rio database Parquet export.

## Scope
Official NNL game modes only: Season 4, 5, 6, 7, 7 Playoffs, 8, 9 and 10. Training modes (friendlies) appear only in the Training section.
Champions: Season 7 has its own playoff mode; for other seasons the final is the last series played in the official mode.

## Conventions
- Duplicates: when a team rosters the same character twice, the one batting first in a game is Character-1, the second Character-2.
- Bowser R: a right-handed Bowser is its own character ("Bowser R"); left-handed Bowser is the default "Bowser".
- Rio 1.9.x games (most of Season 4) record batter, pitcher and fielder ids on the wrong team in the pitch logs; `base.py` remaps them by roster slot. Box scores are unaffected.

## Add a crashed game
```
python merge/merge_rio.py crash.json resumed.json -o data/merged_games/S10/<name>.json --report merge/reports/<name>.json
python -I analysis/season_stats.py 233 S10
```
A finished game that Rio saved as a `quit` file with a 0-0 score needs only its header filled in: use `python merge/fix_header.py quit.json -o <same paths>` for the first command.

If a player picked the wrong colour, add `"CountAs"` to the merged file (see the top of `analysis/stat_files.py`). If the database later gets the same game, the second command stops and says so; delete the merged file, or follow its message.

## Rebuild
Needs Python 3 with `duckdb`, `pyarrow`, `pandas`, `numpy`, `scikit-learn`. Set `D` in `base.py` and `training.py` to the folder holding the Rio Parquet export, then run in order:

```
python analysis/base.py
python analysis/core.py
python analysis/runs.py
python analysis/xcontact.py
python analysis/approach.py
python analysis/extras.py
python analysis/training.py
python analysis/char_seasons.py
python analysis/stadiums.py
python analysis/build_data.py
```

`build_data.py` writes `data.json`; copy it to `data/data.json`.

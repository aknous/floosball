# Season 18 — Preseason Simulation

_Generated 2026-12-07 from 25 runs of `tools_preseason.py`. Raw: `docs/season18_runs.json`._

## Method
- Prod snapshot taken at season 18, week 0: schedule generated (448 games, none played), offseason complete, all 32 rosters full (192 rostered).
- Each run plays the regular season and playoffs to the Floos Bowl in `--timing=fast` from an identical copy, so the spread is the sim's own variance.
- Checks: every team played exactly 28 games in every run; league mean 14.00 wins.

## Floos Bowl by run

| Run | Result |
|---:|---|
| 1 | Strangers def. Raccoons 24-17 |
| 2 | Strangers def. Curd 24-17 |
| 3 | Strangers def. Tuesdays 31-10 |
| 4 | Strangers def. Raccoons 34-10 |
| 5 | Strangers def. Raccoons 51-17 |
| 6 | Strangers def. Raccoons 38-24 |
| 7 | Strangers def. Curd 26-15 |
| 8 | Strangers def. Jetskis 29-16 |
| 9 | Strangers def. Raccoons 34-33 |
| 10 | Caddies def. Raccoons 29-27 |
| 11 | Caddies def. Raccoons 41-38 |
| 12 | Strangers def. Tuesdays 38-0 |
| 13 | Buffalo def. Beans 45-14 |
| 14 | Broads def. Raccoons 26-20 |
| 15 | Strangers def. Curd 37-20 |
| 16 | Curd def. Strangers 20-17 |
| 17 | Normals def. Tuesdays 9-6 |
| 18 | Strangers def. Extras 27-13 |
| 19 | Strangers def. Raccoons 29-3 |
| 20 | Strangers def. Jetskis 30-24 |
| 21 | Strangers def. Tuesdays 24-21 |
| 22 | Raccoons def. Strangers 29-27 |
| 23 | Normals def. Tuesdays 29-16 |
| 24 | Strangers def. Raccoons 28-14 |
| 25 | Strangers def. Jetskis 30-17 |

## Title odds

| Team | Titles | Title% | Reached the Bowl |
|---|---:|---:|---:|
| Strangers | 17 | 68% | 19 |
| Caddies | 2 | 8% | 2 |
| Normals | 2 | 8% | 2 |
| Buffalo | 1 | 4% | 1 |
| Broads | 1 | 4% | 1 |
| Curd | 1 | 4% | 4 |
| Raccoons | 1 | 4% | 11 |
| Tuesdays | 0 | 0% | 5 |
| Jetskis | 0 | 0% | 3 |
| Beans | 0 | 0% | 1 |

## Average wins

| Team | Avg | SD | Min | Max | Roster avg |
|---|---:|---:|---:|---:|---:|
| Strangers | 22.8 | 1.36 | 20 | 26 | 88.5 |
| Tuesdays | 19.4 | 2.00 | 14 | 23 | 86.2 |
| Jetskis | 19.0 | 1.95 | 14 | 22 | 85.7 |
| Raccoons | 18.8 | 2.26 | 15 | 24 | 84.2 |
| Sodas | 18.7 | 1.80 | 15 | 22 | 82.3 |
| Phones | 18.4 | 1.62 | 15 | 21 | 83.2 |
| Curd | 16.9 | 2.83 | 8 | 21 | 84.7 |
| Dry Heat | 16.8 | 2.29 | 11 | 23 | 85.3 |
| Normals | 16.6 | 1.65 | 12 | 19 | 82.7 |
| Caddies | 15.8 | 1.80 | 12 | 20 | 81.0 |
| Beans | 15.8 | 1.94 | 13 | 20 | 81.7 |
| Buffalo | 15.5 | 2.12 | 12 | 22 | 82.8 |
| Trains | 15.5 | 1.98 | 11 | 20 | 83.2 |
| Pops | 15.2 | 1.80 | 12 | 19 | 81.7 |
| Extras | 15.0 | 2.20 | 12 | 21 | 80.7 |
| Rhyme | 15.0 | 2.23 | 12 | 21 | 81.2 |
| Broads | 14.4 | 1.52 | 12 | 17 | 81.5 |
| Residents | 14.3 | 1.32 | 12 | 18 | 82.7 |
| Classics | 14.1 | 2.02 | 11 | 19 | 79.8 |
| Midnights | 13.9 | 1.85 | 10 | 17 | 82.0 |
| Melons | 13.7 | 1.34 | 11 | 17 | 84.2 |
| Oysters | 13.6 | 1.65 | 10 | 16 | 83.3 |
| Monuments | 13.4 | 1.23 | 10 | 17 | 82.3 |
| Sand Dollars | 11.9 | 1.68 | 9 | 16 | 81.0 |
| Exoticos | 11.5 | 2.58 | 7 | 16 | 84.5 |
| Cranes | 10.2 | 1.83 | 6 | 13 | 82.8 |
| Bees | 8.4 | 2.38 | 5 | 13 | 79.2 |
| Pinecones | 8.0 | 2.55 | 3 | 13 | 81.0 |
| Rocks | 7.6 | 1.92 | 3 | 11 | 80.5 |
| Slippers | 7.3 | 2.01 | 3 | 11 | 82.2 |
| Waffles | 6.9 | 2.63 | 2 | 12 | 76.2 |
| Grillmeisters | 3.5 | 1.55 | 1 | 8 | 78.8 |

Roster avg = mean `player_rating` of the six rostered starters at the snapshot.

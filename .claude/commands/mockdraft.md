---
description: Mock the upcoming rookie draft from a prod snapshot, as an average-scouting analyst (Cassian), and print a Discord-ready post
argument-hint: [optional: analyst name, or "first N picks"; defaults to Cassian and all picks]
---

Mock the rookie draft prod is about to run, and give the owner a post ready to paste into
Discord. Focus: $ARGUMENTS

The mock runs **the real draft code** (draft order, traded picks, need, team plans,
the superstar lock, the no-kicker rule). The one change: every team reads every player
through one "analyst" with **average scouting**, the league average of every front office's
own scouting vision, with no per-team scouting error or prospect belief. So it is the
analyst's guess at how teams will pick, not any team's internal board. That is what the
post's disclaimer says.

## When

In the offseason, **before the rookie draft** (`rookie_draft` not yet in
`simulation_state.offseason_completed_steps`). Ideally after step 3 (re-signs), since
who walks feeds each team's plan. The tool refuses a snapshot from after the draft.

## 1. Snapshot prod

The live DB has a write-ahead log, so copy it with SQLite's backup API on the machine,
then download and delete the copy. Never `sftp get` the live file directly.

```bash
mkdir -p /tmp/floo_mock
fly ssh console -C "python3 -c \"import sqlite3; s=sqlite3.connect('/data/floosball.db'); d=sqlite3.connect('/tmp/snap.db'); s.backup(d); d.close()\""
fly ssh sftp get /tmp/snap.db /tmp/floo_mock/prod.db
fly ssh console -C "rm -f /tmp/snap.db"
```

Use the machine's `/tmp` (rootfs), not `/data`: the volume also holds the live DB and
its backups, and filling it takes the site down.

## 2. Run the mock

```bash
.venv/bin/python tools_mock_draft.py --db /tmp/floo_mock/prod.db --json /tmp/floo_mock/picks.json
```

Options: `--analyst NAME` (default Cassian), `--picks N` (post only the first N),
`--work DIR` (default `/tmp/floo_mock_run`). It boots the snapshot on port 8130 in `fast`
timing, lets the offseason reach the rookie draft, records the picks and kills the
process before the FA draft. It takes a minute or two. It never touches port 8000 (the
owner's dev server). The log is at `<work>/log.txt`; check it for `Traceback`/`ERROR`.

## 3. Report

Give the owner the post exactly as printed, in a code block per message so it pastes
cleanly. Discord caps a message at 2000 characters and counts a custom emoji at its sent
form (`<:name:id>`, ~22 characters more than `:name:`), so the tool splits the post into
messages of at most 12 picks, measured that way ("message 1 of 3" markers go to stderr,
not the post). Then print the picks table (public rank beside TRUE rank, hidden talent
included). It is for the owner only: never put the true rank in the post.

Format of each line, as in past seasons:

`**N.** :teamemoji: **Team (from :originalemoji:):** Player, POS (stars now → stars potential) [#public rank]`

- **stars now**: today's rating on the tier lines (92/84/76/68).
- **stars potential**: the analyst's read of the ceiling (`Player.projectionFor(vision)`).
- **public rank**: the public prospect ranking (`/api/draft/class` order). Kickers
  are unranked, and no pick takes one while any other rookie is left.
- **(from :crest:)**: a traded pick, with the crest emoji of the team whose finish set the slot (not its name).
- Team emoji is the team name lowercased with spaces removed (`:sanddollars:`, `:dryheat:`), except the Beans, who are `:beans~1:` (`:beans:` is a stock Discord emoji). Other exceptions go in `EMOJI_OVERRIDES` in the tool.

After the post, mention the analyst's vision (printed to stderr) and anything notable:
a pick far from its public rank, or a team taking a second rookie at a position.

## Caveats

- Picks are shown **as they currently stand**: trade votes still open are not settled
  (they close when the real draft starts), so a pick under a vote stays with its
  current holder. If votes are open, say so after the post: which trades, and which
  picks would move if they pass.
- One draw, not a forecast. Re-sign decisions still to come (an early snapshot) and
  trade votes that pass can move picks.
- Clean up: `rm -rf /tmp/floo_mock /tmp/floo_mock_run`.

# AGENTS.md

Tactical tracking of Lucas's eFootball matches, built from screen recordings.
See `README.md` (Portuguese) for the approach and roadmap.

## Ground rules

- Data comes only from recorded video and in-game screens. Never read or write
  game memory, inject code, or touch game files: the game has anti-cheat and
  Lucas's account is at stake.
- Recordings and derived data (`*.mp4`, `data/`) are never committed.
- Capture happens on `cachyos` (where the game runs, monitor DP-1, 1920x1080).
  Processing, builds and tests run on `devbox`.
- New recordings need no entry anywhere: `efb-match process` reads the teams,
  codes, sides and radar colours from the recording itself (`meta.py`), and
  the dashboard corrects them. `recordings.toml` keeps the hand-written entries
  of the first recordings; a listed recording uses its entry.

## Layout

- `obs/`: OBS profile (`profile/`) and scene collection (`scenes/`) for
  recording; `obs/install.sh` installs them into `~/.config/obs-studio` and
  activates them. Change OBS settings here, then reinstall with `--force`
  (OBS must be closed).
- `src/efootball_tracking/`: Python pipeline (uv project, `uv run efb-radar`).
  - `video.py`: frames through ffmpeg, cropped at decode time;
    `keyframe_times` reads the keyframe times from the packet flags (nothing
    decoded), shared by `gamestats.py`, `lineup.py` and `hud.py`.
  - `radar.py`: radar geometry (1920x1080), radar-on-screen test, dot
    detection, markers (ball, selection ring), pixel-to-metre mapping.
  - `palette.py`: team colours of one recording, learned from its own radar
    and cached in `data/palettes/<id>.json`.
  - `assets/radar_lines.png`: the radar's pitch drawing (from the median of
    many frames), used to tell whether the radar is on screen.
  - `cli.py`: `efb-radar extract` (Parquet of every dot per frame, optional
    debug video), `snap` (one frame to PNG), `calibrate` (relearn colours).
  - `groundtruth.py`, `gt_cli.py`: labels and evaluation (`efb-gt`).
  - `track.py`: 11 slots per team per frame (Hungarian matching, gaps filled
    by interpolation); restarts after each radar gap (replays, cut-scenes).
  - `phases.py`: which goal each team defends (goalkeeper side), halves (the
    side switch), possession (nearest player to the ball, with hysteresis).
    Extra time (see "Extra time" below) is half 3 and has its own side switch.
  - `formation.py`: roles per frame (Bialkowski-style), formation names.
  - `metrics.py`: block metrics and heatmaps; `report.py` puts it together.
  - `states.py`: dead ball (a stoppage until the restart is taken: ball still
    >= 1 s or off the pitch) and the time since the last possession change
    (transitions, `TRANSITION_S`). Dead-ball frames count in no aggregate:
    phases, roles, heatmaps, windows, possession and team metrics are open
    play only; the 10 Hz `frames` keep them with `dead = 1`.
  - `events.py`: possession sequences and ball events (pass, pass_lost, loss,
    recovery, final-third and box entries) from the per-frame control of the
    ball, plus their team metrics (`events.METRICS`). `tactics.py`: line
    gaps, pressure on the ball, players behind it, block height, space control
    (grid Voronoi), field tilt and lanes (`tactics.METRICS`). Both land in
    `team_metrics`; the dashboard's labels are in `web/src/lib/metricLabels.ts`.
  - `shots.py`: shots (release toward the goal mouth from the final third,
    outcome goal / saved / off / blocked, a simple xG from distance and
    angle) into the `shots` table (version 8), and `shots_error_*` /
    `shots_on_target_error_*` (detected minus the stats screen's "Chutes" /
    "Chutes a gol", per radar team) in `quality`.
  - `gamestate.py`: each team's score state (`ahead`, `level`, `behind`)
    from the HUD goals, which `match_cli` passes to `report.build`, and the
    whole-match metrics split by it into `state_metrics` (version 8): the
    tactics and event metrics, the block metrics of `metrics.METRICS` and
    `open_play_s`.
  - `hud.py`: game clock and score of the HUD scoreboard by OCR on keyframes
    (cached in `data/hud/<id>.json`; `--no-hud`, `--refresh-hud`). Cleaned
    reads go to `clock`, score changes become `goal` events.
    `efb-match build` records `clock_share`, `hud_goals_ok_half|full` (HUD
    goals add up to the stats screen's score) and
    `passes_error_*` / `passes_ok_error_*` (detected minus game passes, % of
    the game's, per radar team) in `quality`; these report checks, and the
    goal moment taken from the HUD, live in `match_checks.py`. `efb-match events-check <id>`
    (`events_check.py`) prints, from a stored match, the detected passes,
    completed passes and possession against the stats screens per team and
    half (half 2 = full-time minus half-time, extra time included).
  - `store.py` + `schema.sql`: the SQLite report store `data/efb.sqlite`
    (STRICT tables; a match is replaced whole). New tables come from
    `CREATE ... IF NOT EXISTS`; a column added to an existing table also goes
    in `store.ADDED_COLUMNS`, which `connect` adds to older files. A changed
    CHECK needs the table rebuilt: `connect` does it for the tables it lists
    (`store.HALF_TABLES`, version 7), keeping their rows. Since version 4 it also holds
    `clock`, `sequences`, `events`, `team_metrics` and `frames` (tracks at
    10 Hz in team "a"'s frame, players by role as int16 decimetres in a
    BLOB). `recordings.py` reads `recordings.toml`.
  - `gamestats.py`: the game's own half-time / full-time stats screens, found
    among keyframes (yellow background) and read by OCR (RapidOCR, ONNX on
    CPU, ~45 s per match, every read cached in `data/stats/<id>.json`, one
    per moment picked by `gamestats.pick`). Score and the
    game's possession, shots, passes... `efb-match build` stores them and
    records `possession_error_half` / `possession_error_full` (estimate minus
    game, points) in `quality`: the automatic check of the possession estimate.
    A score digit the whole-frame OCR missed is read again from its cell,
    enlarged (`score_cells`), and so is a possession pair it missed or that
    does not add up to 100 (`possession_cells`; the game's always do, and a
    pair that still does not is left out, never completed as 100 minus one
    side). Without a full-time screen (the opponent quit,
    or the recording was cut) the dashboard's match list takes the score from
    the last HUD read once the clock is in the second half (`score_source:
    "hud"`); a forfeit's official score can differ (3 x 0).
  - `lineup.py`: the pre-match screens by OCR (see "Lineup screens" below):
    lineups of both teams, coaches, team style, formations (fluid or not),
    the Titulares list (shirt numbers) and the four individual-instruction
    slots. `lineup_video.py` takes them from the recording: boxes cached in
    `data/lineups/<id>.json`, formation labels read again in
    `data/lineups/<id>.formations.json`; card and coach crops written to
    `data/media/<id>/`. `efb-match build` stores them (`--no-lineups`,
    `--refresh-lineups`).
  - `banners.py` + `banners_video.py`: the yellow in-play banner beside the
    HUD clock, by OCR: substitutions (player off then on, the report role
    taken over) and incidents (yellow, red, treatment) into `substitutions`
    and `incidents` (version 8). Keyframes find the banner, its windows are
    decoded again at 4 fps (reads cached in `data/banners/<id>.json`,
    `--refresh-hud` re-reads). The team comes from the lineup names, the
    crest (unless both sides are the same club) and the order of the changes
    at a stoppage; what none settles stays NULL. `match_cli` sets the roles
    after `_lineups` (`banners.assign_roles`). A change the game never shows
    on the banner (cut by a pause or the whistle) is missing.
  - `postmatch.py`: the post-match player ratings screen (both teams, shirt,
    name, rating, the star = player of the match) into `player_ratings`, and
    each HUD goal's scorer and minute from the lower scoreboard band after
    it (else the scorers' summary before the full-time stats) into
    `goal_scorers` (version 8). Bounded windows decoded at 2-4 fps, cached in
    `data/postmatch/<id>.json` (`--refresh-game-stats` re-reads); 19-113 s
    per recording.
  - `cards.py`: card identity across matches from the card's art (see
    "Lineup screens" below); `efb-match cards-check` against
    `groundtruth/cards/`.
  - `meta.py`: metadata of a recording not in `recordings.toml`: team names
    beside the score of the stats screen (home left), codes from the HUD
    scoreboard, Lucas's side from the team names on the lineup screens (else
    the opponent's coach; both can be the same), radar colours from the palette.
    What it had to assume goes out as `@note` lines. `apply` merges the
    dashboard's corrections (`--meta file.json`).
  - `match_cli.py`: `efb-match process <id>` (a new recording end to end:
    extracts the radar when the positions are missing or with `--refresh`,
    then builds; prints `@stage`/`@note` lines; exit 3 when the recording has
    no match), `efb-match build <id>` (positions -> tracks -> report in
    SQLite), `efb-match init` (creates the report database, or upgrades an
    older one in place: schema changes are additive) and `efb-match render
    <id>` (debug video of the tracks). Recordings are read from
    `$EFB_RAW_DIR` (default `data/raw`).
- Dashboard: Go (`cmd/efb-dash`, `internal/store`, `internal/api`) serves the
  report API read-only and the Svelte 5 app (`web/`, embedded from
  `web/dist`). `make dash` builds both, `make serve` runs it on
  `127.0.0.1:8765`, `make test` runs every test. To see the dashboard without
  recordings, `make devdb` writes 300 made-up matches to `data/dev/efb.sqlite`
  (`devdb.py`: every table, one match in ten without a full-time score; the
  version 4 tables come from `devdb_tactics.py`, 10 Hz tracks only for the 3
  newest matches, `shots` and `state_metrics` from `devdb_v8.py`,
  `substitutions`, `incidents`, `player_ratings` and `goal_scorers` from
  `devdb_screens.py`; the clock runs into stoppage time in both halves, and radar
  and HUD are off for 20-35 s after each goal, as on the recordings) and
  `make serve-dev` serves them on `127.0.0.1:8766` with processing off. The Go tests build their
  database from `src/efootball_tracking/schema.sql`: change the schema there and
  bump `SCHEMA_VERSION` (Python) and `SchemaVersion` (Go) together.
  - `/media/` serves `data/media` (`-media`): card and coach crops.
  - `GET /api/matches/{id}/frames?from=&to=` serves the 10 Hz tracks of up to
    120 s (the replay of an event); the report JSON carries clock, sequences,
    events, team_metrics, shots, state_metrics, substitutions, incidents,
    ratings and scorers.
  - `GET /api/matches/{id}/baseline` (`store/baseline.go`): every whole-match
    metric of both teams against the same team letter of the other matches
    whose team "a" has the same `played_by` (range, rank) and against the
    other matches with the same opponent; the analysis page's "Fora do
    normal" card lists what falls outside or at the edge of the range.
  - Lineups are mended at read time (`store/lineup.go`): a name that is
    empty, very short or a fragment of what other matches read for the same
    card takes that card's best read, and an empty position its most frequent
    one. The stored rows and saved sheets are untouched; a sheet suggestion
    gets the mended names.
  - `store/opponents.go`: matches whose team "b" fielded mostly the same
    cards (>= 8 shared, chained) are the same opponent; `GET /api/matches`
    carries `opponent` {key, nth, total} and the list shows "2º de 3".
  - `internal/app`: the dashboard's own read-write database
    `data/efb-app.sqlite` (`-app`), separate from the report store, which
    stays Python-written and read-only for Go. It holds what Lucas types in:
    the editable catalogue (team styles, player styles, positions,
    individual instructions) and one match sheet ("ficha da partida") per
    match. Migrations in `internal/app/migrations/`, tracked by
    `user_version`. Sheets reference catalogue items by `key`, so renaming an
    item in the app keeps old sheets valid; never change a key.
  - The catalogue is seeded from `internal/app/catalog_seed.json` only when
    empty; after that the app is the source (Konami adds styles: Lucas adds
    them in `#/catalogo`). A new seed never reaches an existing database: an
    untouched catalogue (compare it with the old seed first) is refreshed by
    deleting its rows with the dashboard stopped. A seed fix that must reach
    existing databases goes in a migration that changes the item only while
    it still has the old value (`006_anchor_man_both.sql`).
  - The seed is built by `tools/catalog/mkseed.py`. Names read on the game's
    own screens win; then eFHUB (`tools/catalog/efhub.json`, written by
    `tools/catalog/efhub.py`: the pt-BR names, descriptions and fitting
    positions of every playing style, from efhub.com's translation
    dictionary and JS tables); then `tools/catalog/research.json` (earlier
    research with sources) for team styles and instructions.
  - Since v6.0.0 a player has an attacking and a defensive playing style. A
    player style's `group` is its list (`attack`, `defence`, `both`), and a
    sheet player has `style` (attacking) and `def_style` (defensive). The
    same pattern for a team's fluid formation: `fluid`, `formation` (then the
    attacking one) and `def_formation` (stored as "" without `fluid`).
  - `GET /api/matches/{id}/sheet` returns the saved sheet, or one suggested
    from the detected lineups (`saved: false`) until it is saved, and `cards`
    (card id -> crop of this match) for the thumbnails. Sheet players carry
    `card` (null when typed in).
  - `GET /api/matches` adds each match's `sheet` (`app.SheetSummaries`): null
    until saved, else `missing` (what it lacks, in Portuguese; empty when
    filled in). Only the own side counts: team style, formation (both of a
    fluid one), players, and every player's (substitutes too) position,
    attacking and defensive styles. Each team's `setup` (formation,
    `def_formation` when fluid, team style name) comes from the saved
    sheet, else the lineup screens (`store/summary.go`), and
    `shots_on_target` from the full-time stats screen ("Chutes a gol").
  - The analysis page also has a shots card (map, totals against the stats
    screen, list), a score-state selector on the tactics metrics (whole
    match: the stretches with team "a" ahead, level or behind) and a players
    table (passes, receptions and where, losses by third, recoveries, shots)
    computed in the browser from the report's events and shots.
  - Who played a role when: `web/src/lib/roster.ts` (the lineup card, then
    each substitution's player in from its time). The players table gives a
    substitute his own row from his entry and the rating column, the events
    list, replay, pass network and shots name whoever was on at that moment,
    goals show the scorer, and the lineups card lists substitutions and
    incidents among the tactic changes.
  - Web routes: `#/<id>` (analysis), `#/<id>/ficha` (match sheet),
    `#/catalogo`, `#/fila` (processing).
  - `internal/worker` + the `jobs` and `corrections` tables (`app`): the
    processing queue. It watches `-inbox`, takes a file once its size and
    time held still for 30 s, moves it to `-raw/<id>.mp4` (id from the OBS
    name, else the file time) and runs `-pipeline process <id>` on one job at
    a time. Jobs: queued -> running -> done | failed | no_match; a job left
    running by a stop is queued again on start. `POST
    /api/matches/{id}/process {"refresh"}` reprocesses, `GET|PUT
    /api/matches/{id}/corrections` holds the fixes passed as `--meta`.
    `-pipeline ""` turns processing off. On start the dashboard runs
    `efb-match init`, which creates the report database or brings an older
    one up to the pipeline's schema before `store.Open` checks the version (a
    new image on an older production database).
- On devbox the repo is `~/dev/pessoal/efootball-tracking`; recordings go to
  `data/raw/<id>.mp4`, outputs to `data/positions/`, `data/tracks/`,
  `data/efb.sqlite` and `data/debug/`.
- `scripts/devbox-run.sh <name> '<command>'` runs a command on devbox against
  this checkout and the real recordings: it copies the checkout to
  `~/scratch/efb/<name>/` with a scratch `data/` (raw and positions linked,
  the caches copied), so a worktree can build real matches without touching
  the dev repo's database. `--clean <name>` removes the copy. Example:
  `scripts/devbox-run.sh w1 'uv run pytest -q'`.

## Pipeline per recording

Normal path: copy the recording into the inbox; the dashboard queues and
processes it (~8 min for a 16 min match). From cachyos,
`scripts/send-recordings.sh` does the whole round: copies every new OBS
recording (verified with `cmp` before the queue sees it), waits for the
queue, prints each match (side, score and its source, notes, checks against
the stats screens) and, with `--delete`, removes the local copies whose job
is done and whose `raw/` copy is identical. Given IDs, it only summarises
them. Check what it prints: it is the review of each new recording. By hand:

```sh
make serve                          # dashboard + queue, inbox data/inbox, http://127.0.0.1:8765
uv run efb-match process <id>       # what the queue runs: radar (~6 min, parallel) + build
uv run efb-match build <id>         # report again from the extracted positions (~1 min)
```

## Deploy

- Image `docker.io/lucasvarjao/efootball-tracking` (`Dockerfile`: dashboard
  and pipeline in one image, ffmpeg with dav1d, OCR models baked in, uid
  1000). `.github/workflows/publish-images.yml` runs `make check` and
  publishes `VERSION` and `latest` on every relevant push to `main` (secrets
  `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN`).
- Every merge to `main` that the workflow publishes deploys itself: the
  cluster tracks the digest of `latest`, and `deploy-watch` on the devbox
  (`~/homelab-gitops/scripts/deploy-watch`, every minute) rolls it out within
  a minute of the workflow ending (about 3 min for the workflow, under 1 min
  for the rollout). No version bump and no `make deploy` needed. After a
  merge, check it reached https://ef.lvarjao.dev: `journalctl --user -u
  deploy-watch` on the devbox shows the deploy, and
  `~/.local/state/deploy-watch/efootball-tracking` the last run deployed.
  `VERSION` is only a label for a release; `make deploy` still forces a
  deploy of that tag.
- Cluster: `~/homelab-gitops/gitops/apps/efootball-tracking`, at
  `https://ef.lvarjao.dev` (LAN only). Volumes: `/srv/homelab/pv/efootball-tracking`
  -> `/srv/efb/data` (databases, media, caches) and `/mnt/hdd/efootball` ->
  `/recordings` (`raw/`, and the inbox `entrada/`, which cachyos reaches at
  the same path over NFS). Both host directories must exist, owned by uid 1000.
- The pod is the only writer of its data: never run the pipeline by hand
  against `/srv/homelab/pv/efootball-tracking` while it runs.

## Analysis notes

- Positions in the report are normalized: each team attacks toward x = 105.
  Team "b" is drawn mirrored so the two face each other.
- The ball marker hides the dot of the player carrying the ball; the selection
  ring gives team "a"'s carrier, `radar._carrier` reads team "b"'s through
  the gap in the marker. Without it possession was badly biased toward "a".
  Dark kits look like the panel there, so their carrier is missed. A dot 3-4 px
  off the ball puts its light rim across the gap, which reads as a white kit:
  the carrier is only read with no dot within 6 px and one colour all round.
- Possession: the ball within 1.5 m of the selection ring is team "a"'s (the
  game moves the ring to the carrier); otherwise the nearest player within
  2 m. Error against the game's stats screens (estimate minus game, points,
  1st half / match), open play only since schema v4: AVI x UDI +2.7 / +3.2,
  BAR x BAR (online) -2.5 / -3.6 (with dead ball: +1.4 / +3.0, -4.3 / -5.0).
  `data/explore/possvariants.py` compares rule variants on both.
- Passes (events.py) against the stats screens, per team and half: within
  ~12 % of "Passes" and ~5 points of the completed share on both matches.
  `loss` counts every change of hands without a pass (duels, loose balls), so
  it is far above the game's "Desarmes". `PASS_MIN_M` and `states.FREE_MPS`
  were tuned on those two matches only.
- Dead ball is 8-9 % of the radar time: most stoppages cut the radar (replays),
  what remains is restarts being set up. Kick-offs happen with the radar off.
- Out-of-possession formations match the lineup screen (AVI x UDI, both
  teams; BAR x BAR shows Lucas's 4-2-1-3 as 4-1-2-3). In-possession names are
  less stable: full-backs push up and the back line reads as three.
- A match played by the game's AI counts as one of Lucas's: the radar and the
  analysis do not change with who controls the team.
- Labels use at most 4 outfield lines; `formation.LINE_PENALTY` was tuned with
  `data/explore/lines.py`.

## Extra time

Seen on one match so far (2026-12-08_00-19-47, 1 x 1 after 90', 2 x 4 after
120'); no penalty shoot-out recorded yet.

- The game shows "Fim de jogo" after 90' as well as after 120', and
  "Intervalo" between extra time's halves. `gamestats.pick` takes the
  "Intervalo" before the first "Fim de jogo" and the last "Fim de jogo"; the
  other two screens are not stored.
- The HUD clock restarts at 90:00 and at 105:00 (`hud.PERIOD_STARTS_S`), after
  stoppage time as at 45:00.
- Teams switch sides again at extra time's start and at its interval. The
  report splits the radar segments at the end of normal time
  (`match_cli.extra_from`: the clock's restart at 90:00, else the first of two
  "Fim de jogo" screens) and finds one side switch in each part. Extra time,
  both its halves, is half 3 ("Prorrogação" in the dashboard) and
  `matches.extra_start_s` says where it starts.
- The stats screens have nothing for extra time alone: the possession and
  passes checks compare half 1 and the whole match, and `events-check`'s half
  2 is the second half and extra time together.
- The dashboard's game minutes take the period from the clock reads (the first
  read after the last restart), so stoppage shows as 105+1' and 120+2'.

## Lineup screens (`lineup.py`)

- Candidates are keyframes whose yellow "Força coletiva" number or white
  "Titulares" bar shows (checked at 384x216); only those are OCR'd.
- Team "a" (own) is the screen with the "Pronto" button, team "b" the one with
  "Fechar". `layout` says which layout the cards come from.
- Fluid formation (either team): the screen has the "Ataque" / "Defesa" label
  and the "Alternar ATQ/DEF" toggle, each tab its own layout and formation
  label; without it, neither (seen on 8 matches: every own team fluid, two
  opponents fluid, six not). The label names the positions, so a layout that
  only moves players keeps it (own 4-2-1-3 on both tabs in 2026-12-05_22-40-50).
  `lineups.fluid`, and `lineup_layouts` places each card on both layouts
  (names paired loosely: a layout seen on one frame has names cut short). Two
  tabs with one formation and every card in place are not fluid. A screen of a
  team with tabs that lacks the label is the switch animation: it counts for
  nothing (no change at half time).
- The whole-frame OCR often misses a short formation label ("4-3-3"):
  `lineup_video.formation_cells` reads the cell again, enlarged. A label only
  counts when its lines add up to 10.
- Settings at kickoff are the last ones read before kickoff (the first time
  the radar stays on for >= 50 % of the next 10 s; menus can show the radar
  briefly). Anything that changes later (style, formations, slot
  instructions, tight-marking targets) goes to `lineup_changes` with its time:
  Lucas often changes the style just before leaving the menu.
- Cards come from position labels plus the name plate under them; a card whose
  label was not read comes from its name plate alone. Reads are grouped per
  card across frames, one card per name, and the 11 groups with the most
  position labels win (popup texts and club badges have none).
- Players' playing styles are not on these screens: they come from the match
  sheet. The dashboard suggests them per card (not per name: a player has
  several cards with different styles) from the latest sheet with that card.
- Card identity (`cards.py`): each card's art (rating, position, left column,
  captain mark, corner triangle and icon bar left out) is located around its
  reads (`Card.reads`, those with its voted name), kept around their medoid and
  matched to the registry in the report database (`cards`, `card_signatures`,
  `lineup_cards`, schema v5): % of the art differing below `cards.MATCH` is
  the same card. The registry outlives match replacement, so ids are stable
  and the app's `sheet_players.card_id` can refer to them. Sheets saved before
  cards get them by name once their match is processed again
  (`api.knownStyles`). `groundtruth/cards/<id>.json` labels every lineup card
  of 7 matches (same label = same card version);
  `uv run efb-match cards-check` compares a built database with it (on them:
  same card <= 2.4 %, different cards >= 11.2 %). `tests/test_cards.py` runs on
  frame crops in `tests/fixtures/cards/`.
- The team style is read right-aligned at the bottom right of the pitch and
  only as a name of `lineup.TEAM_STYLES` (the catalogue seed's team styles;
  a test keeps them equal): a back three's name plate sits on that row, and
  cards cut the label short from the left (".tra-ataque" is "Contra-ataque").
  A style Konami adds goes in both, else it reads as none.
- Cards are matched to the report's roles (`lineup_roles.py`: Hungarian on
  standardized shapes, GO -> role 1) so the average-formation pitch can show
  faces and names.
- `tests/test_lineup.py` runs on OCR boxes of BAR x BAR and AVI x UDI frames
  (`tests/fixtures/`), so it needs no recording.
- `uv run efb-match lineup <id>` prints the detection from the OCR cache in
  seconds, without building the report: `--frames` gives one line per
  keyframe, `--at <s>` the cards read on one keyframe, and
  `--fixture <json> --times a,b,...` writes those keyframes as a test fixture
  (the performance overlay along the top edge is dropped).

## Radar detection notes

- Dot colours come from the kits and change every match. Dots are found by
  shape: each has a light rim (~165-200 grey at r 4-4.5 px) over a dark panel
  (~65-80 at r >= 6), whatever its fill. The fill colour then picks the team
  from the recording's palette (2 clusters). Team "a" is the one with the
  selection ring; with no ring it is arbitrary.
- The panel is translucent: the 3D scene (white pitch lines, players, banners)
  shows through it and causes most false positives.
- Fixed markers: ball (saturated yellow, S and V >= 220: gold kit dots stay
  below) and the cyan selection ring (its centre is the controlled player even
  when the ball hides his dot).
- A dot under another one: its fill is read only from the part not covered.
  Which of two overlapping dots is on top: the one whose rim shows inside the
  other's disc. Ball marker and selection ring pixels are left out by colour
  (the ball's ring is dashed, dots show through it).
- Dots touching others lose rim and are accepted with a weaker rim only next
  to another dot, with a clear mean rim step, and while their team has fewer
  than 11. Corner takers stand outside the panel: dots are also searched
  within 12 px of each corner flag.
- What still fails (see the test baseline): 3D scene through the panel that
  looks like a dot (name banners, a light shirt), team swaps inside piles, and
  dots whose rim is almost all covered.
- Missing dots are mostly occlusion; recovering them is tracking's job.

## Ground truth (`groundtruth/radar/`, `efb-gt`)

- One JSON per recording, committed; the recordings are not, so the test
  (`uv run pytest`) skips files whose video is missing. Frame crops and review
  images are cached in `data/groundtruth/<id>/`.
- Every detector change is judged with `uv run efb-gt eval` (false positives,
  visible dots missed, radar on/off, position error of unoccluded dots).
  Occluded dots missed are reported but not failures. `tests/` keeps a
  per-recording baseline: a change may not make any number worse; lower the
  baseline when it improves.
- Teams are "a"/"b" (the file's `teams` says which); evaluation picks the a/b
  mapping that fits each recording.
- Label rules: every dot with any part visible is listed at the centre of the
  full disc; `occluded: true` when less than about half of its fill shows;
  fully hidden dots only count in `hidden`, so each team adds up to 11. The
  controlled player has a `selected` entry and a team entry at the ring
  centre, never marked occluded (the ring keeps it visible).
- New labels: `efb-gt sample` (pre-labels with the detector), review each frame
  with `efb-gt render` / `efb-gt zoom` (neighbouring frames separate stacked
  dots), write corrections in the `efb-gt apply` format, then `efb-gt check`.
  For a pile of dots, `efb-gt track <id> <frame> <x> <y>` runs the detector on
  that region every 5 frames from -30 to +30 and draws what it finds: stacked
  dots usually separate within a second.
  Labels pre-filled by the detector bias the position error toward it.
- Coordinates: pixel (x, y) has its centre at integer (x, y) of the crop.

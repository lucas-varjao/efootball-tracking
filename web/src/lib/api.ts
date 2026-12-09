// Types and calls of the efb-dash API (internal/store in Go).

export type TeamKey = 'a' | 'b';
export type Phase = 'all' | 'in' | 'out';
/** 0 = whole match, 3 = extra time (both its halves). */
export type Half = 0 | 1 | 2 | 3;
/** A period of play: the halves and extra time (never 0, the whole match). */
export type Period = Exclude<Half, 0>;

export interface Team {
  team: TeamKey;
  side: 'home' | 'away';
  code: string;
  name: string;
  radar_colour: string;
  played_by: string;
  lineup_defence: string | null;
  lineup_attack: string | null;
}

export interface Metrics {
  line_height: number;
  length: number;
  width: number;
  area: number;
  centroid_x: number;
}

export interface MatchSummary {
  id: string;
  duration_s: number;
  processed_at: string;
  teams: Team[];
  possession_a_s: number;
  possession_b_s: number;
  home_goals: number | null;
  away_goals: number | null;
  /** "game": the full-time screen; "hud": the last HUD read (no full-time screen, as
   *  when the opponent quits; a forfeit's official score can differ); "": no score. */
  score_source: 'game' | 'hud' | '';
  /** The match went to extra time: the score is after 120 minutes. */
  extra_time: boolean;
  /** For team "a" (Lucas's); null without a score. */
  result: Result | null;
  /** The match sheet: null until one is saved; `missing` (what Lucas's side lacks) is empty when it is filled in. */
  sheet: { missing: string[] } | null;
  /** By team: formation and team style, from the saved sheet, else the lineup screens ("" when unknown). */
  setup: Record<TeamKey, TeamSetup>;
  /** By team, from the full-time stats screen; null without it. */
  shots_on_target: Record<TeamKey, number> | null;
  /** Who team "b" (Lucas's opponent) was across matches; null when not identified. */
  opponent: Opponent | null;
}

/** Matches whose opponent fielded mostly the same cards share `key`. */
export interface Opponent {
  key: string;
  /** 1 for the first match against this opponent, in recording order. */
  nth: number;
  /** Matches against this opponent in the database. */
  total: number;
}

export interface TeamSetup {
  /** With a fluid formation the attacking one. */
  formation: string;
  /** A fluid formation's defensive one; "" otherwise or when unknown. */
  def_formation: string;
  style: string;
}

/** "4-2-1-3", or "4-2-1-3/4-3-3" (attacking/defensive) for a fluid formation. */
export const setupFormation = (s: TeamSetup) =>
  s.def_formation ? `${s.formation || '?'}/${s.def_formation}` : s.formation;

export type Result = 'win' | 'draw' | 'loss';

/** One of the game's own stats screens, read by OCR. */
export interface GameScreen {
  moment: 'half' | 'full';
  t_s: number;
  home_goals: number | null;
  away_goals: number | null;
  stats: { stat: string; home: number; away: number }[];
}

export interface PhaseRow extends Metrics {
  team: TeamKey;
  half: Half;
  phase: Phase;
  formation: string;
  seconds: number;
}

export interface Role {
  team: TeamKey;
  half: Half;
  phase: Phase;
  role: number;
  line: number;
  x: number;
  y: number;
}

export interface Window extends Metrics {
  team: TeamKey;
  t_start: number;
  half: Half;
  possession: number | null;
}

export interface Possession {
  half: Half;
  a_s: number;
  b_s: number;
  unknown_s: number;
}

export interface Report {
  match: {
    id: string;
    fps: number;
    duration_s: number;
    half2_start_s: number | null;
    extra_start_s: number | null;
    heat_cell_m: number;
    processed_at: string;
  };
  teams: Team[];
  phases: PhaseRow[];
  roles: Role[];
  windows: Window[];
  possession: Possession[];
  quality: Record<string, number>;
  game: GameScreen[];
  lineups: Lineups;
  /** HUD reads (cleaned), time order; [] when the HUD was not read. */
  clock: ClockRead[];
  sequences: Sequence[];
  events: MatchEvent[];
  team_metrics: TeamMetric[];
  /** Time order; [] for a match processed before shots were detected. */
  shots: Shot[];
  /** Whole-match metrics by the team's score state; [] before they were computed. */
  state_metrics: StateMetric[];
  /** In-play banners, time order; [] before they were read. */
  substitutions: Substitution[];
  incidents: Incident[];
  /** Post-match ratings screen, per team in screen order; [] when not read. */
  ratings: PlayerRating[];
  /** Who scored each goal, time order; [] when not read. */
  scorers: GoalScorer[];
}

/** From t_s on, player_in plays report role `role` of player_out. */
export interface Substitution {
  idx: number;
  t_s: number;
  game_s: number | null;
  /** null when it could not be told. */
  team: TeamKey | null;
  player_out: string;
  player_in: string;
  role: number | null;
}

export type IncidentKind = 'yellow' | 'red' | 'injury' | 'injury_back';

export interface Incident {
  idx: number;
  t_s: number;
  game_s: number | null;
  kind: IncidentKind;
  team: TeamKey | null;
  player: string;
}

export interface PlayerRating {
  team: TeamKey;
  idx: number;
  number: number | null;
  name: string;
  rating: number;
  /** Player of the match. */
  motm: boolean;
}

export interface GoalScorer {
  idx: number;
  team: TeamKey;
  /** The goal event's recording time; null when unknown. */
  t_s: number | null;
  /** As the game shows it: "29'", "45+1'". */
  minute: string;
  scorer: string;
}

export type ShotOutcome = 'goal' | 'saved' | 'off' | 'blocked';

/** A shot; positions normalized for `team` (attacks toward x = 105). */
export interface Shot {
  idx: number;
  t_s: number;
  half: Period;
  seq: number | null;
  team: TeamKey;
  /** Shooter; null when unknown. */
  role: number | null;
  x: number;
  y: number;
  end_x: number | null;
  end_y: number | null;
  outcome: ShotOutcome;
  /** Chance of a goal from distance and angle (0-1). */
  xg: number;
}

export type ScoreState = 'ahead' | 'level' | 'behind';

/** TeamMetric names plus "open_play_s" (phase "all"): open-play seconds in that state. */
export interface StateMetric {
  team: TeamKey;
  state: ScoreState;
  phase: MetricPhase;
  metric: string;
  value: number;
}

/** A metric over other matches. */
export interface Range {
  n: number;
  mean: number;
  min: number;
  max: number;
  /** Share (0-1) of those matches with a lower value than this match's. */
  rank: number;
}

/** One whole-match metric of a team against the same team letter in the other matches
 *  whose team "a" was played by the same person ("b" = the opponents). */
export interface BaselineRow {
  team: TeamKey;
  /** "team_metrics": TeamMetric names; "phases": block metrics (line_height, width...). */
  source: 'team_metrics' | 'phases';
  phase: MetricPhase;
  metric: string;
  value: number;
  /** null with fewer than 3 other matches. */
  all: Range | null;
  /** The other matches against the same opponent; null without any. */
  same_opponent: Range | null;
}

/** GET /api/matches/{id}/baseline */
export interface Baseline {
  rows: BaselineRow[];
}

/** One HUD read: game clock (seconds, "45:00" = 2700) and score at a recording time. */
export interface ClockRead {
  t_s: number;
  game_s: number;
  home_goals: number;
  away_goals: number;
}

/** Extra metrics phases: open play only, as every aggregate. */
export type MetricPhase = Phase | 'trans_in' | 'trans_out';

/** Names in src/efootball_tracking/tactics.py and events.py (METRICS). */
export interface TeamMetric {
  team: TeamKey;
  half: Half;
  phase: MetricPhase;
  metric: string;
  value: number;
}

/** A possession sequence; positions normalized for `team` (attacks toward x = 105). */
export interface Sequence {
  seq: number;
  team: TeamKey;
  half: Period;
  t_start: number;
  t_end: number;
  start_how: 'recovery' | 'restart' | 'unknown';
  end_how: 'loss' | 'dead_ball' | 'radar_gap';
  start_x: number;
  start_y: number;
  end_x: number;
  end_y: number;
  max_x: number;
  passes: number;
}

export type EventType = 'pass' | 'pass_lost' | 'loss' | 'recovery' | 'final_third_entry' | 'box_entry' | 'goal';

/** A ball event; positions normalized for `team`, null when unknown (goals have none). */
export interface MatchEvent {
  idx: number;
  t_s: number;
  half: Period;
  seq: number | null;
  team: TeamKey;
  type: EventType;
  role: number | null;
  to_role: number | null;
  x: number | null;
  y: number | null;
  end_x: number | null;
  end_y: number | null;
}

/** Tracks at 10 Hz in team "a"'s frame ("a" attacks toward x = 105 in both halves). */
export interface Frame {
  t_s: number;
  half: Period;
  possession: TeamKey | '';
  dead: boolean;
  ball: [number, number] | null;
  /** Team "a" roles 1..11, then team "b" roles 1..11, as [x, y] in metres. */
  players: [number, number][];
}

/** GET /api/matches/{id}/frames?from=&to= (seconds of the recording, at most MAX_FRAMES_SPAN_S apart). */
export interface Frames {
  hz: number;
  frames: Frame[];
}

export const MAX_FRAMES_SPAN_S = 120;

/** A player card of a lineup screen, read by OCR. x/y place it on the lineup
 *  pitch (0..1, y = 0 at the team's own goal line); role is the report role it matched. */
export interface LineupCard {
  position: string;
  name: string;
  number: number | null;
  rating: number | null;
  x: number;
  y: number;
  role: number | null;
  image: string | null;
  /** Fluid formation: where the card is on each layout it was read on. */
  at: Partial<Record<Layout, { x: number; y: number }>>;
}

export type Layout = 'attack' | 'defence';

export interface Lineup {
  team: TeamKey;
  coach: string | null;
  coach_image: string | null;
  style: string | null;
  layout: 'attack' | 'defence' | '';
  formation: string | null;
  formation_attack: string | null;
  formation_defence: string | null;
  /** Lines up differently with and without the ball; null when processed before this was read. */
  fluid: boolean | null;
  players: LineupCard[];
}

export interface Lineups {
  teams: Lineup[];
  instructions: { slot: string; instruction: string; player: string | null }[];
  /** Settings seen changed after kickoff. what: style, formation[_attack|_defence], a slot, target:<instruction>. */
  changes: { t_s: number; team: TeamKey; what: string; value: string }[];
}

/** URL of a card or coach image stored by efb-match. */
export const mediaUrl = (path: string) => `/media/${path.split('/').map(encodeURIComponent).join('/')}`;

/** The game's possession of radar team `t` on a screen (percent), if it was read. */
export function gamePossession(screen: GameScreen | undefined, teams: Team[], t: TeamKey): number | null {
  const row = screen?.stats.find((s) => s.stat.toLowerCase() === 'posse de bola');
  const side = teams.find((x) => x.team === t)?.side;
  if (!row || !side) return null;
  return (side === 'home' ? row.home : row.away) / (row.home + row.away);
}

export interface Heatmap {
  role: number;
  counts: number[];
}

async function get<T>(path: string): Promise<T> {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`${path}: ${res.status} ${await res.text()}`);
  return res.json() as Promise<T>;
}

/** A request with an optional JSON body; the error carries the server's message. */
export async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) throw new Error((await res.text()).trim() || `${res.status}`);
  return (res.status === 204 ? undefined : await res.json()) as T;
}

export type JobState = 'queued' | 'running' | 'done' | 'failed' | 'no_match';

/** The processing of one recording (internal/app/jobs.go). Times are ISO UTC, '' when not reached. */
export interface Job {
  match_id: string;
  source: string;
  state: JobState;
  stage: string;
  refresh: boolean;
  notes: string[];
  log: string;
  queued_at: string;
  started_at: string;
  finished_at: string;
}

/** Corrections of what the pipeline read about a match; '' keeps what was read. */
export interface Corrections {
  own_side: '' | 'home' | 'away';
  home: { code: string; name: string };
  away: { code: string; name: string };
  opponent: string;
}

const matchPath = (id: string, sub: string) => `/api/matches/${encodeURIComponent(id)}/${sub}`;
export const listJobs = () => call<Job[]>('GET', '/api/jobs');
export const reprocess = (id: string, refresh: boolean) => call<Job>('POST', matchPath(id, 'process'), { refresh });
export const getCorrections = (id: string) => call<Corrections>('GET', matchPath(id, 'corrections'));
export const putCorrections = (id: string, c: Corrections) => call<Corrections>('PUT', matchPath(id, 'corrections'), c);

export const listMatches = () => get<MatchSummary[]>('/api/matches');
export const getReport = (id: string) => get<Report>(`/api/matches/${encodeURIComponent(id)}`);
export const getBaseline = (id: string) => get<Baseline>(`/api/matches/${encodeURIComponent(id)}/baseline`);
export const getFrames = (id: string, from: number, to: number) =>
  get<Frames>(`${matchPath(id, 'frames')}?from=${from}&to=${to}`);
export const getHeatmaps = (id: string, team: TeamKey, half: Half, phase: Phase) =>
  get<Heatmap[]>(
    `/api/matches/${encodeURIComponent(id)}/heatmaps?team=${team}&half=${half}&phase=${phase}`,
  );

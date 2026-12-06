// Types and calls of the efb-dash API (internal/store in Go).

export type TeamKey = 'a' | 'b';
export type Phase = 'all' | 'in' | 'out';
export type Half = 0 | 1 | 2;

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
  /** For team "a" (Lucas's); null without the full-time screen. */
  result: Result | null;
}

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
}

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
}

export interface Lineup {
  team: TeamKey;
  coach: string | null;
  coach_image: string | null;
  style: string | null;
  layout: 'attack' | 'defence' | '';
  formation: string | null;
  formation_attack: string | null;
  formation_defence: string | null;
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
export const getHeatmaps = (id: string, team: TeamKey, half: Half, phase: Phase) =>
  get<Heatmap[]>(
    `/api/matches/${encodeURIComponent(id)}/heatmaps?team=${team}&half=${half}&phase=${phase}`,
  );

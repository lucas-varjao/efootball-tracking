// Labels, filters and strip bands of the events card.
import type { EventType, Half, Lineups, MatchEvent, Report, TeamKey } from './api';

export const EVENT_LABEL: Record<EventType, string> = {
  pass: 'Passe',
  pass_lost: 'Passe perdido',
  loss: 'Perda',
  recovery: 'Recuperação',
  final_third_entry: 'Entrada no último terço',
  box_entry: 'Entrada na área',
  goal: 'Gol',
};

export type EventGroup = 'goals' | 'turnovers' | 'entries' | 'passes';

export const GROUPS: EventGroup[] = ['goals', 'turnovers', 'entries', 'passes'];
export const GROUP_LABEL: Record<EventGroup, string> = {
  goals: 'Gols',
  turnovers: 'Recuperações e perdas',
  entries: 'Entradas',
  passes: 'Passes',
};
export const GROUP_OF: Record<EventType, EventGroup> = {
  goal: 'goals',
  recovery: 'turnovers',
  loss: 'turnovers',
  pass_lost: 'turnovers',
  final_third_entry: 'entries',
  box_entry: 'entries',
  pass: 'passes',
};
/** There are hundreds of passes: off until asked for. */
export const DEFAULT_GROUPS: EventGroup[] = ['goals', 'turnovers', 'entries'];

export interface EventFilter {
  team: TeamKey | 'both';
  groups: ReadonlySet<EventGroup>;
  half: Half;
}

export const sortEvents = (events: MatchEvent[]) => events.toSorted((a, b) => a.t_s - b.t_s || a.idx - b.idx);

export const filterEvents = (events: MatchEvent[], f: EventFilter) =>
  events.filter(
    (e) =>
      (f.team === 'both' || e.team === f.team) &&
      (f.half === 0 || e.half === f.half) &&
      f.groups.has(GROUP_OF[e.type]),
  );

/** Player name of each report role ("a-3"), from the lineup screens. */
export function playerNames(lineups: Lineups): Map<string, string> {
  const m = new Map<string, string>();
  for (const l of lineups.teams) for (const p of l.players) if (p.role !== null) m.set(`${l.team}-${p.role}`, p.name);
  return m;
}

export interface Band {
  from: number;
  to: number;
  kind: 'gap' | 'dead';
}

const WINDOW_S = 5; // report.WINDOW_S, as in Timeline.svelte

/** Radar gaps (windows missing) and dead time (between a dead-ball sequence end and the next sequence). */
export function stripBands(rep: Pick<Report, 'windows' | 'sequences'>): Band[] {
  const out: Band[] = [];
  const starts = rep.windows.filter((w) => w.team === 'a').map((w) => w.t_start).sort((a, b) => a - b);
  for (let i = 1; i < starts.length; i++) {
    const from = starts[i - 1] + WINDOW_S;
    if (starts[i] - from > WINDOW_S / 2) out.push({ from, to: starts[i], kind: 'gap' });
  }
  const seqs = rep.sequences.toSorted((a, b) => a.t_start - b.t_start);
  for (let i = 0; i + 1 < seqs.length; i++) {
    const s = seqs[i];
    if (s.end_how === 'dead_ball' && seqs[i + 1].t_start - s.t_end > 1) {
      out.push({ from: s.t_end, to: seqs[i + 1].t_start, kind: 'dead' });
    }
  }
  return out;
}

/** The replay window around an event: seconds of the recording. */
export const replayWindow = (t: number) => ({ from: Math.max(0, +(t - 5).toFixed(2)), to: +(t + 10).toFixed(2) });

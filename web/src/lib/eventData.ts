// Labels, filters and strip bands of the events card.
import type {
  ClockRead,
  EventType,
  GoalScorer,
  Half,
  Incident,
  IncidentKind,
  MatchEvent,
  Report,
  Substitution,
  TeamKey,
} from './api';
import { minuteLabel, periodStart, whenLabel } from './clock';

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

/** Game minute of something the game timed (`gameS`, as read from its banner), else of its recording time. */
export function minuteOf(clock: ClockRead[], t: number, gameS: number | null): string {
  if (gameS === null) return whenLabel(clock, t);
  // Without clock reads there is no period to tell the stoppage time from.
  return clock.length ? minuteLabel(gameS, periodStart(clock, t)) : `${Math.floor(gameS / 60) + 1}'`;
}

/** A goal event and its scorer are the same goal when the banner was seen this close to the event (s). */
const SCORER_MATCH_S = 8;

/** The scorer of each goal event (by event idx): per team by recording time, else by order of the team's goals. */
export function goalScorers(events: MatchEvent[], scorers: GoalScorer[]): Map<number, GoalScorer> {
  const out = new Map<number, GoalScorer>();
  for (const team of ['a', 'b'] as const) {
    const goals = events.filter((e) => e.type === 'goal' && e.team === team).toSorted((a, b) => a.t_s - b.t_s);
    const mine = scorers.filter((s) => s.team === team).toSorted((a, b) => a.idx - b.idx);
    const free = new Set(goals);
    const unmatched: GoalScorer[] = [];
    for (const s of mine) {
      let best: MatchEvent | null = null;
      if (s.t_s !== null) {
        for (const g of free) {
          if (Math.abs(g.t_s - s.t_s) <= SCORER_MATCH_S && (!best || Math.abs(g.t_s - s.t_s) < Math.abs(best.t_s - s.t_s))) best = g;
        }
      }
      if (best) {
        free.delete(best);
        out.set(best.idx, s);
      } else unmatched.push(s);
    }
    // What is left pairs up by order only when the counts agree: otherwise it would guess.
    const left = goals.filter((g) => free.has(g));
    if (unmatched.length === left.length) unmatched.forEach((s, i) => out.set(left[i].idx, s));
  }
  return out;
}

/** A substitution or an incident, as one line of the match's changes. */
export interface InPlayChange {
  key: string;
  t_s: number;
  game_s: number | null;
  team: TeamKey | null;
  text: string;
}

const INCIDENT_TEXT: Record<IncidentKind, string> = {
  yellow: 'cartão amarelo para',
  red: 'cartão vermelho para',
  injury: 'atendimento médico a',
  injury_back: 'volta ao jogo após atendimento:',
};

export const inPlayChanges = (subs: Substitution[], incidents: Incident[]): InPlayChange[] => [
  ...subs.map((s) => ({
    key: `sub-${s.idx}`,
    t_s: s.t_s,
    game_s: s.game_s,
    team: s.team,
    text: `sai ${s.player_out}, entra ${s.player_in}`,
  })),
  ...incidents.map((i) => ({
    key: `inc-${i.idx}`,
    t_s: i.t_s,
    game_s: i.game_s,
    team: i.team,
    text: `${INCIDENT_TEXT[i.kind]} ${i.player}`,
  })),
];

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

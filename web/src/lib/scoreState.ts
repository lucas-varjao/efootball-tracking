// Whole-match metrics restricted to a stretch of the score, as seen from team "a" (Lucas's):
// while "a" is ahead, "b" is behind, so each team's own state_metrics rows are read with the matching state.
import type { ScoreState, StateMetric, Team, TeamMetric } from './api';

export const OPPOSITE: Record<ScoreState, ScoreState> = { ahead: 'behind', level: 'level', behind: 'ahead' };
export const STATES: ScoreState[] = ['ahead', 'level', 'behind'];

/** How a stretch is named for team a, e.g. "BAR na frente". */
export function stateLabel(state: ScoreState, a: Team | undefined): string {
  const code = a?.code ?? 'time A';
  return state === 'ahead' ? `${code} na frente` : state === 'behind' ? `${code} atrás` : 'empatado';
}

/** Open-play seconds of each stretch (from team a's rows); only stretches that happened. */
export function stateSeconds(rows: StateMetric[]): Map<ScoreState, number> {
  const out = new Map<ScoreState, number>();
  for (const r of rows)
    if (r.team === 'a' && r.phase === 'all' && r.metric === 'open_play_s' && r.value > 0) out.set(r.state, r.value);
  return out;
}

/** The stretch's rows as whole-match (half 0) team metrics, for the metric tables. */
export function stateAsTeamMetrics(rows: StateMetric[], state: ScoreState): TeamMetric[] {
  return rows
    .filter((r) => r.state === (r.team === 'a' ? state : OPPOSITE[state]))
    .map((r) => ({ team: r.team, half: 0, phase: r.phase, metric: r.metric, value: r.value }));
}

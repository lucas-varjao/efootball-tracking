// Shots of a report: per-team totals and the game's own counts to check them against.
import type { Half, Report, Shot, ShotOutcome, TeamKey } from './api';

export const OUTCOME_LABEL: Record<ShotOutcome, string> = {
  goal: 'Gol',
  saved: 'Defendido',
  off: 'Para fora',
  blocked: 'Bloqueado',
};

export interface ShotTotals {
  shots: number;
  /** saved + goal, as the game counts "Chutes a gol". */
  onTarget: number;
  goals: number;
  xg: number;
  /** From the full-time stats screen (half-time one for the 1st half); null when not read. */
  game: { shots: number | null; onTarget: number | null } | null;
}

export const shotsIn = (shots: Shot[], half: Half) => (half === 0 ? shots : shots.filter((s) => s.half === half));

function gameStat(rep: Report, half: Half, team: TeamKey, name: string): number | null {
  const moment = half === 0 ? 'full' : half === 1 ? 'half' : null;
  const screen = moment && rep.game.find((g) => g.moment === moment);
  const row = screen?.stats.find((s) => s.stat.toLowerCase() === name);
  const side = rep.teams.find((t) => t.team === team)?.side;
  if (!row || !side) return null;
  return side === 'home' ? row.home : row.away;
}

export function shotTotals(rep: Report, team: TeamKey, half: Half): ShotTotals {
  const own = shotsIn(rep.shots, half).filter((s) => s.team === team);
  const shots = gameStat(rep, half, team, 'chutes');
  const onTarget = gameStat(rep, half, team, 'chutes a gol');
  return {
    shots: own.length,
    onTarget: own.filter((s) => s.outcome === 'saved' || s.outcome === 'goal').length,
    goals: own.filter((s) => s.outcome === 'goal').length,
    xg: own.reduce((sum, s) => sum + s.xg, 0),
    game: shots === null && onTarget === null ? null : { shots, onTarget },
  };
}

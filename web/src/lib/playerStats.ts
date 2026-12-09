// Per-player numbers of one team and half, from the report's ball events and shots.
// Positions are normalized for the team (attacks toward x = 105), so thirds read the same for both.
import type { Half, Report, TeamKey } from './api';
import { inHalf } from './passNetwork';

/** x where the middle and the attacking third start (m from the team's own goal line). */
export const THIRDS = [35, 70] as const;
const PROGRESSIVE_M = 10; // as events.PROGRESSIVE_M: completed passes this far toward goal, ending past halfway

export interface PlayerRow {
  role: number;
  /** As read on the lineup screen; '' when not read. */
  name: string;
  position: string;
  passes: number;
  completed: number;
  progressive: number;
  received: number;
  /** Mean x where the player received completed passes; null without any. */
  receiveX: number | null;
  /** Lost balls (pass_lost + loss) in the team's defensive, middle and attacking third. */
  losses: [number, number, number];
  recoveries: number;
  shots: number;
  xg: number;
}

export type SortKey = 'role' | 'passes' | 'progressive' | 'received' | 'receiveX' | 'losses' | 'recoveries' | 'shots';

const third = (x: number) => (x < THIRDS[0] ? 0 : x < THIRDS[1] ? 1 : 2);

export function playerStats(rep: Report, team: TeamKey, half: Half): PlayerRow[] {
  const rows = new Map<number, PlayerRow>();
  const lineup = rep.lineups.teams.find((l) => l.team === team);
  const row = (role: number): PlayerRow => {
    let r = rows.get(role);
    if (!r) {
      const card = lineup?.players.find((p) => p.role === role);
      r = {
        role,
        name: card?.name ?? '',
        position: card?.position ?? '',
        passes: 0,
        completed: 0,
        progressive: 0,
        received: 0,
        receiveX: null,
        losses: [0, 0, 0],
        recoveries: 0,
        shots: 0,
        xg: 0,
      };
      rows.set(role, r);
    }
    return r;
  };
  for (let role = 1; role <= 11; role++) row(role);

  const receivedX = new Map<number, number[]>();
  for (const e of rep.events) {
    if (e.team !== team || !inHalf(e, half) || e.role === null) continue;
    const r = row(e.role);
    switch (e.type) {
      case 'pass':
        r.passes++;
        r.completed++;
        if (e.x !== null && e.end_x !== null && e.end_x - e.x >= PROGRESSIVE_M && e.end_x > 52.5) r.progressive++;
        if (e.to_role !== null && e.end_x !== null) {
          const xs = receivedX.get(e.to_role) ?? [];
          xs.push(e.end_x);
          receivedX.set(e.to_role, xs);
        }
        break;
      case 'pass_lost':
        r.passes++;
        if (e.x !== null) r.losses[third(e.x)]++;
        break;
      case 'loss':
        if (e.x !== null) r.losses[third(e.x)]++;
        break;
      case 'recovery':
        r.recoveries++;
        break;
    }
  }
  for (const [role, xs] of receivedX) {
    const r = row(role);
    r.received = xs.length;
    r.receiveX = xs.reduce((a, b) => a + b, 0) / xs.length;
  }
  for (const s of rep.shots) {
    if (s.team !== team || (half !== 0 && s.half !== half) || s.role === null) continue;
    const r = row(s.role);
    r.shots++;
    r.xg += s.xg;
  }
  return [...rows.values()];
}

export const lossTotal = (r: PlayerRow) => r.losses[0] + r.losses[1] + r.losses[2];

/** Sorted copy: role ascending, every other key descending (unknowns last). */
export function sortRows(rows: PlayerRow[], key: SortKey): PlayerRow[] {
  const value = (r: PlayerRow): number => {
    switch (key) {
      case 'role':
        return -r.role;
      case 'losses':
        return lossTotal(r);
      case 'receiveX':
        return r.receiveX ?? -Infinity;
      default:
        return r[key];
    }
  };
  return [...rows].sort((p, q) => value(q) - value(p) || p.role - q.role);
}

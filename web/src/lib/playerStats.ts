// Per-player numbers of one team and half, from the report's ball events and shots.
// Positions are normalized for the team (attacks toward x = 105), so thirds read the same for both.
// A role's events belong to whoever played it at the time: the starter before a substitution, the substitute after.
import type { Half, PlayerRating, Report, Substitution, TeamKey } from './api';
import { inHalf } from './passNetwork';
import { Roster, findRating, halfWindow } from './roster';

/** x where the middle and the attacking third start (m from the team's own goal line). */
export const THIRDS = [35, 70] as const;
const PROGRESSIVE_M = 10; // as events.PROGRESSIVE_M: completed passes this far toward goal, ending past halfway

export interface PlayerRow {
  /** One per player and role: "3-0" is the starter of role 3, "3-1" the first substitute there. */
  key: string;
  role: number;
  /** Index of the player in the role's spells; 0 is the starter. */
  stint: number;
  /** As read on the lineup screen (a substitute's, on the substitution banner); '' when not read. */
  name: string;
  /** The role's position on the lineup card. */
  position: string;
  /** The substitution that brought him in / took him off. */
  entry: Substitution | null;
  exit: Substitution | null;
  /** The post-match rating, when the ratings screen was read and has him. */
  rating: PlayerRating | null;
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

export type SortKey =
  | 'role'
  | 'rating'
  | 'passes'
  | 'progressive'
  | 'received'
  | 'receiveX'
  | 'losses'
  | 'recoveries'
  | 'shots';

const third = (x: number) => (x < THIRDS[0] ? 0 : x < THIRDS[1] ? 1 : 2);

const active = (r: PlayerRow) => r.passes + r.received + lossTotal(r) + r.recoveries + r.shots > 0;

export function playerStats(rep: Report, team: TeamKey, half: Half): PlayerRow[] {
  const roster = new Roster(rep.lineups, rep.substitutions);
  const [from, to] = halfWindow(rep.match, half);
  const lineup = rep.lineups.teams.find((l) => l.team === team);
  const rows = new Map<string, PlayerRow>();
  const addRow = (role: number, stint: number): PlayerRow => {
    const key = `${role}-${stint}`;
    let r = rows.get(key);
    if (!r) {
      const spell = roster.stints(team, role)[stint];
      const card = lineup?.players.find((p) => p.role === role);
      const name = spell?.name ?? '';
      r = {
        key,
        role,
        stint,
        name,
        position: card?.position ?? '',
        entry: spell?.entry ?? null,
        exit: spell?.exit ?? null,
        // The lineup's shirt number is the starter's.
        rating: findRating(rep.ratings, team, name, stint === 0 ? (card?.number ?? null) : null),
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
      rows.set(key, r);
    }
    return r;
  };
  const row = (role: number, t: number) => addRow(role, Math.max(0, roster.stintAt(team, role, t)));
  for (let role = 1; role <= 11; role++) for (let i = 0; i < Math.max(1, roster.stints(team, role).length); i++) addRow(role, i);

  const receivedX = new Map<PlayerRow, number[]>();
  for (const e of rep.events) {
    if (e.team !== team || !inHalf(e, half) || e.role === null) continue;
    const r = row(e.role, e.t_s);
    switch (e.type) {
      case 'pass':
        r.passes++;
        r.completed++;
        if (e.x !== null && e.end_x !== null && e.end_x - e.x >= PROGRESSIVE_M && e.end_x > 52.5) r.progressive++;
        if (e.to_role !== null && e.end_x !== null) {
          const catcher = row(e.to_role, e.t_s);
          const xs = receivedX.get(catcher);
          if (xs) xs.push(e.end_x);
          else receivedX.set(catcher, [e.end_x]);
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
  for (const [r, xs] of receivedX) {
    r.received = xs.length;
    r.receiveX = xs.reduce((a, b) => a + b, 0) / xs.length;
  }
  for (const s of rep.shots) {
    if (s.team !== team || (half !== 0 && s.half !== half) || s.role === null) continue;
    const r = row(s.role, s.t_s);
    r.shots++;
    r.xg += s.xg;
  }
  // Whoever was on the pitch in the half is listed; a substitute with nothing in a half is left out of it.
  return [...rows.values()].filter((r) => {
    const spell = roster.stints(team, r.role)[r.stint];
    // A role the lineup screen did not give is listed only when it has events.
    if (!spell) return active(r);
    const played = spell.from < to && spell.to > from;
    return played && (half === 0 || r.stint === 0 || active(r));
  });
}

export const lossTotal = (r: PlayerRow) => r.losses[0] + r.losses[1] + r.losses[2];

/** Sorted copy: role ascending, every other key descending (unknowns last). */
export function sortRows(rows: PlayerRow[], key: SortKey): PlayerRow[] {
  const value = (r: PlayerRow): number => {
    switch (key) {
      case 'role':
        return -r.role;
      case 'rating':
        return r.rating?.rating ?? -Infinity;
      case 'losses':
        return lossTotal(r);
      case 'receiveX':
        return r.receiveX ?? -Infinity;
      default:
        return r[key];
    }
  };
  return [...rows].sort((p, q) => value(q) - value(p) || p.role - q.role || p.stint - q.stint);
}

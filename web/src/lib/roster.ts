// Who plays each report role over time: the lineup card, replaced from each substitution's t_s by the player coming in.
import type { Half, Lineups, PlayerRating, Substitution, TeamKey } from './api';

/** One player's spell in a role. Times are recording seconds; a starter's `from` is -Infinity, the last spell's `to` Infinity. */
export interface Stint {
  name: string;
  from: number;
  to: number;
  /** The substitution that brought him in (null for the starter). */
  entry: Substitution | null;
  /** The substitution that took him off (null while he stays on). */
  exit: Substitution | null;
}

/** A stretch of the recording, [from, to). */
export type TimeWindow = readonly [from: number, to: number];

const keyOf = (team: TeamKey, role: number) => `${team}-${role}`;

export class Roster {
  private readonly byRole = new Map<string, Stint[]>();

  /** A substitution without team or role cannot be placed, so it changes nobody's name here. */
  constructor(lineups: Lineups, substitutions: Substitution[]) {
    for (const l of lineups.teams) {
      for (const p of l.players) {
        if (p.role === null) continue;
        this.byRole.set(keyOf(l.team, p.role), [{ name: p.name, from: -Infinity, to: Infinity, entry: null, exit: null }]);
      }
    }
    const placed = substitutions
      .filter((s) => s.team !== null && s.role !== null)
      .toSorted((a, b) => a.t_s - b.t_s || a.idx - b.idx);
    for (const s of placed) {
      const k = keyOf(s.team!, s.role!);
      const spells = this.byRole.get(k) ?? [];
      const current = spells.at(-1);
      // The same change read twice: the player coming on already plays the role.
      if (current && normName(current.name) === normName(s.player_in)) continue;
      // Without a lineup card the substitution itself names who was on.
      if (current) Object.assign(current, { to: s.t_s, exit: s });
      else spells.push({ name: s.player_out, from: -Infinity, to: s.t_s, entry: null, exit: s });
      spells.push({ name: s.player_in, from: s.t_s, to: Infinity, entry: s, exit: null });
      this.byRole.set(k, spells);
    }
  }

  /** The role's players in order: the starter, then each substitute. [] when the role is unknown. */
  stints(team: TeamKey, role: number): Stint[] {
    return this.byRole.get(keyOf(team, role)) ?? [];
  }

  /** Index in `stints` of the spell playing at recording time `t`; -1 when the role has none. */
  stintAt(team: TeamKey, role: number, t: number): number {
    return spellAt(this.stints(team, role), t);
  }

  playerAt(team: TeamKey, role: number, t: number): string | null {
    const s = this.stints(team, role)[this.stintAt(team, role, t)];
    return s?.name ? s.name : null;
  }

  /** Player of each role ("a-3") at recording time `t`. */
  namesAt(t: number): Map<string, string> {
    const out = new Map<string, string>();
    for (const [k, spells] of this.byRole) {
      const name = spells[spellAt(spells, t)]?.name;
      if (name) out.set(k, name);
    }
    return out;
  }

  /** Players of each role ("a-3") who played at some point of the window, in order of entry. */
  namesIn([from, to]: TimeWindow): Map<string, string[]> {
    const out = new Map<string, string[]>();
    for (const [k, spells] of this.byRole) {
      const names = spells.filter((s) => s.from < to && s.to > from && s.name).map((s) => s.name);
      if (names.length) out.set(k, names);
    }
    return out;
  }
}

/** Index of the spell on at `t`; -1 without spells. */
function spellAt(spells: Stint[], t: number): number {
  for (let i = spells.length - 1; i >= 0; i--) if (spells[i].from <= t) return i;
  return spells.length ? 0 : -1;
}

/** Recording seconds covered by a half; 0 is the whole recording. A start that was not seen leaves that side open. */
export function halfWindow(
  match: { half2_start_s: number | null; extra_start_s: number | null },
  half: Half,
): TimeWindow {
  switch (half) {
    case 0:
      return [-Infinity, Infinity];
    case 1:
      return [-Infinity, match.half2_start_s ?? Infinity];
    case 2:
      return [match.half2_start_s ?? -Infinity, match.extra_start_s ?? Infinity];
    case 3:
      return [match.extra_start_s ?? -Infinity, Infinity];
  }
}

/** Name as compared across screens: no accents, case or punctuation. */
export const normName = (n: string) =>
  n
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim();

/** The post-match rating of a player: by name within the team, else by shirt number (the lineup's, when read). */
export function findRating(
  ratings: PlayerRating[],
  team: TeamKey,
  name: string,
  number: number | null,
): PlayerRating | null {
  const mine = ratings.filter((r) => r.team === team);
  const n = normName(name);
  const byName = n ? mine.find((r) => normName(r.name) === n) : undefined;
  if (byName) return byName;
  return (number !== null && mine.find((r) => r.number === number)) || null;
}

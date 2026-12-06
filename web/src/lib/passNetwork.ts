// Pass network of one team and half: players (report roles) at their mean position with the ball, linked by completed passes.
import type { Half, MatchEvent, Report, Role, TeamKey } from './api';
import { toPitch } from './format';

export interface NetNode {
  role: number;
  /** Mean position with the ball, on the drawn pitch (team b mirrored). */
  px: number;
  py: number;
  made: number;
  received: number;
}

/** Passes between two roles, both directions; `lo` < `hi`. */
export interface NetEdge {
  lo: number;
  hi: number;
  loToHi: number;
  hiToLo: number;
  count: number;
}

export interface Network {
  nodes: NetNode[];
  edges: NetEdge[];
  /** Completed passes of the team in the half, linked or not. */
  passes: number;
}

export const inHalf = (e: MatchEvent, half: Half) => half === 0 || e.half === half;

export function buildNetwork(events: MatchEvent[], roles: Role[], team: TeamKey, half: Half): Network {
  const made = new Map<number, number>();
  const received = new Map<number, number>();
  const pairs = new Map<string, NetEdge>();
  let passes = 0;
  for (const e of events) {
    if (e.team !== team || e.type !== 'pass' || !inHalf(e, half) || e.role === null || e.to_role === null) continue;
    passes++;
    made.set(e.role, (made.get(e.role) ?? 0) + 1);
    received.set(e.to_role, (received.get(e.to_role) ?? 0) + 1);
    const lo = Math.min(e.role, e.to_role);
    const hi = Math.max(e.role, e.to_role);
    if (lo === hi) continue;
    const key = `${lo}-${hi}`;
    const edge = pairs.get(key) ?? { lo, hi, loToHi: 0, hiToLo: 0, count: 0 };
    if (e.role === lo) edge.loToHi++;
    else edge.hiToLo++;
    edge.count++;
    pairs.set(key, edge);
  }
  const nodes = roles
    .filter((r) => r.team === team && r.half === half && r.phase === 'in')
    .map((r) => {
      const [px, py] = toPitch(team, r.x, r.y);
      return { role: r.role, px, py, made: made.get(r.role) ?? 0, received: received.get(r.role) ?? 0 };
    });
  const placed = new Set(nodes.map((n) => n.role));
  const edges = [...pairs.values()].filter((e) => placed.has(e.lo) && placed.has(e.hi));
  return { nodes, edges, passes };
}

/** Player of each report role ("a-3"), from the lineup screen. */
export function lineupNames(rep: Report): Map<string, string> {
  const names = new Map<string, string>();
  for (const l of rep.lineups.teams)
    for (const p of l.players) if (p.role !== null) names.set(`${l.team}-${p.role}`, p.name);
  return names;
}

// "Lamine Yamal" -> "Yamal", "Frenkie de Jong" -> "de Jong", "Neymar Jr" -> "Neymar".
export function shortName(n: string): string {
  const w = n.split(/\s+/).filter((x) => x && !/^(jr\.?|j[uú]nior)$/i.test(x));
  if (w.length <= 1) return w[0] ?? n;
  const [prev, last] = w.slice(-2);
  return /^(de|da|do|dos|das|van|von|di|del|der|le|la)$/i.test(prev) ? `${prev} ${last}` : last;
}

export const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

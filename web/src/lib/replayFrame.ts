// What the replay draws at a fractional frame position.
import type { Frame } from './api';

/** Frames further apart than this (s) are a radar gap: show the earlier one, do not slide across. */
const MAX_BLEND_S = 0.25;

type Pt = [number, number];
const mix = (a: Pt, b: Pt, f: number): Pt => [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];

export interface Shown {
  t_s: number;
  half: Frame['half'];
  possession: Frame['possession'];
  dead: boolean;
  ball: Pt | null;
  players: Pt[];
}

/** Frame `pos` (index, fractional) of a non-empty list: the 10 Hz samples are blended so motion looks smooth. */
export function shownAt(frames: Frame[], pos: number): Shown {
  const i = Math.min(Math.max(0, Math.floor(pos)), frames.length - 1);
  const a = frames[i];
  const b = frames[Math.min(i + 1, frames.length - 1)];
  const f = pos - i;
  if (a === b || f <= 0 || b.t_s - a.t_s > MAX_BLEND_S || b.players.length !== a.players.length) return a;
  return {
    t_s: a.t_s + (b.t_s - a.t_s) * f,
    half: a.half,
    possession: a.possession,
    dead: a.dead,
    ball: a.ball && b.ball ? mix(a.ball, b.ball, f) : a.ball,
    players: a.players.map((p, k) => mix(p, b.players[k], f)),
  };
}

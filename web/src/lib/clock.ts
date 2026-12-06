// Game minute of a recording time, from the HUD clock reads (api.ts ClockRead).
import type { ClockRead } from './api';
import { clock as mmss } from './format';

/** Reads further apart than this (s of recording) are not interpolated: the clock was off screen. */
const MAX_GAP_S = 30;
/** Without a bracketing pair, a single read this close still gives the clock. */
const NEAR_S = 5;

/** Game seconds at recording time `t`, or null when no read is close enough. `reads` is in time order. */
export function gameSeconds(reads: ClockRead[], t: number): number | null {
  let lo = 0;
  let hi = reads.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (reads[mid].t_s < t) lo = mid + 1;
    else hi = mid;
  }
  const prev = reads[lo - 1];
  const next = reads[lo];
  if (next?.t_s === t) return next.game_s;
  // A drop in game_s between two reads is the half-time reset, not a stretch to interpolate over.
  if (prev && next && next.t_s - prev.t_s < MAX_GAP_S && next.game_s >= prev.game_s) {
    return prev.game_s + ((t - prev.t_s) / (next.t_s - prev.t_s)) * (next.game_s - prev.game_s);
  }
  const dp = prev ? t - prev.t_s : Infinity;
  const dn = next ? next.t_s - t : Infinity;
  if (Math.min(dp, dn) > NEAR_S) return null;
  return dp <= dn ? prev!.game_s : next!.game_s;
}

/** "34'", "45+2'", "90+3'": the minute in progress; past the half's end it is stoppage time. */
export function minuteLabel(gameS: number, half: 1 | 2): string {
  const minute = Math.floor(gameS / 60) + 1;
  const end = half === 1 ? 45 : 90;
  return minute > end ? `${end}+${minute - end}'` : `${minute}'`;
}

/** Game minute at recording time `t`, or null without a clock read nearby. */
export function gameMinute(reads: ClockRead[], t: number, half: 1 | 2): string | null {
  const g = gameSeconds(reads, t);
  return g === null ? null : minuteLabel(g, half);
}

/** Game minute, or the recording time (mm:ss) when the clock was not read nearby. */
export const whenLabel = (reads: ClockRead[], t: number, half: 1 | 2): string =>
  gameMinute(reads, t, half) ?? mmss(t);

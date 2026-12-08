// Game minute of a recording time, from the HUD clock reads (api.ts ClockRead).
import type { ClockRead } from './api';
import { clock as mmss } from './format';

/** Reads further apart than this (s of recording) are not interpolated: the clock was off screen. */
const MAX_GAP_S = 30;
/** Without a bracketing pair, a single read this close still gives the clock. */
const NEAR_S = 5;

/** Index of the first read at or after `t` (`after`: strictly after). `reads` is in time order. */
function searchReads(reads: ClockRead[], t: number, after = false): number {
  let lo = 0;
  let hi = reads.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (reads[mid].t_s < t || (after && reads[mid].t_s === t)) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

/** Game seconds at recording time `t`, or null when no read is close enough. `reads` is in time order. */
export function gameSeconds(reads: ClockRead[], t: number): number | null {
  const lo = searchReads(reads, t);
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

/** Minute each period ends at: the halves, then extra time's two halves. */
const PERIOD_ENDS = [45, 90, 105, 120];
/** A period's first read can be this far (s) below its start: the HUD cleaning (hud.py) allows it. */
const START_SLACK_S = 2;

/** "34'", "45+2'", "90+3'", "105+1'": the minute in progress; past the end of its period
 * (`periodStartS`, the clock when the period started) it is stoppage time. */
export function minuteLabel(gameS: number, periodStartS: number): string {
  const minute = Math.floor(gameS / 60) + 1;
  const end = PERIOD_ENDS.find((m) => m * 60 > periodStartS + START_SLACK_S);
  return end !== undefined && minute > end ? `${end}+${minute - end}'` : `${minute}'`;
}

/** The clock when the period of recording time `t` started: the first read after the last
 * restart (the clock running back) at or before `t`. */
export function periodStart(reads: ClockRead[], t: number): number {
  let i = Math.max(0, searchReads(reads, t, true) - 1);
  while (i > 0 && reads[i - 1].game_s <= reads[i].game_s) i--;
  return reads[i]?.game_s ?? 0;
}

/** Game minute at recording time `t`, or null without a clock read nearby. */
export function gameMinute(reads: ClockRead[], t: number): string | null {
  const g = gameSeconds(reads, t);
  return g === null ? null : minuteLabel(g, periodStart(reads, t));
}

/** Game minute, or the recording time (mm:ss) when the clock was not read nearby. */
export const whenLabel = (reads: ClockRead[], t: number): string => gameMinute(reads, t) ?? mmss(t);

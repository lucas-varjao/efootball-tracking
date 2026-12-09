// What was out of the ordinary in a match: the baseline rows (GET /api/matches/{id}/baseline)
// that fall outside the other matches' range, or in the top or bottom of it.
import type { BaselineRow, Range, TeamKey } from './api';
import { METRIC_LABEL, METRIC_UNIT, type MetricKey } from './format';
import { METRIC_GROUPS, METRIC_PHASE_LABEL, formatMetric, type ValueFormat } from './metricLabels';

/** Share of the other matches (from either end) that counts as "usually" extreme. */
export const EDGE_SHARE = 0.1;

export interface MetricInfo {
  label: string;
  unit: string;
  format: ValueFormat;
}

const INFO = new Map<string, MetricInfo>();
for (const g of METRIC_GROUPS) {
  for (const m of g.metrics) INFO.set(`team_metrics|${m.key}`, { label: m.label, unit: m.unit, format: m.format });
  for (const s of g.shares?.items ?? []) {
    INFO.set(`team_metrics|${s.key}`, { label: `${g.shares!.title}: ${s.label}`, unit: '', format: 'pct' });
  }
}
for (const key of Object.keys(METRIC_LABEL) as MetricKey[]) {
  INFO.set(`phases|${key}`, { label: METRIC_LABEL[key], unit: METRIC_UNIT[key], format: 'm' });
}

/** Label, unit and format of a row's metric; the raw name when the dashboard has no label for it. */
export function metricInfo(row: Pick<BaselineRow, 'source' | 'metric'>): MetricInfo {
  return INFO.get(`${row.source}|${row.metric}`) ?? { label: row.metric, unit: '', format: 'dec' };
}

export type Side = 'high' | 'low';

export interface Unusual {
  row: BaselineRow;
  info: MetricInfo;
  /** Label with the phase in words when it is not the whole match. */
  title: string;
  range: Range;
  /** Where this match stands: above or below the other matches. */
  side: Side;
  /** Outside every other match's value: a record. */
  record: boolean;
  /** Larger = more extreme; comparable across metrics. */
  score: number;
}

/** The row's standing against the other matches, or null when it is within the usual. */
export function unusual(row: BaselineRow): Unusual | null {
  const range = row.all;
  if (!range) return null;
  const v = row.value;
  const record = v < range.min || v > range.max;
  const edge = range.rank <= EDGE_SHARE || range.rank >= 1 - EDGE_SHARE;
  // Every other match has the same value as this one: nothing stands out.
  if (range.max === range.min && v === range.min) return null;
  if (!record && !edge) return null;
  // Tied with the other matches' lowest or highest: rank (share strictly below) would mark
  // a tie at the bottom and not one at the top, and a tie does not stand out anyway.
  if (!record && (v === range.min || v === range.max)) return null;
  const side: Side = v > range.max ? 'high' : v < range.min ? 'low' : range.rank >= 0.5 ? 'high' : 'low';
  const spread = range.max - range.min || Math.abs(range.mean) || 1;
  const outside = v > range.max ? v - range.max : v < range.min ? range.min - v : 0;
  // Records first, by how far past the range they are; then the edges, by how close to it.
  const score = record ? 1 + outside / spread : 2 * Math.abs(range.rank - 0.5);
  const info = metricInfo(row);
  const phase = row.phase === 'all' ? '' : ` · ${METRIC_PHASE_LABEL[row.phase]}`;
  return { row, info, title: `${info.label}${phase}`, range, side, record, score };
}

/** The unusual rows of one team, most extreme first. */
export function unusualOf(rows: BaselineRow[], team: TeamKey): Unusual[] {
  return rows
    .filter((r) => r.team === team)
    .map(unusual)
    .filter((u): u is Unusual => u !== null)
    .sort((a, b) => b.score - a.score || a.title.localeCompare(b.title, 'pt-BR'));
}

/** A value with its unit, in the metric's format. */
export function withUnit(v: number, info: MetricInfo): string {
  const s = formatMetric(v, info.format);
  return info.unit ? `${s} ${info.unit}` : s;
}

/** "5,5 (4,0 a 6,5)" as a person reads it. */
export function usual(range: Range, info: MetricInfo): string {
  if (range.min === range.max) return withUnit(range.mean, info);
  return `${withUnit(range.mean, info)} (de ${formatMetric(range.min, info.format)} a ${withUnit(range.max, info)})`;
}

/** What to call this match's standing: a record or just near the end of the range. */
export function standing(u: Unusual): string {
  if (u.record) return u.side === 'high' ? 'maior de todas' : 'menor de todas';
  return u.side === 'high' ? 'entre os maiores' : 'entre os menores';
}

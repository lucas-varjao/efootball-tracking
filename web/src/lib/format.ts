import type { Half, Phase, TeamKey } from './api';

export const PITCH = { w: 105, h: 68 };

export const teamColour = (t: TeamKey) => (t === 'a' ? 'var(--team-a)' : 'var(--team-b)');

export const HALF_LABEL: Record<Half, string> = { 0: 'Jogo todo', 1: '1º tempo', 2: '2º tempo', 3: 'Prorrogação' };

/** The halves a match has, for the half filters: extra time only when it was played. */
export const halvesOf = (match: { extra_start_s: number | null }): Half[] =>
  match.extra_start_s === null ? [0, 1, 2] : [0, 1, 2, 3];

/** Where the second half and extra time start on a recording timeline. */
export const periodMarks = (match: { half2_start_s: number | null; extra_start_s: number | null }) =>
  [
    { t: match.half2_start_s, label: HALF_LABEL[2] },
    { t: match.extra_start_s, label: HALF_LABEL[3] },
  ].filter((m): m is { t: number; label: string } => m.t !== null);

export const PHASE_LABEL: Record<Phase, string> = {
  all: 'Tudo',
  in: 'Com a bola',
  out: 'Sem a bola',
};

export const METRIC_LABEL = {
  line_height: 'Altura da linha defensiva',
  length: 'Comprimento',
  width: 'Largura',
  area: 'Área (compactação)',
  centroid_x: 'Centro do time',
} as const;
export type MetricKey = keyof typeof METRIC_LABEL;

export const METRIC_UNIT: Record<MetricKey, string> = {
  line_height: 'm',
  length: 'm',
  width: 'm',
  area: 'm²',
  centroid_x: 'm',
};

export const METRIC_HELP: Record<MetricKey, string> = {
  line_height: 'distância média da linha de defesa até o próprio gol',
  length: 'do jogador de linha mais recuado ao mais avançado',
  width: 'entre os jogadores de linha mais abertos',
  area: 'área do contorno dos 10 jogadores de linha; menor = mais compacto',
  centroid_x: 'distância média dos jogadores de linha até o próprio gol',
};

export function clock(s: number): string {
  const m = Math.floor(s / 60);
  return `${m}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
}

export const fmt = (v: number, digits = 1) =>
  v.toLocaleString('pt-BR', { minimumFractionDigits: digits, maximumFractionDigits: digits });

export const pct = (v: number) => `${Math.round(v * 100)}%`;

/** Normalized positions attack toward x = 105; team b is drawn mirrored so the two face each other. */
export function toPitch(team: TeamKey, x: number, y: number): [number, number] {
  return team === 'a' ? [x, y] : [PITCH.w - x, PITCH.h - y];
}

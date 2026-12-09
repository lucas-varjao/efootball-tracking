// Labels, units and one-line meanings of the tactical metrics (names in
// src/efootball_tracking/tactics.py and events.py, METRICS), in pt-BR.
import type { Half, MetricPhase, TeamKey, TeamMetric } from './api';
import { fmt, pct } from './format';

export const METRIC_PHASE_LABEL: Record<MetricPhase, string> = {
  all: 'todos os momentos',
  in: 'com a bola',
  out: 'sem a bola',
  trans_in: 'logo após ganhar a bola',
  trans_out: 'logo após perder a bola',
};

export type ValueFormat = 'm' | 'count' | 'dec' | 'pct';

export interface TacticMetric {
  key: string;
  label: string;
  /** What it measures, in a person's words. */
  help: string;
  /** Shown after the label; '' when the format says it (counts, shares). */
  unit: string;
  format: ValueFormat;
  /** Phases the pipeline aggregates it in; one table row each. */
  phases: readonly MetricPhase[];
}

/** A share of a whole drawn as a bar (block height, lane of the ball). */
export interface ShareMetric {
  key: string;
  label: string;
  help: string;
}

export interface MetricGroup {
  id: string;
  title: string;
  blurb: string;
  metrics: TacticMetric[];
  /** Extra drawing under the table: stacked bar of the block or the five lanes. */
  shares?: { kind: 'block' | 'lanes'; phase: MetricPhase; title: string; note: string; items: ShareMetric[] };
}

const ALL_PHASES = ['all', 'in', 'out', 'trans_in', 'trans_out'] as const;

export const METRIC_GROUPS: MetricGroup[] = [
  {
    id: 'structure',
    title: 'Estrutura',
    blurb: 'Distância entre as linhas do time, no sentido do ataque. Menor = time mais compacto.',
    metrics: [
      {
        key: 'gap_def_mid',
        label: 'Defesa ↔ meio-campo',
        help: 'Distância média entre a linha de defesa e a linha seguinte.',
        unit: 'm',
        format: 'm',
        phases: ALL_PHASES,
      },
      {
        key: 'gap_mid_att',
        label: 'Meio-campo ↔ ataque',
        help: 'Distância média entre a penúltima linha e a linha de frente.',
        unit: 'm',
        format: 'm',
        phases: ALL_PHASES,
      },
    ],
  },
  {
    id: 'pressure',
    title: 'Pressão e defesa',
    blurb: 'Como o time se comporta quando o adversário está com a bola.',
    metrics: [
      {
        key: 'press_dist',
        label: 'Marcador mais próximo da bola',
        help: 'Distância do jogador de linha mais próximo até a bola. Menor = pressão mais perto.',
        unit: 'm',
        format: 'm',
        phases: ['out', 'trans_out'],
      },
      {
        key: 'press_count',
        label: 'Jogadores perto da bola',
        help: 'Quantos jogadores de linha estão a até 10 m da bola.',
        unit: 'jogadores',
        format: 'dec',
        phases: ['out', 'trans_out'],
      },
      {
        key: 'behind_ball',
        label: 'Jogadores atrás da bola',
        help: 'Jogadores de linha entre a bola e o próprio gol. Mais = time mais protegido.',
        unit: 'jogadores',
        format: 'dec',
        phases: ['in', 'out', 'trans_in', 'trans_out'],
      },
    ],
    shares: {
      kind: 'block',
      phase: 'out',
      title: 'Altura do bloco sem a bola',
      note: 'Parte do tempo sem a bola em que a linha defensiva ficou: baixa (menos de 30 m do próprio gol), média (30 a 45 m) ou alta (45 m ou mais).',
      items: [
        { key: 'block_low', label: 'baixo', help: 'linha defensiva a menos de 30 m do próprio gol' },
        { key: 'block_mid', label: 'médio', help: 'linha defensiva entre 30 e 45 m do próprio gol' },
        { key: 'block_high', label: 'alto', help: 'linha defensiva a 45 m ou mais do próprio gol' },
      ],
    },
  },
  {
    id: 'space',
    title: 'Espaço e ataque',
    blurb: 'Quanto do campo o time ocupa e por onde a bola anda quando ele ataca.',
    metrics: [
      {
        key: 'space_share',
        label: 'Domínio do campo',
        help: 'Parte do campo mais perto de jogadores deste time do que do adversário.',
        unit: '',
        format: 'pct',
        phases: ['all', 'in', 'out'],
      },
      {
        key: 'space_final_third',
        label: 'Domínio do terço final',
        help: 'Parte do terço final do adversário (a partir de 70 m) mais perto deste time.',
        unit: '',
        format: 'pct',
        phases: ['in'],
      },
      {
        key: 'field_tilt',
        label: 'Território',
        help: 'Do tempo com a bola, a parte em que ela estava no terço final do adversário.',
        unit: '',
        format: 'pct',
        phases: ['in'],
      },
    ],
    shares: {
      kind: 'lanes',
      phase: 'in',
      title: 'Corredores da bola no ataque',
      note: 'Do tempo com a bola, em qual corredor ela estava. Da esquerda para a direita de quem ataca (cada time visto na própria direção de ataque).',
      items: [
        { key: 'lane_left', label: 'esquerda', help: 'corredor da esquerda' },
        { key: 'lane_half_left', label: 'meia-esq.', help: 'corredor intermediário da esquerda' },
        { key: 'lane_centre', label: 'centro', help: 'corredor central' },
        { key: 'lane_half_right', label: 'meia-dir.', help: 'corredor intermediário da direita' },
        { key: 'lane_right', label: 'direita', help: 'corredor da direita' },
      ],
    },
  },
  {
    id: 'ball',
    title: 'Bola',
    blurb: 'Passes, recuperações e perdas em jogo corrido.',
    metrics: [
      { key: 'passes', label: 'Passes tentados', help: 'Passes certos e errados.', unit: '', format: 'count', phases: ['all'] },
      { key: 'passes_completed', label: 'Passes certos', help: 'Passes que chegaram a um companheiro.', unit: '', format: 'count', phases: ['all'] },
      { key: 'pass_accuracy', label: 'Precisão de passe', help: 'Passes certos em relação aos tentados.', unit: '', format: 'pct', phases: ['all'] },
      {
        key: 'progressive_passes',
        label: 'Passes progressivos',
        help: 'Passes certos que levam a bola 10 m ou mais em direção ao gol e terminam depois do meio-campo.',
        unit: '',
        format: 'count',
        phases: ['all'],
      },
      { key: 'recoveries', label: 'Recuperações de bola', help: 'Vezes em que o time tomou a bola do adversário.', unit: '', format: 'count', phases: ['all'] },
      {
        key: 'recovery_x',
        label: 'Altura das recuperações',
        help: 'Distância média do próprio gol onde o time recupera a bola. Maior = recupera mais alto.',
        unit: 'm',
        format: 'm',
        phases: ['all'],
      },
      { key: 'losses', label: 'Perdas de bola', help: 'Passes errados e bolas tomadas pelo adversário.', unit: '', format: 'count', phases: ['all'] },
      {
        key: 'counterpress',
        label: 'Contrapressão',
        help: 'Das bolas perdidas, a parte que o time recuperou em até 5 s.',
        unit: '',
        format: 'pct',
        phases: ['all'],
      },
      { key: 'final_third_entries', label: 'Entradas no terço final', help: 'Vezes em que a bola entrou no terço final do adversário numa posse.', unit: '', format: 'count', phases: ['all'] },
      { key: 'box_entries', label: 'Entradas na área', help: 'Vezes em que a bola entrou na área do adversário numa posse.', unit: '', format: 'count', phases: ['all'] },
      {
        key: 'fast_breaks',
        label: 'Contra-ataques',
        help: 'Bolas recuperadas que chegaram à área do adversário em até 15 s. Os do adversário são os contra-ataques sofridos.',
        unit: '',
        format: 'count',
        phases: ['all'],
      },
      { key: 'sequences', label: 'Sequências de posse', help: 'Trechos em que o time manteve a bola em jogo corrido.', unit: '', format: 'count', phases: ['all'] },
      { key: 'seq_passes', label: 'Passes por sequência', help: 'Média de passes certos em cada sequência de posse.', unit: '', format: 'dec', phases: ['all'] },
      { key: 'seq_s', label: 'Duração da sequência', help: 'Duração média de uma sequência de posse.', unit: 's', format: 'dec', phases: ['all'] },
      {
        key: 'ppda',
        label: 'PPDA',
        help: 'Passes do adversário nos seus 60% iniciais do campo para cada bola que este time recupera ali. Menor = pressiona mais.',
        unit: '',
        format: 'dec',
        phases: ['all'],
      },
    ],
  },
];

export function formatMetric(value: number | undefined, format: ValueFormat): string {
  if (value === undefined || !Number.isFinite(value)) return '—';
  switch (format) {
    case 'm':
    case 'dec':
      return fmt(value, 1);
    case 'count':
      return fmt(value, 0);
    case 'pct':
      return pct(value);
  }
}

/** One half's metrics by team, phase and name. */
export class MetricIndex {
  #values = new Map<string, number>();

  constructor(rows: TeamMetric[], half: Half) {
    for (const r of rows) if (r.half === half) this.#values.set(`${r.team}|${r.phase}|${r.metric}`, r.value);
  }

  get(team: TeamKey, phase: MetricPhase, metric: string): number | undefined {
    return this.#values.get(`${team}|${phase}|${metric}`);
  }
}

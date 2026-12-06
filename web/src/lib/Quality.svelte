<script lang="ts">
  import { clock, fmt, pct } from './format';

  let { q, codes = { a: 'A', b: 'B' } }: { q: Record<string, number>; codes?: Record<string, string> } = $props();

  const MOMENT = { half: '1º tempo', full: 'jogo' } as const;
  const signed = (e: number, unit: string) => `${e >= 0 ? '+' : '−'}${fmt(Math.abs(e), 1)} ${unit}`;
  const rows = $derived([
    ['Frames com radar', fmt(q.radar_frames ?? 0, 0), 'frames do vídeo em que o radar estava na tela'],
    ['Tempo analisado', clock(q.analysed_s ?? 0), 'tempo com os 22 jogadores posicionados (amostrado a 10 Hz)'],
    ['22 jogadores no frame', pct(q.full_frames_share ?? 0), 'frames de radar com as 22 posições preenchidas'],
    ['Posições observadas', pct(q.observed_share ?? 0), 'o restante foi interpolado pelo tracking (ponto encoberto)'],
    ['Bola localizada', pct(q.ball_share ?? 0), 'frames de radar com a posição da bola'],
    ['Posse conhecida', pct(q.possession_known_share ?? 0), 'tempo em que se sabe qual time tem a bola'],
    ['Trechos de tracking', fmt(q.segments ?? 0, 0), 'o tracking recomeça a cada replay ou corte'],
    ['Processamento', `${fmt((q.tracking_s ?? 0) + (q.analysis_s ?? 0), 1)} s`, 'tracking + análise (sem a extração do radar)'],
    ...(['half', 'full'] as const)
      .filter((m) => q[`possession_error_${m}`] !== undefined)
      .map((m) => {
        const e = q[`possession_error_${m}`];
        return [
          `Erro da posse (${MOMENT[m]})`,
          signed(e, 'pts'),
          'posse estimada pelo radar menos a da tela de estatísticas do jogo',
        ];
      }),
    ...(q.dead_share !== undefined
      ? [['Bola parada', pct(q.dead_share), 'tempo analisado com a bola parada (fora de todas as médias)']]
      : []),
    ...(q.clock_share !== undefined
      ? [['Relógio do HUD', pct(q.clock_share), 'tempo analisado com o minuto do jogo lido no placar']]
      : []),
    ...(['half', 'full'] as const)
      .filter((m) => q[`hud_goals_ok_${m}`] !== undefined)
      .map((m) => [
        `Gols do HUD (${MOMENT[m]})`,
        q[`hud_goals_ok_${m}`] ? 'conferem' : 'não conferem',
        'gols lidos no placar do HUD contra o placar da tela de estatísticas',
      ]),
    ...(['full', 'half'] as const).flatMap((m) =>
      (['a', 'b'] as const)
        .filter((t) => q[`passes_error_${m}_${t}`] !== undefined)
        .map((t) => [
          `Passes ${codes[t]} (${MOMENT[m]})`,
          `${signed(q[`passes_error_${m}_${t}`], '%')} · certos ${signed(q[`passes_ok_error_${m}_${t}`] ?? 0, '%')}`,
          'passes detectados menos os da tela de estatísticas do jogo, em % dos do jogo',
        ]),
    ),
  ]);
</script>

<dl>
  {#each rows as [k, v, help] (k)}
    <div title={help}>
      <dt class="muted">{k}</dt>
      <dd class="num">{v}</dd>
    </div>
  {/each}
</dl>

<style>
  dl {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(170px, 1fr));
    gap: 12px;
    margin: 0;
  }
  dt {
    font-size: 12px;
  }
  dd {
    margin: 2px 0 0;
    font-size: 18px;
    font-weight: 600;
  }
</style>

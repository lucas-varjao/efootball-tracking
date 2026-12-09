<script lang="ts">
  import type { Half, Report, Shot, TeamKey } from './api';
  import { whenLabel } from './clock';
  import { HALF_LABEL, PITCH, fmt, teamColour, toPitch } from './format';
  import PitchLines from './PitchLines.svelte';
  import { Roster } from './roster';
  import { OUTCOME_LABEL, scorerOf, shotTotals, shotsIn } from './shotData';

  interface Props {
    rep: Report;
    half: Half;
  }
  let { rep, half }: Props = $props();

  const shots = $derived(shotsIn(rep.shots, half).toSorted((a, b) => a.t_s - b.t_s));
  // Who was on at the shot (a substitute after his entry); a goal names the scorer the game showed.
  const roster = $derived(new Roster(rep.lineups, rep.substitutions));
  const totals = $derived(rep.teams.map((t) => ({ team: t, ...shotTotals(rep, t.team, half) })));
  let chosen = $state<number | null>(null);
  // A shot picked in another half is not on the map: nothing is picked then.
  const picked = $derived(shots.some((s) => s.idx === chosen) ? chosen : null);

  // Marker radius grows with the chance (area ~ xG), so big chances stand out.
  const radius = (s: Shot) => 0.9 + 2.6 * Math.sqrt(s.xg);
  const at = (team: TeamKey, x: number, y: number) => toPitch(team, x, y);
  const who = (s: Shot) =>
    scorerOf(s, rep.scorers)?.scorer ||
    (s.role === null ? '' : (roster.playerAt(s.team, s.role, s.t_s) ?? `função ${s.role}`));
  const code = (t: TeamKey) => rep.teams.find((x) => x.team === t)?.code ?? t;
  const versus = (own: number, game: number | null | undefined) =>
    game === null || game === undefined ? '' : own === game ? ' ✓' : ` (jogo: ${game})`;
</script>

{#if rep.shots.length || rep.team_metrics.length}
  <section class="card">
    <h2>Chutes</h2>
    <p class="muted small">
      Chutes {half === 3 ? 'da' : 'do'} {HALF_LABEL[half].toLowerCase()} detectados no radar: a bola saindo em direção ao gol do terço final. O
      tamanho da marca é o xG, a chance de gol estimada pela distância e pelo ângulo; entre parênteses, a contagem da tela
      de estatísticas do jogo quando ela difere.
    </p>
    {#if !rep.shots.length}
      <p class="muted">Sem chutes detectados: reprocesse a partida para detectá-los.</p>
    {:else}
      <table>
        <thead>
          <tr>
            <th></th>
            <th>Chutes</th>
            <th>No gol</th>
            <th>Gols</th>
            <th>xG</th>
          </tr>
        </thead>
        <tbody>
          {#each totals as t (t.team.team)}
            <tr>
              <th scope="row"><span class="swatch" style:background={teamColour(t.team.team)}></span>{t.team.name}</th>
              <td class="num">{t.shots}<span class="muted">{versus(t.shots, t.game?.shots)}</span></td>
              <td class="num">{t.onTarget}<span class="muted">{versus(t.onTarget, t.game?.onTarget)}</span></td>
              <td class="num">{t.goals}</td>
              <td class="num">{fmt(t.xg, 2)}</td>
            </tr>
          {/each}
        </tbody>
      </table>

      <div class="grid2">
        <svg viewBox="-2 -2 {PITCH.w + 4} {PITCH.h + 4}" role="img" aria-label="Mapa de chutes">
          <rect x="-2" y="-2" width={PITCH.w + 4} height={PITCH.h + 4} fill="var(--pitch)" />
          <PitchLines />
          {#each shots as s (s.idx)}
            {@const [px, py] = at(s.team, s.x, s.y)}
            {@const colour = teamColour(s.team)}
            {#if s.end_x !== null && s.end_y !== null}
              {@const [ex, ey] = at(s.team, s.end_x, s.end_y)}
              <line
                x1={px}
                y1={py}
                x2={ex}
                y2={ey}
                stroke={colour}
                stroke-width="0.3"
                opacity={picked === null || picked === s.idx ? 0.7 : 0.15}
              />
            {/if}
            <circle
              cx={px}
              cy={py}
              r={radius(s)}
              fill={s.outcome === 'goal' || s.outcome === 'saved' ? colour : 'none'}
              fill-opacity={s.outcome === 'saved' ? 0.45 : 1}
              stroke={s.outcome === 'goal' ? 'var(--text-primary)' : colour}
              stroke-width={s.outcome === 'goal' ? 0.6 : 0.4}
              stroke-dasharray={s.outcome === 'blocked' ? '0.8 0.6' : undefined}
              opacity={picked === null || picked === s.idx ? 1 : 0.3}
            >
              <title>{code(s.team)} · {OUTCOME_LABEL[s.outcome]} · xG {fmt(s.xg, 2)}{who(s) ? ` · ${who(s)}` : ''}</title>
            </circle>
          {/each}
        </svg>
        <ul class="list">
          {#each shots as s (s.idx)}
            <li>
              <button aria-current={picked === s.idx} onclick={() => (chosen = picked === s.idx ? null : s.idx)}>
                <span class="when num">{whenLabel(rep.clock, s.t_s)}</span>
                <span class="swatch" style:background={teamColour(s.team)}></span>
                <span class="code">{code(s.team)}</span>
                <span class={['what', s.outcome === 'goal' && 'goal']}>{OUTCOME_LABEL[s.outcome]}</span>
                <span class="muted">{who(s)}</span>
                <span class="num xg">xG {fmt(s.xg, 2)}</span>
              </button>
            </li>
          {:else}
            <li class="muted">Nenhum chute neste tempo.</li>
          {/each}
        </ul>
      </div>
      <p class="muted small legend">
        Cheio: gol (contorno claro) ou defendido (mais claro); vazado: para fora; tracejado: bloqueado. A linha vai até
        onde a bola parou. {code('a')} ataca → e {code('b')} ataca ←.
      </p>
    {/if}
  </section>
{/if}

<style>
  .small {
    font-size: 12px;
    margin: 4px 0 10px;
  }
  table {
    border-collapse: collapse;
    margin-bottom: 12px;
  }
  th,
  td {
    padding: 5px 12px;
    border-bottom: 1px solid var(--grid);
    text-align: right;
  }
  th[scope='row'] {
    text-align: left;
    font-weight: 400;
  }
  .grid2 {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
    gap: 20px;
    align-items: start;
  }
  svg {
    display: block;
    width: 100%;
    border-radius: 8px;
  }
  .list {
    list-style: none;
    margin: 0;
    padding: 0;
    max-height: 340px;
    overflow-y: auto;
  }
  .list button {
    display: flex;
    gap: 8px;
    align-items: center;
    width: 100%;
    padding: 6px 8px;
    background: none;
    border: 0;
    border-bottom: 1px solid var(--grid);
    color: inherit;
    font: inherit;
    text-align: left;
    cursor: pointer;
  }
  .list button[aria-current='true'] {
    background: var(--surface-2);
  }
  .when {
    width: 44px;
  }
  .code {
    width: 40px;
  }
  .what {
    width: 80px;
  }
  .goal {
    font-weight: 600;
  }
  .xg {
    margin-left: auto;
  }
  .legend {
    margin-top: 8px;
  }
</style>

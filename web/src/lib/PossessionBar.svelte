<script lang="ts">
  import { gamePossession, type GameScreen, type Possession, type Team } from './api';
  import { HALF_LABEL, clock, pct } from './format';

  interface Props {
    rows: Possession[];
    teams: Team[];
    game: GameScreen[];
  }
  let { rows, teams, game }: Props = $props();
  const code = (t: 'a' | 'b') => teams.find((x) => x.team === t)?.code ?? t;
  // The half-time screen covers half 1, the full-time screen the whole match.
  const screenFor = (half: number) => game.find((g) => g.moment === (half === 1 ? 'half' : 'full'));
</script>

<div class="rows">
  <div class="row head muted">
    <span></span><span></span><span>estimada pelo radar</span><span></span>
    <span class="game">jogo ({code('a')})</span>
  </div>
  {#each rows as r (r.half)}
    {@const known = r.a_s + r.b_s}
    {@const a = known ? r.a_s / known : 0.5}
    {@const g = r.half === 2 ? null : gamePossession(screenFor(r.half), teams, 'a')}
    <div class="row">
      <span class="label muted">{HALF_LABEL[r.half]}</span>
      <span class="num val">{code('a')} {pct(a)}</span>
      <div class="bar" title="{code('a')} {clock(r.a_s)} · {code('b')} {clock(r.b_s)} · sem dono {clock(r.unknown_s)}">
        <div class="seg a" style:flex-grow={a}></div>
        <div class="seg b" style:flex-grow={1 - a}></div>
      </div>
      <span class="num val right">{pct(1 - a)} {code('b')}</span>
      <span class="num game" title="Tela de estatísticas do jogo">
        {#if g !== null}{pct(g)} <span class="muted">({a - g >= 0 ? '+' : '−'}{Math.round(Math.abs(a - g) * 100)})</span>{:else}<span class="muted">—</span>{/if}
      </span>
    </div>
  {/each}
</div>

<style>
  .rows {
    display: grid;
    gap: 8px;
  }
  .row {
    display: grid;
    /* Each row is its own grid: fixed columns keep the bars aligned. */
    grid-template-columns: 90px 100px 1fr 100px 110px;
    align-items: center;
    gap: 10px;
    white-space: nowrap;
  }
  .head {
    font-size: 12px;
  }
  .right,
  .game {
    text-align: right;
  }
  .bar {
    display: flex;
    gap: 2px;
    height: 12px;
  }
  .seg {
    border-radius: 4px;
    min-width: 2px;
  }
  .a {
    background: var(--team-a);
  }
  .b {
    background: var(--team-b);
  }
</style>

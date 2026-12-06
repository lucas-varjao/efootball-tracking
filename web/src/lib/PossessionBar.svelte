<script lang="ts">
  import type { Possession, Team } from './api';
  import { HALF_LABEL, clock, pct } from './format';

  interface Props {
    rows: Possession[];
    teams: Team[];
  }
  let { rows, teams }: Props = $props();
  const code = (t: 'a' | 'b') => teams.find((x) => x.team === t)?.code ?? t;
</script>

<div class="rows">
  {#each rows as r (r.half)}
    {@const known = r.a_s + r.b_s}
    {@const a = known ? r.a_s / known : 0.5}
    <div class="row">
      <span class="label muted">{HALF_LABEL[r.half]}</span>
      <span class="num val">{code('a')} {pct(a)}</span>
      <div class="bar" title="{code('a')} {clock(r.a_s)} · {code('b')} {clock(r.b_s)} · sem dono {clock(r.unknown_s)}">
        <div class="seg a" style:flex-grow={a}></div>
        <div class="seg b" style:flex-grow={1 - a}></div>
      </div>
      <span class="num val">{pct(1 - a)} {code('b')}</span>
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
    grid-template-columns: 90px 70px 1fr 70px;
    align-items: center;
    gap: 10px;
  }
  .val:last-child {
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

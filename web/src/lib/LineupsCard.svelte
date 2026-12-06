<script lang="ts">
  import type { Lineups, Team } from './api';
  import { clock } from './format';
  import LineupBoard from './LineupBoard.svelte';
  import { SLOT_LABEL, type SlotKey } from './sheet';

  interface Props {
    lineups: Lineups;
    teams: Team[];
  }
  let { lineups, teams }: Props = $props();

  const code = (t: string) => teams.find((x) => x.team === t)?.code ?? t;
  const WHAT: Record<string, string> = {
    style: 'estilo do time',
    formation: 'formação',
    formation_attack: 'formação com a bola',
    formation_defence: 'formação sem a bola',
  };
  const what = (w: string) =>
    WHAT[w] ?? (w.startsWith('target:') ? `novo alvo (${w.slice(7)})` : (SLOT_LABEL[w as SlotKey] ?? w));
</script>

<div class="boards">
  {#each teams as t (t.team)}
    {@const l = lineups.teams.find((x) => x.team === t.team)}
    {#if l}
      <LineupBoard lineup={l} team={t} />
    {/if}
  {/each}
</div>

{#if lineups.instructions.length}
  <p class="line">
    <strong>Instruções individuais ({code('a')}):</strong>
    {#each lineups.instructions as s, i (s.slot)}
      {i ? ' · ' : ''}{SLOT_LABEL[s.slot as SlotKey] ?? s.slot}
      <span class:muted={s.instruction === 'Desligado'}>{s.instruction}</span>{#if s.player}&nbsp;→ {s.player}{/if}
    {/each}
  </p>
{/if}

{#if lineups.changes.length}
  <div class="line">
    <strong>Mudanças durante a partida</strong>
    <ul>
      {#each lineups.changes as c (`${c.t_s}-${c.team}-${c.what}`)}
        <li><span class="num muted">{clock(c.t_s)}</span> {code(c.team)}: {what(c.what)} → {c.value}</li>
      {/each}
    </ul>
  </div>
{:else if lineups.teams.length}
  <p class="muted small">Nenhuma mudança de estilo, formação ou instrução vista depois do início.</p>
{/if}

<style>
  .boards {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(440px, 1fr));
    gap: 24px;
  }
  .line {
    margin: 4px 0 8px;
  }
  ul {
    margin: 4px 0;
    padding-left: 18px;
  }
  .small {
    font-size: 12px;
    margin: 0;
  }
</style>

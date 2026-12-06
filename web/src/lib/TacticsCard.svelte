<script lang="ts">
  import type { Half, Report, TeamKey } from './api';
  import { HALF_LABEL, teamColour } from './format';
  import { MetricIndex } from './metricLabels';
  import { lineupNames } from './passNetwork';
  import PassNetwork from './PassNetwork.svelte';
  import RecoveryMap from './RecoveryMap.svelte';
  import TacticsMetrics from './TacticsMetrics.svelte';

  interface Props {
    rep: Report;
    half: Half;
  }
  let { rep, half }: Props = $props();

  let team = $state<TeamKey>('a');
  const current = $derived(rep.teams.find((t) => t.team === team) ?? rep.teams[0]);
  const hasMetrics = $derived(rep.team_metrics.length > 0);
  const hasEvents = $derived(rep.events.length > 0);
  const names = $derived(lineupNames(rep));
  const recoveryX = $derived(new MetricIndex(rep.team_metrics, half).get(current.team, 'all', 'recovery_x'));
  const EMPTY = 'sem dados táticos — reprocesse a partida';
</script>

<section class="card">
  <h2>Análise tática</h2>
  <p class="muted small">
    Métricas, rede de passes e bolas recuperadas e perdidas de {HALF_LABEL[half].toLowerCase()}, só com a bola
    rolando: o tempo de bola parada (da interrupção até a cobrança) fica de fora.
  </p>

  {#if !hasMetrics && !hasEvents}
    <p class="muted empty">{EMPTY}</p>
  {:else}
    <h3>Métricas táticas</h3>
    {#if hasMetrics}
      <TacticsMetrics metrics={rep.team_metrics} teams={rep.teams} {half} />
    {:else}
      <p class="muted empty">{EMPTY}</p>
    {/if}

    <div class="row">
      <h3>Rede de passes, recuperações e perdas</h3>
      <div class="seg" role="group" aria-label="Time">
        {#each rep.teams as t (t.team)}
          <button aria-pressed={team === t.team} onclick={() => (team = t.team)}>
            <span class="swatch" style:background={teamColour(t.team)}></span>{t.code}
          </button>
        {/each}
      </div>
    </div>
    {#if hasEvents}
      <div class="grid2">
        <div>
          <h4>Rede de passes</h4>
          <PassNetwork events={rep.events} roles={rep.roles} team={current} {half} {names} />
        </div>
        <div>
          <h4>Recuperações e perdas</h4>
          <RecoveryMap events={rep.events} team={current} {half} {recoveryX} />
        </div>
      </div>
    {:else}
      <p class="muted empty">{EMPTY}</p>
    {/if}
  {/if}
</section>

<style>
  .small {
    font-size: 12px;
    margin: 4px 0 10px;
  }
  h3 {
    font-size: 15px;
    margin: 18px 0 8px;
  }
  h3:first-of-type {
    margin-top: 0;
  }
  h4 {
    font-size: 13px;
    font-weight: 600;
    margin: 0;
  }
  .row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
    margin-top: 22px;
    padding-top: 14px;
    border-top: 1px solid var(--border);
  }
  .row h3 {
    margin: 0;
  }
  .grid2 {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(440px, 1fr));
    gap: 20px;
    margin-top: 10px;
  }
  .empty {
    margin: 8px 0;
  }
</style>

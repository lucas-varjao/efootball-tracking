<script lang="ts">
  import type { Half, Report, ScoreState, TeamKey } from './api';
  import { HALF_LABEL, clock, teamColour } from './format';
  import { MetricIndex } from './metricLabels';
  import PassNetwork from './PassNetwork.svelte';
  import RecoveryMap from './RecoveryMap.svelte';
  import { Roster, halfWindow } from './roster';
  import { STATES, stateAsTeamMetrics, stateLabel, stateSeconds } from './scoreState';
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
  const names = $derived(new Roster(rep.lineups, rep.substitutions).namesIn(halfWindow(rep.match, half)));
  const recoveryX = $derived(new MetricIndex(rep.team_metrics, half).get(current.team, 'all', 'recovery_x'));
  const EMPTY = 'sem dados táticos — reprocesse a partida';

  // A stretch of the score (team a's view) narrows the metric tables; whole match only.
  let scoreState = $state<ScoreState | null>(null);
  const stretches = $derived(stateSeconds(rep.state_metrics));
  const byState = $derived(half === 0 && stretches.size > 1);
  const shownMetrics = $derived(
    byState && scoreState !== null && stretches.has(scoreState)
      ? stateAsTeamMetrics(rep.state_metrics, scoreState)
      : rep.team_metrics,
  );
  const teamA = $derived(rep.teams.find((t) => t.team === 'a'));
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
    {#if byState}
      <div class="score">
        <span class="muted">Placar:</span>
        <div class="seg" role="group" aria-label="Trecho do placar">
          <button aria-pressed={scoreState === null || !stretches.has(scoreState)} onclick={() => (scoreState = null)}>
            jogo todo
          </button>
          {#each STATES.filter((s) => stretches.has(s)) as s (s)}
            <button aria-pressed={scoreState === s} onclick={() => (scoreState = s)}>
              {stateLabel(s, teamA)} <span class="muted">{clock(stretches.get(s) ?? 0)}</span>
            </button>
          {/each}
        </div>
      </div>
    {/if}
    {#if hasMetrics}
      <TacticsMetrics metrics={shownMetrics} teams={rep.teams} {half} />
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
  .score {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
    margin: 0 0 12px;
    font-size: 13px;
  }
</style>

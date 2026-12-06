<script lang="ts">
  import type { Half, Team, TeamMetric } from './api';
  import { teamColour } from './format';
  import { METRIC_GROUPS, METRIC_PHASE_LABEL, MetricIndex, formatMetric } from './metricLabels';
  import MetricShares from './MetricShares.svelte';

  interface Props {
    metrics: TeamMetric[];
    teams: Team[];
    half: Half;
  }
  let { metrics, teams, half }: Props = $props();

  const index = $derived(new MetricIndex(metrics, half));
</script>

<div class="groups">
  {#each METRIC_GROUPS as g (g.id)}
    <section class="group">
      <h3>{g.title}</h3>
      <p class="muted blurb">{g.blurb}</p>
      <table>
        <thead>
          <tr>
            <th></th>
            {#each teams as t (t.team)}
              <th title={t.name}><span class="swatch" style:background={teamColour(t.team)}></span>{t.code}</th>
            {/each}
          </tr>
        </thead>
        <tbody>
          {#each g.metrics as m (m.key)}
            {#snippet name()}
              {m.label}{#if m.unit}&nbsp;<span class="muted">({m.unit})</span>{/if}
            {/snippet}
            {#if m.phases.length > 1}
              <tr class="head">
                <th scope="colgroup" colspan={teams.length + 1} title={m.help}>
                  {@render name()}
                  <span class="muted help">{m.help}</span>
                </th>
              </tr>
              {#each m.phases as ph (ph)}
                <tr class="phase-row">
                  <th scope="row">{METRIC_PHASE_LABEL[ph]}</th>
                  {#each teams as t (t.team)}
                    <td class="num">{formatMetric(index.get(t.team, ph, m.key), m.format)}</td>
                  {/each}
                </tr>
              {/each}
            {:else}
              {@const ph = m.phases[0]}
              <tr class="head">
                <th scope="row" title={m.help}>
                  {@render name()}{#if ph !== 'all'}<span class="muted">&nbsp;· {METRIC_PHASE_LABEL[ph]}</span>{/if}
                  <span class="muted help">{m.help}</span>
                </th>
                {#each teams as t (t.team)}
                  <td class="num">{formatMetric(index.get(t.team, ph, m.key), m.format)}</td>
                {/each}
              </tr>
            {/if}
          {/each}
        </tbody>
      </table>
      {#if g.shares}
        <MetricShares shares={g.shares} {teams} {index} />
      {/if}
    </section>
  {/each}
</div>

<style>
  /* Columns, not a grid: the groups differ a lot in height and pack side by side without holes. */
  .groups {
    columns: 440px 2;
    column-gap: 28px;
  }
  .group {
    break-inside: avoid;
    margin-bottom: 20px;
  }
  h3 {
    font-size: 14px;
  }
  .blurb {
    font-size: 12px;
    margin: 2px 0 6px;
  }
  table {
    width: 100%;
    border-collapse: collapse;
    table-layout: fixed;
  }
  th,
  td {
    padding: 5px 8px;
    border-bottom: 1px solid var(--grid);
    text-align: right;
    vertical-align: top;
  }
  thead th {
    font-weight: 600;
    width: 72px;
  }
  th[scope='row'],
  th[scope='colgroup'] {
    text-align: left;
    font-weight: 400;
  }
  /* A metric with several phases: its name and meaning on one row, one compact row per phase below. */
  tr.head:has(th[scope='colgroup']) th {
    border-bottom: 0;
    padding-bottom: 0;
  }
  tr.phase-row th {
    padding: 2px 8px 2px 22px;
    font-size: 12px;
    color: var(--text-secondary);
  }
  tr.phase-row td {
    padding-top: 2px;
    padding-bottom: 2px;
  }
  tr.phase-row:has(+ tr.head, + tr.phase-row) th,
  tr.phase-row:has(+ tr.head, + tr.phase-row) td {
    border-bottom-color: transparent;
  }
  .help {
    display: block;
    font-size: 11px;
    line-height: 1.3;
  }
</style>

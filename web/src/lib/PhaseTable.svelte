<script lang="ts">
  import type { Half, PhaseRow, Team, TeamKey } from './api';
  import { METRIC_HELP, METRIC_LABEL, METRIC_UNIT, fmt, teamColour, clock, type MetricKey } from './format';

  interface Props {
    phases: PhaseRow[];
    teams: Team[];
    half: Half;
  }
  let { phases, teams, half }: Props = $props();

  const cols = $derived(
    teams.flatMap((t) =>
      (['in', 'out'] as const).map((ph) => ({
        team: t,
        phase: ph,
        row: phases.find((p) => p.team === t.team && p.half === half && p.phase === ph),
      })),
    ),
  );
  const metrics: MetricKey[] = ['line_height', 'length', 'width', 'area'];
  const lineup = (t: Team, ph: 'in' | 'out') => (ph === 'in' ? t.lineup_attack : t.lineup_defence);
  const teamOf = (k: TeamKey) => teams.find((t) => t.team === k)!;
</script>

<table>
  <thead>
    <tr>
      <th></th>
      {#each teams as t (t.team)}
        <th colspan="2"><span class="swatch" style:background={teamColour(t.team)}></span>{t.name}</th>
      {/each}
    </tr>
    <tr>
      <th></th>
      {#each cols as c (`${c.team.team}-${c.phase}`)}
        <th class="muted sub">{c.phase === 'in' ? 'com a bola' : 'sem a bola'}</th>
      {/each}
    </tr>
  </thead>
  <tbody>
    <tr>
      <th scope="row">Formação medida</th>
      {#each cols as c (`${c.team.team}-${c.phase}`)}
        <td class="strong">{c.row?.formation ?? '—'}</td>
      {/each}
    </tr>
    <tr>
      <th scope="row">Escalação do jogo</th>
      {#each cols as c (`${c.team.team}-${c.phase}`)}
        <td class="muted">{lineup(teamOf(c.team.team), c.phase) ?? '—'}</td>
      {/each}
    </tr>
    <tr>
      <th scope="row">Tempo</th>
      {#each cols as c (`${c.team.team}-${c.phase}`)}
        <td class="num">{c.row ? clock(c.row.seconds) : '—'}</td>
      {/each}
    </tr>
    {#each metrics as m (m)}
      <tr>
        <th scope="row" title={METRIC_HELP[m]}>{METRIC_LABEL[m]} <span class="muted">({METRIC_UNIT[m]})</span></th>
        {#each cols as c (`${c.team.team}-${c.phase}`)}
          <td class="num">{c.row ? fmt(c.row[m], m === 'area' ? 0 : 1) : '—'}</td>
        {/each}
      </tr>
    {/each}
  </tbody>
</table>

<style>
  table {
    width: 100%;
    border-collapse: collapse;
  }
  th,
  td {
    padding: 6px 8px;
    border-bottom: 1px solid var(--grid);
    text-align: right;
  }
  th[scope='row'] {
    text-align: left;
    font-weight: 400;
  }
  thead th {
    font-weight: 600;
  }
  .sub {
    font-weight: 400;
    font-size: 12px;
  }
  .strong {
    font-weight: 600;
  }
</style>

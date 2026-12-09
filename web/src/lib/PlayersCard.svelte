<script lang="ts">
  import type { Half, Report, TeamKey } from './api';
  import { HALF_LABEL, fmt, teamColour } from './format';
  import { THIRDS, lossTotal, playerStats, sortRows, type SortKey } from './playerStats';
  import { shortName } from './passNetwork';

  interface Props {
    rep: Report;
    half: Half;
  }
  let { rep, half }: Props = $props();

  let team = $state<TeamKey>('a');
  let sort = $state<SortKey>('role');
  const hasShots = $derived(rep.shots.length > 0);
  const rows = $derived(sortRows(playerStats(rep, team, half), sort));

  const COLS: { key: SortKey; label: string; help: string }[] = [
    { key: 'passes', label: 'Passes', help: 'Passes certos / tentados.' },
    { key: 'progressive', label: 'Progressivos', help: 'Passes certos que avançaram 10 m ou mais em direção ao gol e terminaram no campo do adversário.' },
    { key: 'received', label: 'Recebidos', help: 'Passes certos que o jogador recebeu.' },
    { key: 'receiveX', label: 'Recebe a', help: 'Distância média do próprio gol onde recebeu os passes. Maior = recebe mais perto do gol adversário.' },
    { key: 'losses', label: 'Perdas', help: `Passes errados e bolas tomadas; entre parênteses, na defesa (até ${THIRDS[0]} m), no meio e no ataque (de ${THIRDS[1]} m).` },
    { key: 'recoveries', label: 'Recuperações', help: 'Bolas que tomou do adversário.' },
    { key: 'shots', label: 'Chutes', help: 'Chutes detectados no radar; entre parênteses, o xG somado (chance de gol pela distância e ângulo).' },
  ];
  const cols = $derived(COLS.filter((c) => c.key !== 'shots' || hasShots));
</script>

{#if rep.events.length}
  <section class="card">
    <div class="row">
      <h2>Jogadores</h2>
      <div class="seg" role="group" aria-label="Time">
        {#each rep.teams as t (t.team)}
          <button aria-pressed={team === t.team} onclick={() => (team = t.team)}>
            <span class="swatch" style:background={teamColour(t.team)}></span>{t.code}
          </button>
        {/each}
      </div>
    </div>
    <p class="muted small">
      Números de cada jogador em {HALF_LABEL[half].toLowerCase()}, dos lances detectados no radar. O jogador é o da
      função na escalação inicial: depois de uma substituição, os lances continuam no titular. Clique numa coluna para ordenar.
    </p>
    <div class="scroll">
      <table>
        <thead>
          <tr>
            <th class="name"><button class="sort" aria-pressed={sort === 'role'} onclick={() => (sort = 'role')}>Jogador</button></th>
            {#each cols as c (c.key)}
              <th title={c.help}>
                <button class="sort" aria-pressed={sort === c.key} onclick={() => (sort = c.key)}>{c.label}</button>
              </th>
            {/each}
          </tr>
        </thead>
        <tbody>
          {#each rows as r (r.role)}
            <tr>
              <th scope="row" class="name" title={r.name}>
                {r.name ? shortName(r.name) : `Função ${r.role}`}{#if r.position}<span class="muted pos">{r.position}</span>{/if}
              </th>
              <td class="num">{r.completed}<span class="muted">/{r.passes}</span></td>
              <td class="num">{r.progressive}</td>
              <td class="num">{r.received}</td>
              <td class="num">{r.receiveX === null ? '—' : `${fmt(r.receiveX, 0)} m`}</td>
              <td class="num">
                {lossTotal(r)}{#if lossTotal(r)}<span class="muted">{` (${r.losses.join('·')})`}</span>{/if}
              </td>
              <td class="num">{r.recoveries}</td>
              {#if hasShots}
                <td class="num">{r.shots}{#if r.shots}<span class="muted">{` (${fmt(r.xg, 2)})`}</span>{/if}</td>
              {/if}
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
  </section>
{/if}

<style>
  .row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
  }
  .small {
    font-size: 12px;
    margin: 4px 0 10px;
  }
  .scroll {
    overflow-x: auto;
  }
  table {
    width: 100%;
    border-collapse: collapse;
  }
  th,
  td {
    padding: 6px 8px;
    border-bottom: 1px solid var(--grid);
    text-align: right;
    white-space: nowrap;
  }
  thead th {
    font-weight: 600;
  }
  .name {
    text-align: left;
  }
  th[scope='row'] {
    font-weight: 400;
  }
  .pos {
    margin-left: 6px;
    font-size: 12px;
  }
  .sort {
    background: none;
    border: 0;
    padding: 0;
    color: inherit;
    font: inherit;
    cursor: pointer;
  }
  .sort[aria-pressed='true'] {
    text-decoration: underline;
  }
</style>

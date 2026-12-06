<script lang="ts">
  import type { GameScreen, Team } from './api';
  import { clock, teamColour } from './format';

  let { game, teams }: { game: GameScreen[]; teams: Team[] } = $props();

  const home = $derived(teams.find((t) => t.side === 'home')!);
  const away = $derived(teams.find((t) => t.side === 'away')!);
  const label = (m: GameScreen['moment']) => (m === 'half' ? 'Intervalo' : 'Fim de jogo');
  // Stat names in screen order, from the screen that has the most rows.
  const names = $derived(
    [...game].sort((a, b) => b.stats.length - a.stats.length)[0]?.stats.map((s) => s.stat) ?? [],
  );
  const value = (g: GameScreen, name: string) => g.stats.find((s) => s.stat === name);
  const n = (v: number, name: string) => `${v}${name.toLowerCase() === 'posse de bola' ? '%' : ''}`;
</script>

<table>
  <thead>
    <tr>
      <th></th>
      {#each game as g (g.moment)}
        <th colspan="2">{label(g.moment)} <span class="muted sub">({clock(g.t_s)} da gravação)</span></th>
      {/each}
    </tr>
    <tr>
      <th></th>
      {#each game as g (g.moment)}
        <th class="sub"><span class="swatch" style:background={teamColour(home.team)}></span>{home.code}</th>
        <th class="sub"><span class="swatch" style:background={teamColour(away.team)}></span>{away.code}</th>
      {/each}
    </tr>
  </thead>
  <tbody>
    <tr>
      <th scope="row">Placar</th>
      {#each game as g (g.moment)}
        <td class="num strong">{g.home_goals ?? '—'}</td>
        <td class="num strong">{g.away_goals ?? '—'}</td>
      {/each}
    </tr>
    {#each names as name (name)}
      <tr>
        <th scope="row">{name}</th>
        {#each game as g (g.moment)}
          {@const v = value(g, name)}
          <td class="num">{v ? n(v.home, name) : '—'}</td>
          <td class="num">{v ? n(v.away, name) : '—'}</td>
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
    padding: 5px 8px;
    border-bottom: 1px solid var(--grid);
    text-align: right;
  }
  th[scope='row'] {
    text-align: left;
    font-weight: 400;
  }
  .sub {
    font-weight: 400;
    font-size: 12px;
  }
  .strong {
    font-weight: 600;
  }
</style>

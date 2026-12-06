<script lang="ts">
  import {
    getReport,
    listMatches,
    mediaUrl,
    type Half,
    type MatchSummary,
    type Phase,
    type Report,
    type TeamKey,
  } from './lib/api';
  import CatalogPage from './lib/CatalogPage.svelte';
  import FormationPitch from './lib/FormationPitch.svelte';
  import GameStats from './lib/GameStats.svelte';
  import HeatmapPitch from './lib/HeatmapPitch.svelte';
  import LineupsCard from './lib/LineupsCard.svelte';
  import MatchSheet from './lib/MatchSheet.svelte';
  import PhaseTable from './lib/PhaseTable.svelte';
  import PossessionBar from './lib/PossessionBar.svelte';
  import Quality from './lib/Quality.svelte';
  import Timeline from './lib/Timeline.svelte';
  import { HALF_LABEL, METRIC_LABEL, PHASE_LABEL, teamColour, type MetricKey } from './lib/format';

  const matches = listMatches();

  // Routes: #/<id> (analysis), #/<id>/ficha (match sheet), #/catalogo.
  type View = 'report' | 'sheet' | 'catalog';
  function parseHash(): { view: View; id: string } {
    const h = decodeURIComponent(location.hash.replace(/^#\/?/, ''));
    if (h === 'catalogo') return { view: 'catalog', id: '' };
    const [id = '', sub] = h.split('/');
    return { view: sub === 'ficha' ? 'sheet' : 'report', id };
  }
  let route = $state(parseHash());
  let half = $state<Half>(0);
  let phase = $state<Phase>('all');
  let focus = $state<{ team: TeamKey; role: number | null }>({ team: 'a', role: null });
  let metric = $state<MetricKey | 'possession'>('line_height');
  let formTeam = $state<TeamKey | 'both'>('both');
  let faces = $state(true);

  function choose(list: MatchSummary[]): string {
    return list.some((m) => m.id === route.id) ? route.id : (list[0]?.id ?? '');
  }
  function go(id: string, view: View) {
    route = { id, view };
    location.hash = view === 'catalog' ? '#/catalogo' : `#/${encodeURIComponent(id)}${view === 'sheet' ? '/ficha' : ''}`;
  }
  // Player of each report role, from the lineup screen.
  function players(rep: Report) {
    const m = new Map<string, { name: string; image: string | null }>();
    for (const l of rep.lineups.teams)
      for (const p of l.players)
        if (p.role !== null) m.set(`${l.team}-${p.role}`, { name: p.name, image: p.image && mediaUrl(p.image) });
    return m;
  }
  const title = (m: MatchSummary) => {
    const [a, b] = ['home', 'away'].map((s) => m.teams.find((t) => t.side === s)?.code ?? '?');
    const score = m.home_goals !== null ? ` ${m.home_goals} x ${m.away_goals} ` : ' x ';
    return `${a}${score}${b} · ${m.id.replace('_', ' ').replaceAll('-', (c, i) => (i > 10 ? ':' : c))}`;
  };

  const halves: Half[] = [0, 1, 2];
  const phasesList: Phase[] = ['all', 'in', 'out'];
  const metrics: (MetricKey | 'possession')[] = ['line_height', 'length', 'width', 'area', 'possession'];
</script>

<svelte:window onhashchange={() => (route = parseHash())} />

<main>
  {#await matches}
    <p class="muted">Carregando partidas…</p>
  {:then list}
    {@const id = choose(list)}
    <header>
      <h1>Relatório tático</h1>
      {#if list.length && route.view !== 'catalog'}
        <label>
          <span class="muted">Partida</span>
          <select value={id} onchange={(e) => go(e.currentTarget.value, route.view)}>
            {#each list as m (m.id)}
              <option value={m.id}>{title(m)}</option>
            {/each}
          </select>
        </label>
      {/if}
    </header>
    {#if route.view === 'catalog'}
      <CatalogPage />
    {:else if !list.length}
      <p class="muted">Nenhuma partida processada. Rode <code>uv run efb-match build &lt;id&gt;</code>.</p>
    {:else}
      {#key id}
        {#await getReport(id)}
          <p class="muted">Carregando relatório…</p>
        {:then rep}
          {@const teamName = (k: TeamKey) => rep.teams.find((t) => t.team === k)!}
          <section class="teams card">
            <div class="names">
              {#each rep.teams as t (t.team)}
                <div>
                  <span class="swatch" style:background={teamColour(t.team)}></span>
                  <strong>{t.name}</strong>
                  <!-- The name already carries the side when both teams are the same club. -->
                  <span class="muted">({t.name.endsWith(')') ? '' : `${t.side === 'home' ? 'mandante' : 'visitante'}, `}{t.played_by})</span>
                </div>
              {/each}
            </div>
            {#if rep.game.find((g) => g.moment === 'full')?.home_goals != null}
              {@const full = rep.game.find((g) => g.moment === 'full')!}
              <p class="score num">Placar final: {full.home_goals} x {full.away_goals}</p>
            {/if}
            <h3 class="muted small">Posse de bola</h3>
            <PossessionBar rows={rep.possession} teams={rep.teams} game={rep.game} />
          </section>

          <nav class="seg tabs" aria-label="Seções da partida">
            <button aria-pressed={route.view === 'report'} onclick={() => go(id, 'report')}>Análise</button>
            <button aria-pressed={route.view === 'sheet'} onclick={() => go(id, 'sheet')}>Ficha da partida</button>
          </nav>

          {#if route.view === 'sheet'}
            <section class="card">
              <h2>Ficha da partida</h2>
              <p class="muted small">
                Jogadores, posições, estilos e instruções individuais usados. A ficha fica guardada à parte do
                relatório: reprocessar a gravação não a apaga.
              </p>
              <MatchSheet {id} teams={rep.teams} />
            </section>
          {:else}
          {#if rep.lineups.teams.length}
            <section class="card">
              <h2>Escalações</h2>
              <p class="muted small">Lidas das telas do jogo antes do início (técnico, cartas, formação e estilo do time).</p>
              <LineupsCard lineups={rep.lineups} teams={rep.teams} />
            </section>
          {/if}

          <div class="filters">
            <div class="seg" role="group" aria-label="Tempo">
              {#each halves as h (h)}
                <button aria-pressed={half === h} onclick={() => (half = h)}>{HALF_LABEL[h]}</button>
              {/each}
            </div>
            <div class="seg" role="group" aria-label="Fase">
              {#each phasesList as p (p)}
                <button aria-pressed={phase === p} onclick={() => (phase = p)}>{PHASE_LABEL[p]}</button>
              {/each}
            </div>
          </div>

          <div class="grid2">
            <section class="card">
              <h2>Formação média</h2>
              <p class="muted small">
                Posição média de cada função ({PHASE_LABEL[phase].toLowerCase()}, {HALF_LABEL[half].toLowerCase()}).
                {teamName('a').code} ataca → e {teamName('b').code} ataca ←, nos dois tempos. Clique numa função
                para ver o mapa de calor dela.
              </p>
              <div class="filters inner">
                <div class="seg" role="group" aria-label="Times no campo">
                  <button aria-pressed={formTeam === 'both'} onclick={() => (formTeam = 'both')}>Os dois</button>
                  {#each rep.teams as t (t.team)}
                    <button aria-pressed={formTeam === t.team} onclick={() => (formTeam = t.team)}>{t.code}</button>
                  {/each}
                </div>
                {#if rep.lineups.teams.some((l) => l.players.some((p) => p.role !== null))}
                  <label class="muted small check"><input type="checkbox" bind:checked={faces} /> rostos e nomes</label>
                {/if}
              </div>
              <FormationPitch
                roles={rep.roles.filter(
                  (r) => r.half === half && r.phase === phase && (formTeam === 'both' || r.team === formTeam),
                )}
                teams={rep.teams}
                selected={focus}
                onselect={(team, role) => (focus = { team, role })}
                players={faces ? players(rep) : undefined}
              />
              <div class="legend">
                {#each rep.teams as t (t.team)}
                  {@const f = rep.phases.find((p) => p.team === t.team && p.half === half && p.phase === phase)}
                  <span><span class="swatch" style:background={teamColour(t.team)}></span>{t.code}
                    <strong>{f?.formation ?? '—'}</strong></span>
                {/each}
              </div>
            </section>
            <section class="card">
              <h2>Mapa de calor</h2>
              <div class="filters inner">
                <div class="seg" role="group" aria-label="Time">
                  {#each rep.teams as t (t.team)}
                    <button aria-pressed={focus.team === t.team} onclick={() => (focus = { team: t.team, role: null })}>{t.code}</button>
                  {/each}
                </div>
                <span class="muted small">
                  {focus.role === null ? 'time inteiro (os 11)' : `função ${focus.role}${focus.role === 1 ? ' (goleiro)' : ''}`}
                </span>
                {#if focus.role !== null}
                  <button class="link" onclick={() => (focus = { team: focus.team, role: null })}>ver o time inteiro</button>
                {/if}
              </div>
              <HeatmapPitch id={rep.match.id} team={focus.team} role={focus.role} {half} {phase} cell={rep.match.heat_cell_m} />
            </section>
          </div>

          <section class="card">
            <h2>Bloco com e sem a bola</h2>
            <p class="muted small">Médias de {HALF_LABEL[half].toLowerCase()}. Métricas dos 10 jogadores de linha, em metros.</p>
            <PhaseTable phases={rep.phases} teams={rep.teams} {half} />
          </section>

          <section class="card">
            <div class="row">
              <h2>Ao longo da partida</h2>
              <div class="seg" role="group" aria-label="Métrica">
                {#each metrics as m (m)}
                  <button aria-pressed={metric === m} onclick={() => (metric = m)}>
                    {m === 'possession' ? 'Posse' : METRIC_LABEL[m]}
                  </button>
                {/each}
              </div>
            </div>
            <p class="muted small">
              Médias a cada 5 s do tempo da gravação; falhas na linha são replays e cortes sem radar.
              {#if metric === 'possession'}Cada coluna divide a posse da janela entre os dois times.{/if}
            </p>
            <div class="legend">
              {#each rep.teams as t (t.team)}
                <span><span class="swatch" style:background={teamColour(t.team)}></span>{t.name}</span>
              {/each}
            </div>
            <Timeline windows={rep.windows} teams={rep.teams} half2={rep.match.half2_start_s} {metric} />
          </section>

          {#if rep.game.length}
            <section class="card">
              <h2>Estatísticas do jogo</h2>
              <p class="muted small">Lidas por OCR das telas de intervalo e de fim de jogo da gravação.</p>
              <GameStats game={rep.game} teams={rep.teams} />
            </section>
          {/if}

          <section class="card">
            <h2>Qualidade dos dados</h2>
            <Quality q={rep.quality} />
          </section>
          {/if}
        {:catch err}
          <p class="muted">Erro ao carregar o relatório: {err.message}</p>
        {/await}
      {/key}
    {/if}
  {:catch err}
    <p class="muted">Erro ao carregar as partidas: {err.message}</p>
  {/await}
</main>

<style>
  main {
    max-width: 1280px;
    margin: 0 auto;
    padding: 24px;
    display: grid;
    gap: 16px;
  }
  header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 16px;
    flex-wrap: wrap;
  }
  header label {
    display: flex;
    gap: 8px;
    align-items: center;
  }
  select {
    background: var(--surface-1);
    color: var(--text-primary);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 6px 10px;
    font: inherit;
  }
  .teams .names {
    display: flex;
    gap: 32px;
    flex-wrap: wrap;
    font-size: 16px;
    margin-bottom: 12px;
  }
  .score {
    margin: 0 0 8px;
    font-size: 16px;
    font-weight: 600;
  }
  .small {
    font-size: 12px;
    font-weight: 400;
    margin: 4px 0 10px;
  }
  .filters {
    display: flex;
    gap: 12px;
    flex-wrap: wrap;
    align-items: center;
  }
  .filters.inner {
    margin: 8px 0 12px;
  }
  .grid2 {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(440px, 1fr));
    gap: 16px;
  }
  .legend {
    display: flex;
    gap: 20px;
    margin: 8px 0;
    flex-wrap: wrap;
  }
  .row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
  }
  .tabs {
    justify-self: start;
  }
  .tabs button {
    padding: 8px 18px;
    font-weight: 600;
  }
  .check {
    display: flex;
    gap: 4px;
    align-items: center;
    margin: 0;
  }
  .link {
    background: none;
    border: 0;
    color: var(--team-a);
    text-decoration: underline;
    padding: 0;
    font-size: 12px;
  }
  h2 {
    font-size: 16px;
  }
</style>

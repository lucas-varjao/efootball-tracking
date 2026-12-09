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
  import BaselineCard from './lib/BaselineCard.svelte';
  import CatalogPage from './lib/CatalogPage.svelte';
  import EventsCard from './lib/EventsCard.svelte';
  import TacticsCard from './lib/TacticsCard.svelte';
  import FormationPitch from './lib/FormationPitch.svelte';
  import GameStats from './lib/GameStats.svelte';
  import HeatmapPitch from './lib/HeatmapPitch.svelte';
  import LineupsCard from './lib/LineupsCard.svelte';
  import MatchData from './lib/MatchData.svelte';
  import MatchesPage from './lib/MatchesPage.svelte';
  import { HUD_SCORE_NOTE } from './lib/matches.svelte';
  import MatchNav from './lib/MatchNav.svelte';
  import MatchSheet from './lib/MatchSheet.svelte';
  import QueuePage from './lib/QueuePage.svelte';
  import { Queue } from './lib/queue.svelte';
  import PhaseTable from './lib/PhaseTable.svelte';
  import PlayersCard from './lib/PlayersCard.svelte';
  import PossessionBar from './lib/PossessionBar.svelte';
  import Quality from './lib/Quality.svelte';
  import ShotsCard from './lib/ShotsCard.svelte';
  import Timeline from './lib/Timeline.svelte';
  import {
    HALF_LABEL,
    METRIC_LABEL,
    PHASE_LABEL,
    halvesOf,
    periodMarks,
    teamColour,
    type MetricKey,
  } from './lib/format';

  // The list is replaced in place when a processing ends, so an open page keeps its state.
  let list = $state<MatchSummary[] | null>(null);
  let listError = $state('');
  const loadMatches = () =>
    listMatches().then(
      (l) => ((list = l), (listError = '')),
      (e) => (listError = e.message),
    );
  loadMatches();
  // A match reprocessed while open: its report reloads only when asked (the sheet may have unsaved edits).
  let reprocessed = $state(new Set<string>());
  let rev = $state(0);
  const queue = new Queue((ids) => {
    loadMatches();
    reprocessed = new Set([...reprocessed, ...ids]);
  });
  $effect(() => queue.start());
  let correcting = $state(false);

  // Routes: #/partidas (list, also the home: no hash), #/<id> (analysis), #/<id>/ficha (match sheet),
  // #/catalogo, #/fila (processing).
  type View = 'list' | 'report' | 'sheet' | 'catalog' | 'queue';
  function parseHash(): { view: View; id: string } {
    const h = decodeURIComponent(location.hash.replace(/^#\/?/, ''));
    if (h === '' || h === 'partidas') return { view: 'list', id: '' };
    if (h === 'catalogo') return { view: 'catalog', id: '' };
    if (h === 'fila') return { view: 'queue', id: '' };
    const [id = '', sub] = h.split('/');
    return { view: sub === 'ficha' ? 'sheet' : 'report', id };
  }
  let route = $state(parseHash());
  // The half picked in the filters; a match without it (extra time) shows the whole match.
  let pickedHalf = $state<Half>(0);
  let phase = $state<Phase>('all');
  let focus = $state<{ team: TeamKey; role: number | null }>({ team: 'a', role: null });
  let metric = $state<MetricKey | 'possession'>('line_height');
  let formTeam = $state<TeamKey | 'both'>('both');
  let faces = $state(true);

  function choose(list: MatchSummary[]): string {
    return list.some((m) => m.id === route.id) ? route.id : (list[0]?.id ?? '');
  }
  function go(id: string, view: View) {
    if (id !== route.id) correcting = false;
    route = { id, view };
    location.hash = `#/${encodeURIComponent(id)}${view === 'sheet' ? '/ficha' : ''}`;
  }
  function reload(id: string) {
    reprocessed.delete(id);
    reprocessed = new Set(reprocessed);
    rev++;
  }
  // Player of each report role, from the lineup screen.
  function players(rep: Report) {
    const m = new Map<string, { name: string; image: string | null }>();
    for (const l of rep.lineups.teams)
      for (const p of l.players)
        if (p.role !== null) m.set(`${l.team}-${p.role}`, { name: p.name, image: p.image && mediaUrl(p.image) });
    return m;
  }
  const phasesList: Phase[] = ['all', 'in', 'out'];
  const metrics: (MetricKey | 'possession')[] = ['line_height', 'length', 'width', 'area', 'possession'];
</script>

<svelte:window
  onhashchange={() => {
    const next = parseHash();
    if (next.id !== route.id) correcting = false;
    route = next;
  }}
/>

<main>
  {#if list === null}
    <p class="muted">{listError ? `Erro ao carregar as partidas: ${listError}` : 'Carregando partidas…'}</p>
  {:else}
    {@const id = choose(list)}
    {@const job = queue.job(id)}
    <header>
      <h1>Relatório tático</h1>
      <nav class="top">
        <a href="#/partidas" aria-current={['list', 'report', 'sheet'].includes(route.view) ? 'page' : undefined}>Partidas</a>
        <a href="#/fila" aria-current={route.view === 'queue' ? 'page' : undefined}>
          Processamento{#if queue.active}<span class="count num">{queue.active}</span>{/if}
        </a>
      </nav>
      {#if list.length && (route.view === 'report' || route.view === 'sheet')}
        <MatchNav matches={list} {id} onpick={(next) => go(next, route.view)} />
      {/if}
    </header>
    {#if route.view === 'catalog'}
      <CatalogPage />
    {:else if route.view === 'queue'}
      <QueuePage {queue} matches={list} />
    {:else if !list.length}
      <p class="muted">
        Nenhuma partida processada. Copie uma gravação para a pasta de entrada e acompanhe em
        <a href="#/fila">Processamento</a>.
      </p>
    {:else if route.view === 'list'}
      <MatchesPage matches={list} />
    {:else}
      {#if reprocessed.has(id)}
        <p class="banner">
          Esta partida foi reprocessada.
          <button class="btn" onclick={() => reload(id)}>Recarregar o relatório</button>
        </p>
      {/if}
      {#key `${id}:${rev}`}
        {#await getReport(id)}
          <p class="muted">Carregando relatório…</p>
        {:then rep}
          {@const teamName = (k: TeamKey) => rep.teams.find((t) => t.team === k)!}
          {@const half = halvesOf(rep.match).includes(pickedHalf) ? pickedHalf : 0}
          {#if job && (job.notes.length || job.state === 'queued' || job.state === 'running')}
            <section class="card notes">
              {#if job.state === 'queued' || job.state === 'running'}
                <p>Esta partida está na fila de processamento. <a href="#/fila">Acompanhar</a></p>
              {/if}
              {#if job.notes.length}
                <p>Ao processar, alguns dados não foram lidos da gravação e foram presumidos:</p>
                <ul>
                  {#each job.notes as n, i (i)}<li>{n}</li>{/each}
                </ul>
                <button class="btn" onclick={() => (correcting = true)}>Corrigir dados da partida</button>
              {/if}
            </section>
          {/if}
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
            {:else if rep.clock.length && rep.clock[rep.clock.length - 1].game_s >= 45 * 60}
              {@const last = rep.clock[rep.clock.length - 1]}
              <p class="score num" title={HUD_SCORE_NOTE}>Placar no fim da gravação (HUD): {last.home_goals} x {last.away_goals}</p>
            {/if}
            <h3 class="muted small">Posse de bola</h3>
            <PossessionBar rows={rep.possession} teams={rep.teams} game={rep.game} />
            {#if correcting}
              <div class="correct">
                <h3>Dados da partida</h3>
                <MatchData {id} teams={rep.teams} onqueued={(j) => queue.put(j)} />
              </div>
            {:else}
              <button class="link fix" onclick={() => (correcting = true)}>Corrigir times, lado ou adversário</button>
            {/if}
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
              <MatchSheet {id} teams={rep.teams} onsaved={loadMatches} />
            </section>
          {:else}
          {#if rep.lineups.teams.length}
            <section class="card">
              <h2>Escalações</h2>
              <p class="muted small">Lidas das telas do jogo antes do início (técnico, cartas, formação e estilo do time).</p>
              <LineupsCard lineups={rep.lineups} teams={rep.teams} substitutions={rep.substitutions}
                incidents={rep.incidents} clock={rep.clock} />
            </section>
          {/if}

          <div class="filters">
            <div class="seg" role="group" aria-label="Tempo">
              {#each halvesOf(rep.match) as h (h)}
                <button aria-pressed={half === h} onclick={() => (pickedHalf = h)}>{HALF_LABEL[h]}</button>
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
                {teamName('a').code} ataca → e {teamName('b').code} ataca ←, {rep.match.extra_start_s === null ? 'nos dois tempos' : 'em todos os tempos'}. Clique numa função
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
            <p class="muted small">Médias de {HALF_LABEL[half].toLowerCase()}. Métricas dos 10 jogadores de linha, em metros, só com a bola rolando.</p>
            <PhaseTable phases={rep.phases} teams={rep.teams} {half} />
          </section>

          <BaselineCard {rep} />

          <TacticsCard {rep} {half} />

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
              Médias a cada 5 s do tempo da gravação; falhas na linha são replays, cortes sem radar e bola parada.
              {#if metric === 'possession'}Cada coluna divide a posse da janela entre os dois times.{/if}
            </p>
            <div class="legend">
              {#each rep.teams as t (t.team)}
                <span><span class="swatch" style:background={teamColour(t.team)}></span>{t.name}</span>
              {/each}
            </div>
            <Timeline windows={rep.windows} teams={rep.teams} marks={periodMarks(rep.match)} {metric} />
          </section>

          <section class="card">
            <h2>Eventos</h2>
            <p class="muted small">Lances da bola detectados no radar e gols do placar; clique num lance para ver o replay.</p>
            <EventsCard {rep} />
          </section>

          <ShotsCard {rep} {half} />

          <PlayersCard {rep} {half} />

          {#if rep.game.length}
            <section class="card">
              <h2>Estatísticas do jogo</h2>
              <p class="muted small">Lidas por OCR das telas de intervalo e de fim de jogo da gravação.</p>
              <GameStats game={rep.game} teams={rep.teams} />
            </section>
          {/if}

          <section class="card">
            <h2>Qualidade dos dados</h2>
            <Quality q={rep.quality} codes={{ a: teamName('a').code, b: teamName('b').code }} />
          </section>
          {/if}
        {:catch err}
          <p class="muted">Erro ao carregar o relatório: {err.message}</p>
        {/await}
      {/key}
    {/if}
  {/if}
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
  nav.top {
    display: flex;
    gap: 16px;
    margin-right: auto;
  }
  nav.top a {
    color: var(--text-secondary);
    text-decoration: none;
    padding: 4px 0;
    border-bottom: 2px solid transparent;
  }
  nav.top a[aria-current='page'] {
    color: var(--text-primary);
    border-color: var(--team-a);
  }
  .count {
    margin-left: 6px;
    background: var(--team-a);
    color: #fff;
    border-radius: 999px;
    padding: 0 7px;
    font-size: 12px;
  }
  .banner,
  .notes {
    border-color: #6b5a2a;
  }
  .banner {
    display: flex;
    gap: 12px;
    align-items: center;
    margin: 0;
  }
  .notes p {
    margin: 0 0 6px;
  }
  .notes ul {
    margin: 0 0 10px;
    color: #f0c674;
  }
  .link.fix {
    margin-top: 12px;
  }
  .correct {
    margin-top: 14px;
    border-top: 1px solid var(--border);
    padding-top: 12px;
    display: grid;
    gap: 10px;
  }
  .correct h3 {
    font-size: 14px;
  }
  main a {
    color: var(--team-a);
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

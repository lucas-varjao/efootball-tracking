<script lang="ts">
  // Every processed match, newest first and grouped by month, with a search and filters.
  import { setupFormation, type MatchSummary } from './api';
  import { pct } from './format';
  import {
    byMonth,
    emptyFilters,
    filters,
    EXTRA_TIME_NOTE,
    HUD_SCORE_NOTE,
    monthKey,
    monthLabel,
    own,
    ownPossession,
    passes,
    rival,
    RESULT_LABEL,
    RESULT_SHORT,
    SHEET_LABEL,
    sheetNote,
    sheetState,
    side,
    when,
  } from './matches.svelte';

  let { matches }: { matches: MatchSummary[] } = $props();

  const shown = $derived(matches.filter((m) => passes(m, filters)));
  const groups = $derived(byMonth(shown));
  const months = $derived([...new Set(matches.map((m) => monthKey(m.id)))]);
  const filtering = $derived(Object.entries(emptyFilters()).some(([k, v]) => filters[k as keyof typeof filters] !== v));

  const OWN_FIRST =
    'Em cima (azul) o seu time, embaixo o adversário. Formação e estilo: da ficha, senão das telas de escalação. ' +
    'Formação fluida: ofensiva/defensiva.';
  const formationTitle = (m: MatchSummary) =>
    m.setup.a.def_formation || m.setup.b.def_formation ? 'Formação (fluida: ofensiva/defensiva)' : 'Formação';
  const both = (mine: string, theirs: string) => `seu time ${mine || '?'}, adversário ${theirs || '?'}`;

  let search = $state<HTMLInputElement>();
  function onkeydown(e: KeyboardEvent) {
    const typing = e.target instanceof HTMLElement && e.target.closest('input, select, textarea');
    if (e.key === '/' && !typing) {
      e.preventDefault();
      search?.focus();
    }
  }
</script>

<svelte:window {onkeydown} />

<section class="card">
  <h2>Partidas</h2>
  <div class="filters">
    <input
      bind:this={search}
      bind:value={filters.q}
      type="search"
      placeholder="Buscar time, adversário ou data  ( / )"
      aria-label="Buscar partidas"
    />
    <div class="seg" role="group" aria-label="Resultado">
      <button aria-pressed={filters.result === ''} onclick={() => (filters.result = '')}>Todos</button>
      {#each ['win', 'draw', 'loss'] as const as r (r)}
        <button aria-pressed={filters.result === r} onclick={() => (filters.result = r)}>{RESULT_LABEL[r]}</button>
      {/each}
      <button aria-pressed={filters.result === 'none'} onclick={() => (filters.result = 'none')}>Sem placar</button>
    </div>
    <div class="seg" role="group" aria-label="Adversário">
      <button aria-pressed={filters.opponent === ''} onclick={() => (filters.opponent = '')}>Todos</button>
      <button aria-pressed={filters.opponent === 'cpu'} onclick={() => (filters.opponent = 'cpu')}>CPU</button>
      <button aria-pressed={filters.opponent === 'people'} onclick={() => (filters.opponent = 'people')}>Pessoas</button>
    </div>
    <div class="seg" role="group" aria-label="Ficha da partida">
      <button aria-pressed={filters.sheet === ''} onclick={() => (filters.sheet = '')}>Todas</button>
      <button aria-pressed={filters.sheet === 'done'} onclick={() => (filters.sheet = 'done')}>Ficha completa</button>
      <button aria-pressed={filters.sheet === 'todo'} onclick={() => (filters.sheet = 'todo')}>Ficha pendente</button>
    </div>
    <select bind:value={filters.month} aria-label="Mês">
      <option value="">Todos os meses</option>
      {#each months as k (k)}<option value={k}>{monthLabel(k)}</option>{/each}
    </select>
  </div>
  <p class="muted small">
    {shown.length === matches.length ? `${matches.length} partidas` : `${shown.length} de ${matches.length} partidas`}
    {#if filtering}· <button class="link" onclick={() => Object.assign(filters, emptyFilters())}>limpar filtros</button>{/if}
  </p>

  {#snippet pair(own: string, opp: string, title: string)}
    <span class="pair wide" {title}><span class="own">{own || '–'}</span><span>{opp || '–'}</span></span>
  {/snippet}

  {#if !shown.length}
    <p class="muted">Nenhuma partida com esses filtros.</p>
  {:else}
    <div class="row head muted small" aria-hidden="true">
      <span></span><span></span><span></span><span class="mid"></span>
      <span class="wide" title={OWN_FIRST}>Formação</span>
      <span class="wide" title={OWN_FIRST}>Estilo de jogo</span>
      <span class="wide" title={OWN_FIRST}>Chutes a gol</span>
      <span>Ficha</span>
      <span class="wide right">Posse</span>
    </div>
  {/if}
  {#each groups as g (g.key)}
    <h3 class="month">
      <span>{monthLabel(g.key)}</span>
      <span class="muted small num">
        {g.matches.length} {g.matches.length === 1 ? 'partida' : 'partidas'} ·
        {g.tally.win}V {g.tally.draw}E {g.tally.loss}D
      </span>
    </h3>
    <ul>
      {#each g.matches as m (m.id)}
        {@const poss = ownPossession(m)}
        {@const st = sheetState(m)}
        {@const shots = m.shots_on_target}
        {@const fa = setupFormation(m.setup.a)}
        {@const fb = setupFormation(m.setup.b)}
        <li>
          <a class="row" href="#/{encodeURIComponent(m.id)}">
            <span class="muted num">{when(m.id)}</span>
            <span class="num score" title="{side(m, 'home')?.name} x {side(m, 'away')?.name}">
              {#each ['home', 'away'] as const as s, k (s)}
                {@const t = side(m, s)}
                {#if k}{m.home_goals !== null ? ` ${m.home_goals} x ${m.away_goals} ` : ' x '}{/if}
                <span class:own={t?.team === 'a'}>{t?.code ?? '?'}</span>
              {/each}
              {#if m.score_source === 'hud'}
                <span class="hud muted" title={HUD_SCORE_NOTE}>HUD</span>
              {/if}
              {#if m.extra_time}
                <span class="hud muted" title={EXTRA_TIME_NOTE}>prorr.</span>
              {/if}
            </span>
            {#if m.result}
              <span class="res {m.result}" title={RESULT_LABEL[m.result]}>{RESULT_SHORT[m.result]}</span>
            {:else}
              <span class="res none" title="Placar não lido">–</span>
            {/if}
            <span class="muted contra mid" title="{own(m)?.name} contra {rival(m)?.played_by}">
              <span class="ellipsis">contra {rival(m)?.played_by || '?'}</span>
              {#if m.opponent && m.opponent.total > 1}
                <span class="nth" title="{m.opponent.nth}º jogo contra este adversário ({m.opponent.total} no total, pelas cartas do elenco)">
                  {m.opponent.nth}º de {m.opponent.total}
                </span>
              {/if}
            </span>
            {@render pair(fa, fb, `${formationTitle(m)}: ${both(fa, fb)}`)}
            {@render pair(m.setup.a.style, m.setup.b.style, `Estilo de jogo: ${both(m.setup.a.style, m.setup.b.style)}`)}
            {#if shots}
              {@render pair(String(shots.a), String(shots.b), `Chutes a gol: ${both(String(shots.a), String(shots.b))}`)}
            {:else}
              <span class="muted wide" title="Sem a tela de fim de jogo">–</span>
            {/if}
            <span class="sheet {st}" title={sheetNote(m)}>
              <span class="dot" aria-hidden="true"></span><span class="txt">{SHEET_LABEL[st]}</span>
            </span>
            <span class="num muted right wide">{poss === null ? '' : pct(poss)}</span>
          </a>
        </li>
      {/each}
    </ul>
  {/each}
</section>

<style>
  h2 {
    font-size: 16px;
    margin-bottom: 12px;
  }
  .filters {
    display: flex;
    gap: 12px;
    flex-wrap: wrap;
    align-items: center;
  }
  input,
  select {
    background: var(--surface-0);
    color: var(--text-primary);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 6px 10px;
    font: inherit;
  }
  input {
    flex: 1 1 260px;
  }
  .small {
    font-size: 12px;
  }
  p.small {
    margin: 10px 0;
  }
  .month {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 12px;
    font-size: 14px;
    margin: 18px 0 6px;
    padding-bottom: 6px;
    border-bottom: 1px solid var(--border);
  }
  .month > span:first-child::first-letter {
    text-transform: uppercase;
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  .row {
    display: grid;
    grid-template-columns: 140px minmax(120px, 190px) 22px minmax(80px, 1fr) 92px 150px 76px 90px 40px;
    gap: 12px;
    align-items: center;
    padding: 5px 8px;
    border-radius: 6px;
    color: inherit;
    text-decoration: none;
  }
  .row.head {
    padding-top: 0;
    padding-bottom: 0;
    margin-top: 12px;
  }
  .pair {
    display: grid;
    font-size: 12px;
    line-height: 16px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .pair > span {
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .pair > span:not(.own) {
    color: var(--text-secondary);
  }
  .row:hover,
  .row:focus-visible {
    background: var(--surface-2);
  }
  .score {
    font-weight: 600;
    white-space: nowrap;
  }
  .own {
    color: var(--team-a);
  }
  .hud {
    margin-left: 4px;
    font-size: 11px;
    font-weight: 400;
  }
  .res {
    display: inline-grid;
    place-items: center;
    width: 22px;
    height: 22px;
    border-radius: 6px;
    font-size: 12px;
    font-weight: 700;
    color: #111;
  }
  .res.win {
    background: #5cb85c;
  }
  .res.draw {
    background: #9c9c9c;
  }
  .res.loss {
    background: #e05252;
  }
  .res.none {
    color: var(--text-secondary);
  }
  .sheet {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 12px;
    white-space: nowrap;
    color: var(--text-secondary);
  }
  .sheet .dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    border: 1.5px solid currentColor;
  }
  .sheet.done {
    color: #5cb85c;
  }
  .sheet.done .dot {
    background: currentColor;
  }
  .sheet.partial {
    color: #e0a030;
  }
  .sheet.partial .dot {
    background: linear-gradient(90deg, currentColor 50%, transparent 50%);
  }
  .ellipsis {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .contra {
    display: flex;
    align-items: center;
    gap: 6px;
    min-width: 0;
  }
  .nth {
    flex: none;
    font-size: 11px;
    line-height: 16px;
    padding: 0 6px;
    border: 1px solid var(--border);
    border-radius: 999px;
    color: var(--text-secondary);
    white-space: nowrap;
  }
  .right {
    text-align: right;
  }
  .link {
    background: none;
    border: 0;
    color: var(--team-a);
    text-decoration: underline;
    padding: 0;
    font-size: 12px;
  }
  @media (max-width: 1100px) {
    .row {
      grid-template-columns: 140px minmax(120px, 190px) 22px 92px minmax(100px, 1fr) 76px 90px 40px;
    }
    .mid {
      display: none;
    }
  }
  @media (max-width: 640px) {
    .row {
      grid-template-columns: 1fr auto 22px auto;
    }
    .wide,
    .sheet .txt {
      display: none;
    }
    /* The five result buttons are wider than a phone at the default padding,
       which widened the whole page. */
    .seg {
      max-width: 100%;
    }
    .seg button {
      flex: 1 1 auto;
      min-width: 0;
      padding: 6px 7px;
    }
  }
</style>

<script lang="ts">
  import { getBaseline, type Baseline, type Report, type Team } from './api';
  import { standing, unusualOf, usual, withUnit, type Unusual } from './baseline';
  import { teamColour } from './format';

  let { rep }: { rep: Report } = $props();

  const SHOWN = 8;

  type Load = { kind: 'loading' } | { kind: 'error'; message: string } | { kind: 'ready'; baseline: Baseline };
  let load = $state.raw<Load>({ kind: 'loading' });
  let expanded = $state<Record<string, boolean>>({});

  // Another match was opened before the answer came: its answer is dropped.
  $effect(() => {
    const id = rep.match.id;
    let current = true;
    load = { kind: 'loading' };
    expanded = {};
    getBaseline(id).then(
      (baseline) => current && (load = { kind: 'ready', baseline }),
      (e) => current && (load = { kind: 'error', message: e instanceof Error ? e.message : String(e) }),
    );
    return () => (current = false);
  });

  const rows = $derived(load.kind === 'ready' ? load.baseline.rows : []);
  const groups = $derived(rep.teams.map((team) => ({ team, items: unusualOf(rows, team.team) })));
  const compared = $derived(rows.some((r) => r.all !== null));
  const nothing = $derived(groups.every((g) => g.items.length === 0));

  const who = (t: Team) => (t.team === 'a' ? 'seu time' : 'o adversário');
  const shown = (t: Team, items: Unusual[]) => (expanded[t.team] ? items : items.slice(0, SHOWN));
</script>

<section class="card">
  <h2>Fora do normal</h2>
  <p class="muted small">
    O que ficou fora do comum nesta partida, comparado com as outras (jogo todo, só com a bola rolando): valores além do
    menor e do maior já vistos, ou entre os 10% mais extremos. Alto ou baixo não é bom nem ruim por si só: depende da
    métrica. O seu time é comparado com o seu time das outras partidas, e o adversário com os adversários.
  </p>

  {#if load.kind === 'loading'}
    <p class="muted empty">carregando…</p>
  {:else if load.kind === 'error'}
    <p class="muted empty">não foi possível comparar com as outras partidas ({load.message})</p>
  {:else if !compared}
    <p class="muted empty">ainda não há outras partidas suficientes para comparar</p>
  {:else if nothing}
    <p class="muted empty">nada fora do normal nesta partida</p>
  {:else}
    <div class="teams">
      {#each groups as { team, items } (team.team)}
        <div class="team">
          <h3 title={team.name}>
            <span class="swatch" style:background={teamColour(team.team)}></span>{team.code}
            <span class="muted who">· {who(team)}</span>
          </h3>
          {#if items.length === 0}
            <p class="muted empty">nada fora do normal</p>
          {:else}
            <ul>
              {#each shown(team, items) as u (`${u.row.source}|${u.row.phase}|${u.row.metric}`)}
                <li>
                  <div class="line">
                    <span class="title">{u.title}</span>
                    <span class="num value">{withUnit(u.row.value, u.info)}</span>
                  </div>
                  <div class="muted detail">
                    <span class="tag" class:record={u.record}>{standing(u)}</span>
                    costuma {usual(u.range, u.info)}
                  </div>
                  {#if u.row.same_opponent}
                    <div class="muted detail">
                      contra este adversário: {usual(u.row.same_opponent, u.info)}, {u.row.same_opponent.n === 1
                        ? '1 partida'
                        : `${u.row.same_opponent.n} partidas`}
                    </div>
                  {/if}
                </li>
              {/each}
            </ul>
            {#if items.length > SHOWN}
              <button
                type="button"
                class="link"
                aria-expanded={!!expanded[team.team]}
                onclick={() => (expanded[team.team] = !expanded[team.team])}>
                {expanded[team.team] ? 'ver menos' : `ver todas (${items.length})`}
              </button>
            {/if}
          {/if}
        </div>
      {/each}
    </div>
  {/if}
</section>

<style>
  .small {
    font-size: 12px;
    margin: 4px 0 10px;
  }
  .empty {
    margin: 8px 0;
  }
  .teams {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(340px, 1fr));
    gap: 20px;
  }
  h3 {
    font-size: 14px;
    margin: 0 0 6px;
  }
  .who {
    font-weight: 400;
    font-size: 12px;
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  li {
    padding: 6px 0;
    border-bottom: 1px solid var(--grid);
  }
  .line {
    display: flex;
    justify-content: space-between;
    gap: 12px;
  }
  .value {
    font-weight: 600;
    white-space: nowrap;
  }
  .detail {
    font-size: 12px;
    line-height: 1.4;
  }
  /* Neutral tags: high or low is not good or bad by itself. */
  .tag {
    display: inline-block;
    border: 1px solid var(--border);
    border-radius: 4px;
    padding: 0 5px;
    margin-right: 4px;
    font-size: 11px;
  }
  .tag.record {
    background: var(--surface-2);
    border-color: var(--text-secondary);
    color: var(--text-primary);
  }
  .link {
    background: none;
    border: 0;
    padding: 6px 0 0;
    color: var(--text-secondary);
    text-decoration: underline;
  }
</style>

<script lang="ts">
  import CatalogRow from './CatalogRow.svelte';
  import { KIND_LABEL, getCatalog, type Item, type Kind } from './sheet';

  const KINDS: Kind[] = ['team_style', 'player_style', 'position', 'instruction'];
  let kind = $state<Kind>('team_style');
  let items = $state<Item[]>([]);
  let draft = $state<Item | null>(null);
  let error = $state('');
  let filter = $state('');

  async function load() {
    try {
      items = await getCatalog();
    } catch (e) {
      error = (e as Error).message;
    }
  }
  load();

  let positions = $derived(items.filter((i) => i.kind === 'position'));
  let shown = $derived(
    items.filter(
      (i) => i.kind === kind && (!filter || `${i.name} ${i.abbr} ${i.description}`.toLowerCase().includes(filter.toLowerCase())),
    ),
  );

  function add() {
    const last = Math.max(0, ...items.filter((i) => i.kind === kind).map((i) => i.sort));
    draft = { kind, key: '', name: '', abbr: '', description: '', group: '', positions: [], target: '', active: true, sort: last + 1 };
  }
  function saved(it: Item) {
    const i = items.findIndex((x) => x.kind === it.kind && x.key === it.key);
    if (i >= 0) items[i] = it;
    else items.push(it);
    draft = null;
  }
</script>

<section class="card">
  <div class="top">
    <h2>Catálogo</h2>
    <a href="#/" class="muted small">← voltar às partidas</a>
  </div>
  <p class="muted small">
    Os nomes que aparecem nas fichas, em pt-BR como no jogo. Quando a Konami lançar um estilo ou instrução nova,
    adicione aqui; renomear não afeta as fichas já salvas (elas guardam a chave), e um item desativado some das
    listas de escolha sem sumir das fichas antigas.
  </p>
  <div class="bar">
    <div class="seg" role="group" aria-label="Tipo">
      {#each KINDS as k (k)}
        <button aria-pressed={kind === k} onclick={() => ((kind = k), (draft = null))}>{KIND_LABEL[k]}</button>
      {/each}
    </div>
    <input bind:value={filter} placeholder="Filtrar…" aria-label="Filtrar" />
    <button class="btn" onclick={add} disabled={draft !== null}>+ Novo item</button>
  </div>
  {#if error}<p class="muted">Erro ao carregar o catálogo: {error}</p>{/if}
  {#if draft}
    {#key draft}
      <CatalogRow item={draft} {positions} isNew onsaved={saved} ondeleted={() => (draft = null)} />
    {/key}
  {/if}
  {#each shown as it (it.key)}
    <CatalogRow
      item={it}
      {positions}
      onsaved={saved}
      ondeleted={() => (items = items.filter((x) => !(x.kind === it.kind && x.key === it.key)))}
    />
  {:else}
    <p class="muted">Nenhum item.</p>
  {/each}
</section>

<style>
  .top {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
  }
  h2 {
    font-size: 16px;
  }
  .small {
    font-size: 12px;
  }
  .bar {
    display: flex;
    gap: 12px;
    align-items: center;
    flex-wrap: wrap;
    margin: 8px 0;
  }
</style>

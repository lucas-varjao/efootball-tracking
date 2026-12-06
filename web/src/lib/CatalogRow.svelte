<script lang="ts">
  import { GROUP_LABEL, PHASE_LABEL, TARGET_LABEL, deleteItem, putItem, slug, type Item } from './sheet';

  interface Props {
    item: Item;
    positions: Item[]; // for a player style's positions
    isNew?: boolean;
    onsaved: (it: Item) => void;
    ondeleted: () => void;
  }
  let { item, positions, isNew = false, onsaved, ondeleted }: Props = $props();

  const init = () => structuredClone($state.snapshot(item)) as Item;
  let draft = $state(init());
  let keyEdited = $state(false);
  let error = $state('');
  let busy = $state(false);
  let dirty = $derived(JSON.stringify(draft) !== JSON.stringify(item));

  const GROUPS: Record<string, string[]> = {
    player_style: ['attack', 'defence', 'both'],
    position: ['goalkeeper', 'defence', 'midfield', 'attack'],
    instruction: ['attack', 'defence'],
  };
  const groupLabel = (g: string) => (draft.kind === 'player_style' ? PHASE_LABEL : GROUP_LABEL)[g];

  function rename(name: string) {
    draft.name = name;
    if (isNew && !keyEdited) draft.key = slug(name);
  }
  function togglePosition(key: string) {
    draft.positions = draft.positions.includes(key)
      ? draft.positions.filter((k) => k !== key)
      : [...draft.positions, key];
  }
  async function save() {
    busy = true;
    error = '';
    try {
      onsaved(await putItem(draft));
    } catch (e) {
      error = (e as Error).message;
    } finally {
      busy = false;
    }
  }
  async function remove() {
    if (!confirm(`Apagar "${item.name}" do catálogo? Fichas antigas que usam o item vão mostrar só a chave "${item.key}".`)) return;
    busy = true;
    try {
      await deleteItem(item.kind, item.key);
      ondeleted();
    } catch (e) {
      error = (e as Error).message;
      busy = false;
    }
  }
</script>

<div class="row" class:inactive={!draft.active} class:new={isNew}>
  <div class="main">
    <input class="name" value={draft.name} oninput={(e) => rename(e.currentTarget.value)} placeholder="Nome como aparece no jogo" aria-label="Nome" />
    {#if draft.kind === 'position'}
      <input class="abbr" bind:value={draft.abbr} placeholder="Sigla" aria-label="Sigla" maxlength="4" />
    {/if}
    {#if GROUPS[draft.kind]}
      <select bind:value={draft.group} aria-label={draft.kind === 'player_style' ? 'Lista (ofensivo ou defensivo)' : 'Grupo'}>
        <option value="">—</option>
        {#each GROUPS[draft.kind] as g (g)}<option value={g}>{groupLabel(g)}</option>{/each}
      </select>
    {/if}
    {#if draft.kind === 'instruction'}
      <select bind:value={draft.target} aria-label="Aplica-se a">
        <option value="">—</option>
        {#each Object.entries(TARGET_LABEL) as [k, v] (k)}<option value={k}>{v}</option>{/each}
      </select>
    {/if}
    <label class="check"><input type="checkbox" bind:checked={draft.active} /> ativo</label>
    {#if isNew}
      <input
        class="key"
        value={draft.key}
        oninput={(e) => {
          keyEdited = true;
          draft.key = e.currentTarget.value;
        }}
        aria-label="Chave"
        title="Chave interna (não muda depois)"
      />
    {:else}
      <code class="muted key" title="Chave interna: as fichas guardam esta chave, então renomear não as afeta">{draft.key}</code>
    {/if}
  </div>
  {#if draft.kind === 'player_style'}
    <div class="positions" role="group" aria-label="Posições">
      {#each positions as p (p.key)}
        <button class="chip" aria-pressed={draft.positions.includes(p.key)} onclick={() => togglePosition(p.key)}>{p.abbr}</button>
      {/each}
    </div>
  {/if}
  <textarea bind:value={draft.description} rows="2" placeholder="Descrição" aria-label="Descrição"></textarea>
  <div class="actions">
    {#if dirty || isNew}
      <button class="btn primary" onclick={save} disabled={busy || !draft.name || !draft.key}>Salvar</button>
      {#if !isNew}<button class="btn" onclick={() => (draft = init())} disabled={busy}>Desfazer</button>{/if}
    {/if}
    {#if isNew}
      <button class="btn" onclick={ondeleted}>Cancelar</button>
    {:else}
      <button class="btn danger" onclick={remove} disabled={busy}>Apagar</button>
    {/if}
    {#if error}<span class="error">{error}</span>{/if}
  </div>
</div>

<style>
  .row {
    display: grid;
    gap: 6px;
    padding: 10px 0;
    border-bottom: 1px solid var(--border);
  }
  .row.new {
    border-left: 3px solid var(--team-a);
    padding-left: 10px;
  }
  .inactive .name {
    color: var(--text-secondary);
    text-decoration: line-through;
  }
  .main {
    display: flex;
    gap: 8px;
    align-items: center;
    flex-wrap: wrap;
  }
  .name {
    flex: 1;
    min-width: 200px;
    font-weight: 600;
  }
  .abbr {
    width: 70px;
  }
  .key {
    font-size: 12px;
  }
  input.key {
    width: 160px;
  }
  .check {
    display: flex;
    gap: 4px;
    align-items: center;
    font-size: 12px;
  }
  .positions {
    display: flex;
    gap: 4px;
    flex-wrap: wrap;
  }
  .chip {
    background: transparent;
    border: 1px solid var(--border);
    border-radius: 999px;
    padding: 1px 8px;
    font-size: 12px;
    color: var(--text-secondary);
  }
  .chip[aria-pressed='true'] {
    background: var(--surface-2);
    color: var(--text-primary);
    border-color: var(--team-a);
  }
  textarea {
    width: 100%;
    resize: vertical;
    font-size: 13px;
  }
  .actions {
    display: flex;
    gap: 8px;
    align-items: center;
  }
  .error {
    color: #ff8a80;
    font-size: 12px;
  }
</style>

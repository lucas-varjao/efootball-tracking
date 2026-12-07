<script lang="ts">
  import type { Team } from './api';
  import { teamColour } from './format';
  import SheetInstructions from './SheetInstructions.svelte';
  import SheetTeam from './SheetTeam.svelte';
  import { getCatalog, getSheet, putSheet, type Instruction, type Item, type Sheet, type SlotKey, type Styles } from './sheet';

  interface Props {
    id: string;
    teams: Team[];
    onsaved?: () => void; // the match list shows each sheet's status
  }
  let { id, teams, onsaved }: Props = $props();

  const SLOTS: SlotKey[] = ['attack1', 'attack2', 'defence1', 'defence2'];
  const own = $derived(teams.find((t) => t.team === 'a'));
  const opp = $derived(teams.find((t) => t.team === 'b'));

  let catalog = $state<Item[]>([]);
  let sheet = $state<Sheet | null>(null);
  let slots = $state<Instruction[]>([]);
  let knownStyles = $state<Record<string, Styles>>({});
  let saved = $state(false);
  let snapshot = $state('');
  let status = $state<{ kind: 'ok' | 'error'; text: string } | null>(null);
  let saving = $state(false);
  let loadError = $state('');

  // What gets sent: slots that are off are left out.
  const payload = (): Sheet => ({ ...sheet!, instructions: slots.filter((s) => s.instruction) });
  let dirty = $derived(sheet !== null && JSON.stringify(payload()) !== snapshot);

  function take(s: Sheet) {
    sheet = s;
    slots = SLOTS.map(
      (slot) => s.instructions.find((i) => i.slot === slot) ?? { slot, instruction: '', own_player: '', opp_player: '' },
    );
    snapshot = JSON.stringify(payload());
  }

  async function load() {
    loadError = '';
    try {
      const [reply, items] = await Promise.all([getSheet(id), getCatalog()]);
      catalog = items;
      knownStyles = reply.known_styles;
      saved = reply.saved;
      take(reply.sheet);
    } catch (e) {
      loadError = (e as Error).message;
    }
  }

  async function save() {
    saving = true;
    status = null;
    try {
      const stored = await putSheet(payload());
      const reply = await getSheet(id);
      knownStyles = reply.known_styles;
      saved = true;
      take(stored);
      status = { kind: 'ok', text: 'Ficha salva.' };
      onsaved?.();
    } catch (e) {
      status = { kind: 'error', text: (e as Error).message };
    } finally {
      saving = false;
    }
  }

  load(); // the page re-creates this component for another match

  const names = (s: Sheet['own']) => s.players.map((p) => p.name).filter(Boolean);
  const when = (iso: string) => new Date(iso).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });
</script>

<svelte:window
  onbeforeunload={(e) => {
    if (dirty) e.preventDefault();
  }}
/>

{#if loadError}
  <p class="muted">Erro ao carregar a ficha: {loadError}</p>
{:else if sheet}
  <p class="banner" class:auto={!saved}>
    {#if saved}
      Ficha salva em {when(sheet.updated_at)}.
    {:else}
      Ainda não salva. O que deu para ler das telas do jogo (escalações, estilo do time, instruções) já está
      preenchido: confira, complete e salve.
    {/if}
  </p>

  <datalist id="known-players">
    {#each Object.keys(knownStyles) as n (n)}<option value={n}></option>{/each}
  </datalist>

  <div class="cols">
    <section>
      <h3><span class="swatch" style:background={teamColour('a')}></span>Meu time · {own?.name ?? 'a'}</h3>
      <SheetTeam bind:team={sheet.own} own={true} {catalog} {knownStyles} />
    </section>
    <section>
      <h3><span class="swatch" style:background={teamColour('b')}></span>Adversário · {opp?.name ?? 'b'}</h3>
      <SheetTeam bind:team={sheet.opp} own={false} {catalog} {knownStyles} />
    </section>
  </div>

  <section>
    <h3>Instruções individuais</h3>
    <p class="muted small">Até dois slots de ataque e dois de defesa. A marcação pressão escolhe um adversário.</p>
    <SheetInstructions
      bind:slots
      {catalog}
      ownNames={names(sheet.own)}
      oppNames={names(sheet.opp)}
      ownLabel={own?.code ?? 'meu time'}
      oppLabel={opp?.code ?? 'adversário'}
    />
  </section>

  <section>
    <h3>Notas</h3>
    <textarea bind:value={sheet.notes} rows="3" placeholder="O que mudou no intervalo, como o adversário jogou…"></textarea>
  </section>

  <div class="foot">
    <button class="btn primary" onclick={save} disabled={saving || (saved && !dirty)}>
      {saving ? 'Salvando…' : 'Salvar ficha'}
    </button>
    {#if dirty}<button class="btn" onclick={load} disabled={saving}>Descartar alterações</button>{/if}
    {#if status}<span class:error={status.kind === 'error'} role="status">{status.text}</span>{/if}
    {#if dirty}<span class="muted small">Alterações não salvas.</span>{/if}
    <a class="muted small catalog" href="#/catalogo">Editar catálogo (estilos, posições, instruções)</a>
  </div>
{:else}
  <p class="muted">Carregando ficha…</p>
{/if}

<style>
  .banner {
    margin: 0 0 12px;
    padding: 8px 12px;
    border-radius: 8px;
    background: var(--surface-2);
    font-size: 13px;
  }
  .banner.auto {
    border-left: 3px solid var(--team-a);
  }
  /* My team has two style columns more than the opponent: it gets the wider side. */
  .cols {
    display: grid;
    grid-template-columns: minmax(0, 3fr) minmax(0, 2fr);
    gap: 24px;
  }
  @media (max-width: 1100px) {
    .cols {
      grid-template-columns: minmax(0, 1fr);
    }
  }
  section {
    margin-bottom: 18px;
  }
  h3 {
    font-size: 14px;
    margin-bottom: 8px;
  }
  .small {
    font-size: 12px;
    margin: 0 0 8px;
  }
  textarea {
    width: 100%;
    resize: vertical;
  }
  .foot {
    display: flex;
    gap: 12px;
    align-items: center;
    flex-wrap: wrap;
  }
  .error {
    color: #ff8a80;
  }
  .catalog {
    margin-left: auto;
  }
</style>

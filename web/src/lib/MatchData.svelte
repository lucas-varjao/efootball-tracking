<script lang="ts">
  // Corrects what the pipeline read about a match (sides, team codes and names,
  // opponent) and reprocesses it. Empty fields keep what was read, shown as placeholders.
  import { getCorrections, putCorrections, reprocess, type Corrections, type Job, type Team } from './api';

  let { id, teams, onqueued }: { id: string; teams?: Team[]; onqueued: (j: Job) => void } = $props();

  const empty = (): Corrections => ({ own_side: '', home: { code: '', name: '' }, away: { code: '', name: '' }, opponent: '' });
  let fix = $state<Corrections>(empty());
  let error = $state('');
  let busy = $state(false);
  let done = $state(false);

  $effect(() => {
    getCorrections(id).then(
      (c) => (fix = c),
      (e) => (error = e.message),
    );
  });

  // What was read, without the suffixes added when both sides are the same club.
  const read = (side: 'home' | 'away') => {
    const t = teams?.find((x) => x.side === side);
    return {
      code: t?.code.replace(/-[MV]$/, '') ?? '',
      name: t?.name.replace(/ \((mandante|visitante)\)$/, '') ?? '',
    };
  };
  const ownRead = $derived(teams?.find((t) => t.team === 'a')?.side);
  const opponentRead = $derived(teams?.find((t) => t.team === 'b')?.played_by ?? '');
  const SIDE = { home: 'mandante', away: 'visitante' } as const;

  async function save() {
    busy = true;
    error = '';
    try {
      fix = await putCorrections(id, fix);
      onqueued(await reprocess(id, false));
      done = true;
    } catch (e) {
      error = (e as Error).message;
    } finally {
      busy = false;
    }
  }
</script>

<div class="data">
  <label>
    <span class="muted">Você jogou como</span>
    <select bind:value={fix.own_side} onchange={() => (done = false)}>
      <option value="">automático{ownRead ? ` (lido: ${SIDE[ownRead]})` : ''}</option>
      <option value="home">mandante</option>
      <option value="away">visitante</option>
    </select>
  </label>
  {#each ['home', 'away'] as const as side (side)}
    <fieldset>
      <legend class="muted">{side === 'home' ? 'Mandante' : 'Visitante'} (lado {side === 'home' ? 'esquerdo' : 'direito'} do placar)</legend>
      <input bind:value={fix[side].code} placeholder={read(side).code || 'sigla'} size="6" aria-label="Sigla do {SIDE[side]}" oninput={() => (done = false)} />
      <input bind:value={fix[side].name} placeholder={read(side).name || 'nome do time'} aria-label="Nome do {SIDE[side]}" oninput={() => (done = false)} />
    </fieldset>
  {/each}
  <label>
    <span class="muted">Quem jogou do outro lado</span>
    <input bind:value={fix.opponent} placeholder={opponentRead || 'adversário'} oninput={() => (done = false)} />
  </label>
</div>
<p class="muted small">
  Campos vazios mantêm o que foi lido da gravação. Ao salvar, a partida é reprocessada com as correções; a ficha da
  partida não é afetada.
</p>
<div class="actions">
  <button class="btn primary" onclick={save} disabled={busy}>Salvar e reprocessar</button>
  <button class="btn" onclick={() => ((fix = empty()), (done = false))} disabled={busy}>Limpar campos</button>
  {#if done}<span class="muted small">Na fila. Acompanhe em <a href="#/fila">Processamento</a>.</span>{/if}
  {#if error}<span class="err small">{error}</span>{/if}
</div>

<style>
  .data {
    display: flex;
    flex-wrap: wrap;
    gap: 12px 20px;
    align-items: end;
  }
  label {
    display: grid;
    gap: 4px;
  }
  fieldset {
    border: 0;
    padding: 0;
    margin: 0;
    display: flex;
    gap: 6px;
    align-items: end;
    flex-wrap: wrap;
  }
  legend {
    padding: 0 0 4px;
  }
  .small {
    font-size: 12px;
  }
  p.small {
    margin: 10px 0;
  }
  .actions {
    display: flex;
    gap: 10px;
    align-items: center;
    flex-wrap: wrap;
  }
  .err {
    color: #ff8a80;
  }
  a {
    color: var(--team-a);
  }
</style>

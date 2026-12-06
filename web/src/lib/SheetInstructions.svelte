<script lang="ts">
  import { SLOT_LABEL, TARGET_LABEL, type Instruction, type Item } from './sheet';

  interface Props {
    slots: Instruction[]; // always the four slots, in order; instruction "" = off
    catalog: Item[];
    ownNames: string[];
    oppNames: string[];
    ownLabel: string;
    oppLabel: string;
  }
  let { slots = $bindable(), catalog, ownNames, oppNames, ownLabel, oppLabel }: Props = $props();

  const instructions = (group: string, current: string) =>
    catalog.filter((i) => i.kind === 'instruction' && i.group === group && (i.active || i.key === current));
  const item = (key: string) => catalog.find((i) => i.kind === 'instruction' && i.key === key);
  const target = (key: string) => item(key)?.target || '';

  function choose(s: Instruction, key: string) {
    s.instruction = key;
    const t = target(key);
    if (!key || t === 'opponent') s.own_player = '';
    if (!key || t === 'own') s.opp_player = '';
  }

  // Tight marking ("Marcação pressão") is what the analysis follows: say where it went.
  let pressure = $derived(
    slots.filter((s) => s.instruction === 'tight_marking').map((s) => s.opp_player || 'adversário não informado'),
  );
</script>

<datalist id="own-names">
  {#each ownNames as n (n)}<option value={n}></option>{/each}
</datalist>
<datalist id="opp-names">
  {#each oppNames as n (n)}<option value={n}></option>{/each}
</datalist>

<p class="summary">
  <strong>Marcação pressão:</strong>
  {#if pressure.length}
    usada em {pressure.join(' e ')}
  {:else}
    <span class="muted">não usada</span>
  {/if}
</p>

<div class="slots">
  {#each slots as s (s.slot)}
    {@const group = s.slot.startsWith('attack') ? 'attack' : 'defence'}
    {@const t = target(s.instruction)}
    <div class="slot">
      <span class="name">{SLOT_LABEL[s.slot]}</span>
      <select
        value={s.instruction}
        onchange={(e) => choose(s, e.currentTarget.value)}
        aria-label="Instrução de {SLOT_LABEL[s.slot]}"
        class:off={!s.instruction}
      >
        <option value="">Desligado</option>
        {#each instructions(group, s.instruction) as it (it.key)}
          <option value={it.key}>{it.name}{it.active ? '' : ' (inativa)'}</option>
        {/each}
        {#if s.instruction && !item(s.instruction)}<option value={s.instruction}>{s.instruction}</option>{/if}
      </select>
      {#if s.instruction && (t === 'own' || t === 'both' || t === '')}
        <input bind:value={s.own_player} list="own-names" placeholder="jogador ({ownLabel})" aria-label="Jogador de {ownLabel} em {SLOT_LABEL[s.slot]}" />
      {/if}
      {#if s.instruction && (t === 'opponent' || t === 'both')}
        <input bind:value={s.opp_player} list="opp-names" placeholder="alvo ({oppLabel})" aria-label="Adversário em {SLOT_LABEL[s.slot]}" />
      {/if}
      {#if s.instruction && t}
        <span class="muted hint">aplica-se a {TARGET_LABEL[t]}</span>
      {/if}
    </div>
  {/each}
</div>

<style>
  .summary {
    margin: 0 0 10px;
  }
  .slots {
    display: grid;
    gap: 8px;
  }
  .slot {
    display: flex;
    gap: 8px;
    align-items: center;
    flex-wrap: wrap;
  }
  .name {
    width: 72px;
    font-weight: 600;
  }
  select {
    min-width: 180px;
  }
  select.off {
    color: var(--text-secondary);
  }
  input {
    min-width: 180px;
  }
  .hint {
    font-size: 12px;
  }
</style>

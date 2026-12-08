<script lang="ts">
  import { mediaUrl } from './api';
  import { emptyPlayer, stylesOf, type Item, type Player, type TeamSheet } from './sheet';

  interface Props {
    team: TeamSheet;
    own: boolean; // the user's team: players get playing styles
    catalog: Item[];
    cards: Record<string, string>; // card id -> crop path in this match
  }
  let { team = $bindable(), own, catalog, cards }: Props = $props();

  const of = (kind: string) => catalog.filter((i) => i.kind === kind);
  let teamStyles = $derived(of('team_style'));
  let positions = $derived(of('position'));
  let attackStyles = $derived(stylesOf(catalog, 'attack'));
  let defenceStyles = $derived(stylesOf(catalog, 'defence'));
  const label = (it: Item) => (it.active ? it.name : `${it.name} (inativo)`);
  const usable = (list: Item[], current: string) => list.filter((i) => i.active || i.key === current);
  const unknown = (list: Item[], key: string) => key !== '' && !list.some((i) => i.key === key);
  const styleName = (key: string) => catalog.find((i) => i.kind === 'player_style' && i.key === key)?.name ?? key;

  // Styles that apply to the player's position first, the rest after.
  function stylesFor(list: Item[], position: string, current: string) {
    const all = usable(list, current);
    const fits = all.filter((s) => s.positions.includes(position));
    return { fits, rest: all.filter((s) => !fits.includes(s)) };
  }

  const cardImage = (p: Player) => (p.card == null ? undefined : cards[p.card]);
  function move(i: number, d: number) {
    const j = i + d;
    if (j < 0 || j >= team.players.length) return;
    [team.players[i], team.players[j]] = [team.players[j], team.players[i]];
  }
  let starters = $derived(team.players.filter((p) => p.starter).length);
</script>

{#snippet styleSelect(list: Item[], p: Player, value: string, set: (key: string) => void, name: string)}
  {@const st = stylesFor(list, p.position, value)}
  <select {value} onchange={(e) => set(e.currentTarget.value)} aria-label={name} class:empty={!value}>
    <option value="">—</option>
    {#if st.fits.length}
      <optgroup label="Da posição">
        {#each st.fits as s (s.key)}<option value={s.key}>{label(s)}</option>{/each}
      </optgroup>
    {/if}
    <optgroup label={st.fits.length ? 'Outros' : 'Estilos'}>
      {#each st.rest as s (s.key)}<option value={s.key}>{label(s)}</option>{/each}
    </optgroup>
    {#if unknown(list, value)}<option value={value}>{styleName(value)}</option>{/if}
  </select>
{/snippet}

<div class="fields">
  <label>
    <span class="muted">Estilo de jogo do time</span>
    <select bind:value={team.style}>
      <option value="">—</option>
      {#each usable(teamStyles, team.style) as s (s.key)}
        <option value={s.key}>{label(s)}</option>
      {/each}
      {#if unknown(teamStyles, team.style)}<option value={team.style}>{team.style} (fora do catálogo)</option>{/if}
    </select>
  </label>
  <label class="check" title="Formação ofensiva e defensiva diferentes (abas Ataque/Defesa na escalação)">
    <input type="checkbox" bind:checked={team.fluid} />
    <span>Formação fluida</span>
  </label>
  <label>
    <span class="muted">{team.fluid ? 'Formação ofensiva' : 'Formação'}</span>
    <input bind:value={team.formation} placeholder="4-2-1-3" size="8" />
  </label>
  {#if team.fluid}
    <label>
      <span class="muted">Formação defensiva</span>
      <input bind:value={team.def_formation} placeholder="4-3-3" size="8" />
    </label>
  {/if}
  <label class="grow">
    <span class="muted">Técnico</span>
    <input bind:value={team.coach} />
  </label>
</div>

<table>
  <thead>
    <tr class="muted">
      <th class="numcol">Nº</th>
      <th>Jogador</th>
      <th>Posição</th>
      {#if own}<th>Estilo ofensivo</th><th>Estilo defensivo</th>{/if}
      <th title="Titular">Tit.</th>
      <th></th>
    </tr>
  </thead>
  <tbody>
    {#each team.players as p, i (i)}
      <tr>
        <td class="numcol">
          <input
            class="num"
            type="number"
            min="1"
            max="99"
            value={p.number ?? ''}
            oninput={(e) => (p.number = e.currentTarget.value ? Number(e.currentTarget.value) : null)}
            aria-label="Número"
          />
        </td>
        <td>
          <div class="player">
            {#if cardImage(p)}
              <img class="thumb" src={mediaUrl(cardImage(p)!)} alt="" title="Carta lida na escalação" />
            {/if}
            <input bind:value={p.name} aria-label="Nome" />
          </div>
        </td>
        <td>
          <select bind:value={p.position} aria-label="Posição">
            <option value="">—</option>
            {#each usable(positions, p.position) as s (s.key)}
              <option value={s.key}>{s.abbr} · {s.name}</option>
            {/each}
            {#if unknown(positions, p.position)}<option value={p.position}>{p.position}</option>{/if}
          </select>
        </td>
        {#if own}
          <td>{@render styleSelect(attackStyles, p, p.style, (k) => (p.style = k), 'Estilo ofensivo')}</td>
          <td>{@render styleSelect(defenceStyles, p, p.def_style, (k) => (p.def_style = k), 'Estilo defensivo')}</td>
        {/if}
        <td><input type="checkbox" bind:checked={p.starter} aria-label="Titular" /></td>
        <td class="actions">
          <button class="icon" onclick={() => move(i, -1)} aria-label="Subir" disabled={i === 0}>↑</button>
          <button class="icon" onclick={() => move(i, 1)} aria-label="Descer" disabled={i === team.players.length - 1}>↓</button>
          <button class="icon" onclick={() => team.players.splice(i, 1)} aria-label="Remover">✕</button>
        </td>
      </tr>
    {/each}
  </tbody>
</table>
<div class="foot">
  <button class="btn" onclick={() => team.players.push(emptyPlayer())} disabled={team.players.length >= 23}>+ Jogador</button>
  <span class="muted small">{starters} titular{starters === 1 ? '' : 'es'}{starters > 11 ? ' (mais de 11!)' : ''}</span>
</div>

<style>
  .fields {
    display: flex;
    gap: 12px;
    flex-wrap: wrap;
    margin-bottom: 10px;
  }
  label {
    display: grid;
    gap: 2px;
    font-size: 12px;
  }
  .grow {
    flex: 1;
    min-width: 140px;
  }
  label.check {
    display: flex;
    gap: 6px;
    align-items: center;
    align-self: end;
    padding-bottom: 6px;
  }
  table {
    width: 100%;
    border-collapse: collapse;
  }
  th {
    text-align: left;
    font-weight: 400;
    font-size: 12px;
    padding: 2px 4px;
  }
  td {
    padding: 2px 4px;
  }
  .numcol {
    width: 56px;
  }
  .player {
    display: flex;
    gap: 6px;
    align-items: center;
  }
  /* The card crop is 180x120: small enough for a row, big enough to tell versions apart. */
  .thumb {
    width: 42px;
    height: 28px;
    border-radius: 3px;
    flex: none;
  }
  td input:not([type='checkbox']),
  td select {
    width: 100%;
  }
  select.empty {
    color: var(--text-secondary);
  }
  .actions {
    white-space: nowrap;
    width: 1%;
  }
  .icon {
    background: none;
    border: 0;
    color: var(--text-secondary);
    padding: 2px 4px;
  }
  .icon:hover:not(:disabled) {
    color: var(--text-primary);
  }
  .icon:disabled {
    opacity: 0.3;
    cursor: default;
  }
  .foot {
    display: flex;
    gap: 12px;
    align-items: center;
    margin-top: 6px;
  }
  .small {
    font-size: 12px;
  }
</style>

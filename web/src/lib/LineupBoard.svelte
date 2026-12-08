<script lang="ts">
  import { mediaUrl, type Layout, type Lineup, type LineupCard, type Team } from './api';
  import { teamColour } from './format';

  interface Props {
    lineup: Lineup;
    team: Team;
  }
  let { lineup, team }: Props = $props();

  const LAYOUT: Record<string, string> = { attack: 'ofensiva', defence: 'defensiva', '': '' };
  const LAYOUTS: Layout[] = ['attack', 'defence'];
  let fluid = $derived(lineup.fluid === true);
  let formations = $derived(
    fluid
      ? [
          'Formação fluida',
          lineup.formation_attack && `${lineup.formation_attack} ofensiva`,
          lineup.formation_defence && `${lineup.formation_defence} defensiva`,
        ]
      : [
          // Matches processed before fluid formations were read keep the old labels.
          lineup.formation_defence && `${lineup.formation_defence} sem a bola`,
          lineup.formation_attack && lineup.formation_attack !== lineup.formation_defence && `${lineup.formation_attack} com a bola`,
          !lineup.formation_defence && !lineup.formation_attack && lineup.formation,
        ],
  );
  // A fluid formation's layouts with cards placed on them, and the one on the pitch.
  let layouts = $derived(fluid ? LAYOUTS.filter((l) => lineup.players.some((p) => p.at[l])) : []);
  let chosen = $state<Layout | null>(null);
  let view: Layout | '' = $derived(
    chosen && layouts.includes(chosen)
      ? chosen
      : layouts.find((l) => l === lineup.layout) ?? layouts[0] ?? lineup.layout,
  );
  const placed = (p: LineupCard) => (view ? p.at[view] : undefined);
  const place = (p: LineupCard) => placed(p) ?? p;
  const unplaced = (p: LineupCard) => layouts.length > 0 && !placed(p);
  const formationOf = (l: Layout) => (l === 'attack' ? lineup.formation_attack : lineup.formation_defence);
</script>

<div class="board">
  <div class="head">
    {#if lineup.coach_image}
      <img class="coach" src={mediaUrl(lineup.coach_image)} alt="Técnico {lineup.coach ?? ''}" />
    {:else}
      <div class="coach none" aria-hidden="true">?</div>
    {/if}
    <div>
      <div class="name"><span class="swatch" style:background={teamColour(team.team)}></span>{team.name}</div>
      <div class="muted">Técnico: {lineup.coach ?? '—'}</div>
      <div>
        {#if lineup.style}<span class="chip">{lineup.style}</span>{/if}
        {#each formations.filter(Boolean) as f (f)}<span class="chip">{f}</span>{/each}
      </div>
    </div>
  </div>
  {#if lineup.players.length}
    {#if layouts.length > 1}
      <div class="seg toggle" role="group" aria-label="Disposição de {team.name}">
        {#each layouts as l (l)}
          <button type="button" aria-pressed={view === l} onclick={() => (chosen = l)}>
            {l === 'attack' ? 'Ofensiva' : 'Defensiva'}
            {#if formationOf(l)}<span class="num">{formationOf(l)}</span>{/if}
          </button>
        {/each}
      </div>
    {/if}
    <div class="pitch" role="img" aria-label="Escalação de {team.name}{LAYOUT[view] ? `, disposição ${LAYOUT[view]}` : ''}">
      <div class="box top"></div>
      <div class="box bottom"></div>
      {#each lineup.players as p, i (i)}
        {@const at = place(p)}
        <figure
          class={['pcard', unplaced(p) && 'unplaced']}
          style:left="{at.x * 100}%"
          style:top="{(1 - at.y) * 100}%"
          title={unplaced(p) ? `Posição não lida na disposição ${LAYOUT[view]}` : undefined}
        >
          {#if p.image}
            <img src={mediaUrl(p.image)} alt="" />
          {:else}
            <div class="blank">{p.position || '?'}</div>
          {/if}
          <figcaption>
            {#if p.number !== null}<span class="num muted">{p.number}</span>{/if}
            {p.name || '—'}
          </figcaption>
        </figure>
      {/each}
    </div>
    {#if fluid && layouts.length === 1}
      <p class="muted small">
        Disposição {LAYOUT[view]} na tela de escalação; a {LAYOUT[view === 'attack' ? 'defence' : 'attack']} não foi lida na gravação.
      </p>
    {:else if !fluid && lineup.layout}
      <p class="muted small">Disposição {lineup.layout === 'attack' ? 'com' : 'sem'} a bola na tela de escalação.</p>
    {/if}
  {:else}
    <p class="muted small">A tela de escalação deste time não aparece na gravação.</p>
  {/if}
</div>

<style>
  .head {
    display: flex;
    gap: 12px;
    align-items: center;
    margin-bottom: 10px;
  }
  .coach {
    width: 64px;
    height: 64px;
    border-radius: 8px;
    object-fit: cover;
    border: 1px solid var(--border);
  }
  .coach.none {
    display: grid;
    place-items: center;
    background: var(--surface-2);
    color: var(--text-secondary);
    font-size: 24px;
  }
  .name {
    font-weight: 600;
    font-size: 15px;
  }
  .chip {
    display: inline-block;
    margin: 4px 6px 0 0;
    padding: 1px 8px;
    border-radius: 999px;
    background: var(--surface-2);
    border: 1px solid var(--border);
    font-size: 12px;
  }
  /* Same proportions as the game's lineup pitch (1135 x 900 px at 1080p). */
  .pitch {
    position: relative;
    aspect-ratio: 1135 / 900;
    background: var(--pitch);
    border: 1px solid var(--pitch-line);
    border-radius: 8px;
    margin: 0 0 40px;
  }
  .box {
    position: absolute;
    left: 37%;
    width: 26%;
    height: 11%;
    border: 1px solid var(--pitch-line);
  }
  .box.top {
    top: -1px;
  }
  .box.bottom {
    bottom: -1px;
  }
  .pcard {
    position: absolute;
    width: 15.9%;
    margin: 0;
    transform: translate(-50%, -50%);
    text-align: center;
    transition:
      left 0.25s ease,
      top 0.25s ease;
  }
  .pcard.unplaced {
    opacity: 0.4;
  }
  @media (prefers-reduced-motion: reduce) {
    .pcard {
      transition: none;
    }
  }
  .toggle {
    margin-bottom: 8px;
  }
  .toggle .num {
    margin-left: 4px;
    font-size: 12px;
  }
  .pcard img,
  .blank {
    display: block;
    width: 100%;
    aspect-ratio: 180 / 120;
    border-radius: 4px;
    object-fit: cover;
  }
  .blank {
    display: grid;
    place-items: center;
    background: var(--surface-2);
    color: var(--text-secondary);
  }
  figcaption {
    font-size: 11px;
    line-height: 1.2;
    margin-top: 2px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    text-shadow: 0 0 3px #000;
  }
  .small {
    font-size: 12px;
    margin: 0;
  }
</style>

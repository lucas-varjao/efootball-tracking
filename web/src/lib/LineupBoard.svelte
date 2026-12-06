<script lang="ts">
  import { mediaUrl, type Lineup, type Team } from './api';
  import { teamColour } from './format';

  interface Props {
    lineup: Lineup;
    team: Team;
  }
  let { lineup, team }: Props = $props();

  const LAYOUT: Record<string, string> = { attack: 'com a bola', defence: 'sem a bola', '': '' };
  let formations = $derived(
    [
      lineup.formation_defence && `${lineup.formation_defence} sem a bola`,
      lineup.formation_attack && lineup.formation_attack !== lineup.formation_defence && `${lineup.formation_attack} com a bola`,
      !lineup.formation_defence && !lineup.formation_attack && lineup.formation,
    ].filter(Boolean) as string[],
  );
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
        {#each formations as f (f)}<span class="chip">{f}</span>{/each}
      </div>
    </div>
  </div>
  {#if lineup.players.length}
    <div class="pitch" role="img" aria-label="Escalação de {team.name}{LAYOUT[lineup.layout] ? `, ${LAYOUT[lineup.layout]}` : ''}">
      <div class="box top"></div>
      <div class="box bottom"></div>
      {#each lineup.players as p, i (i)}
        <figure class="pcard" style:left="{p.x * 100}%" style:top="{(1 - p.y) * 100}%">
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
    {#if lineup.layout}
      <p class="muted small">Disposição {LAYOUT[lineup.layout]} na tela de escalação.</p>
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

<script lang="ts">
  import type { ClockRead, MatchEvent, Team, TeamKey } from './api';
  import { whenLabel } from './clock';
  import { EVENT_LABEL } from './eventData';
  import { clock as mmss, teamColour } from './format';

  interface Props {
    events: MatchEvent[]; // the filtered ones, in time order
    teams: Team[];
    names: Map<string, string>;
    clock: ClockRead[];
    selected: number | null; // event idx
    onpick: (ev: MatchEvent) => void;
  }
  let { events, teams, names, clock, selected, onpick }: Props = $props();

  const code = (t: TeamKey) => teams.find((v) => v.team === t)?.code ?? t;
  let box = $state<HTMLUListElement>();

  // Keep the clicked event in view when it was picked on the strip.
  $effect(() => {
    const el = selected === null ? null : box?.querySelector<HTMLElement>('[aria-current="true"]');
    if (!el || !box) return;
    if (el.offsetTop < box.scrollTop || el.offsetTop + el.offsetHeight > box.scrollTop + box.clientHeight) {
      box.scrollTop = el.offsetTop - box.clientHeight / 2;
    }
  });
</script>

{#snippet who(team: TeamKey, role: number | null)}
  {#if role !== null}
    <span class="who">
      <span class="role num" style:background={teamColour(team)}>{role}</span>
      {#if names.get(`${team}-${role}`)}<span>{names.get(`${team}-${role}`)}</span>{/if}
    </span>
  {/if}
{/snippet}

{#if events.length}
  <ul bind:this={box}>
    {#each events as ev (ev.idx)}
      <li>
        <button
          class="row"
          class:goal={ev.type === 'goal'}
          style:--c={teamColour(ev.team)}
          aria-current={selected === ev.idx}
          onclick={() => onpick(ev)}
        >
          <span class="when">
            <strong class="num">{whenLabel(clock, ev.t_s, ev.half)}</strong>
            <span class="muted num rec">{mmss(ev.t_s)}</span>
          </span>
          <span class="team"><span class="swatch" style:background={teamColour(ev.team)}></span>{code(ev.team)}</span>
          <span class="what">
            <span class="label">{ev.type === 'goal' ? '⚽ ' : ''}{EVENT_LABEL[ev.type]}</span>
            {@render who(ev.team, ev.role)}
            {#if ev.to_role !== null}<span class="muted">→</span>{@render who(ev.team, ev.to_role)}{/if}
          </span>
        </button>
      </li>
    {/each}
  </ul>
{:else}
  <p class="muted empty">Nenhum evento com esses filtros.</p>
{/if}

<style>
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
    position: relative;
    max-height: 480px;
    overflow-y: auto;
    border: 1px solid var(--border);
    border-radius: 8px;
  }
  li + li .row {
    border-top: 1px solid var(--grid);
  }
  .row {
    display: grid;
    grid-template-columns: 52px 56px 1fr;
    gap: 8px;
    align-items: center;
    width: 100%;
    text-align: left;
    background: transparent;
    border: 0;
    border-left: 3px solid transparent;
    padding: 6px 10px;
  }
  .row:hover {
    background: var(--surface-2);
  }
  .row[aria-current='true'] {
    background: var(--surface-2);
    border-left-color: var(--text-primary);
  }
  .row.goal {
    border-left-color: var(--c);
    background: color-mix(in srgb, var(--c) 18%, transparent);
    font-weight: 600;
    padding-block: 10px;
  }
  .row.goal[aria-current='true'] {
    border-left-color: var(--text-primary);
  }
  .when {
    display: grid;
    line-height: 1.2;
  }
  .rec {
    font-size: 11px;
  }
  .what {
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
    align-items: center;
  }
  .who {
    display: inline-flex;
    gap: 4px;
    align-items: center;
    font-weight: 400;
  }
  .role {
    display: inline-grid;
    place-items: center;
    min-width: 18px;
    height: 18px;
    border-radius: 50%;
    color: var(--surface-0);
    font-size: 11px;
    font-weight: 700;
  }
  .empty {
    margin: 8px 0;
  }
</style>

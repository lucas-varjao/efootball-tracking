<script lang="ts">
  import { getFrames, type Frame, type Half, type MatchEvent, type Report, type TeamKey } from './api';
  import EventList from './EventList.svelte';
  import {
    DEFAULT_GROUPS,
    GROUPS,
    GROUP_LABEL,
    filterEvents,
    goalScorers,
    replayWindow,
    sortEvents,
    stripBands,
    type EventGroup,
  } from './eventData';
  import EventTimeline from './EventTimeline.svelte';
  import { HALF_LABEL, halvesOf, periodMarks } from './format';
  import ReplayPlayer from './ReplayPlayer.svelte';
  import { Roster } from './roster';

  let { rep }: { rep: Report } = $props();

  let team = $state<TeamKey | 'both'>('both');
  let half = $state<Half>(0);
  let groups = $state.raw(new Set<EventGroup>(DEFAULT_GROUPS));

  let events = $derived(sortEvents(rep.events));
  let shown = $derived(filterEvents(events, { team, half, groups }));
  let roster = $derived(new Roster(rep.lineups, rep.substitutions));
  let scorers = $derived(goalScorers(rep.events, rep.scorers));
  let bands = $derived(stripBands(rep));

  function toggle(g: EventGroup) {
    const next = new Set(groups);
    if (!next.delete(g)) next.add(g);
    groups = next;
  }

  type Replay =
    | { kind: 'idle' }
    | { kind: 'loading'; ev: MatchEvent }
    | { kind: 'empty'; ev: MatchEvent }
    | { kind: 'error'; ev: MatchEvent; message: string }
    | { kind: 'ready'; ev: MatchEvent; frames: Frame[]; hz: number };
  let replay = $state.raw<Replay>({ kind: 'idle' });
  let selected = $derived(replay.kind === 'idle' ? null : replay.ev.idx);
  let cursor = $state<number | null>(null);

  // A click while another request is in flight supersedes it: only the latest answer is used.
  let latest = 0;
  async function open(ev: MatchEvent) {
    const mine = ++latest;
    replay = { kind: 'loading', ev };
    cursor = null;
    try {
      const { from, to } = replayWindow(ev.t_s);
      const r = await getFrames(rep.match.id, from, to);
      if (mine !== latest) return;
      replay = r.frames.length ? { kind: 'ready', ev, frames: r.frames, hz: r.hz } : { kind: 'empty', ev };
      cursor = r.frames[0]?.t_s ?? null;
    } catch (e) {
      if (mine !== latest) return;
      replay = { kind: 'error', ev, message: e instanceof Error ? e.message : String(e) };
    }
  }
</script>

<div class="filters">
  <div class="seg" role="group" aria-label="Time dos eventos">
    <button aria-pressed={team === 'both'} onclick={() => (team = 'both')}>Os dois</button>
    {#each rep.teams as t (t.team)}
      <button aria-pressed={team === t.team} onclick={() => (team = t.team)}>
        <span class="swatch" style:background="var(--team-{t.team})"></span>{t.code}
      </button>
    {/each}
  </div>
  <div class="seg" role="group" aria-label="Tipos de evento">
    {#each GROUPS as g (g)}
      <button aria-pressed={groups.has(g)} onclick={() => toggle(g)}>{GROUP_LABEL[g]}</button>
    {/each}
  </div>
  <div class="seg" role="group" aria-label="Tempo dos eventos">
    {#each halvesOf(rep.match) as h (h)}
      <button aria-pressed={half === h} onclick={() => (half = h)}>{HALF_LABEL[h]}</button>
    {/each}
  </div>
  <span class="muted count num">{shown.length} de {events.length} eventos</span>
</div>

{#if !events.length}
  <p class="muted">Esta partida não tem eventos guardados.</p>
{:else}
  <EventTimeline
    events={shown}
    duration={rep.match.duration_s}
    marks={periodMarks(rep.match)}
    {bands}
    teams={rep.teams}
    clock={rep.clock}
    {scorers}
    {selected}
    {cursor}
    onpick={open}
  />
  <div class="cols">
    <EventList events={shown} teams={rep.teams} {roster} {scorers} clock={rep.clock} {selected} onpick={open} />
    <div class="replay">
      {#if replay.kind === 'idle'}
        <p class="muted note">Clique num evento da lista ou da linha do tempo para ver o replay 2D de 5 s antes a 10 s depois.</p>
      {:else if replay.kind === 'loading'}
        <p class="muted note">Carregando os tracks…</p>
      {:else if replay.kind === 'empty'}
        <p class="muted note">Sem tracks guardados para este trecho.</p>
      {:else if replay.kind === 'error'}
        {@const failed = replay.ev}
        <p class="note err">Não foi possível carregar os tracks: {replay.message}</p>
        <button class="btn" onclick={() => open(failed)}>Tentar de novo</button>
      {:else}
        {#key replay.ev.idx}
          <ReplayPlayer
            frames={replay.frames}
            hz={replay.hz}
            event={replay.ev}
            teams={rep.teams}
            names={roster.namesAt(replay.ev.t_s)}
            clock={rep.clock}
            ontime={(t) => (cursor = t)}
          />
        {/key}
      {/if}
    </div>
  </div>
{/if}

<style>
  .filters {
    display: flex;
    gap: 12px;
    flex-wrap: wrap;
    align-items: center;
    margin: 8px 0 12px;
  }
  .count {
    font-size: 12px;
    margin-left: auto;
  }
  .cols {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(380px, 1fr));
    gap: 16px;
    margin-top: 8px;
    align-items: start;
  }
  .note {
    margin: 8px 0;
  }
  .err {
    color: #ff8a80;
  }
</style>

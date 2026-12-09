<script lang="ts">
  import type { ClockRead, GoalScorer, MatchEvent, Team, TeamKey } from './api';
  import { whenLabel } from './clock';
  import { EVENT_LABEL, type Band } from './eventData';
  import { clock as mmss, teamColour } from './format';

  interface Props {
    events: MatchEvent[]; // the filtered ones
    duration: number;
    /** Where later periods start (format.periodMarks). */
    marks: { t: number; label: string }[];
    bands: Band[];
    teams: Team[];
    clock: ClockRead[];
    /** Scorer of each goal event, by event idx. */
    scorers: Map<number, GoalScorer>;
    selected: number | null; // event idx
    /** Recording time of the replay playhead. */
    cursor: number | null;
    onpick: (ev: MatchEvent) => void;
  }
  let { events, duration, marks, bands, teams, clock, scorers, selected, cursor, onpick }: Props = $props();

  const H = 76;
  const pad = { l: 12, r: 12 };
  const lane: Record<TeamKey, number> = { a: 20, b: 48 };
  const AXIS_Y = 70;
  const PICK_PX = 10;
  let width = $state(800);

  const x = (t: number) => pad.l + (Math.min(Math.max(t, 0), duration) / duration) * (width - pad.l - pad.r);
  let xTicks = $derived.by(() => {
    const step = duration > 1800 ? 300 : 120;
    const out: number[] = [];
    for (let t = 0; t <= duration; t += step) out.push(t);
    return out;
  });
  const code = (t: TeamKey) => teams.find((v) => v.team === t)?.code ?? t;

  // One pointer target for the whole strip: hundreds of passes are too dense for a target each.
  let hover = $state<MatchEvent | null>(null);
  function nearest(e: MouseEvent): MatchEvent | null {
    const r = (e.currentTarget as SVGElement).getBoundingClientRect();
    const px = e.clientX - r.left;
    const py = e.clientY - r.top;
    let best: MatchEvent | null = null;
    let bestD = PICK_PX;
    for (const ev of events) {
      const d = Math.hypot(x(ev.t_s) - px, lane[ev.team] - py) - (ev.type === 'goal' ? 4 : 0);
      if (d < bestD) (best = ev), (bestD = d);
    }
    return best;
  }
</script>

<div class="wrap" bind:clientWidth={width}>
  <!-- The event list is the keyboard path to the same events. -->
  <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
  <svg
    {width}
    height={H}
    role="group"
    aria-label="Eventos ao longo da gravação; a lista abaixo tem os mesmos eventos"
    class:pick={hover !== null}
    onpointermove={(e) => (hover = nearest(e))}
    onpointerleave={() => (hover = null)}
    onclick={(e) => {
      const ev = nearest(e);
      if (ev) onpick(ev);
    }}
  >
    {#each bands as b, i (i)}
      <rect x={x(b.from)} y="4" width={Math.max(1, x(b.to) - x(b.from))} height={AXIS_Y - 12} class={b.kind} />
    {/each}
    {#each ['a', 'b'] as const as k (k)}
      <line x1={pad.l} x2={width - pad.r} y1={lane[k]} y2={lane[k]} class="lane" />
    {/each}
    {#each xTicks as t (t)}
      <text x={x(t)} y={H - 2} text-anchor="middle" class="tick">{mmss(t)}</text>
    {/each}
    {#each marks as m (m.label)}
      <line x1={x(m.t)} x2={x(m.t)} y1="4" y2={AXIS_Y - 8} class="half" />
      <text x={x(m.t) + 4} y="12" class="tick label">{m.label}</text>
    {/each}
    {#each events as ev (ev.idx)}
      {#if ev.type === 'goal'}
        <circle cx={x(ev.t_s)} cy={lane[ev.team]} r="6" fill={teamColour(ev.team)} stroke="#fff" stroke-width="2" />
      {:else}
        <line
          x1={x(ev.t_s)}
          x2={x(ev.t_s)}
          y1={lane[ev.team] - (ev.type === 'pass' ? 4 : 8)}
          y2={lane[ev.team] + (ev.type === 'pass' ? 4 : 8)}
          stroke={teamColour(ev.team)}
          stroke-width="2"
          opacity={ev.type === 'pass' ? 0.45 : 0.9}
        />
      {/if}
    {/each}
    {#if selected !== null}
      {@const ev = events.find((v) => v.idx === selected)}
      {#if ev}
        <circle cx={x(ev.t_s)} cy={lane[ev.team]} r={ev.type === 'goal' ? 10 : 9} fill="none" stroke="#fff" stroke-width="1.5" />
      {/if}
    {/if}
    {#if cursor !== null}
      <line x1={x(cursor)} x2={x(cursor)} y1="2" y2={AXIS_Y - 8} class="cursor" />
    {/if}
  </svg>
  {#if hover}
    <div class="tooltip" style:left="{Math.min(x(hover.t_s) + 12, width - 200)}px" style:top="{lane[hover.team] + 14}px">
      <strong class="num">{whenLabel(clock, hover.t_s)}</strong>
      <span class="swatch" style:background={teamColour(hover.team)}></span>{code(hover.team)} · {EVENT_LABEL[hover.type]}
      {#if hover.type === 'goal' && scorers.get(hover.idx)}
        {@const sc = scorers.get(hover.idx)!}
        · {sc.scorer} {sc.minute}
      {/if}
    </div>
  {/if}
  <div class="key muted">
    <span>{code('a')} em cima, {code('b')} embaixo</span>
    {#if bands.some((b) => b.kind === 'gap')}<span><i class="gapkey"></i> sem radar</span>{/if}
    {#if bands.some((b) => b.kind === 'dead')}<span><i class="deadkey"></i> bola parada</span>{/if}
  </div>
</div>

<style>
  .wrap {
    position: relative;
  }
  svg {
    display: block;
  }
  svg.pick {
    cursor: pointer;
  }
  .lane {
    stroke: var(--grid);
  }
  .gap {
    fill: #ffffff;
    opacity: 0.1;
  }
  .dead {
    fill: var(--text-secondary);
    opacity: 0.18;
  }
  .tick {
    fill: var(--text-secondary);
    font-size: 11px;
  }
  .half {
    stroke: var(--text-primary);
    stroke-dasharray: 3 3;
  }
  .label {
    fill: var(--text-primary);
  }
  .cursor {
    stroke: var(--text-primary);
    stroke-width: 1.5;
    opacity: 0.8;
  }
  .key {
    display: flex;
    gap: 16px;
    font-size: 12px;
  }
  .key i {
    display: inline-block;
    width: 12px;
    height: 8px;
    margin-right: 4px;
  }
  .gapkey {
    background: #ffffff;
    opacity: 0.2;
  }
  .deadkey {
    background: var(--text-secondary);
    opacity: 0.4;
  }
</style>

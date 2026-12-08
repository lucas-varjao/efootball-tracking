<script lang="ts">
  import type { Team, TeamKey, Window } from './api';
  import { METRIC_LABEL, METRIC_UNIT, clock, fmt, pct, teamColour, type MetricKey } from './format';

  type Key = MetricKey | 'possession';
  interface Props {
    windows: Window[];
    teams: Team[];
    /** Where later periods start (format.periodMarks). */
    marks: { t: number; label: string }[];
    metric: Key;
  }
  let { windows, teams, marks, metric }: Props = $props();

  const STEP = 5; // s per window (report.WINDOW_S)
  const H = 240;
  const pad = { l: 44, r: 12, t: 12, b: 26 };
  let width = $state(800);

  const value = (w: Window) => (metric === 'possession' ? w.possession : w[metric]);
  const unit = $derived(metric === 'possession' ? '%' : METRIC_UNIT[metric]);
  const show = (v: number) => (metric === 'possession' ? pct(v) : `${fmt(v, metric === 'area' ? 0 : 1)} ${unit}`);

  let byTeam = $derived(
    (['a', 'b'] as TeamKey[]).map((t) => ({
      team: t,
      pts: windows.filter((w) => w.team === t && value(w) !== null),
    })),
  );
  let t0 = $derived(Math.min(...windows.map((w) => w.t_start)));
  let t1 = $derived(Math.max(...windows.map((w) => w.t_start)) + STEP);
  let yMax = $derived.by(() => {
    if (metric === 'possession') return 1;
    const m = Math.max(...byTeam.flatMap((s) => s.pts.map((w) => value(w) as number)));
    const step = m > 200 ? 200 : 10;
    return Math.ceil(m / step) * step;
  });
  const x = (t: number) => pad.l + ((t - t0) / (t1 - t0)) * (width - pad.l - pad.r);
  const y = (v: number) => pad.t + (1 - v / yMax) * (H - pad.t - pad.b);
  let yTicks = $derived([0, 0.25, 0.5, 0.75, 1].map((f) => f * yMax));
  let xTicks = $derived.by(() => {
    const out = [];
    for (let t = Math.ceil(t0 / 120) * 120; t <= t1; t += 120) out.push(t);
    return out;
  });

  // Line segments break where the radar was off (gap between windows).
  function path(pts: Window[]): string {
    let d = '';
    pts.forEach((w, i) => {
      const gap = i === 0 || w.t_start - pts[i - 1].t_start > STEP * 1.5;
      d += `${gap ? 'M' : 'L'}${x(w.t_start + STEP / 2).toFixed(1)},${y(value(w) as number).toFixed(1)}`;
    });
    return d;
  }

  let hoverT = $state<number | null>(null);
  function move(e: PointerEvent) {
    const r = (e.currentTarget as SVGElement).getBoundingClientRect();
    const t = t0 + ((e.clientX - r.left - pad.l) / (width - pad.l - pad.r)) * (t1 - t0);
    hoverT = t < t0 || t > t1 ? null : Math.floor(t / STEP) * STEP;
  }
  let hoverRows = $derived(
    hoverT === null
      ? []
      : byTeam
          .map((s) => ({ team: s.team, w: s.pts.find((w) => w.t_start === hoverT) }))
          .filter((r) => r.w),
  );
  const code = (t: TeamKey) => teams.find((x) => x.team === t)?.code ?? t;
</script>

<div class="wrap" bind:clientWidth={width}>
  <svg {width} height={H} role="img" aria-label="{METRIC_LABEL[metric as MetricKey] ?? 'Posse'} ao longo da gravação"
    onpointermove={move} onpointerleave={() => (hoverT = null)}>
    {#each yTicks as v (v)}
      <line x1={pad.l} x2={width - pad.r} y1={y(v)} y2={y(v)} class="grid" />
      <text x={pad.l - 6} y={y(v) + 4} text-anchor="end" class="tick">
        {metric === 'possession' ? pct(v) : fmt(v, 0)}
      </text>
    {/each}
    {#each xTicks as t (t)}
      <text x={x(t)} y={H - 8} text-anchor="middle" class="tick">{clock(t)}</text>
    {/each}
    {#if metric === 'possession'}
      <!-- One column per window: team a's share from the bottom, team b's on top of it. -->
      {#each byTeam[0].pts as w (w.t_start)}
        {@const share = w.possession as number}
        {@const cw = Math.max(1, x(w.t_start + STEP) - x(w.t_start) - 1)}
        <rect x={x(w.t_start)} y={y(share)} width={cw} height={y(0) - y(share)} fill="var(--team-a)" />
        <rect x={x(w.t_start)} y={y(1)} width={cw} height={Math.max(0, y(share) - y(1) - 1)} fill="var(--team-b)" />
      {/each}
    {:else}
      {#each byTeam as s (s.team)}
        <path d={path(s.pts)} fill="none" stroke={teamColour(s.team)} stroke-width="2" stroke-linejoin="round" />
      {/each}
    {/if}
    {#each marks as m (m.label)}
      <line x1={x(m.t)} x2={x(m.t)} y1={pad.t} y2={H - pad.b} class="half" />
      <text x={x(m.t) + 4} y={pad.t + 10} class="tick label">{m.label}</text>
    {/each}
    {#if hoverT !== null}
      <line x1={x(hoverT + STEP / 2)} x2={x(hoverT + STEP / 2)} y1={pad.t} y2={H - pad.b} class="cross" />
      {#each hoverRows as r (r.team)}
        {#if metric !== 'possession'}
          <circle cx={x(hoverT + STEP / 2)} cy={y(value(r.w!) as number)} r="4" fill={teamColour(r.team)}
            stroke="var(--surface-1)" stroke-width="2" />
        {/if}
      {/each}
    {/if}
  </svg>
  {#if hoverT !== null && hoverRows.length}
    <div class="tooltip" style:left="{Math.min(x(hoverT) + 14, width - 180)}px" style:top="14px">
      <div class="muted">{clock(hoverT)}–{clock(hoverT + STEP)} da gravação</div>
      {#each hoverRows as r (r.team)}
        {@const v = value(r.w!) as number}
        {#if metric !== 'possession'}
          <div><span class="swatch" style:background={teamColour(r.team)}></span>{code(r.team)}
            <span class="num">{show(v)}</span></div>
        {:else if r.team === 'a'}
          {#each ['a', 'b'] as const as t (t)}
            <div><span class="swatch" style:background={teamColour(t)}></span>{code(t)}
              <span class="num">{pct(t === 'a' ? v : 1 - v)} da posse</span></div>
          {/each}
        {/if}
      {/each}
    </div>
  {/if}
</div>

<style>
  .wrap {
    position: relative;
  }
  svg {
    display: block;
  }
  .grid {
    stroke: var(--grid);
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
    paint-order: stroke;
    stroke: var(--surface-1);
    stroke-width: 3px;
  }
  .cross {
    stroke: var(--text-secondary);
  }
</style>

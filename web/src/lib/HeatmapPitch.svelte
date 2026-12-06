<script lang="ts">
  import { getHeatmaps, type Half, type Phase, type TeamKey } from './api';
  import { PITCH, fmt, teamColour } from './format';
  import PitchLines from './PitchLines.svelte';

  interface Props {
    id: string;
    team: TeamKey;
    role: number | null; // null: the whole team
    half: Half;
    phase: Phase;
    cell: number;
  }
  let { id, team, role, half, phase, cell }: Props = $props();

  let request = $derived(getHeatmaps(id, team, half, phase));
  const cols = $derived(Math.ceil(PITCH.w / cell));

  function grid(hs: { role: number; counts: number[] }[]): number[] {
    const chosen = role === null ? hs : hs.filter((h) => h.role === role);
    const sum = new Array(chosen[0]?.counts.length ?? 0).fill(0);
    for (const h of chosen) h.counts.forEach((v, i) => (sum[i] += v));
    return sum;
  }

  let hover = $state<{ i: number; v: number } | null>(null);
</script>

{#await request}
  <p class="muted">Carregando…</p>
{:then hs}
  {@const g = grid(hs)}
  {@const max = Math.max(...g, 1e-9)}
  {@const total = g.reduce((a, b) => a + b, 0)}
  <div class="wrap">
    <svg viewBox="-2 -2 {PITCH.w + 4} {PITCH.h + 4}" role="img" aria-label="Mapa de calor">
      <rect x="-2" y="-2" width={PITCH.w + 4} height={PITCH.h + 4} fill="var(--pitch)" />
      {#each g as v, i (i)}
        {@const x = (i % cols) * cell}
        {@const y = Math.floor(i / cols) * cell}
        <rect
          {x}
          {y}
          width={Math.min(cell, PITCH.w - x)}
          height={Math.min(cell, PITCH.h - y)}
          fill={teamColour(team)}
          fill-opacity={v > 0 ? 0.08 + 0.85 * (v / max) : 0}
          role="presentation"
          onpointerenter={() => (hover = { i, v })}
          onpointerleave={() => (hover = null)}
        />
      {/each}
      <PitchLines />
      <path d="M 92 -1 L 100 -1" stroke="var(--text-secondary)" stroke-width="0.4" marker-end="url(#arrow)" />
      <defs>
        <marker id="arrow" viewBox="0 0 6 6" refX="5" refY="3" markerWidth="4" markerHeight="4" orient="auto">
          <path d="M0,0 L6,3 L0,6 z" fill="var(--text-secondary)" />
        </marker>
      </defs>
    </svg>
    <div class="legend">
      <span class="muted">0 s</span>
      <span class="bar" style:--c={teamColour(team)}></span>
      <span class="muted num">{fmt(max, 0)} s por quadrado de {cell} m</span>
      <span class="muted">· ataque →</span>
      {#if hover}
        <span class="num">
          · {fmt(hover.v, 1)} s ({fmt((100 * hover.v) / Math.max(total, 1e-9), 1)}% do tempo)
        </span>
      {/if}
    </div>
  </div>
{:catch err}
  <p class="muted">Erro: {err.message}</p>
{/await}

<style>
  svg {
    display: block;
    width: 100%;
    border-radius: 8px;
  }
  .legend {
    display: flex;
    gap: 8px;
    align-items: center;
    margin-top: 8px;
    font-size: 12px;
    flex-wrap: wrap;
  }
  .bar {
    width: 80px;
    height: 8px;
    border-radius: 4px;
    background: linear-gradient(to right, transparent, var(--c));
    border: 1px solid var(--border);
  }
</style>

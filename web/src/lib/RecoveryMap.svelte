<script lang="ts">
  import type { Half, MatchEvent, Team } from './api';
  import { PITCH, fmt, teamColour, toPitch } from './format';
  import { inHalf, plural } from './passNetwork';
  import PitchLines from './PitchLines.svelte';

  interface Props {
    events: MatchEvent[];
    team: Team;
    half: Half;
    /** Mean height of the recoveries (team_metrics `recovery_x`); computed from the events when missing. */
    recoveryX?: number;
  }
  let { events, team, half, recoveryX }: Props = $props();

  type Mark = { px: number; py: number; x: number };
  const marks = $derived.by(() => {
    const recoveries: Mark[] = [];
    const losses: Mark[] = [];
    let lostPasses = 0;
    for (const e of events) {
      if (e.team !== team.team || !inHalf(e, half) || e.x === null || e.y === null) continue;
      if (e.type !== 'recovery' && e.type !== 'loss' && e.type !== 'pass_lost') continue;
      const [px, py] = toPitch(team.team, e.x, e.y);
      (e.type === 'recovery' ? recoveries : losses).push({ px, py, x: e.x });
      if (e.type === 'pass_lost') lostPasses++;
    }
    return { recoveries, losses, lostPasses };
  });
  const meanX = $derived(
    recoveryX ?? (marks.recoveries.length ? marks.recoveries.reduce((s, m) => s + m.x, 0) / marks.recoveries.length : undefined),
  );
  const lineX = $derived(meanX === undefined ? null : toPitch(team.team, meanX, 0)[0]);
  const colour = $derived(teamColour(team.team));
  const total = $derived(marks.recoveries.length + marks.losses.length);
</script>

{#if !total}
  <p class="muted">Nenhuma recuperação ou perda com posição neste recorte.</p>
{:else}
  <svg viewBox="-2 -2 {PITCH.w + 4} {PITCH.h + 4}" role="img" aria-label="Recuperações e perdas de {team.code}">
    <rect x="-2" y="-2" width={PITCH.w + 4} height={PITCH.h + 4} fill="var(--pitch)" />
    <PitchLines />
    {#if lineX !== null}
      <line x1={lineX} y1="0" x2={lineX} y2={PITCH.h} stroke={colour} stroke-width="0.4" stroke-dasharray="1.6 1.2" />
    {/if}
    {#each marks.losses as m, i (i)}
      <path
        d="M{m.px - 1},{m.py - 1} L{m.px + 1},{m.py + 1} M{m.px - 1},{m.py + 1} L{m.px + 1},{m.py - 1}"
        stroke="var(--text-primary)"
        stroke-width="0.55"
        stroke-linecap="round"
        opacity="0.85"
      />
    {/each}
    {#each marks.recoveries as m, i (i)}
      <circle cx={m.px} cy={m.py} r="1.1" fill={colour} stroke="var(--surface-1)" stroke-width="0.25" />
    {/each}
  </svg>
  <div class="legend">
    <span>
      <svg width="12" height="12" viewBox="-6 -6 12 12" aria-hidden="true"><circle r="4.5" fill={colour} /></svg>
      <strong class="num">{plural(marks.recoveries.length, 'recuperação', 'recuperações')}</strong>
    </span>
    <span>
      <svg width="12" height="12" viewBox="-6 -6 12 12" aria-hidden="true">
        <path d="M-4,-4 L4,4 M-4,4 L4,-4" stroke="var(--text-primary)" stroke-width="2" stroke-linecap="round" />
      </svg>
      <strong class="num">{plural(marks.losses.length, 'perda', 'perdas')}</strong>
      <span class="muted">({plural(marks.lostPasses, 'passe errado', 'passes errados')}, {plural(marks.losses.length - marks.lostPasses, 'bola tomada', 'bolas tomadas')})</span>
    </span>
    {#if meanX !== undefined}
      <span>
        <svg width="16" height="12" viewBox="0 -6 16 12" aria-hidden="true">
          <line x1="1" y1="0" x2="15" y2="0" stroke={colour} stroke-width="2" stroke-dasharray="4 3" />
        </svg>
        altura média das recuperações: <strong class="num">{fmt(meanX, 1)} m</strong> do próprio gol
      </span>
    {/if}
  </div>
  <p class="muted small">{team.code} ataca {team.team === 'a' ? '→' : '←'}. Cada marca é o lugar do campo onde a bola foi recuperada ou perdida.</p>
{/if}

<style>
  svg:not([width]) {
    display: block;
    width: 100%;
    border-radius: 8px;
  }
  svg[width] {
    vertical-align: -2px;
    margin-right: 4px;
  }
  .legend {
    display: flex;
    flex-wrap: wrap;
    gap: 4px 18px;
    margin: 8px 0 4px;
    font-size: 12px;
  }
  .small {
    font-size: 12px;
    margin: 4px 0 0;
  }
</style>

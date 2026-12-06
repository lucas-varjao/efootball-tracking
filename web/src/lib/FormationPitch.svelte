<script lang="ts">
  import type { Role, Team, TeamKey } from './api';
  import { PITCH, fmt, teamColour, toPitch } from './format';
  import PitchLines from './PitchLines.svelte';

  interface Props {
    roles: Role[]; // one half/phase, both teams
    teams: Team[];
    selected: { team: TeamKey; role: number | null } | null;
    onselect: (team: TeamKey, role: number) => void;
    /** Player of each role ("a-3"), from the lineup screen: name and card image URL. */
    players?: Map<string, { name: string; image: string | null }>;
  }
  let { roles, teams, selected, onselect, players = new Map() }: Props = $props();
  const uid = $props.id();

  // Card crops (180 x 120 px): the face sits right of centre; scale it to fill the bubble.
  const FACE_R = 2.5;
  const CARD_H = (2 * FACE_R) / 0.5;
  const CARD_W = CARD_H * 1.5;
  // "Lamine Yamal" -> "Yamal", "Frenkie de Jong" -> "de Jong", "Neymar Jr" -> "Neymar".
  function shortName(n: string): string {
    const w = n.split(/\s+/).filter((x) => x && !/^(jr\.?|j[uú]nior)$/i.test(x));
    if (w.length <= 1) return w[0] ?? n;
    const [prev, last] = w.slice(-2);
    return /^(de|da|do|dos|das|van|von|di|del|der|le|la)$/i.test(prev) ? `${prev} ${last}` : last;
  }

  const name = (t: TeamKey) => teams.find((x) => x.team === t)?.code ?? t;

  let points = $derived(
    roles.map((r) => {
      const [px, py] = toPitch(r.team, r.x, r.y);
      return { ...r, px, py };
    }),
  );

  // Players of one line (same team, same line number) joined top to bottom.
  let links = $derived.by(() => {
    const groups = new Map<string, typeof points>();
    for (const p of points) {
      if (p.line === 0) continue;
      const k = `${p.team}-${p.line}`;
      groups.set(k, [...(groups.get(k) ?? []), p]);
    }
    return [...groups.entries()].map(([key, ps]) => ({
      key,
      team: ps[0].team,
      d: ps
        .toSorted((a, b) => a.py - b.py)
        .map((p, i) => `${i ? 'L' : 'M'}${p.px},${p.py}`)
        .join(''),
    }));
  });

  let hover = $state<(typeof points)[number] | null>(null);
  let box = $state<HTMLDivElement>();

  const isSelected = (p: Role) =>
    selected !== null && selected.team === p.team && selected.role === p.role;
</script>

<div class="wrap" bind:this={box}>
  <svg viewBox="-2 -2 {PITCH.w + 4} {PITCH.h + 4}" role="img" aria-label="Posição média de cada função">
    <rect x="-2" y="-2" width={PITCH.w + 4} height={PITCH.h + 4} fill="var(--pitch)" />
    <PitchLines />
    {#each links as l (l.key)}
      <path d={l.d} fill="none" stroke={teamColour(l.team)} stroke-width="0.35" opacity="0.55" />
    {/each}
    {#each points as p (`${p.team}-${p.role}`)}
      {@const pl = players.get(`${p.team}-${p.role}`)}
      <g
        class="dot"
        role="button"
        tabindex="0"
        aria-label="{name(p.team)} função {p.role}"
        onclick={() => onselect(p.team, p.role)}
        onkeydown={(e) => (e.key === 'Enter' || e.key === ' ') && onselect(p.team, p.role)}
        onpointerenter={() => (hover = p)}
        onpointerleave={() => (hover = null)}
      >
        <circle cx={p.px} cy={p.py} r="3.2" fill="transparent" />
        {#if pl?.image}
          <clipPath id="{uid}-{p.team}-{p.role}">
            <circle cx={p.px} cy={p.py} r={FACE_R} />
          </clipPath>
          <circle cx={p.px} cy={p.py} r={FACE_R} fill="var(--surface-2)" />
          <image
            href={pl.image}
            x={p.px - 0.64 * CARD_W}
            y={p.py - 0.45 * CARD_H}
            width={CARD_W}
            height={CARD_H}
            clip-path="url(#{uid}-{p.team}-{p.role})"
            preserveAspectRatio="none"
          />
          <circle
            cx={p.px}
            cy={p.py}
            r={FACE_R}
            fill="none"
            stroke={isSelected(p) ? 'var(--text-primary)' : teamColour(p.team)}
            stroke-width={isSelected(p) ? 0.6 : 0.45}
          />
        {:else}
          <circle
            cx={p.px}
            cy={p.py}
            r="1.9"
            fill={teamColour(p.team)}
            stroke={isSelected(p) ? 'var(--text-primary)' : 'var(--surface-1)'}
            stroke-width={isSelected(p) ? 0.5 : 0.3}
          />
          <text x={p.px} y={p.py + 0.75} text-anchor="middle">{p.role}</text>
        {/if}
        {#if pl?.name}
          <text class="label" x={p.px} y={p.py + (pl.image ? FACE_R : 1.9) + 1.7} text-anchor="middle">{shortName(pl.name)}</text>
        {/if}
      </g>
    {/each}
  </svg>
  {#if hover && box}
    <div
      class="tooltip"
      style:left="{(hover.px / (PITCH.w + 4)) * box.clientWidth + 12}px"
      style:top="{(hover.py / (PITCH.h + 4)) * box.clientHeight + 12}px"
    >
      <span class="swatch" style:background={teamColour(hover.team)}></span>
      <strong>{name(hover.team)}</strong> · função {hover.role}{hover.role === 1 ? ' (goleiro)' : ''}
      {#if players.get(`${hover.team}-${hover.role}`)?.name}· {players.get(`${hover.team}-${hover.role}`)?.name}{/if}<br />
      <span class="muted">a {fmt(hover.x, 0)} m do próprio gol · linha {hover.line || 'GK'}</span>
    </div>
  {/if}
</div>

<style>
  .wrap {
    position: relative;
  }
  svg {
    display: block;
    width: 100%;
    border-radius: 8px;
  }
  .dot {
    cursor: pointer;
    outline: none;
  }
  .dot:focus-visible circle:last-of-type {
    stroke: var(--text-primary);
  }
  text {
    font-size: 2px;
    font-weight: 700;
    fill: var(--surface-0);
    pointer-events: none;
  }
  text.label {
    font-size: 1.6px;
    font-weight: 600;
    fill: var(--text-primary);
    paint-order: stroke;
    stroke: var(--pitch);
    stroke-width: 0.4px;
  }
</style>

<script lang="ts">
  import type { Half, MatchEvent, Role, Team, TeamKey } from './api';
  import { PITCH, teamColour } from './format';
  import { buildNetwork, plural, shortName } from './passNetwork';
  import PitchLines from './PitchLines.svelte';

  interface Props {
    events: MatchEvent[];
    roles: Role[];
    team: Team;
    half: Half;
    /** Players of each role ("a-3") in the half: the starter, then the substitutes who took over. */
    names: Map<string, string[]>;
  }
  let { events, roles, team, half, names }: Props = $props();

  const net = $derived(buildNetwork(events, roles, team.team, half));
  const maxPair = $derived(Math.max(0, ...net.edges.map((e) => e.count)));
  let minCount = $state(2);
  // The slider keeps its value when a half has fewer passes; the filter never asks for more than exists.
  const min = $derived(Math.max(1, Math.min(minCount, maxPair)));
  const shown = $derived(net.edges.filter((e) => e.count >= min));
  const maxInvolved = $derived(Math.max(1, ...net.nodes.map((n) => n.made + n.received)));
  const nodeOf = $derived(new Map(net.nodes.map((n) => [n.role, n])));

  let hover = $state<number | null>(null);
  let pinned = $state<{ team: TeamKey; role: number } | null>(null);
  const active = $derived(hover ?? (pinned?.team === team.team ? pinned.role : null));
  const detail = $derived(net.nodes.find((n) => n.role === active));

  const players = (role: number) => names.get(`${team.team}-${role}`) ?? [];
  // "Forlán/Raphinha": the starter and the substitute who took the role over.
  const short = (role: number) => players(role).map(shortName).join('/');
  const who = (role: number) => (short(role) ? `${role} ${short(role)}` : `${role}`);
  const partners = $derived.by(() => {
    if (active === null) return [];
    return net.edges
      .filter((e) => e.lo === active || e.hi === active)
      .map((e) => ({ role: e.lo === active ? e.hi : e.lo, sent: e.lo === active ? e.loToHi : e.hiToLo, got: e.lo === active ? e.hiToLo : e.loToHi }))
      .toSorted((a, b) => b.sent + b.got - (a.sent + a.got))
      .slice(0, 3);
  });
  const toggle = (role: number) =>
    (pinned = pinned?.team === team.team && pinned.role === role ? null : { team: team.team, role });
  const radius = (n: { made: number; received: number }) => 1.9 + 1.9 * Math.sqrt((n.made + n.received) / maxInvolved);
  const dim = (lo: number, hi: number) => active !== null && lo !== active && hi !== active;
</script>

<div class="controls">
  <label class="muted small">
    mínimo de passes por ligação:
    <input type="range" min="1" max={Math.max(1, maxPair)} bind:value={minCount} disabled={maxPair < 1} />
    <strong class="num">{min}</strong>
  </label>
</div>

{#if !net.nodes.length}
  <p class="muted">Sem posições médias com a bola para este recorte.</p>
{:else}
  <svg viewBox="-2 -2 {PITCH.w + 4} {PITCH.h + 4}" role="img" aria-label="Rede de passes de {team.code}">
    <rect x="-2" y="-2" width={PITCH.w + 4} height={PITCH.h + 4} fill="var(--pitch)" />
    <PitchLines />
    {#each shown as e (`${e.lo}-${e.hi}`)}
      {@const a = nodeOf.get(e.lo)!}
      {@const b = nodeOf.get(e.hi)!}
      <line
        x1={a.px}
        y1={a.py}
        x2={b.px}
        y2={b.py}
        stroke={teamColour(team.team)}
        stroke-width={0.35 + (2.6 * e.count) / maxPair}
        stroke-linecap="round"
        opacity={dim(e.lo, e.hi) ? 0.12 : 0.35 + (0.5 * e.count) / maxPair}
      >
        <title>{who(e.lo)} → {who(e.hi)}: {e.loToHi} · {who(e.hi)} → {who(e.lo)}: {e.hiToLo}</title>
      </line>
    {/each}
    {#each net.nodes as n (n.role)}
      {@const r = radius(n)}
      <g
        class="node"
        role="button"
        tabindex="0"
        aria-label="Função {n.role}: {n.made} passes feitos, {n.received} recebidos"
        aria-pressed={pinned?.team === team.team && pinned.role === n.role}
        onclick={() => toggle(n.role)}
        onkeydown={(e) => (e.key === 'Enter' || e.key === ' ') && (e.preventDefault(), toggle(n.role))}
        onpointerenter={() => (hover = n.role)}
        onpointerleave={() => (hover = null)}
        onfocus={() => (hover = n.role)}
        onblur={() => (hover = null)}
      >
        <circle
          cx={n.px}
          cy={n.py}
          {r}
          fill={teamColour(team.team)}
          stroke={n.role === active ? 'var(--text-primary)' : 'var(--surface-1)'}
          stroke-width={n.role === active ? 0.6 : 0.3}
        />
        <text x={n.px} y={n.py + 0.75} text-anchor="middle">{n.role}</text>
        {#if short(n.role)}
          <text class="label" x={n.px} y={n.py + r + 1.7} text-anchor="middle">{short(n.role)}</text>
        {/if}
      </g>
    {/each}
  </svg>
  <div class="detail" aria-live="polite">
    {#if detail}
      <span class="swatch" style:background={teamColour(team.team)}></span>
      <strong>Função {detail.role}{detail.role === 1 ? ' (goleiro)' : ''}{players(detail.role).length ? ` · ${players(detail.role).join(' → ')}` : ''}</strong>
      · fez <strong class="num">{plural(detail.made, 'passe', 'passes')}</strong> · recebeu <strong class="num">{detail.received}</strong>
      {#if partners.length}
        <span class="muted">· mais trocas com {partners.map((p) => `${who(p.role)} (${p.sent} + ${p.got})`).join(', ')}</span>
      {/if}
    {:else}
      <span class="muted">Passe o mouse ou clique numa função para ver os passes feitos e recebidos.</span>
    {/if}
  </div>
  <p class="muted small">
    {plural(net.passes, 'passe certo', 'passes certos')} de {team.code}; {plural(shown.length, 'ligação', 'ligações')} com {min} ou mais. Cada função fica na posição média
    com a bola; o tamanho mostra os passes feitos mais os recebidos e a espessura da linha, os passes trocados.
    {team.code} ataca {team.team === 'a' ? '→' : '←'}.
  </p>
{/if}

<style>
  .controls {
    margin: 8px 0 10px;
  }
  .small {
    font-size: 12px;
    margin: 0;
  }
  label input {
    vertical-align: middle;
    width: 140px;
    padding: 0;
  }
  svg {
    display: block;
    width: 100%;
    border-radius: 8px;
  }
  .node {
    cursor: pointer;
    outline: none;
  }
  .node:focus-visible circle {
    stroke: var(--text-primary);
    stroke-width: 0.6;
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
  .detail {
    min-height: 2.9em;
    margin: 8px 0 4px;
    font-size: 12px;
  }
  p.small {
    margin-top: 4px;
  }
</style>

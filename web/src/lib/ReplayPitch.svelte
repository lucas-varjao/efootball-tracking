<script lang="ts">
  import type { MatchEvent, Team, TeamKey } from './api';
  import { PITCH, teamColour, toPitch } from './format';
  import PitchLines from './PitchLines.svelte';
  import type { Shown } from './replayFrame';

  interface Props {
    shown: Shown;
    teams: Team[];
    /** Player name of each role ("a-3"), when the lineup screen matched it. */
    names: Map<string, string>;
    /** The clicked event: its place on the pitch stays marked during the replay. */
    event: MatchEvent;
  }
  let { shown, teams, names, event }: Props = $props();

  const code = (t: TeamKey) => teams.find((x) => x.team === t)?.code ?? t;

  // Frame order: team "a" roles 1..11, then team "b" roles 1..11, all in team a's frame.
  let dots = $derived(
    shown.players.map(([x, y], i) => {
      const team: TeamKey = i < 11 ? 'a' : 'b';
      const role = (i % 11) + 1;
      return { team, role, x, y, name: names.get(`${team}-${role}`) };
    }),
  );

  // Event positions are normalized for the event's own team.
  let mark = $derived.by(() => {
    if (event.x === null || event.y === null) return null;
    const [x, y] = toPitch(event.team, event.x, event.y);
    const end = event.end_x !== null && event.end_y !== null ? toPitch(event.team, event.end_x, event.end_y) : null;
    return { x, y, end };
  });
</script>

<div class="wrap">
  <svg viewBox="-2 -2 {PITCH.w + 4} {PITCH.h + 4}" role="img" aria-label="Replay 2D dos jogadores e da bola">
    <rect x="-2" y="-2" width={PITCH.w + 4} height={PITCH.h + 4} fill="var(--pitch)" />
    <PitchLines />
    {#if mark}
      {#if mark.end}
        <line x1={mark.x} y1={mark.y} x2={mark.end[0]} y2={mark.end[1]} class="mark" stroke={teamColour(event.team)} />
      {/if}
      <circle cx={mark.x} cy={mark.y} r="3.4" class="mark" stroke={teamColour(event.team)} fill="none" />
    {/if}
    {#each dots as d (`${d.team}-${d.role}`)}
      <g>
        <title>{code(d.team)} função {d.role}{d.name ? ` · ${d.name}` : ''}</title>
        <circle cx={d.x} cy={d.y} r="1.9" fill={teamColour(d.team)} stroke="var(--surface-1)" stroke-width="0.3" />
        <text x={d.x} y={d.y + 0.75} text-anchor="middle">{d.role}</text>
      </g>
    {/each}
    {#if shown.ball}
      {#if shown.possession}
        <circle cx={shown.ball[0]} cy={shown.ball[1]} r="1.6" fill="none" stroke={teamColour(shown.possession)} stroke-width="0.4" />
      {/if}
      <circle
        cx={shown.ball[0]}
        cy={shown.ball[1]}
        r="0.85"
        class="ball"
        class:dead={shown.dead}
      />
    {/if}
  </svg>
  {#if shown.dead}<span class="badge">bola parada</span>{/if}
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
  text {
    font-size: 2px;
    font-weight: 700;
    fill: var(--surface-0);
    pointer-events: none;
  }
  .ball {
    fill: #fff;
    stroke: #000;
    stroke-width: 0.25;
  }
  .ball.dead {
    fill: #bbb;
  }
  .mark {
    stroke-width: 0.35;
    stroke-dasharray: 1 0.8;
    opacity: 0.8;
  }
  .badge {
    position: absolute;
    top: 8px;
    left: 50%;
    transform: translateX(-50%);
    background: rgba(17, 17, 17, 0.8);
    border: 1px solid var(--border);
    border-radius: 999px;
    padding: 1px 10px;
    font-size: 12px;
  }
</style>

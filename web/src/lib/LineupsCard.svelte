<script lang="ts">
  import type { ClockRead, Incident, Lineups, Substitution, Team, TeamKey } from './api';
  import { inPlayChanges, minuteOf } from './eventData';
  import { clock as mmss } from './format';
  import LineupBoard from './LineupBoard.svelte';
  import { SLOT_LABEL, type SlotKey } from './sheet';

  interface Props {
    lineups: Lineups;
    teams: Team[];
    /** The in-play banners and the clock that times them; without them only the settings changes are listed. */
    substitutions?: Substitution[];
    incidents?: Incident[];
    clock?: ClockRead[];
  }
  let { lineups, teams, substitutions = [], incidents = [], clock = [] }: Props = $props();

  const code = (t: string) => teams.find((x) => x.team === t)?.code ?? t;
  const WHAT: Record<string, string> = {
    style: 'estilo do time',
    formation: 'formação',
    formation_attack: 'formação ofensiva',
    formation_defence: 'formação defensiva',
  };
  const what = (w: string) =>
    WHAT[w] ?? (w.startsWith('target:') ? `novo alvo (${w.slice(7)})` : (SLOT_LABEL[w as SlotKey] ?? w));

  interface Change {
    key: string;
    t_s: number;
    /** Game minute, "34'"; the recording time when the game's clock was not read. */
    when: string;
    team: TeamKey | null;
    text: string;
  }
  // Settings changes, substitutions and incidents in one list, in time order.
  const changes = $derived.by((): Change[] => {
    const settings = lineups.changes.map((c) => ({
      key: `set-${c.t_s}-${c.team}-${c.what}`,
      t_s: c.t_s,
      game_s: null,
      team: c.team,
      text: `${what(c.what)} → ${c.value}`,
    }));
    return [...settings, ...inPlayChanges(substitutions, incidents)]
      .toSorted((a, b) => a.t_s - b.t_s)
      .map((c) => ({ ...c, when: minuteOf(clock, c.t_s, c.game_s) }));
  });
</script>

<div class="boards">
  {#each teams as t (t.team)}
    {@const l = lineups.teams.find((x) => x.team === t.team)}
    {#if l}
      <LineupBoard lineup={l} team={t} />
    {/if}
  {/each}
</div>

{#if lineups.instructions.length}
  <p class="line">
    <strong>Instruções individuais ({code('a')}):</strong>
    {#each lineups.instructions as s, i (s.slot)}
      {i ? ' · ' : ''}{SLOT_LABEL[s.slot as SlotKey] ?? s.slot}
      <span class:muted={s.instruction === 'Desligado'}>{s.instruction}</span>{#if s.player}&nbsp;→ {s.player}{/if}
    {/each}
  </p>
{/if}

{#if changes.length}
  <div class="line">
    <strong>Mudanças durante a partida</strong>
    <ul>
      {#each changes as c (c.key)}
        <li>
          <span class="num muted">{c.when}</span>
          {c.team ? `${code(c.team)}: ` : ''}{c.text}
          {#if c.when !== mmss(c.t_s)}<span class="num muted rec">({mmss(c.t_s)})</span>{/if}
        </li>
      {/each}
    </ul>
  </div>
{:else if lineups.teams.length}
  <p class="muted small">Nenhuma mudança de estilo, formação ou instrução vista depois do início.</p>
{/if}

<style>
  .boards {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(440px, 1fr));
    gap: 24px;
  }
  .line {
    margin: 4px 0 8px;
  }
  ul {
    margin: 4px 0;
    padding-left: 18px;
  }
  .small {
    font-size: 12px;
    margin: 0;
  }
  .rec {
    font-size: 11px;
  }
</style>

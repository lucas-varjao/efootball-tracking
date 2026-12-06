<script lang="ts">
  import type { Team } from './api';
  import { pct, teamColour } from './format';
  import type { MetricIndex, MetricGroup } from './metricLabels';

  type Shares = NonNullable<MetricGroup['shares']>;
  interface Props {
    shares: Shares;
    teams: Team[];
    index: MetricIndex;
  }
  let { shares, teams, index }: Props = $props();

  const rows = $derived(
    teams.map((t) => ({
      team: t,
      values: shares.items.map((it) => ({ ...it, value: index.get(t.team, shares.phase, it.key) })),
    })),
  );
  // One scale for both teams, so a taller bar means a bigger share on either.
  const top = $derived(Math.max(0.01, ...rows.flatMap((r) => r.values.map((v) => v.value ?? 0))));
  const stacked = $derived(shares.kind === 'block');
  // Darker = higher block: low, mid, high.
  const MIX = [30, 60, 100];
</script>

<div class="shares">
  <h4>{shares.title}</h4>
  <p class="muted note">{shares.note}</p>
  <div class="teams" class:lanes={!stacked}>
    {#each rows as r (r.team.team)}
      {@const known = r.values.some((v) => v.value !== undefined)}
      <div class="team">
        <div class="name"><span class="swatch" style:background={teamColour(r.team.team)}></span>{r.team.code}</div>
        {#if !known}
          <div class="muted none">—</div>
        {:else if stacked}
          <div
            class="stack"
            role="img"
            aria-label="{r.team.code}: {r.values.map((v) => `${v.label} ${v.value === undefined ? '—' : pct(v.value)}`).join(', ')}"
          >
            {#each r.values as v, i (v.key)}
              {#if v.value}
                <div
                  class="seg"
                  class:dark={MIX[i] === 100}
                  style:flex-grow={v.value}
                  style:background="color-mix(in srgb, {teamColour(r.team.team)} {MIX[i]}%, var(--surface-1))"
                  title="{v.label}: {v.help}"
                >
                  {#if v.value >= 0.14}{v.label} {pct(v.value)}{/if}
                </div>
              {/if}
            {/each}
          </div>
          <div class="muted tiny">
            {#each r.values as v (v.key)}<span>{v.label} {v.value === undefined ? '—' : pct(v.value)}</span>{/each}
          </div>
        {:else}
          <div class="cols">
            {#each r.values as v (v.key)}
              <div class="col" title="{v.label}: {v.help}">
                <span class="num val">{v.value === undefined ? '—' : pct(v.value)}</span>
                <div class="track">
                  <div class="bar" style:height="{((v.value ?? 0) / top) * 100}%" style:background={teamColour(r.team.team)}></div>
                </div>
                <span class="muted tiny">{v.label}</span>
              </div>
            {/each}
          </div>
        {/if}
      </div>
    {/each}
  </div>
</div>

<style>
  .shares {
    margin-top: 14px;
    padding-top: 10px;
    border-top: 1px solid var(--grid);
  }
  h4 {
    margin: 0;
    font-size: 13px;
    font-weight: 600;
  }
  .note {
    font-size: 12px;
    margin: 2px 0 8px;
  }
  .teams {
    display: grid;
    gap: 10px;
  }
  .teams.lanes {
    grid-template-columns: 1fr 1fr;
    gap: 16px;
  }
  .name {
    font-size: 12px;
    margin-bottom: 3px;
  }
  .stack {
    display: flex;
    height: 24px;
    border-radius: 6px;
    overflow: hidden;
    background: var(--surface-2);
  }
  .seg {
    flex-basis: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 11px;
    font-weight: 600;
    white-space: nowrap;
    overflow: hidden;
    color: #fff;
  }
  .seg.dark {
    color: var(--surface-0);
  }
  .tiny {
    font-size: 11px;
    display: flex;
    gap: 10px;
    margin-top: 3px;
  }
  .cols {
    display: grid;
    grid-template-columns: repeat(5, 1fr);
    gap: 4px;
  }
  .col {
    display: grid;
    justify-items: center;
    gap: 2px;
  }
  .col .tiny {
    margin: 0;
    white-space: nowrap;
  }
  .val {
    font-size: 11px;
  }
  .track {
    height: 64px;
    width: 100%;
    display: flex;
    align-items: flex-end;
    border-bottom: 1px solid var(--grid);
  }
  .bar {
    width: 100%;
    border-radius: 3px 3px 0 0;
    min-height: 1px;
  }
  .none {
    font-size: 12px;
  }
</style>

<script lang="ts">
  // Pitch markings in metres (105 x 68), drawn inside a parent <svg>.
  const W = 105;
  const H = 68;
  const box = { d: 16.5, w: 40.3 };
  const six = { d: 5.5, w: 18.3 };
</script>

<g class="lines" fill="none">
  <rect x="0" y="0" width={W} height={H} />
  <line x1={W / 2} y1="0" x2={W / 2} y2={H} />
  <circle cx={W / 2} cy={H / 2} r="9.15" />
  <circle cx={W / 2} cy={H / 2} r="0.4" class="spot" />
  {#each [0, 1] as side (side)}
    {@const x0 = side ? W - box.d : 0}
    {@const s0 = side ? W - six.d : 0}
    <rect x={x0} y={(H - box.w) / 2} width={box.d} height={box.w} />
    <rect x={s0} y={(H - six.w) / 2} width={six.d} height={six.w} />
    <circle cx={side ? W - 11 : 11} cy={H / 2} r="0.4" class="spot" />
  {/each}
</g>

<style>
  .lines {
    stroke: var(--pitch-line);
    stroke-width: 0.3;
  }
  .spot {
    fill: var(--pitch-line);
  }
</style>

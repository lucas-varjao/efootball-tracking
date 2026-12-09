<script lang="ts">
  import type { Report } from './api';

  // Renders its own <section class="card">, or nothing when it has nothing to show.
  let { rep }: { rep: Report } = $props();
</script>

<!-- When each outlet published, as marks on a time axis. -->
<script lang="ts">
	import { place, type Tick } from './time.ts';
	import type { Mention } from './types.ts';

	interface Props {
		coverage: Mention[];
		start: number;
		end: number;
		ticks?: Tick[];
		tall?: boolean;
	}
	let { coverage, start, end, ticks = [], tall = false }: Props = $props();

	const half = $derived(tall ? 20 : 12);
	const percent = (at: number) => `${(at * 100).toFixed(2)}%`;
	const marks = $derived(
		coverage.flatMap(({ source, at }) => {
			const x = place(at, start, end);
			return x === null ? [] : [{ source, x: percent(x) }];
		})
	);
	const earlier = $derived(coverage.length - marks.length);
</script>

<!-- Hidden from screen readers: the text beside it gives the same facts. -->
<div class={["track", { tall }]} aria-hidden="true">
	<svg height="100%">
		{#each ticks as tick (tick.at)}
			<line class="grid" x1={percent(tick.at)} x2={percent(tick.at)} y1="0" y2="100%" />
		{/each}
		{#if ticks.length}<line class="grid" x1="100%" x2="100%" y1="0" y2="100%" />{/if}
		<!-- Zero is the vertical middle in here. -->
		<svg y="50%">
			{#if marks.length}
				<line class="span" x1={earlier ? '0%' : marks[0].x} x2={marks[marks.length - 1].x} />
			{/if}
			{#each marks as mark, i (i)}
				<g>
					<title>{mark.source}</title>
					<line class="hit" x1={mark.x} x2={mark.x} y1={-half} y2={half} />
					<line class="mark" x1={mark.x} x2={mark.x} y1={-half} y2={half} />
				</g>
			{/each}
			{#if marks.length && !earlier}
				<circle class="first" cx={marks[0].x} r="5" />
			{/if}
		</svg>
	</svg>
</div>

<style>
	.track {
		position: relative;
		min-height: 2.75rem;
	}
	.tall {
		min-height: 4.5rem;
	}
	/* Out of the flow, or its default height would stretch the row. */
	.track > svg {
		position: absolute;
		inset: 0 6px;
		width: calc(100% - 12px);
	}
	svg {
		overflow: visible;
	}
	.grid {
		stroke: var(--border);
	}
	.span {
		stroke: var(--fg);
		stroke-width: 1;
	}
	.mark {
		stroke: var(--fg);
		stroke-width: 2;
	}
	.hit {
		stroke: transparent;
		stroke-width: 10;
	}
	.first {
		fill: var(--bg);
		stroke: var(--fg);
		stroke-width: 2;
	}
</style>

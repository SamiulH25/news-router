<script lang="ts">
	import { invalidateAll } from '$app/navigation';
	import { ago, ticksBack } from '#lib/time.ts';
	import Track from '#lib/Track.svelte';
	import type { Story } from '#lib/types.ts';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const start = $derived(data.now - data.hours * 3_600_000);
	const ticks = $derived(ticksBack(data.hours));

	let waiting = $state(false);
	let refreshing = $state(false);

	$effect(() => {
		const updates = new EventSource('/api/live');
		updates.addEventListener('stories', () => (waiting = true));
		return () => updates.close();
	});

	async function refresh() {
		refreshing = true;
		waiting = false;
		try {
			await invalidateAll();
		} finally {
			refreshing = false;
		}
	}

	const windowLabel = (hours: number) => (hours > 24 ? `${hours / 24} days` : `${hours} hours`);
	function windowLink(hours: number) {
		const params = new URLSearchParams({ hours: String(hours) });
		if (data.q) params.set('q', data.q);
		return `/?${params}`;
	}
	// The more outlets, the larger the headline.
	const size = (story: Story) =>
		story.source_count >= 8 ? 'large' : story.source_count >= 4 ? 'medium' : 'small';
</script>

<svelte:head>
	<title>{data.q ? `${data.q} · ` : ''}News Router</title>
	<meta name="description" content="News stories side by side from the outlets that covered them." />
</svelte:head>

<h1 class="visually-hidden">{data.q ? `Stories matching ${data.q}` : 'Most covered stories'}</h1>

<div class="controls">
	<form role="search" action="/">
		<label for="q">Search headlines</label>
		<div>
			<input id="q" name="q" type="search" value={data.q} maxlength="200" />
			<input type="hidden" name="hours" value={data.hours} />
			<button class="button">Search</button>
		</div>
	</form>
	<nav aria-label="Time span">
		{#each data.windows as hours (hours)}
			<a href={windowLink(hours)} aria-current={hours === data.hours ? 'page' : undefined}>
				{windowLabel(hours)}
			</a>
		{/each}
	</nav>
</div>

<div class="news" role="status">
	{#if waiting || refreshing}
		<button class="button" onclick={refresh} disabled={refreshing}>
			{refreshing ? 'Loading…' : 'New coverage. Show it'}
		</button>
	{/if}
</div>

{#if data.stories.length}
	<div class="axis meta" aria-hidden="true">
		<span>Outlets</span>
		<div>
			{#each ticks as tick (tick.at)}<span>{tick.label}</span>{/each}
			<span class="now">Now</span>
		</div>
	</div>
	<ol>
		{#each data.stories as story, i (story.id)}
			<li class={size(story)}>
				<p class="count">
					{story.source_count}<span class="visually-hidden">
						{story.source_count === 1 ? 'outlet' : 'outlets'}</span
					>
				</p>
				<div class="words">
					<h2><a href="/story/{story.id}">{story.title}</a></h2>
					{#if story.summary && (i === 0 || size(story) === 'large')}
						<p class="summary">{story.summary}</p>
					{/if}
					<p class="meta">
						{#if story.source_count > 1}
							{story.coverage[0].source} first, {ago(story.first_at, data.now)}. Latest {ago(
								story.last_at,
								data.now
							)}
						{:else}
							{story.lead_source}, {ago(story.last_at, data.now)}
						{/if}
					</p>
				</div>
				<Track coverage={story.coverage} {start} end={data.now} {ticks} />
			</li>
		{/each}
	</ol>
{:else}
	<div class="empty">
		{#if data.q}
			<h2>No headline matches “{data.q}”</h2>
			<p>Try fewer words, or a longer time span.</p>
			<p><a href="/?hours={data.hours}">Clear the search</a></p>
		{:else}
			<h2>No story has two outlets yet</h2>
			<p>Stories appear here once a second outlet reports them.</p>
		{/if}
	</div>
{/if}

<style>
	.controls {
		display: flex;
		flex-wrap: wrap;
		justify-content: space-between;
		align-items: end;
		gap: 1rem 2rem;
		padding-block: 0.5rem 1.5rem;
	}
	form {
		flex: 0 1 28rem;
	}
	form div {
		display: flex;
		gap: 0.5rem;
	}
	label {
		display: block;
		margin-bottom: 0.25rem;
		font: 500 var(--small) / 1.4 var(--display);
	}
	input[type='search'] {
		flex: 1;
		min-width: 0;
		height: 2.75rem;
		padding-inline: 0.75rem;
		border: 1px solid var(--control);
		border-radius: var(--radius);
		background: var(--surface);
	}
	input[type='search']:hover {
		border-color: var(--fg);
	}
	nav {
		display: flex;
		gap: 0.25rem;
	}
	nav a {
		padding: 0.6rem 0.75rem;
		font: 500 1rem/1.5 var(--display);
		color: var(--muted);
		text-decoration: none;
	}
	nav a:hover {
		color: var(--fg);
	}
	nav a[aria-current] {
		color: var(--fg);
		box-shadow: inset 0 -3px var(--fg);
	}
	.news {
		position: sticky;
		top: 0.75rem;
		z-index: 1;
		display: flex;
		justify-content: center;
		height: 0;
	}
	@media (min-width: 64rem) {
		/* In the gap between the search and the time spans. */
		.news {
			margin-block: -4.25rem 4.25rem;
		}
	}
	.news .button {
		flex: none;
		background: var(--fg);
		border-color: var(--fg);
		color: var(--bg);
	}

	li,
	.axis {
		display: grid;
		grid-template-columns: 3.5rem minmax(0, 1fr) minmax(0, 1fr);
		column-gap: 1.5rem;
	}
	.axis {
		padding-bottom: 0.5rem;
		border-bottom: 2px solid var(--fg);
	}
	.axis div {
		grid-column: 3;
		position: relative;
		display: grid;
		grid-template-columns: repeat(4, 1fr);
		padding-inline: 6px;
	}
	.now {
		position: absolute;
		right: 6px;
	}
	li {
		--pad: 1rem;
		padding-block: var(--pad);
		border-bottom: 1px solid var(--border);
	}
	li.large {
		--pad: 1.5rem;
	}
	/* Stretched over the row's padding, so the hour lines run unbroken down the page. */
	li > :global(.track) {
		margin-block: calc(-1 * var(--pad));
	}
	.count {
		align-self: start;
		font: 500 var(--h3) / 1.18 var(--display);
		font-variant-numeric: tabular-nums;
	}
	h2 {
		font-size: 1.125rem;
		font-weight: 600;
	}
	.medium :is(h2, .count) {
		font-size: var(--h2);
	}
	.large :is(h2, .count) {
		font-size: var(--lead);
		line-height: 1.12;
	}
	.medium h2,
	.large h2 {
		font-weight: 700;
	}
	h2 a {
		text-decoration-color: transparent;
	}
	.summary {
		max-width: 62ch;
		margin-top: 0.625rem;
		display: -webkit-box;
		-webkit-box-orient: vertical;
		-webkit-line-clamp: 3;
		line-clamp: 3;
		overflow: hidden;
	}
	.words .meta {
		margin-top: 0.375rem;
	}
	.empty {
		padding-block: 3rem;
	}
	.empty h2 {
		font-size: var(--h2);
		margin-bottom: 0.5rem;
	}
	.empty p + p {
		margin-top: 0.75rem;
	}

	@media (max-width: 52rem) {
		li,
		.axis {
			grid-template-columns: 2.25rem minmax(0, 1fr);
			column-gap: 0.75rem;
		}
		.axis > span {
			display: none;
		}
		.axis div,
		li > :global(.track) {
			grid-column: 1 / -1;
		}
		li > :global(.track) {
			margin-block: 0.75rem 0;
			min-height: 2rem;
		}
		.axis div > :nth-child(even) {
			visibility: hidden;
		}
		form {
			flex-basis: 100%;
		}
		nav {
			margin-left: -0.75rem;
		}
	}
</style>

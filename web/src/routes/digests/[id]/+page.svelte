<script lang="ts">
	import { ago } from '#lib/time.ts';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();
	const content = $derived(data.digest.content);
</script>

<svelte:head><title>Digest · News Router</title></svelte:head>

<div class="digest">
	<h1>Your digest</h1>
	<p class="meta">Written {ago(data.digest.created_at, data.now)}, covering the 24 hours before</p>
	{#each content.sections as section, i (i)}
		<h2>{section.title}</h2>
		<ul class="ruled">
			{#each section.stories as story (story.id)}
				<li>
					<a href="/story/{story.id}">{story.title}</a>
					<span class="meta"
						>{story.source_count} {story.source_count === 1 ? 'outlet' : 'outlets'}</span
					>
				</li>
			{/each}
		</ul>
	{/each}
	{#if content.articles.length}
		<h2>From your feeds</h2>
		<ul class="ruled">
			{#each content.articles as article, i (i)}
				<li>
					<a href={article.url} target="_blank" rel="noopener noreferrer"
						>{article.title}<span class="visually-hidden"> (opens in a new tab)</span></a
					>
					<span class="meta">{article.source}</span>
				</li>
			{/each}
		</ul>
	{/if}
</div>

<style>
	.digest {
		max-width: 46rem;
		padding-top: 1rem;
	}
	h1 {
		font-size: var(--h1);
		margin-bottom: 0.5rem;
	}
	h2 {
		font-size: var(--h2);
		margin: 2.5rem 0 0.625rem;
	}
	li {
		display: flex;
		justify-content: space-between;
		align-items: baseline;
		gap: 1.5rem;
		font: 500 1.125rem/1.35 var(--display);
	}
	li a {
		text-decoration-color: transparent;
	}
	li .meta {
		flex: none;
		max-width: 9rem;
		text-align: right;
	}
</style>

<script lang="ts">
	import { after, ago } from '#lib/time.ts';
	import Track from '#lib/Track.svelte';
	import type { StoryArticle } from '#lib/types.ts';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();
	const story = $derived(data.story);
	const first = $derived(Date.parse(story.first_at));
	const last = $derived(Date.parse(story.last_at));
	const compared = $derived(story.source_count > 2);

	const countries = new Intl.DisplayNames('en', { type: 'region' });
	const country = (code: string | null) =>
		!code ? null : code === 'WW' ? 'International' : countries.of(code);

	/** Earlier headlines, without ones that differ only in spacing. */
	function earlier(article: StoryArticle) {
		const seen = new Set([plain(article.title)]);
		return article.revisions.filter(({ title }) => {
			const isNew = !seen.has(plain(title));
			seen.add(plain(title));
			return isNew;
		});
	}
	const plain = (title: string) => title.replace(/\s+/g, ' ').trim();
</script>

<svelte:head>
	<title>{story.title} · News Router</title>
</svelte:head>

<p class="back"><a href="/">All stories</a></p>

<article>
	<div class={['top', { pictured: story.image_url?.startsWith('https:') }]}>
		<div>
			<h1>{story.title}</h1>
			{#if story.summary}<p class="summary">{story.summary}</p>{/if}
			<p class="meta">Headline and summary from {story.lead_source}</p>
		</div>
		{#if story.image_url?.startsWith('https:')}
			<img src={story.image_url} alt="" referrerpolicy="no-referrer" />
		{/if}
	</div>

	{#if story.article_count > 1}
		<section aria-labelledby="spread">
			<h2 id="spread">
				{story.article_count} articles from {story.source_count}
				{story.source_count === 1 ? 'outlet' : 'outlets'}
			</h2>
			<Track coverage={story.coverage} start={first} end={last} tall />
			<p class="ends meta">
				<span>{story.coverage[0].source}, {ago(story.first_at, data.now)}</span>
				<span
					>{story.coverage[story.coverage.length - 1].source}, {ago(story.last_at, data.now)}</span
				>
			</p>
		</section>
	{/if}

	<section aria-labelledby="headlines">
		<h2 id="headlines">How each outlet put it</h2>
		{#if compared}
			<p class="key"><mark>Marked words</mark> appear in no other outlet’s headline or summary.</p>
		{/if}
		<ol>
			{#each story.articles as article (article.id)}
				<li>
					<time class="meta" datetime={article.published_at}>
						{after(article.published_at, story.first_at)}
					</time>
					<p class="outlet">
						{article.source_title}
						{#if country(article.country)}<span class="meta">{country(article.country)}</span>{/if}
					</p>
					<div>
						<h3>
							<a href={article.url} target="_blank" rel="noopener noreferrer"
								>{#each article.headline as piece, i (i)}{#if piece.unique}<mark>{piece.text}</mark
										>{:else}{piece.text}{/if}{/each}<span class="visually-hidden">
									(opens in a new tab)</span
								></a
							>
						</h3>
						{#each earlier(article) as old (old.seen_at)}
							<p class="was"><span class="meta">Headline changed from</span> <s>{old.title}</s></p>
						{/each}
					</div>
				</li>
			{/each}
		</ol>
	</section>
</article>

<style>
	.back {
		padding-block: 0.5rem 1.25rem;
		font: 500 1rem/1.75 var(--display);
	}
	.top {
		display: grid;
		gap: 1.5rem 3rem;
		align-items: start;
	}
	h1 {
		font-size: var(--h1);
		line-height: 1.1;
		max-width: 24ch;
	}
	.summary {
		max-width: 62ch;
		margin-block: 1rem 0.75rem;
		font-size: 1.125rem;
	}
	img {
		width: 100%;
		max-height: 22rem;
		object-fit: cover;
		background: var(--border);
	}
	section {
		margin-top: 3.5rem;
	}
	h2 {
		font-size: var(--h2);
	}
	.ends {
		display: flex;
		justify-content: space-between;
		gap: 2rem;
	}
	.ends span:last-child {
		text-align: right;
	}
	.key {
		margin-top: 0.5rem;
	}
	ol {
		margin-top: 1.25rem;
		border-top: 2px solid var(--fg);
	}
	li {
		display: grid;
		grid-template-columns: 7rem 12rem minmax(0, 1fr);
		column-gap: 1.5rem;
		align-items: baseline;
		padding-block: 1rem;
		border-bottom: 1px solid var(--border);
	}
	time {
		font-variant-numeric: tabular-nums;
	}
	.outlet {
		font: 600 1rem/1.35 var(--display);
	}
	.outlet .meta {
		display: block;
	}
	h3 {
		font-size: var(--h3);
		font-weight: 500;
		line-height: 1.35;
		max-width: 46ch;
		text-wrap: pretty;
	}
	h3 a {
		text-decoration-color: transparent;
	}
	.was {
		margin-top: 0.5rem;
		max-width: 62ch;
	}
	.was s {
		text-decoration-color: var(--muted);
	}
	@media (min-width: 60rem) {
		.pictured {
			grid-template-columns: minmax(0, 7fr) minmax(0, 5fr);
		}
	}
	@media (max-width: 52rem) {
		li {
			grid-template-columns: minmax(0, 1fr) auto;
			row-gap: 0.375rem;
		}
		time {
			order: 2;
		}
		.outlet .meta {
			display: inline;
			margin-left: 0.25rem;
		}
		li > div {
			order: 3;
			grid-column: 1 / -1;
		}
	}
</style>

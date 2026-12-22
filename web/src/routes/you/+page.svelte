<script lang="ts">
	import { ago } from '#lib/time.ts';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();
	const { topics, articles, digests } = $derived(data.page);
</script>

<svelte:head><title>Your page · News Router</title></svelte:head>

<h1>Your page</h1>

{#if !topics.length && !articles.length}
	<div class="start">
		<p>Topics are searches that stay here. Feeds are any site you want to follow.</p>
		<p><a class="button main" href="/settings">Add topics and feeds</a></p>
	</div>
{/if}

<div class="columns">
	{#if topics.length}
		<div>
			{#each topics as topic (topic.id)}
				<section aria-labelledby="topic-{topic.id}">
					<h2 id="topic-{topic.id}">
						<a href="/?hours=72&q={encodeURIComponent(topic.query)}">{topic.name}</a>
					</h2>
					{#if topic.stories.length}
						<ul class="ruled">
							{#each topic.stories as story (story.id)}
								<li>
									<h3><a href="/story/{story.id}">{story.title}</a></h3>
									<p class="meta">
										{story.source_count > 1 ? `${story.source_count} outlets` : story.lead_source},
										{ago(story.last_at, data.now)}
									</p>
								</li>
							{/each}
						</ul>
					{:else}
						<p class="none">Nothing in the last 3 days for “{topic.query}”.</p>
					{/if}
				</section>
			{/each}
		</div>
	{/if}

	<div>
		{#if articles.length}
			<section aria-labelledby="feeds">
				<h2 id="feeds">From your feeds</h2>
				<ul class="ruled">
					{#each articles as article (article.id)}
						<li>
							<h3>
								<a href={article.url} target="_blank" rel="noopener noreferrer"
									>{article.title}<span class="visually-hidden"> (opens in a new tab)</span></a
								>
							</h3>
							<p class="meta">
								{article.source}, {ago(article.published_at, data.now)}{#if (article.source_count ?? 0) > 1}.
									<a href="/story/{article.story_id}">In {article.source_count} outlets</a>{/if}
							</p>
						</li>
					{/each}
				</ul>
			</section>
		{/if}
		{#if digests.length}
			<section aria-labelledby="digests">
				<h2 id="digests">Digests</h2>
				<ul class="ruled">
					{#each digests as digest (digest.id)}
						<li><a href="/digests/{digest.id}">{ago(digest.created_at, data.now)}</a></li>
					{/each}
				</ul>
			</section>
		{/if}
	</div>
</div>

<style>
	h1 {
		font-size: var(--h1);
		padding-top: 1rem;
	}
	.start {
		display: grid;
		gap: 1.25rem;
		margin-top: 1rem;
	}
	.columns {
		display: grid;
		gap: 0 4rem;
	}
	section {
		margin-top: 2.5rem;
	}
	h2 {
		font-size: var(--h2);
		margin-bottom: 0.625rem;
	}
	h2 a,
	h3 a {
		text-decoration-color: transparent;
	}
	h3 {
		font-size: 1.125rem;
		font-weight: 500;
		line-height: 1.3;
	}
	li .meta {
		margin-top: 0.25rem;
	}
	.none {
		padding-top: 0.75rem;
		border-top: 2px solid var(--fg);
		color: var(--muted);
	}
	@media (min-width: 60rem) {
		.columns {
			grid-template-columns: repeat(auto-fit, minmax(24rem, 1fr));
		}
	}
</style>

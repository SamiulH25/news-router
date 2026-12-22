<script lang="ts">
	import '@fontsource-variable/schibsted-grotesk/wght.css';
	import '@fontsource-variable/source-serif-4/wght.css';
	import '../app.css';
	import favicon from '#lib/assets/favicon.svg';
	import { navigating, page } from '$app/state';
	import type { LayoutProps } from './$types';

	let { data, children }: LayoutProps = $props();
</script>

<svelte:head>
	<link rel="icon" href={favicon} />
</svelte:head>

<a class="skip" href="#main">Skip to content</a>
<header>
	<a class="name" href="/">News Router</a>
	<p class="meta">The same story, from every outlet that ran it</p>
	<nav aria-label="Account">
		{#if data.user}
			<a href="/you" aria-current={page.route.id === '/you' ? 'page' : undefined}>Your page</a>
			<a href="/settings" aria-current={page.route.id === '/settings' ? 'page' : undefined}
				>Settings</a
			>
			<form method="POST" action="/logout"><button>Log out</button></form>
		{:else}
			<a href="/login">Log in</a>
		{/if}
	</nav>
</header>
<main id="main" tabindex="-1" aria-busy={navigating.to !== null}>
	{@render children()}
</main>
<footer class="meta">
	Headlines and summaries belong to their outlets and link to the original articles. Stories are
	grouped by software, which sometimes gets it wrong.
</footer>

<style>
	header,
	main,
	footer {
		max-width: 84rem;
		margin-inline: auto;
		padding-inline: var(--gutter);
	}
	header {
		display: flex;
		flex-wrap: wrap;
		align-items: baseline;
		gap: 0.125rem 1rem;
		padding-block: 1.25rem 1rem;
	}
	.name {
		font: 800 1.25rem/1.4 var(--display);
		letter-spacing: -0.02em;
		text-decoration: none;
	}
	nav {
		display: flex;
		align-items: baseline;
		gap: 1.25rem;
		margin-left: auto;
		font: 500 1rem/1.5 var(--display);
	}
	nav :is(a, button) {
		padding: 0.25rem 0;
		text-decoration: none;
	}
	nav a[aria-current] {
		box-shadow: inset 0 -2px var(--fg);
	}
	nav button {
		border: 0;
		background: none;
		cursor: pointer;
	}
	nav :is(a, button):hover {
		text-decoration: underline;
	}
	@media (max-width: 40rem) {
		header > .meta {
			flex-basis: 100%;
		}
		nav {
			margin: 0.5rem 0 0;
		}
	}
	main {
		min-height: 70vh;
		transition: opacity var(--quick);
	}
	main:focus {
		outline: none;
	}
	main[aria-busy='true'] {
		opacity: 0.6;
		transition-delay: 150ms;
	}
	footer {
		margin-top: 5rem;
		padding-block: 1.5rem 3rem;
	}
	.skip {
		position: absolute;
		left: 1rem;
		top: -4rem;
		z-index: 2;
		padding: 0.75rem 1rem;
		background: var(--surface);
		font-family: var(--display);
	}
	.skip:focus {
		top: 0.5rem;
	}
</style>

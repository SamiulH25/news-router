<script lang="ts">
	import '@fontsource-variable/schibsted-grotesk/wght.css';
	import '@fontsource-variable/source-serif-4/wght.css';
	import '../app.css';
	import favicon from '#lib/assets/favicon.svg';
	import { navigating } from '$app/state';
	import type { LayoutProps } from './$types';

	let { children }: LayoutProps = $props();
</script>

<svelte:head>
	<link rel="icon" href={favicon} />
</svelte:head>

<a class="skip" href="#main">Skip to content</a>
<header>
	<a class="name" href="/">News Router</a>
	<p class="meta">The same story, from every outlet that ran it</p>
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

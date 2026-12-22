<script lang="ts">
	import { page } from '$app/state';
</script>

<svelte:head><title>{page.error?.message} · News Router</title></svelte:head>

{#if page.status === 404}
	<h1>There is nothing at this address</h1>
	<p>The story may have been removed. <a href="/">See all stories</a></p>
{:else}
	<h1>The news can’t be loaded right now</h1>
	<p>{page.error?.message}. <a href={page.url.href} data-sveltekit-reload>Try again</a></p>
{/if}

<style>
	h1 {
		padding-top: 3rem;
		font-size: var(--h1);
		max-width: 20ch;
	}
	p {
		margin-top: 1rem;
	}
</style>

<!-- The form shared by the log in and sign up pages. -->
<script lang="ts">
	import { enhanced } from './enhanced.ts';
	import type { Snippet } from 'svelte';

	interface Props {
		title: string;
		action: string;
		isNew?: boolean;
		form: { name: string; message: string } | null;
		children: Snippet;
	}
	let { title, action, isNew = false, form, children }: Props = $props();
	let sending = $state(false);
</script>

<svelte:head><title>{title} · News Router</title></svelte:head>

<div class="narrow">
	<h1>{title}</h1>
	<form
		method="POST"
		{@attach enhanced(() => {
			sending = true;
			return async ({ update }) => {
				await update({ reset: false });
				sending = false;
			};
		})}
	>
		{#if form?.message}<p class="notice" role="alert">{form.message}</p>{/if}
		<div class="field">
			<label for="name">Name</label>
			<input
				id="name"
				name="name"
				value={form?.name ?? ''}
				required
				maxlength="100"
				autocomplete="username"
				autocapitalize="none"
				spellcheck="false"
				aria-describedby={isNew ? 'name-help' : undefined}
			/>
			{#if isNew}<p id="name-help" class="meta">3 to 30 letters, digits, - or _</p>{/if}
		</div>
		<div class="field">
			<label for="password">Password</label>
			<input
				id="password"
				name="password"
				type="password"
				required
				minlength={isNew ? 10 : undefined}
				maxlength="200"
				autocomplete={isNew ? 'new-password' : 'current-password'}
				aria-describedby={isNew ? 'password-help' : undefined}
			/>
			{#if isNew}
				<p id="password-help" class="meta">
					At least 10 characters. No email is asked for, so a lost password can only be reset by
					whoever runs this site.
				</p>
			{/if}
		</div>
		<button class="button main" disabled={sending}>{action}</button>
	</form>
	<p class="other">{@render children()}</p>
</div>

<style>
	.narrow {
		max-width: 26rem;
		padding-top: 2rem;
	}
	h1 {
		font-size: var(--h1);
		margin-bottom: 1.5rem;
	}
	form {
		display: grid;
		gap: 1.25rem;
		justify-items: start;
	}
	.field,
	.notice {
		width: 100%;
	}
	.other {
		margin-top: 2rem;
	}
</style>

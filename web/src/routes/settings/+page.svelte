<script lang="ts">
	import { enhanced } from '#lib/enhanced.ts';
	import type { SubmitFunction } from '$app/forms';
	import { onMount } from 'svelte';
	import type { PageProps } from './$types';

	let { data, form }: PageProps = $props();
	const account = $derived(data.account);

	let busy = $state(false);
	const submit =
		(reset: boolean): SubmitFunction =>
		() => {
			busy = true;
			return async ({ update }) => {
				await update({ reset });
				busy = false;
			};
		};
	const send = submit(true);
	// Clearing this one would show the choices the page was loaded with, not the saved ones.
	const save = submit(false);

	const hours = Array.from({ length: 24 }, (_, hour) => hour);
	// Until a digest is set up, suggest the zone this browser is in.
	let here = $state('');
	onMount(() => (here = Intl.DateTimeFormat().resolvedOptions().timeZone));
	const timezone = $derived(account.digest_hour === null && here ? here : account.timezone);
	const zones = $derived([...new Set([timezone, 'UTC', ...data.timezones])]);
</script>

<svelte:head><title>Settings · News Router</title></svelte:head>

{#snippet result(part: string)}
	<div role="status">
		{#if form?.part === part && form.message}
			<p class="notice">{form.message}</p>
		{/if}
	</div>
{/snippet}

<h1>Settings</h1>

<section aria-labelledby="topics">
	<div>
		<h2 id="topics">Topics</h2>
		<p>
			A topic is a search over headlines. Use <b>or</b> between words, quotes for a phrase and
			<b>-</b> to leave a word out.
		</p>
	</div>
	<div>
		{@render result('topics')}
		{#if account.topics.length}
			<ul class="ruled">
				{#each account.topics as topic (topic.id)}
					<li>
						<div>
							<b>{topic.name}</b>
							{#if topic.query !== topic.name}<span class="meta">{topic.query}</span>{/if}
						</div>
						<form method="POST" action="?/removeTopic" {@attach enhanced(send)}>
							<input type="hidden" name="id" value={topic.id} />
							<button class="button" disabled={busy} aria-label="Remove {topic.name}">Remove</button>
						</form>
					</li>
				{/each}
			</ul>
		{/if}
		<form class="row" method="POST" action="?/addTopic" {@attach enhanced(send)}>
			<div class="field">
				<label for="topic-name">Name</label>
				<input id="topic-name" name="name" maxlength="60" required />
			</div>
			<div class="field">
				<label for="topic-query">Headlines with</label>
				<input id="topic-query" name="query" maxlength="200" required />
			</div>
			<button class="button main" disabled={busy}>Add topic</button>
		</form>
	</div>
</section>

<section aria-labelledby="feeds">
	<div>
		<h2 id="feeds">Feeds</h2>
		<p>Feeds you add by address are only shown to you, and are not part of the public stories.</p>
	</div>
	<div>
		{@render result('feeds')}
		{#if account.feeds.length}
			<ul class="ruled">
				{#each account.feeds as feed (feed.id)}
					<li>
						<div>
							<b>{feed.title}</b>
							{#if !feed.shared}<span class="meta address">{feed.url}</span>{/if}
							{#if feed.last_error}<span class="meta">Last check failed: {feed.last_error}</span>{/if}
						</div>
						<form method="POST" action="?/removeFeed" {@attach enhanced(send)}>
							<input type="hidden" name="id" value={feed.id} />
							<button class="button" disabled={busy} aria-label="Remove {feed.title}">Remove</button>
						</form>
					</li>
				{/each}
			</ul>
		{/if}
		<form class="row" method="POST" action="?/addFeed" {@attach enhanced(send)}>
			<div class="field">
				<label for="feed-url">Address of a site or feed</label>
				<input id="feed-url" name="url" maxlength="2000" required inputmode="url" autocapitalize="none" spellcheck="false" />
			</div>
			<button class="button main" disabled={busy}>Add feed</button>
		</form>
		{#if data.outlets.length}
			<form class="row" method="POST" action="?/followOutlet" {@attach enhanced(send)}>
				<div class="field">
					<label for="outlet">Or one of our outlets</label>
					<select id="outlet" name="outlet">
						{#each data.outlets as outlet (outlet.id)}
							<option value={outlet.id}>{outlet.title}</option>
						{/each}
					</select>
				</div>
				<button class="button" disabled={busy}>Follow</button>
			</form>
		{/if}
		<form class="row" method="POST" action="?/importOpml" enctype="multipart/form-data" {@attach enhanced(send)}>
			<div class="field">
				<label for="opml">Import from another reader (OPML file)</label>
				<input id="opml" name="file" type="file" accept=".opml,.xml,text/xml,text/x-opml" required />
			</div>
			<button class="button" disabled={busy}>Import</button>
		</form>
		{#if account.feeds.length}
			<p class="after"><a href="/settings/opml" download data-sveltekit-reload>Export your feeds</a></p>
		{/if}
	</div>
</section>

<section aria-labelledby="digest">
	<div>
		<h2 id="digest">Daily digest</h2>
		<p>
			The day’s stories in your topics, ready on your page each day. To get it on your phone too,
			pick a hard-to-guess name in the <a href="https://ntfy.sh" rel="noreferrer">ntfy</a> app and enter
			it here. Anyone who knows the name can read what is sent.
		</p>
	</div>
	<div>
		{@render result('digest')}
		<form class="row" method="POST" action="?/digest" {@attach enhanced(save)}>
			<div class="field short">
				<label for="hour">Time</label>
				<select id="hour" name="hour" value={account.digest_hour ?? ''}>
					<option value="">Off</option>
					{#each hours as hour (hour)}
						<option value={hour}>{String(hour).padStart(2, '0')}:00</option>
					{/each}
				</select>
			</div>
			<div class="field">
				<label for="timezone">Time zone</label>
				<select id="timezone" name="timezone" value={timezone}>
					{#each zones as zone (zone)}<option value={zone}>{zone.replaceAll('_', ' ')}</option>{/each}
				</select>
			</div>
			<div class="field">
				<label for="ntfy">ntfy topic (optional)</label>
				<input
					id="ntfy"
					name="ntfy"
					value={account.ntfy_topic ?? ''}
					pattern="[A-Za-z0-9_\-]{'{8,64}'}"
					title="8 to 64 letters, digits, - or _"
					autocapitalize="none"
					autocomplete="off"
					spellcheck="false"
				/>
			</div>
			<button class="button main" disabled={busy}>Save</button>
		</form>
	</div>
</section>

<section aria-labelledby="account">
	<div>
		<h2 id="account">Account</h2>
		<p>You are logged in as <b>{account.name}</b>.</p>
	</div>
	<div>
		{@render result('password')}
		<form class="row" method="POST" action="?/password" {@attach enhanced(send)}>
			<input type="hidden" name="username" value={account.name} autocomplete="username" />
			<div class="field">
				<label for="current">Current password</label>
				<input id="current" name="current" type="password" required autocomplete="current-password" />
			</div>
			<div class="field">
				<label for="new">New password</label>
				<input id="new" name="new" type="password" required minlength="10" maxlength="200" autocomplete="new-password" />
			</div>
			<button class="button" disabled={busy}>Change password</button>
		</form>
		<details open={form?.part === 'delete'}>
			<summary>Delete this account</summary>
			{@render result('delete')}
			<form class="row" method="POST" action="?/delete" {@attach enhanced(send)}>
				<div class="field">
					<label for="confirm">Your password, to delete everything for good</label>
					<input id="confirm" name="password" type="password" required autocomplete="current-password" />
				</div>
				<button class="button" disabled={busy}>Delete account</button>
			</form>
		</details>
	</div>
</section>

<style>
	h1 {
		font-size: var(--h1);
		padding-block: 1rem 1.5rem;
	}
	section {
		display: grid;
		gap: 1rem 3rem;
		padding-block: 2rem 2.5rem;
		border-top: 2px solid var(--fg);
	}
	section > div:last-child {
		min-width: 0;
	}
	h2 {
		font-size: var(--h2);
		margin-bottom: 0.5rem;
	}
	.ruled {
		border-top: 0;
		margin-bottom: 1.5rem;
	}
	.ruled > li {
		display: flex;
		justify-content: space-between;
		align-items: center;
		gap: 1rem;
	}
	.ruled > li:first-child {
		padding-top: 0;
	}
	li > div {
		min-width: 0;
		font-family: var(--display);
	}
	li .meta {
		display: block;
		overflow-wrap: anywhere;
	}
	b {
		font-weight: 600;
	}
	.row {
		display: flex;
		flex-wrap: wrap;
		align-items: end;
		gap: 0.75rem;
	}
	.row + .row {
		margin-top: 1.25rem;
	}
	.row .field {
		flex: 1 1 12rem;
		min-width: 0;
	}
	.row .short {
		flex: 0 0 7rem;
	}
	.after,
	details {
		margin-top: 1.5rem;
	}
	summary {
		padding-block: 0.5rem;
		font: 500 1rem/1.5 var(--display);
		cursor: pointer;
	}
	details form {
		margin-top: 0.5rem;
	}
	@media (min-width: 60rem) {
		section {
			grid-template-columns: minmax(0, 1fr) minmax(0, 2fr);
		}
	}
</style>

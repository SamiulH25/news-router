<script lang="ts">
	import AccountForm from '#lib/AccountForm.svelte';
	import type { PageProps } from './$types';
	let { form }: PageProps = $props();
</script>

<AccountForm title="Create an account" action="Create account" isNew {form}>
	Already have one? <a href="/login">Log in</a>
</AccountForm>

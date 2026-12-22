<script lang="ts">
	import AccountForm from '#lib/AccountForm.svelte';
	import type { PageProps } from './$types';
	let { form }: PageProps = $props();
</script>

<AccountForm title="Log in" action="Log in" {form}>
	New here? <a href="/signup">Create an account</a>
</AccountForm>

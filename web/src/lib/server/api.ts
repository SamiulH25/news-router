import { error } from '@sveltejs/kit';
import { NEWSROUTER_API_URL } from '$app/env/private';

export async function api<T>(path: string, params: Record<string, string | number> = {}): Promise<T> {
	const url = new URL(path, NEWSROUTER_API_URL);
	for (const [name, value] of Object.entries(params)) url.searchParams.set(name, String(value));
	let response: Response;
	try {
		response = await fetch(url, { signal: AbortSignal.timeout(10_000) });
	} catch (cause) {
		console.error(`News Router API unreachable: ${url.pathname}`, cause);
		error(503, 'The news service is not answering');
	}
	if (response.status === 404) error(404, 'Not found');
	if (!response.ok) {
		console.error(`News Router API answered ${response.status}: ${url.pathname}`);
		error(502, 'The news service had a problem');
	}
	return response.json();
}

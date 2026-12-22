import { error, redirect, type RequestEvent } from '@sveltejs/kit';
import { NEWSROUTER_API_URL } from '$app/env/private';

type Method = 'GET' | 'POST' | 'PUT' | 'DELETE';

/** One request to the API on behalf of whoever is asking. */
export async function call(
	event: RequestEvent,
	method: Method,
	path: string,
	body?: object | ArrayBuffer
): Promise<Response> {
	const headers: Record<string, string> = { 'x-client-address': event.getClientAddress() };
	if (event.locals.token) headers.authorization = `Bearer ${event.locals.token}`;
	if (body && !(body instanceof ArrayBuffer)) headers['content-type'] = 'application/json';
	try {
		return await fetch(new URL(path, NEWSROUTER_API_URL), {
			method,
			headers,
			body: body instanceof ArrayBuffer ? body : body && JSON.stringify(body),
			// Adding a feed waits for the other site.
			signal: AbortSignal.timeout(method === 'GET' ? 10_000 : 45_000)
		});
	} catch (cause) {
		console.error(`News Router API unreachable: ${method} ${path}`, cause);
		error(503, 'The news service is not answering');
	}
}

/** Fetch what a page needs, or show the error page. */
export async function get<T>(
	event: RequestEvent,
	path: string,
	params: Record<string, string | number> = {}
): Promise<T> {
	const query = new URLSearchParams(Object.entries(params).map(([k, v]) => [k, String(v)]));
	const response = await call(event, 'GET', query.size ? `${path}?${query}` : path);
	if (response.status === 404) error(404, 'Not found');
	if (!response.ok) {
		console.error(`News Router API answered ${response.status}: ${path}`);
		error(502, 'The news service had a problem');
	}
	return response.json();
}

/** What went wrong, in words for the person who sent the form; null if nothing did. */
export async function problem(response: Response): Promise<string | null> {
	if (response.ok) return null;
	if (response.status >= 500) return 'Something went wrong. Try again in a moment.';
	const { detail } = await response.json().catch(() => ({ detail: null }));
	if (typeof detail === 'string') return `${detail}.`;
	const message: string | undefined = detail?.[0]?.msg;
	return message ? `${message.replace(/^Value error, /, '')}.` : 'That was not accepted.';
}

export function requireUser(event: RequestEvent): { name: string } {
	if (event.locals.user) return event.locals.user;
	// The cookie was not refused, so the API could not be asked.
	if (event.locals.token) error(503, 'The news service is not answering');
	redirect(303, '/login');
}

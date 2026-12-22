import { NEWSROUTER_API_URL } from '$app/env/private';
import type { RequestHandler } from './$types';

/** Passes the API's live updates on, so browsers only ever talk to this server. */
export const GET: RequestHandler = async ({ request }) => {
	try {
		const upstream = await fetch(`${NEWSROUTER_API_URL}/api/live`, { signal: request.signal });
		return new Response(upstream.body, {
			status: upstream.status,
			headers: {
				'content-type': upstream.headers.get('content-type') ?? 'text/plain',
				'cache-control': 'no-cache',
				'x-accel-buffering': 'no'
			}
		});
	} catch {
		return new Response('Live updates are unavailable', { status: 503 });
	}
};

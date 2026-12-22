import type { Handle } from '@sveltejs/kit/hooks';
import { call } from '#lib/server/api.ts';
import { COOKIE, forget } from '#lib/server/session.ts';

export const handle: Handle = async ({ event, resolve }) => {
	event.locals.user = null;
	event.locals.token = event.cookies.get(COOKIE);
	// The live stream is the same for everyone.
	if (event.locals.token && event.route.id !== '/api/live') {
		try {
			const response = await call(event, 'GET', '/api/me');
			if (response.ok) event.locals.user = await response.json();
			else if (response.status === 401) forget(event);
		} catch {
			// The page itself will report that the API is down.
		}
	}
	const response = await resolve(event);
	response.headers.set('x-content-type-options', 'nosniff');
	response.headers.set('referrer-policy', 'strict-origin-when-cross-origin');
	if (event.locals.token) response.headers.set('cache-control', 'private, no-store');
	return response;
};

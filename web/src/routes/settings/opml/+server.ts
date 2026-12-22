import { error } from '@sveltejs/kit';
import { call, requireUser } from '#lib/server/api.ts';
import type { RequestHandler } from './$types';

export const GET: RequestHandler = async (event) => {
	requireUser(event);
	const response = await call(event, 'GET', '/api/me/opml');
	if (!response.ok) error(502, 'The news service had a problem');
	return new Response(response.body, {
		headers: {
			'content-type': 'text/x-opml',
			'content-disposition': 'attachment; filename="news-router.opml"'
		}
	});
};

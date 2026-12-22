import { redirect } from '@sveltejs/kit';
import { call } from '#lib/server/api.ts';
import { forget } from '#lib/server/session.ts';
import type { Actions, PageServerLoad } from './$types';

export const load: PageServerLoad = () => redirect(303, '/');

export const actions: Actions = {
	default: async (event) => {
		if (event.locals.token) await call(event, 'POST', '/api/logout');
		forget(event);
		redirect(303, '/');
	}
};

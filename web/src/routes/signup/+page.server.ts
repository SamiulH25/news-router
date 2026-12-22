import { redirect } from '@sveltejs/kit';
import { enter } from '#lib/server/session.ts';
import type { Actions, PageServerLoad } from './$types';

export const load: PageServerLoad = ({ locals }) => {
	if (locals.user) redirect(303, '/you');
};

export const actions: Actions = { default: (event) => enter(event, '/api/signup') };

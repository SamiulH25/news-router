import { error } from '@sveltejs/kit';
import { get, requireUser } from '#lib/server/api.ts';
import type { Digest } from '#lib/types.ts';
import type { PageServerLoad } from './$types';

export const load: PageServerLoad = async (event) => {
	requireUser(event);
	if (!/^\d{1,9}$/.test(event.params.id)) error(404, 'Not found');
	return {
		now: Date.now(),
		digest: await get<Digest>(event, `/api/me/digests/${event.params.id}`)
	};
};

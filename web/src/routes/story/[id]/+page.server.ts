import { error } from '@sveltejs/kit';
import { get } from '#lib/server/api.ts';
import type { StoryDetail } from '#lib/types.ts';
import type { PageServerLoad } from './$types';

export const load: PageServerLoad = async (event) => {
	const { id } = event.params;
	if (!/^\d{1,9}$/.test(id)) error(404, 'Not found');
	return { now: Date.now(), story: await get<StoryDetail>(event, `/api/stories/${id}`) };
};

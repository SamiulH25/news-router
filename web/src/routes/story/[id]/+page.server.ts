import { error } from '@sveltejs/kit';
import { api } from '#lib/server/api.ts';
import type { StoryDetail } from '#lib/types.ts';
import type { PageServerLoad } from './$types';

export const load: PageServerLoad = async ({ params }) => {
	if (!/^\d{1,9}$/.test(params.id)) error(404, 'Not found');
	return { now: Date.now(), story: await api<StoryDetail>(`/api/stories/${params.id}`) };
};

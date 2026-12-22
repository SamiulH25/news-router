import { get } from '#lib/server/api.ts';
import type { Story } from '#lib/types.ts';
import type { PageServerLoad } from './$types';

const WINDOWS = [6, 24, 72];

export const load: PageServerLoad = async (event) => {
	const { url } = event;
	const asked = Number(url.searchParams.get('hours'));
	const hours = WINDOWS.includes(asked) ? asked : 24;
	const q = (url.searchParams.get('q') ?? '').trim().slice(0, 200);
	return {
		q,
		hours,
		windows: WINDOWS,
		now: Date.now(),
		// A search also looks at stories only one outlet has.
		stories: await get<Story[]>(event, '/api/stories', {
			q,
			hours,
			min_sources: q ? 1 : 2,
			limit: 50
		})
	};
};

import { get, requireUser } from '#lib/server/api.ts';
import type { YourPage } from '#lib/types.ts';
import type { PageServerLoad } from './$types';

export const load: PageServerLoad = async (event) => {
	requireUser(event);
	return { now: Date.now(), page: await get<YourPage>(event, '/api/me/page') };
};

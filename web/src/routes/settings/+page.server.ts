import { fail, redirect, type RequestEvent } from '@sveltejs/kit';
import { call, get, problem, requireUser } from '#lib/server/api.ts';
import { forget } from '#lib/server/session.ts';
import type { Account } from '#lib/types.ts';
import type { Actions, PageServerLoad } from './$types';

export const load: PageServerLoad = async (event) => {
	requireUser(event);
	const [account, outlets] = await Promise.all([
		get<Account>(event, '/api/me/account'),
		get<{ id: number; title: string }[]>(event, '/api/sources')
	]);
	const followed = new Set(account.feeds.map((feed) => feed.id));
	return {
		account,
		outlets: outlets.filter(({ id }) => !followed.has(id)).map(({ id, title }) => ({ id, title })),
		timezones: Intl.supportedValuesOf('timeZone')
	};
};

type Part = 'topics' | 'feeds' | 'digest' | 'password' | 'delete';

/** Sends one change, and says beside the right form how it went. */
async function change(
	event: RequestEvent,
	part: Part,
	done: string,
	...request: [method: 'POST' | 'PUT' | 'DELETE', path: string, body?: object]
) {
	requireUser(event);
	const response = await call(event, ...request);
	const message = await problem(response);
	return message ? fail(response.status, { part, message, ok: false }) : { part, message: done, ok: true };
}

const read = async (event: RequestEvent) => {
	const form = await event.request.formData();
	return (name: string) => String(form.get(name) ?? '').trim();
};
const id = (value: string) => (/^\d{1,18}$/.test(value) ? value : '0');

export const actions: Actions = {
	addTopic: async (event) => {
		const field = await read(event);
		const query = field('query');
		const body = { name: (field('name') || query).slice(0, 60), query };
		return change(event, 'topics', `Added ${body.name}.`, 'POST', '/api/me/topics', body);
	},
	removeTopic: async (event) => {
		const field = await read(event);
		return change(event, 'topics', 'Removed.', 'DELETE', `/api/me/topics/${id(field('id'))}`);
	},
	addFeed: async (event) => {
		const field = await read(event);
		return change(event, 'feeds', 'Added. Its articles will show up within a few minutes.', 'POST', '/api/me/feeds', {
			url: field('url')
		});
	},
	followOutlet: async (event) => {
		const field = await read(event);
		return change(event, 'feeds', 'Added.', 'POST', '/api/me/feeds', {
			source_id: Number(id(field('outlet')))
		});
	},
	removeFeed: async (event) => {
		const field = await read(event);
		return change(event, 'feeds', 'Removed.', 'DELETE', `/api/me/feeds/${id(field('id'))}`);
	},
	importOpml: async (event) => {
		requireUser(event);
		const file = (await event.request.formData()).get('file');
		if (!(file instanceof File) || !file.size)
			return fail(400, { part: 'feeds' as Part, message: 'Choose a file first.', ok: false });
		const response = await call(event, 'POST', '/api/me/opml', await file.arrayBuffer());
		const message = await problem(response);
		if (message) return fail(response.status, { part: 'feeds' as Part, message, ok: false });
		const { added, already } = await response.json();
		return {
			part: 'feeds' as Part,
			message: `Added ${added} feeds.${already ? ` You already followed ${already}.` : ''}`,
			ok: true
		};
	},
	digest: async (event) => {
		const field = await read(event);
		return change(event, 'digest', 'Saved.', 'PUT', '/api/me/preferences', {
			digest_hour: field('hour') === '' ? null : Number(field('hour')),
			timezone: field('timezone'),
			ntfy_topic: field('ntfy') || null
		});
	},
	password: async (event) => {
		const form = await event.request.formData();
		return change(event, 'password', 'Changed. Other devices were logged out.', 'POST', '/api/me/password', {
			current: String(form.get('current') ?? ''),
			new: String(form.get('new') ?? '')
		});
	},
	delete: async (event) => {
		const form = await event.request.formData();
		const result = await change(event, 'delete', '', 'POST', '/api/me/delete', {
			password: String(form.get('password') ?? '')
		});
		if ('status' in result) return result;
		forget(event);
		redirect(303, '/');
	}
};

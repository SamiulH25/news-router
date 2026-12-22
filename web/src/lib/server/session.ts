import { fail, redirect, type RequestEvent } from '@sveltejs/kit';
import { call, problem } from './api.ts';

export const COOKIE = 'session';
const DAYS = 60; // as long as the API keeps a session

/** Logging in and signing up differ only in which door they knock on. */
export async function enter(event: RequestEvent, path: '/api/login' | '/api/signup') {
	const form = await event.request.formData();
	const name = String(form.get('name') ?? '');
	const password = String(form.get('password') ?? '');
	const response = await call(event, 'POST', path, { name, password });
	const message = await problem(response);
	if (message) return fail(response.status, { name, message });
	const { token } = await response.json();
	event.cookies.set(COOKIE, token, {
		path: '/',
		httpOnly: true,
		sameSite: 'lax',
		secure: event.url.protocol === 'https:',
		maxAge: DAYS * 24 * 60 * 60
	});
	redirect(303, '/you');
}

export function forget(event: RequestEvent) {
	event.cookies.delete(COOKIE, { path: '/' });
	event.locals.token = undefined;
	event.locals.user = null;
}

import { enhance, type SubmitFunction } from '$app/forms';
import { fromAction } from 'svelte/attachments';

/** Sends a form without reloading the page. It still works as a plain form without JavaScript. */
export const enhanced = (submit: SubmitFunction) =>
	fromAction<HTMLFormElement, SubmitFunction>(enhance, () => submit);

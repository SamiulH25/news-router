import { defineEnvVars } from '@sveltejs/kit/env';

export const variables = defineEnvVars({
	NEWSROUTER_API_URL: {
		description: 'Where the web server reaches the News Router API',
		schema: (value) => new URL(value || 'http://127.0.0.1:8000').origin
	}
});

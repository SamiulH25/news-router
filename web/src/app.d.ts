declare global {
	namespace App {
		interface Locals {
			/** The session cookie, if there is one. */
			token: string | undefined;
			user: { name: string } | null;
		}
		interface PageData {
			user?: { name: string } | null;
		}
	}
}

export {};

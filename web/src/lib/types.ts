// What the API sends. Mirrors server/newsrouter/stories/routes.py.

export interface Mention {
	source: string;
	at: string;
}

export interface Story {
	id: number;
	title: string;
	summary: string | null;
	image_url: string | null;
	lead_source: string;
	first_at: string;
	last_at: string;
	article_count: number;
	source_count: number;
	coverage: Mention[];
}

export interface Revision {
	title: string;
	summary: string | null;
	seen_at: string;
}

export interface StoryArticle {
	id: number;
	url: string;
	title: string;
	summary: string | null;
	published_at: string;
	source_title: string;
	country: string | null;
	headline: { text: string; unique: boolean }[];
	revisions: Revision[];
}

export interface StoryDetail extends Story {
	articles: StoryArticle[];
}

// server/newsrouter/accounts/routes.py

export interface Topic {
	id: number;
	name: string;
	query: string;
}

export interface Feed {
	id: number;
	title: string;
	url: string;
	shared: boolean;
	last_success_at: string | null;
	last_error: string | null;
}

export interface Account {
	name: string;
	digest_hour: number | null;
	timezone: string;
	ntfy_topic: string | null;
	next_digest_at: string | null;
	topics: Topic[];
	feeds: Feed[];
}

export interface YourPage {
	topics: (Topic & { stories: Story[] })[];
	articles: {
		id: number;
		title: string;
		url: string;
		source: string;
		published_at: string;
		story_id: number | null;
		source_count: number | null;
	}[];
	digests: { id: number; created_at: string }[];
}

export interface Digest {
	id: number;
	created_at: string;
	content: {
		sections: { title: string; stories: { id: number; title: string; source_count: number }[] }[];
		articles: { title: string; url: string; source: string }[];
	};
}

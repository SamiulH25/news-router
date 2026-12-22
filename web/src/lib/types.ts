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

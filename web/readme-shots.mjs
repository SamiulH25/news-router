// Makes the pictures in the README, from a running site with recent news on it.
// Usage: node readme-shots.mjs [site address] [search] [words in the headline to open]
// Needs ffmpeg and ImageMagick.
// Look at the results before publishing them: headlines are whatever the day brought. Pick a story
// without a photo, since photos belong to the outlets.
import { execFileSync } from 'node:child_process';
import { mkdir, mkdtemp, readdir, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { chromium } from 'playwright-core';

const site = process.argv[2] ?? 'http://localhost:3000';
const search = process.argv[3] ?? 'chip or nvidia or openai';
const words = process.argv[4] ?? 'OpenAI';
const out = new URL('../docs/images/', import.meta.url).pathname;
await mkdir(out, { recursive: true });

const browser = await chromium.launch({
	executablePath: process.env.CHROMIUM ?? '/usr/bin/chromium',
	args: ['--mute-audio']
});
const open = (options) => browser.newContext({ deviceScaleFactor: 2, ...options });
const settled = (page) => page.evaluate(() => document.fonts.ready);
const results = `${site}/?q=${encodeURIComponent(search)}`;

// A throwaway account, deleted at the end.
const owner = await open({ viewport: { width: 1200, height: 800 } });
const page = await owner.newPage();
const password = crypto.randomUUID();
await page.goto(`${site}/signup`);
await page.fill('#name', `reader-${Date.now().toString(36)}`);
await page.fill('#password', password);
await page.click('main form button');
await page.waitForURL('**/you');
await page.goto(`${site}/settings`);
for (const [name, query] of [
	['Chips and AI', search],
	['Space', 'nasa or spacex or rocket or moon or satellite']
]) {
	await page.fill('#topic-name', name);
	await page.fill('#topic-query', query);
	await page.click('text=Add topic');
	await page.waitForSelector(`text=Added ${name}.`);
}
await page.fill('#feed-url', 'xkcd.com');
await page.click('text=Add feed');
await page.waitForSelector('text=xkcd.com/atom.xml', { timeout: 20_000 });
const storageState = await owner.storageState();

await page.goto(results);
const storyPath = await page
	.locator('h2 a', { hasText: words })
	.first()
	.getAttribute('href');

for (const colorScheme of ['light', 'dark']) {
	const save = (target, name) => target.screenshot({ path: `${out}${name}-${colorScheme}.png` });
	const context = await open({ viewport: { width: 1200, height: 760 }, colorScheme });
	const shot = await context.newPage();
	await shot.goto(results);
	await settled(shot);
	await save(shot, 'timeline');
	await shot.goto(site + storyPath);
	await settled(shot);
	if (await shot.locator('article img').count()) throw new Error('That story has a photo');
	await shot.setViewportSize({ width: 1200, height: 1060 });
	await save(shot, 'story');

	const mine = await open({ viewport: { width: 1200, height: 760 }, colorScheme, storageState });
	const settings = await mine.newPage();
	await settings.goto(`${site}/settings`);
	await settled(settings);
	await save(settings, 'settings');

	const phone = await open({ viewport: { width: 390, height: 800 }, colorScheme, storageState });
	for (const [name, path] of [
		['phone-timeline', results.slice(site.length)],
		['phone-story', storyPath],
		['phone-topics', '/you']
	]) {
		const small = await phone.newPage();
		await small.goto(site + path);
		await settled(small);
		if (name === 'phone-story')
			await small.locator('#headlines').evaluate((e) => scrollTo(0, e.offsetTop - 20));
		await save(small, name);
	}
}

// The walkthrough: search, open a story, read down the comparison.
const frames = await mkdtemp(join(tmpdir(), 'walkthrough-'));
const list = [];
const tour = await (
	await open({ viewport: { width: 1100, height: 680 }, deviceScaleFactor: 1, colorScheme: 'light' })
).newPage();
const frame = async (seconds) => {
	const path = join(frames, `${String(list.length).padStart(3, '0')}.png`);
	await tour.screenshot({ path });
	list.push([path, seconds]);
};
const scroll = async (to, steps) => {
	const from = await tour.evaluate(() => scrollY);
	for (let n = 1; n <= steps; n++) {
		const eased = 1 - (1 - n / steps) ** 3;
		await tour.evaluate((y) => scrollTo(0, y), from + (to - from) * eased);
		await frame(0.05);
	}
};
await tour.goto(`${site}/?q=openai`);
await tour.fill('#q', '');
await settled(tour);
await tour.click('#q');
for (const letter of search) {
	await tour.keyboard.type(letter);
	await frame(0.06);
}
await frame(0.4);
await tour.click('[role=search] button');
await tour.waitForURL((url) => url.searchParams.get('q') === search);
await tour.waitForSelector('main[aria-busy=false]');
await tour.waitForTimeout(300);
await frame(1.8);
const link = tour.locator('h2 a', { hasText: words }).first();
await link.hover();
await tour.waitForTimeout(200);
await frame(0.7);
await link.click();
await tour.waitForSelector('#headlines');
await tour.waitForTimeout(300);
await tour.evaluate(() => scrollTo(0, 0));
await frame(1.8);
const headlines = await tour.locator('#headlines').evaluate((e) => e.offsetTop - 24);
await scroll(headlines, 14);
await frame(2);
await scroll(headlines + 420, 14);
await frame(2.4);
await writeFile(
	join(frames, 'list.txt'),
	[...list, list.at(-1)].map(([path, s]) => `file '${path}'\nduration ${s}`).join('\n')
);
execFileSync('ffmpeg', [
	...['-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', join(frames, 'list.txt')],
	...['-vf', 'fps=20,split[a][b];[a]palettegen=max_colors=64[p];[b][p]paletteuse=dither=none'],
	`${out}walkthrough.gif`
]);

// The banner, with the story's own headlines.
await tour.goto(site + storyPath);
const rows = await tour.locator('ol > li').evaluateAll((items) =>
	items
		.map((li) => ({
			outlet: li.querySelector('.outlet').firstChild.textContent.trim(),
			html: li
				.querySelector('h3 a')
				.innerHTML.replace(/<!--.*?-->/g, '')
				.replace(/<span.*?<\/span>/s, ''),
			length: li.querySelector('h3 a').textContent.length,
			marked: [...li.querySelectorAll('mark')].reduce((n, m) => n + m.textContent.length, 0)
		}))
		// The three that differ most, each short enough for one line.
		.filter((row) => row.marked && row.length < 112)
		.sort((a, b) => b.marked - a.marked)
		.filter((row, i, all) => all.findIndex((other) => other.outlet === row.outlet) === i)
		.slice(0, 3)
);
const track = await tour.locator('.track').first().innerHTML();
for (const colorScheme of ['light', 'dark']) {
	const banner = await (
		await open({ viewport: { width: 1200, height: 500 }, colorScheme, bypassCSP: true })
	).newPage();
	await banner.goto(site + storyPath);
	await banner.evaluate(
		([rows, track]) => {
			document.querySelector('main').parentElement.innerHTML = `
				<div class="banner">
					<h1>News Router</h1>
					<p class="tag">The same story, from every outlet that ran it</p>
					<div class="line">${track}</div>
					${rows.map((r) => `<div class="row"><b>${r.outlet}</b><span>${r.html}</span></div>`).join('')}
				</div>`;
			const style = document.createElement('style');
			style.textContent = `
				.banner { padding: 44px 56px; font-family: var(--display); }
				.banner h1 { font-size: 76px; font-weight: 800; letter-spacing: -0.035em; line-height: 1; }
				.tag { margin-top: 12px; font: 400 24px/1.3 var(--text); color: var(--muted); }
				.line { position: relative; height: 84px; margin-top: 8px; }
				.line > svg { position: absolute; inset: 0 6px; width: calc(100% - 12px); overflow: visible; }
				.line svg svg { overflow: visible; }
				.line .span, .line .mark, .line .first { stroke: var(--fg); stroke-width: 2.5; }
				.line .first { fill: var(--bg); } .line .hit { stroke: none; }
				.row { display: grid; grid-template-columns: 210px 1fr; align-items: baseline;
					padding: 13px 0; border-top: 1px solid var(--border); font-size: 19px; line-height: 1.35; white-space: nowrap; }
				.row b { font-size: 17px; font-weight: 600; }`;
			document.head.append(style);
		},
		[rows, track]
	);
	await settled(banner);
	await banner.locator('.banner').screenshot({ path: `${out}banner-${colorScheme}.png` });
}

// Flat colours need no more than this, and it makes the files a quarter of the size.
for (const file of await readdir(out))
	if (file.endsWith('.png'))
		execFileSync('magick', [out + file, '-strip', '-colors', '200', `PNG8:${out}${file}`]);

await page.goto(`${site}/settings`);
await page.click('summary');
await page.fill('#confirm', password);
await page.click('text=Delete account');
await page.waitForURL(`${site}/`);
await browser.close();

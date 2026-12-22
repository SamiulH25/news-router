// Pictures of every page, for checking changes by eye. Headless, so no window opens.
// Usage: npm run shots -- [site address] [output folder]
import { mkdir } from 'node:fs/promises';
import { chromium } from 'playwright-core';

const site = process.argv[2] ?? 'http://localhost:3000';
const out = process.argv[3] ?? 'shots';
await mkdir(out, { recursive: true });

const browser = await chromium.launch({
	executablePath: process.env.CHROMIUM ?? '/usr/bin/chromium',
	args: ['--mute-audio']
});
let problems = 0;

async function shoot(name, path, { width = 1360, height = 900, dark = false, full = false, as } = {}) {
	const page = await browser.newPage({
		viewport: { width, height },
		colorScheme: dark ? 'dark' : 'light',
		storageState: as
	});
	const complain = (text) => {
		problems++;
		console.error(`${name}: ${text}`);
	};
	page.on('pageerror', (error) => complain(error.message));
	page.on('console', (message) => {
		// The missing-page shot is meant to answer 404.
		if (message.type() === 'error' && !name.startsWith('missing')) complain(message.text());
	});
	await page.goto(site + path, { waitUntil: 'load' });
	await page.evaluate(() => document.fonts.ready);
	const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
	if (wide > 0) complain(`${wide}px wider than the screen`);
	await page.screenshot({ path: `${out}/${name}.png`, fullPage: full });
	await page.close();
}

const context = await browser.newContext();
const page = await context.newPage();
await page.goto(site);
const story = await page.locator('h2 a').first().getAttribute('href');

// Someone with a topic and two feeds, whose account is deleted at the end.
const password = crypto.randomUUID();
await page.goto(`${site}/signup`);
await page.fill('#name', `shots-${Date.now().toString(36)}`);
await page.fill('#password', password);
await page.click('main form button');
await page.waitForURL('**/you');
await page.goto(`${site}/settings`);
await page.fill('#topic-name', 'Chips');
await page.fill('#topic-query', 'chip or nvidia or openai');
await page.click('text=Add topic');
await page.waitForSelector('text=Added Chips.');
for (const outlet of ['BBC News', 'The Guardian']) {
	await page.selectOption('#outlet', { label: outlet });
	await page.click('text=Follow');
	await page.waitForSelector(`li b:text-is("${outlet}")`);
}
const as = await context.storageState();

const phone = { width: 390, height: 844 };
await Promise.all([
	shoot('front', '/', { height: 1500 }),
	shoot('front-dark', '/', { dark: true }),
	shoot('front-phone', '/', phone),
	shoot('story', story, { full: true }),
	shoot('story-dark', story, { dark: true }),
	shoot('story-phone', story, { ...phone, height: 1500 }),
	shoot('login', '/login', { height: 700 }),
	shoot('signup-phone', '/signup', phone),
	shoot('you', '/you', { as, full: true }),
	shoot('you-phone', '/you', { ...phone, as }),
	shoot('settings', '/settings', { as, full: true }),
	shoot('settings-dark', '/settings', { as, dark: true }),
	shoot('settings-phone', '/settings', { ...phone, as, full: true }),
	shoot('no-results', '/?q=zzzz', { height: 600 }),
	shoot('missing', '/story/999999999', { height: 600 })
]);
await page.goto(`${site}/settings`);
await page.click('summary');
await page.fill('#confirm', password);
await page.click('text=Delete account');
await page.waitForURL(`${site}/`);
await browser.close();
process.exitCode = problems ? 1 : 0;

import assert from 'node:assert/strict';
import test from 'node:test';
import { after, ago, place, ticksBack } from './time.ts';

const now = Date.parse('2026-12-21T12:00:00Z');

test('ago', () => {
	assert.equal(ago('2026-12-21T12:00:30Z', now), 'just now'); // a clock slightly ahead
	assert.equal(ago('2026-12-21T11:59:00Z', now), '1 min ago');
	assert.equal(ago('2026-12-21T09:30:00Z', now), '2 h ago');
	assert.equal(ago('2026-12-19T11:00:00Z', now), '2 d ago');
});

test('after', () => {
	const first = '2026-12-21T08:00:00Z';
	assert.equal(after(first, first), 'First');
	assert.equal(after('2026-12-21T10:14:00Z', first), '+2 h 14 min');
	assert.equal(after('2026-12-21T10:00:00Z', first), '+2 h');
	assert.equal(after('2026-12-22T11:00:00Z', first), '+1 d 3 h');
});

test('ticks and places line up', () => {
	assert.deepEqual(ticksBack(24).map((t) => t.label), ['24 h ago', '18 h ago', '12 h ago', '6 h ago']);
	assert.deepEqual(ticksBack(6).map((t) => t.label), ['6 h ago', '4.5 h ago', '3 h ago', '1.5 h ago']);
	assert.deepEqual(ticksBack(72).map((t) => t.label), ['3 d ago', '54 h ago', '36 h ago', '18 h ago']);
	const start = now - 24 * 3_600_000;
	assert.equal(place('2026-12-21T06:00:00Z', start, now), ticksBack(24)[3].at);
	assert.equal(place('2026-12-20T06:00:00Z', start, now), null);
	assert.equal(place('2026-12-21T13:00:00Z', start, now), 1);
	assert.equal(place('2026-12-21T12:00:00Z', now, now), 0);
});

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

/** "3 h ago", for a moment in the past. */
export function ago(at: string, now: number): string {
	const elapsed = now - Date.parse(at);
	if (elapsed < MINUTE) return 'just now';
	return `${length(elapsed)} ago`;
}

/** "+2 h 14 min", how long after the first report. */
export function after(at: string, first: string): string {
	const elapsed = Date.parse(at) - Date.parse(first);
	return elapsed < MINUTE ? 'First' : `+${length(elapsed, true)}`;
}

function length(ms: number, precise = false): string {
	const days = Math.floor(ms / DAY);
	const hours = Math.floor((ms % DAY) / HOUR);
	const minutes = Math.floor((ms % HOUR) / MINUTE);
	if (days) return precise && hours ? `${days} d ${hours} h` : `${days} d`;
	if (hours) return precise && minutes ? `${hours} h ${minutes} min` : `${hours} h`;
	return `${minutes} min`;
}

export interface Tick {
	at: number; // 0 to 1 along the axis
	label: string;
}

/** Evenly spaced marks counted back from now, oldest first. */
export function ticksBack(hours: number): Tick[] {
	const step = hours / 4;
	return [4, 3, 2, 1].map((n) => {
		const back = n * step;
		return { at: 1 - back / hours, label: back % 24 === 0 && back > 24 ? `${back / 24} d ago` : `${+back.toFixed(1)} h ago` };
	});
}

/** Position of a moment between two others, or null when it is before the start. */
export function place(at: string, start: number, end: number): number | null {
	const moment = Date.parse(at);
	if (moment < start) return null;
	return Math.min(1, (moment - start) / Math.max(1, end - start));
}

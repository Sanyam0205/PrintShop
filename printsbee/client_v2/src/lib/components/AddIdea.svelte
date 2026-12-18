<script module lang="ts">
	import { resolve } from '$app/paths';

	export type Idea = {
		id: number;
		name: string;
		url: string;
		notes: string;
		status: string;
		added_by: string;
		created: string;
		has_image: boolean;
		grams: number | null;
		hours: number | null;
		colour: string | null;
		file_url: string | null;
		sell_price: number | null;
		details?: {
			site: string;
			designer?: string | null;
			licence?: string | null;
			price?: string | null;
			variations: { name: string; hours: number | null; grams: number | null; material: string; colours: string[] }[];
		} | null;
		calc?: {
			fits: boolean | null;
			fit_note: string;
			cost?: number;
			suggested?: number;
			margin?: number;
			price_note?: string;
		} | null;
	};

	export type Colour = { key: string; name: string; grams: number; days: number | null; known: boolean; hex: string };

	export const ideasApi = resolve('/').replace(/\/$/, '') + '/ideas-api/ideas';

	/** GET, or POST `body` as JSON. A non-2xx answer throws with the server's message and status. */
	export async function ideasFetch(path = '', body?: unknown) {
		const res = await fetch(
			ideasApi + path,
			body === undefined
				? undefined
				: { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
		);
		const data = await res.json().catch(() => ({}));
		if (!res.ok) throw Object.assign(new Error(data.error ?? `HTTP ${res.status}`), { status: res.status });
		return data;
	}
</script>

<script lang="ts">
	let { onadded }: { onadded: () => void } = $props();

	let url = $state('');
	let name = $state('');
	let notes = $state('');
	let file = $state<File | null>(null);
	let fileInput = $state<HTMLInputElement>();
	let busy = $state(false);
	let message = $state('');
	let duplicate = $state(false);
	let niche = $state('');
	let finding = $state(false);
	let page = $state<{ meta?: Record<string, string>; title?: string; json?: unknown[] }>();
	let pageUrl = '';
	let found = $state('');

	// "Save to shop" opens this tab with what the owner's browser saw in the fragment
	$effect(() => {
		if (!location.hash.startsWith('#save=')) return;
		try {
			const sent = JSON.parse(decodeURIComponent(location.hash.slice(6)));
			url = pageUrl = String(sent.url);
			page = sent.page;
			message = `Read “${sent.page.meta['og:title'] || sent.page.title}”. Press Add idea to save it.`;
		} catch {
			message = 'Could not read what the Save to shop button sent.';
		}
		history.replaceState(history.state, '', location.pathname + location.search);
	});

	async function find() {
		finding = true;
		found = '';
		try {
			// the browser resolves this to /ideas-api/scout, next to /ideas-api/ideas
			const r = await ideasFetch('/../scout', { query: niche });
			found = r.added ? `Found ${r.added} new idea(s).` : 'Nothing new found.';
			if (r.failed.length) found += ` Could not read: ${r.failed.join(', ')}.`;
			onadded();
		} catch (e) {
			found = e instanceof Error ? e.message : String(e);
		}
		finding = false;
	}

	// Phone screenshots are large; store a JPEG no wider or taller than 1000 px.
	async function shrink(f: File): Promise<string> {
		const bmp = await createImageBitmap(f);
		const k = Math.min(1, 1000 / Math.max(bmp.width, bmp.height));
		const canvas = document.createElement('canvas');
		canvas.width = Math.round(bmp.width * k);
		canvas.height = Math.round(bmp.height * k);
		const ctx = canvas.getContext('2d')!;
		ctx.fillStyle = '#fff';
		ctx.fillRect(0, 0, canvas.width, canvas.height);
		ctx.drawImage(bmp, 0, 0, canvas.width, canvas.height);
		return canvas.toDataURL('image/jpeg', 0.85);
	}

	async function save(force = false) {
		busy = true;
		message = '';
		duplicate = false;
		try {
			const image = file ? await shrink(file) : undefined;
			await ideasFetch('', { url, name, notes, image, force, page: url === pageUrl ? page : undefined });
			url = name = notes = pageUrl = '';
			file = null;
			if (fileInput) fileInput.value = '';
			message = 'Added.';
			onadded();
		} catch (e) {
			message = e instanceof Error ? e.message : String(e);
			duplicate = (e as { status?: number }).status === 409;
		}
		busy = false;
	}
</script>

<form
	class="find"
	onsubmit={(e) => {
		e.preventDefault();
		void find();
	}}
>
	<input required maxlength="80" placeholder="Find popular products in a niche, e.g. desk organisers" aria-label="Niche to search" bind:value={niche} />
	<button type="submit" disabled={finding}>{finding ? 'Searching…' : 'Find ideas'}</button>
	{#if found}<p role="status">{found}</p>{/if}
</form>

<form
	onsubmit={(e) => {
		e.preventDefault();
		void save();
	}}
>
	<input type="url" required={!file} placeholder="Paste any product or video link (not needed with a screenshot)" aria-label="Link" bind:value={url} />
	<input placeholder="Name (optional, e.g. Cable holder 2h 40g)" aria-label="Name" maxlength="200" bind:value={name} />
	<input placeholder="Notes" aria-label="Notes" maxlength="2000" bind:value={notes} />
	<label class="file">
		<span>Screenshot</span>
		<input type="file" accept="image/*" bind:this={fileInput} onchange={(e) => (file = e.currentTarget.files?.[0] ?? null)} />
	</label>
	<button type="submit" disabled={busy}>{busy ? 'Adding…' : 'Add idea'}</button>
	{#if message}
		<p role="status">
			{message}
			{#if duplicate}<button type="button" class="link" onclick={() => save(true)}>Add anyway</button>{/if}
		</p>
	{/if}
</form>

<style>
	form { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
	.find { margin-bottom: 12px; padding-bottom: 12px; border-bottom: 1px solid var(--border-soft); }
	input { min-height: 40px; padding: 8px 12px; border: 1px solid var(--border-strong); border-radius: var(--radius); background: var(--surface); color: var(--text); font: inherit; flex: 1 1 160px; min-width: 0; }
	input[type='url'] { flex-basis: 280px; }
	.file { display: flex; flex-direction: column; font-size: 12px; color: var(--text-dim); }
	.file input { flex: none; border: 0; padding: 0; min-height: 0; background: none; font-size: 12px; }
	button[type='submit'] { min-height: 40px; padding: 8px 18px; border: 0; border-radius: var(--radius); background: var(--accent-fill); color: var(--on-accent); font-weight: 600; cursor: pointer; }
	button:disabled { opacity: 0.6; }
	p { flex-basis: 100%; margin: 0; font-size: 13px; color: var(--text-dim); }
	.link { border: 0; background: none; padding: 8px; color: var(--accent-soft); font: inherit; font-weight: 600; cursor: pointer; }
</style>

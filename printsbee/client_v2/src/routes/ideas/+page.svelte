<script lang="ts">
	/* eslint-disable svelte/no-navigation-without-resolve -- links here are external or API pictures. */
	import AddIdea, { ideasApi, ideasFetch, me, type Colour, type Idea } from '$components/AddIdea.svelte';

	const statuses = ['new', 'shortlist', 'printing', 'listed', 'rejected'];
	const statusName: Record<string, string> = {
		new: 'New',
		shortlist: 'Shortlist',
		printing: 'Printing',
		listed: 'Listed',
		rejected: 'Rejected'
	};
	const licences = [
		['unknown', 'Licence not checked'],
		['free_sell', 'Free, may sell prints'],
		['free_no_sell', 'Free, no selling'],
		['paid_commercial', 'Paid, commercial licence']
	];
	const sites: [string, (q: string) => string][] = [
		['MakerWorld', (q) => `https://makerworld.com/en/search/models?keyword=${q}`],
		['Printables', (q) => `https://www.printables.com/search/models?q=${q}`],
		['Thingiverse', (q) => `https://www.thingiverse.com/search?q=${q}`],
		['Thangs', (q) => `https://thangs.com/search/${q}`],
		['Cults3D', (q) => `https://cults3d.com/en/search?q=${q}`]
	];

	let ideas = $state<Idea[]>([]);
	let people = $state<string[]>([]);
	let colours = $state<Colour[]>([]);
	let voter = $state('');
	let filter = $state('all');
	let query = $state('');
	let loading = $state(true);
	let error = $state('');

	async function load() {
		try {
			const data = await ideasFetch();
			ideas = data.ideas;
			people = data.people;
			colours = data.colours;
			error = '';
		} catch (e) {
			error = e instanceof Error ? e.message : String(e);
		}
		loading = false;
	}
	$effect(() => {
		voter = me();
		void load();
	});

	async function change(idea: Idea, path: string, body: unknown) {
		try {
			const saved: Idea = await ideasFetch(`/${idea.id}${path}`, body);
			ideas = ideas.map((i) => (i.id === saved.id ? saved : i));
			error = '';
		} catch (e) {
			error = e instanceof Error ? e.message : String(e);
		}
	}

	const shown = $derived(
		ideas.filter(
			(i) =>
				(filter === 'all' || i.status === filter) &&
				`${i.name} ${i.notes} ${i.url}`.toLowerCase().includes(query.trim().toLowerCase())
		)
	);
	const count = (s: string) => (s === 'all' ? ideas.length : ideas.filter((i) => i.status === s).length);
	const likes = (i: Idea) => Object.entries(i.votes).map(([n, v]) => `${n} ${v ? '👍' : '👎'}`).join(' · ');
</script>

<svelte:head><title>Ideas</title></svelte:head>

<div class="page">
	<h1>Ideas</h1>
	<p class="dim">Products you might print. Two likes move an idea to the shortlist.</p>

	<section class="card"><AddIdea onadded={load} /></section>

	<div class="tools">
		{#each ['all', ...statuses] as s (s)}
			<button type="button" class="chip" class:on={filter === s} aria-pressed={filter === s} onclick={() => (filter = s)}>
				{s === 'all' ? 'All' : statusName[s]} <small>{count(s)}</small>
			</button>
		{/each}
		<input type="search" placeholder="Search ideas" aria-label="Search ideas" bind:value={query} />
		<label class="dim">
			You are
			<select bind:value={voter} onchange={() => localStorage.setItem('printshop-me', voter)}>
				<option value="">choose…</option>
				{#each people as p (p)}<option value={p}>{p}</option>{/each}
			</select>
		</label>
	</div>
	{#if !loading && people.length === 0}
		<p class="dim">To vote here, each of you first sends /help in the Telegram group so your name appears.</p>
	{/if}

	{#if error}<p class="banner" role="alert">{error}</p>{/if}
	{#if loading}<p class="dim">Loading…</p>
	{:else if shown.length === 0}<p class="dim">{ideas.length ? 'No ideas match.' : 'No ideas yet. Paste a link above.'}</p>
	{/if}

	<div class="grid">
		{#each shown as i (i.id)}
			{@const q = encodeURIComponent(i.name)}
			<article class="card">
				{#if i.has_image}<img src="{ideasApi}/{i.id}/image" alt="" loading="lazy" />{/if}
				<h2><a href={i.url} target="_blank" rel="noopener noreferrer">{i.name}</a></h2>
				<p class="dim">Added by {i.added_by}{i.notes ? ` · ${i.notes}` : ''}</p>

				<div class="row">
					<select aria-label="Status of {i.name}" value={i.status} onchange={(e) => change(i, '', { status: e.currentTarget.value })}>
						{#each statuses as s (s)}<option value={s}>{statusName[s]}</option>{/each}
					</select>
					<button type="button" class="chip" class:on={i.votes[voter] === true} disabled={!voter} aria-label="Like {i.name}" onclick={() => change(i, '/vote', { name: voter, like: true })}>👍</button>
					<button type="button" class="chip" class:on={i.votes[voter] === false} disabled={!voter} aria-label="Dislike {i.name}" onclick={() => change(i, '/vote', { name: voter, like: false })}>👎</button>
					<span class="dim">{likes(i)}</span>
				</div>

				<p class="sites">
					Find a file:
					{#each sites as [site, link] (site)}<a href={link(q)} target="_blank" rel="noopener noreferrer">{site}</a>{/each}
				</p>

				<details>
					<summary>Chosen file{i.file_url ? ' ✓' : ''}</summary>
					<input type="url" placeholder="File link" aria-label="File link" value={i.file_url} onchange={(e) => change(i, '', { file_url: e.currentTarget.value })} />
					<input type="number" min="0" step="1" placeholder="File price in ₹ (0 if free)" aria-label="File price in rupees" value={i.price ?? ''} onchange={(e) => change(i, '', { price: e.currentTarget.value })} />
					<select aria-label="Licence" value={i.licence} onchange={(e) => change(i, '', { licence: e.currentTarget.value })}>
						{#each licences as [value, text] (value)}<option {value}>{text}</option>{/each}
					</select>
					{#if i.file_url}<a href={i.file_url} target="_blank" rel="noopener noreferrer">Open the file page</a>{/if}
				</details>
				<details>
					<summary>Cost and fit{i.calc?.suggested != null ? ` · sell at ₹${i.calc.suggested}` : ''}</summary>
					<input type="number" min="0" step="any" placeholder="Grams per piece (from the slicer)" aria-label="Grams per piece" value={i.grams ?? ''} onchange={(e) => change(i, '', { grams: e.currentTarget.value })} />
					<input type="number" min="0" step="any" placeholder="Print hours" aria-label="Print hours" value={i.hours ?? ''} onchange={(e) => change(i, '', { hours: e.currentTarget.value })} />
					<select aria-label="Filament colour" value={i.colour ?? ''} onchange={(e) => change(i, '', { colour: e.currentTarget.value })}>
						<option value="">Whatever is loaded</option>
						{#each colours as c (c.key)}<option value={c.key}>{c.name}</option>{/each}
					</select>
					<input type="number" min="0" step="any" placeholder="Your selling price in ₹" aria-label="Selling price in rupees" value={i.sell_price ?? ''} onchange={(e) => change(i, '', { sell_price: e.currentTarget.value })} />
					{#if i.calc}
						<p class:warn={i.calc.fits === false}>{i.calc.fit_note}</p>
						{#if i.calc.cost != null}
							<p>Cost ₹{i.calc.cost} a piece · suggested price ₹{i.calc.suggested}{i.calc.margin != null ? ` · your margin ₹${i.calc.margin}` : ''}</p>
						{/if}
						{#if i.calc.price_note}<p class="dim">{i.calc.price_note}</p>{/if}
					{:else}<p class="dim">Enter the grams to see cost and whether it fits.</p>{/if}
				</details>
				{#if i.licence === 'free_no_sell'}<p class="warn">The licence does not allow selling prints.</p>{/if}
			</article>
		{/each}
	</div>
</div>

<style>
	.page { padding: 28px 32px 40px; max-width: 1240px; margin: 0 auto; width: 100%; overflow-y: auto; }
	h1 { font-size: 34px; margin: 0; line-height: 1.1; letter-spacing: -0.02em; }
	h2 { font-size: 16px; margin: 10px 0 2px; overflow-wrap: anywhere; }
	h2 a { color: var(--text); }
	.dim { color: var(--text-dim); font-size: 13px; margin: 4px 0; }
	.card { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-xl); padding: 16px 18px; }
	section.card { margin: 16px 0; }
	.tools, .row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
	.tools { margin-bottom: 14px; }
	.chip { min-height: 36px; padding: 6px 12px; border: 1px solid var(--border-strong); border-radius: 999px; background: none; color: var(--text); font: inherit; font-size: 13px; cursor: pointer; }
	.chip.on { background: var(--accent-fill); color: var(--on-accent); border-color: transparent; }
	.chip:disabled { opacity: 0.5; cursor: default; }
	input, select { min-height: 38px; padding: 6px 10px; border: 1px solid var(--border-strong); border-radius: var(--radius); background: var(--surface); color: var(--text); font: inherit; }
	.tools input { flex: 1 1 180px; }
	.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(300px, 100%), 1fr)); gap: 16px; align-items: start; }
	img { width: 100%; height: 190px; object-fit: cover; border-radius: var(--radius-md); }
	.sites { font-size: 13px; display: flex; flex-wrap: wrap; gap: 4px 12px; }
	.sites a { padding: 6px 0; }
	details { font-size: 13px; }
	summary { cursor: pointer; min-height: 36px; display: flex; align-items: center; }
	details input, details select { display: block; width: 100%; margin-bottom: 8px; }
	.warn { color: var(--danger); font-size: 13px; margin: 8px 0 0; }
	.banner { padding: 8px 12px; border-radius: var(--radius); background: var(--danger-wash); color: var(--danger); font-size: 13px; }
	@media (max-width: 860px) { .page { padding: 18px 14px 32px; } .chip { min-height: 44px; } }
</style>

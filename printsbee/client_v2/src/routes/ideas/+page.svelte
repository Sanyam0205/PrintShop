<script lang="ts">
	/* eslint-disable svelte/no-navigation-without-resolve -- idea links are external. */
	import { resolve } from '$app/paths';
	import { bookmarklet, shortcutScript } from '$lib/utils/saveToShop';
	import AddIdea, { ideasApi, ideasFetch, type Colour, type Idea } from '$components/AddIdea.svelte';

	const statuses = ['new', 'shortlist', 'printing', 'listed', 'rejected'];
	const statusName: Record<string, string> = {
		new: 'New',
		shortlist: 'Shortlist',
		printing: 'Printing',
		listed: 'Listed',
		rejected: 'Rejected'
	};
	let ideas = $state<Idea[]>([]);
	let colours = $state<Colour[]>([]);
	let filter = $state('all');
	let query = $state('');
	let loading = $state(true);
	let error = $state('');
	let ideasPage = $state('');
	$effect(() => {
		ideasPage = location.origin + resolve('/ideas');
	});

	async function load() {
		try {
			const data = await ideasFetch();
			ideas = data.ideas;
			colours = data.colours;
			error = '';
		} catch (e) {
			error = e instanceof Error ? e.message : String(e);
		}
		loading = false;
	}
	$effect(() => {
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
	let editing = $state<number | null>(null);
	let draft = $state({ name: '', notes: '', grams: '', hours: '' });

	function edit(i: Idea) {
		editing = i.id;
		draft = { name: i.name, notes: i.notes, grams: String(i.grams ?? ''), hours: String(i.hours ?? '') };
	}

	async function saveEdit(i: Idea) {
		// number inputs hand back a number, or null when emptied
		await change(i, '', { ...draft, grams: draft.grams ?? '', hours: draft.hours ?? '' });
		if (!error) editing = null;
	}

	async function remove(gone: Idea[]) {
		const what = gone.length === 1 ? `“${gone[0].name}”` : `${gone.length} ideas`;
		if (!gone.length || !confirm(`Delete ${what}? This cannot be undone.`)) return;
		try {
			// the browser resolves this to /ideas-api/ideas/delete
			await ideasFetch('/delete', { ids: gone.map((i) => i.id) });
			await load();
		} catch (e) {
			error = e instanceof Error ? e.message : String(e);
		}
	}

	const count = (s: string) => (s === 'all' ? ideas.length : ideas.filter((i) => i.status === s).length);
</script>

<svelte:head><title>Ideas</title></svelte:head>

<div class="page">
	<h1>Ideas</h1>
	<p class="dim">Popular products you might print. New ones arrive every day.</p>

	<section class="card"><AddIdea onadded={load} /></section>

	<details class="save">
		<summary>Save to shop button, for sites the bot cannot read</summary>
		<p>On a computer, drag this to your bookmarks bar, then click it while a product page is open:
			<a class="chip" href={bookmarklet(ideasPage)} onclick={(e) => e.preventDefault()}>Save to shop</a>
		</p>
		<p>
			On an iPhone (home Wi-Fi): in Shortcuts, make a shortcut shown in the Share Sheet for Safari web pages, add
			“Run JavaScript on Web Page” with the text below, then “Open URLs”. Open this page on the phone to get the
			right address.
		</p>
		<textarea readonly rows="4" aria-label="Script for the iPhone shortcut" value={shortcutScript(ideasPage)} onfocus={(e) => e.currentTarget.select()}></textarea>
	</details>

	<div class="tools">
		{#each ['all', ...statuses] as s (s)}
			<button type="button" class="chip" class:on={filter === s} aria-pressed={filter === s} onclick={() => (filter = s)}>
				{s === 'all' ? 'All' : statusName[s]} <small>{count(s)}</small>
			</button>
		{/each}
		<input type="search" placeholder="Search ideas" aria-label="Search ideas" bind:value={query} />
		{#if shown.length}
			<button type="button" class="chip danger" onclick={() => remove(shown)}>
				{shown.length === ideas.length ? 'Delete all' : `Delete ${shown.length} shown`}
			</button>
		{/if}
	</div>
	{#if error}<p class="banner" role="alert">{error}</p>{/if}
	{#if loading}<p class="dim">Loading…</p>
	{:else if shown.length === 0}<p class="dim">{ideas.length ? 'No ideas match.' : 'No ideas yet. Paste a link above.'}</p>
	{/if}

	<div class="grid">
		{#each shown as i (i.id)}
			<article class="card">
				{#if i.has_image}<img src="{ideasApi}/{i.id}/image" alt="" loading="lazy" />{/if}
				<h2>{#if i.url}<a href={i.url} target="_blank" rel="noopener noreferrer">{i.name}</a>{:else}{i.name}{/if}</h2>
				<p class="dim">
					{[i.added_by, i.grams != null && `${i.grams} g`, i.hours != null && `${i.hours} h`].filter(Boolean).join(' · ')}
				</p>
				{#if editing === i.id}
					<form
						class="edit"
						onsubmit={(e) => {
							e.preventDefault();
							void saveEdit(i);
						}}
					>
						<label>Name <input required maxlength="200" bind:value={draft.name} /></label>
						<label>Notes for your partner <textarea rows="4" maxlength="2000" bind:value={draft.notes}></textarea></label>
						<label>Weight in grams <input type="number" min="0" step="any" bind:value={draft.grams} /></label>
						<label>Print time in hours <input type="number" min="0" step="any" bind:value={draft.hours} /></label>
						<div class="row">
							<button type="submit" class="chip on">Save</button>
							<button type="button" class="chip" onclick={() => (editing = null)}>Cancel</button>
						</div>
					</form>
				{:else if i.notes}
					<p class="notes">{i.notes}</p>
				{/if}

				<div class="row">
					<select aria-label="Status of {i.name}" value={i.status} onchange={(e) => change(i, '', { status: e.currentTarget.value })}>
						{#each statuses as s (s)}<option value={s}>{statusName[s]}</option>{/each}
					</select>
					<button type="button" class="chip" class:on={i.status === 'shortlist'} aria-pressed={i.status === 'shortlist'} onclick={() => change(i, '', { status: i.status === 'shortlist' ? 'new' : 'shortlist' })}>⭐ Shortlist</button>
					{#if i.status !== 'rejected'}<button type="button" class="chip" aria-label="Pass on {i.name}" onclick={() => change(i, '', { status: 'rejected' })}>Pass</button>{/if}
					{#if editing !== i.id}<button type="button" class="chip" aria-label="Edit {i.name}" onclick={() => edit(i)}>Edit</button>{/if}
					<button type="button" class="chip danger" aria-label="Delete {i.name}" onclick={() => remove([i])}>Delete</button>
				</div>

				{#if i.file_url}
					<p class="dim"><a href={i.file_url} target="_blank" rel="noopener noreferrer">File link ↗</a></p>
				{:else}
					<input class="filelink" type="url" placeholder="No file yet: paste the link here" aria-label="File link for {i.name}" onchange={(e) => change(i, '', { file_url: e.currentTarget.value })} />
				{/if}

				{#if i.details}
					{@const d = i.details}
					<p class="dim">
						{[d.site, d.designer && `by ${d.designer}`, d.price, d.licence && `licence: ${d.licence}`].filter(Boolean).join(' · ')}
					</p>
					{#if d.variations.length}
						<ul class="profiles">
							{#each d.variations as v, n (n)}
								<li>
									<span>{v.name || `Profile ${n + 1}`}</span>
									<span>{[v.hours && `${v.hours} h`, v.grams && `${v.grams} g`, v.material].filter(Boolean).join(' · ')}</span>
									<span class="dots">{#each v.colours as c, k (k)}<i style:background={c} title={c}></i>{/each}</span>
								</li>
							{/each}
						</ul>
					{/if}
				{/if}

				<details>
					<summary>Cost and fit{i.calc?.suggested != null ? ` · sell at ₹${i.calc.suggested}` : ''}</summary>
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
					{:else}<p class="dim">Press Edit and enter the grams to see cost and whether it fits.</p>{/if}
				</details>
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
	.danger { color: var(--danger); }
	.notes { font-size: 13px; margin: 4px 0 8px; white-space: pre-wrap; overflow-wrap: anywhere; }
	.edit { margin: 6px 0 10px; }
	.edit label { display: block; font-size: 12px; color: var(--text-dim); margin-bottom: 8px; }
	.edit input, .edit textarea { display: block; width: 100%; margin-top: 2px; }
	textarea { padding: 6px 10px; border: 1px solid var(--border-strong); border-radius: var(--radius); background: var(--surface); color: var(--text); font: inherit; }
	input, select { min-height: 38px; padding: 6px 10px; border: 1px solid var(--border-strong); border-radius: var(--radius); background: var(--surface); color: var(--text); font: inherit; }
	.tools input { flex: 1 1 180px; }
	.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(300px, 100%), 1fr)); gap: 16px; align-items: start; }
	img { width: 100%; height: 190px; object-fit: cover; border-radius: var(--radius-md); }
	details { font-size: 13px; }
	.profiles { list-style: none; margin: 6px 0; padding: 0; font-size: 13px; }
	.profiles li { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; padding: 4px 0; border-top: 1px solid var(--border-soft); }
	.dots { display: inline-flex; gap: 3px; }
	.dots i { width: 12px; height: 12px; border-radius: 50%; border: 1px solid var(--swatch-border); }
	.save { margin: -6px 0 16px; }
	.save textarea { width: 100%; font: 12px monospace; padding: 8px; border: 1px solid var(--border-strong); border-radius: var(--radius); background: var(--surface); color: var(--text); }
	.save a.chip { display: inline-block; text-decoration: none; }
	.filelink { width: 100%; margin: 6px 0; font-size: 13px; }
	summary { cursor: pointer; min-height: 36px; display: flex; align-items: center; }
	details input, details select { display: block; width: 100%; margin-bottom: 8px; }
	.warn { color: var(--danger); font-size: 13px; margin: 8px 0 0; }
	.banner { padding: 8px 12px; border-radius: var(--radius); background: var(--danger-wash); color: var(--danger); font-size: 13px; }
	@media (max-width: 860px) { .page { padding: 18px 14px 32px; } .chip { min-height: 44px; } }
</style>

<script lang="ts">
	/* eslint-disable svelte/no-navigation-without-resolve --
	   spool hrefs come from params.selectHref, which already applies the base path. */
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import AddIdea, { ideasApi, ideasFetch, type Colour, type Idea } from '$components/AddIdea.svelte';
	import SpoolRing from '$components/SpoolRing.svelte';
	import { API_BASE } from '$lib/api/config';
	import { spoolSource } from '$lib/api/spoolSource';
	import { inventory } from '$lib/stores/inventory.svelte';
	import { settings } from '$lib/stores/settings.svelte';
	import * as params from '$lib/library/params';
	import type { Spool } from '$lib/types';

	type Print = {
		id: string;
		title: string;
		grams: number;
		grams_used: number | null;
		status: string;
		outcome: string;
		spool_id: number | null;
		seen_at: string;
		end_time: string | null;
		filament_type: string | null;
		color: string | null;
	};
	type Status = { dry_run: boolean; last_poll: string | null; auth_expired: boolean; token_present: boolean };

	const bridge = resolve('/').replace(/\/$/, '') + '/bridge-api';

	let spools = $state<Spool[]>([]);
	let prints = $state<Print[]>([]);
	let status = $state<Status | null>(null);
	let loading = $state(true);
	let error = $state<string | null>(null);
	let bridgeError = $state<string | null>(null);

	async function load() {
		try {
			const res = await spoolSource.listSpools({
				filters: {},
				sort: [{ field: 'id', dir: 'asc' }],
				limit: 1000,
				offset: 0,
				lowThreshold: settings.lowThreshold
			});
			spools = res.items;
			error = null;
		} catch (e) {
			error = e instanceof Error ? e.message : String(e);
		}
		try {
			const [s, p] = await Promise.all([fetch(`${bridge}/status`), fetch(`${bridge}/prints?limit=60`)]);
			if (!s.ok || !p.ok) throw new Error(`Bridge answered ${s.status}/${p.status}`);
			status = await s.json();
			prints = (await p.json()).prints;
			bridgeError = null;
		} catch (e) {
			bridgeError = e instanceof Error ? e.message : String(e);
		}
		loading = false;
	}
	let ideas = $state<Idea[]>([]);
	let ideasError = $state('');
	let colours = $state<Colour[]>([]);
	async function loadIdeas() {
		try {
			const data = await ideasFetch();
			ideas = data.ideas;
			colours = data.colours;
			ideasError = '';
		} catch (e) {
			ideasError = e instanceof Error ? e.message : String(e);
		}
	}
	// Soonest to run out first; colours with no recent use have no estimate.
	const lasting = $derived(colours.filter((c) => c.days != null).sort((a, b) => a.days! - b.days!));
	// Shortlisted first, then newest (the API already sends newest first).
	const topIdeas = $derived(
		ideas
			.filter((i) => i.status !== 'rejected' && i.status !== 'listed')
			.sort((a, b) => Number(b.status === 'shortlist') - Number(a.status === 'shortlist'))
			.slice(0, 6)
	);
	async function shortlist(i: Idea) {
		try {
			await ideasFetch(`/${i.id}`, { status: i.status === 'shortlist' ? 'new' : 'shortlist' });
			await loadIdeas();
		} catch (e) {
			ideasError = e instanceof Error ? e.message : String(e);
		}
	}
	$effect(() => {
		void load();
		void loadIdeas();
	});

	const money = (n: number) =>
		new Intl.NumberFormat('en-IN', { style: 'currency', currency: settings.currency, maximumFractionDigits: 0 }).format(n);
	const kg = (g: number) => `${(g / 1000).toFixed(2)} kg`;
	const fil = (s: Spool) => inventory.filamentById(s.filamentId);
	const brandOf = (s: Spool) => {
		const f = fil(s);
		return f ? (inventory.vendorById(f.vendorId)?.name ?? '') : '';
	};
	const pct = (s: Spool) => (s.initial > 0 ? (s.remaining / s.initial) * 100 : 0);

	const stockG = $derived(spools.reduce((a, s) => a + Math.max(0, s.remaining), 0));
	const stockValue = $derived(
		spools.reduce((a, s) => {
			const price = s.price ?? fil(s)?.price ?? 0;
			return a + (s.initial > 0 ? price * Math.max(0, s.remaining) / s.initial : 0);
		}, 0)
	);
	const lowSpools = $derived(
		spools
			.filter((s) => !s.unused && s.remaining <= settings.lowThreshold)
			.sort((a, b) => a.remaining - b.remaining)
	);
	const outCount = $derived(lowSpools.filter((s) => s.remaining <= 0).length);

	const byType = $derived.by(() => {
		const m = new Map<string, number>();
		for (const s of spools) {
			const k = fil(s)?.material || 'Other';
			m.set(k, (m.get(k) ?? 0) + Math.max(0, s.remaining));
		}
		return [...m.entries()].sort((a, b) => b[1] - a[1]);
	});
	const maxType = $derived(Math.max(1, ...byType.map((t) => t[1])));

	const whenOf = (p: Print) => new Date(p.end_time ?? p.seen_at + 'Z');
	const weekAgo = Date.now() - 7 * 864e5;
	const weekG = $derived(
		prints.filter((p) => p.status !== 'cancelled' && whenOf(p).getTime() >= weekAgo).reduce((a, p) => a + (p.grams_used ?? p.grams ?? 0), 0)
	);
	const recent = $derived(prints.slice(0, 6));
	const review = $derived(prints.filter((p) => p.outcome.startsWith('needs_review')).length);
	const day = (p: Print) => whenOf(p).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
	const result = (p: Print) =>
		p.outcome === 'deducted' || p.outcome === 'deducted_manual'
			? 'Deducted'
			: p.outcome.startsWith('needs_review')
				? 'Needs review'
				: p.outcome === 'dry_run'
					? 'Dry run'
					: p.spool_id
						? 'Spool recorded'
						: 'No spool yet';
</script>

<svelte:head><title>Dashboard</title></svelte:head>

<div class="page">
	<header>
		<div>
			<h1>Dashboard</h1>
			<p class="dim">
				Your stock, what is running low, and the latest prints{#if status}{' · '}{status.dry_run ? 'dry run, nothing is subtracted yet' : 'live deduction on'}{/if}
			</p>
		</div>
		<a class="btn ghost" href={resolve('/dashboard/board')}>Organise spools by location</a>
	</header>

	{#if loading}<p class="dim">Loading…</p>
	{:else}
		{#if error}<p class="banner">Could not load spools: {error}</p>{/if}

		<div class="stats">
			<div class="stat"><div class="l">Filament in stock</div><div class="v">{kg(stockG)}</div><div class="d">{spools.length} {spools.length === 1 ? 'spool' : 'spools'}</div></div>
			<div class="stat"><div class="l">Stock value</div><div class="v">{stockValue > 0 ? money(stockValue) : '–'}</div><div class="d">{stockValue > 0 ? 'at purchase price' : 'no prices on your spools yet'}</div></div>
			<div class="stat" class:alert={lowSpools.length > 0}>
				<div class="l">Need restock</div><div class="v">{lowSpools.length}</div>
				<div class="d">{outCount} empty, {lowSpools.length - outCount} at or under {settings.lowThreshold} g</div>
			</div>
			<div class="stat"><div class="l">Printed, last 7 days</div><div class="v">{Math.round(weekG)} g</div><div class="d">{bridgeError ? 'bridge offline' : review ? `${review} print${review === 1 ? '' : 's'} to review` : 'sliced weight'}</div></div>
		</div>

		<div class="cols">
			<section class="card">
				<h2>Running low</h2>
				{#if lowSpools.length === 0}
					<p class="dim pad">Nothing is low. Every spool is above {settings.lowThreshold} g.</p>
				{:else}
					<ul>
						{#each lowSpools as s (s.id)}
							{@const f = fil(s)}
							<li>
								<a class="low" href={params.selectHref(page.url.searchParams, 'spool', String(s.id))}>
									<SpoolRing value={pct(s)} color={f?.colors?.[0]} low size={32} label="{Math.round(s.remaining)} g left" />
									<span class="nm">
										<b>{f?.name ?? `Spool #${s.id}`}</b>
										<small>{brandOf(s)}{f?.material ? ' · ' + f.material : ''}{s.location ? ' · ' + s.location : ''}</small>
									</span>
									<span class="g" class:out={s.remaining <= 0}>{s.remaining <= 0 ? 'Empty' : Math.round(s.remaining) + ' g'}</span>
								</a>
							</li>
						{/each}
					</ul>
				{/if}
			</section>

			<section class="card">
				<h2>Stock by type</h2>
				{#each byType as [type, g] (type)}
					<div class="bar">
						<span class="t">{type}</span>
						<span class="track"><span class="fill" style:width="{(g / maxType) * 100}%"></span></span>
						<span class="n">{kg(g)}</span>
					</div>
				{:else}<p class="dim pad">No spools yet.</p>{/each}
				{#if lasting.length}
					<h2 class="lasts">How long it lasts</h2>
					<ul>
						{#each lasting as c (c.key)}
							<li class="last"><span>{c.name}</span><b>about {c.days} {c.days === 1 ? 'day' : 'days'}</b></li>
						{/each}
					</ul>
				{/if}
			</section>
		</div>

		<section class="card ideas">
			<div class="rowhead">
				<h2>Product ideas</h2>
				<a href={resolve('/ideas')}>All ideas</a>
			</div>
			<AddIdea onadded={loadIdeas} />
			{#if ideasError}
				<p class="dim pad">Can't load ideas: {ideasError}</p>
			{:else if topIdeas.length === 0}
				<p class="dim pad">No ideas yet.</p>
			{:else}
				<div class="prints">
					{#each topIdeas as i (i.id)}
						<div class="idea">
							<a class="print" href={i.url} target="_blank" rel="noopener noreferrer">
								{#if i.has_image}<img class="dot" src="{ideasApi}/{i.id}/image" alt="" />{:else}<span class="dot"></span>{/if}
								<span class="nm"><b>{i.name}</b><small>{i.added_by}{i.notes ? ' · ' + i.notes : ''}</small></span>
							</a>
							<button type="button" class="star" class:on={i.status === 'shortlist'} aria-pressed={i.status === 'shortlist'} aria-label="Shortlist {i.name}" onclick={() => shortlist(i)}>⭐</button>
						</div>
					{/each}
				</div>
			{/if}
		</section>

		<section class="card wide">
			<div class="rowhead">
				<h2>Recent prints</h2>
				<a href={resolve('/prints')}>All prints</a>
			</div>
			{#if bridgeError}
				<p class="dim pad">Can't reach the bridge, so prints are not shown: {bridgeError}</p>
			{:else if recent.length === 0}
				<p class="dim pad">No prints yet.</p>
			{:else}
				<div class="prints">
					{#each recent as p (p.id)}
						<a class="print" href={resolve('/prints')}>
							<span class="dot" style:background={p.color ? '#' + p.color.slice(0, 6) : 'var(--track)'}></span>
							<span class="nm"><b>{p.title}</b><small>{day(p)}{p.filament_type ? ' · ' + p.filament_type : ''} · {result(p)}</small></span>
							<span class="g">{p.grams_used ?? p.grams} g</span>
						</a>
					{/each}
				</div>
			{/if}
		</section>
	{/if}
</div>

<style>
	.page { padding: 28px 32px 40px; max-width: 1240px; margin: 0 auto; width: 100%; overflow-y: auto; }
	header { display: flex; justify-content: space-between; align-items: flex-end; flex-wrap: wrap; gap: 12px; margin-bottom: 20px; }
	h1 { font-size: 34px; margin: 0; line-height: 1.1; letter-spacing: -0.02em; }
	h2 { font-size: 15px; margin: 0 0 10px; }
	header p { margin: 6px 0 0; font-size: 13.5px; }
	.dim { color: var(--text-dim); }
	.pad { padding: 14px 0; }
	.banner { padding: 8px 12px; border-radius: var(--radius); background: var(--danger-wash); color: var(--danger); font-size: 13px; }
	.btn { display: inline-flex; align-items: center; padding: 9px 16px; border-radius: var(--radius); font-size: 13px; font-weight: 600; min-height: 38px; text-decoration: none; }
	.btn.ghost { border: 1px solid var(--border-strong); color: var(--text); }
	.btn:hover { border-color: var(--text); }
	.stats { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); background: var(--rail-bg); color: #e7efe9; border-radius: var(--radius-xl); margin-bottom: 18px; overflow: hidden; }
	.stat { padding: 18px 22px; border-right: 1px solid rgba(255, 255, 255, 0.14); }
	.stat:last-child { border-right: 0; }
	.l { font-size: 12.5px; opacity: 0.75; }
	.v { font: 700 30px/1.15 var(--font-display); letter-spacing: -0.02em; margin-top: 2px; color: #c5ef3c; }
	.stat.alert .v { color: #ffb4a6; }
	.d { font-size: 12.5px; opacity: 0.75; margin-top: 2px; }
	.cols { display: grid; grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr); gap: 18px; margin-bottom: 18px; }
	.card { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-xl); padding: 18px 20px; }
	ul { list-style: none; margin: 0; padding: 0; }
	.low, .print { display: flex; align-items: center; gap: 12px; padding: 9px 6px; border-radius: var(--radius-md); color: inherit; text-decoration: none; }
	.low:hover, .print:hover { background: var(--accent-wash-soft); }
	li + li .low { border-top: 1px solid var(--border-soft); }
	.nm { display: flex; flex-direction: column; min-width: 0; flex: 1; }
	.nm b { font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.nm small { color: var(--text-dim); font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.g { font-weight: 600; white-space: nowrap; }
	.g.out { color: var(--danger); }
	.bar { display: grid; grid-template-columns: 70px 1fr 74px; align-items: center; gap: 10px; padding: 6px 0; font-size: 13px; }
	.track { height: 10px; border-radius: 5px; background: var(--track); overflow: hidden; }
	.fill { display: block; height: 100%; border-radius: 5px; background: var(--accent); }
	.n { text-align: right; color: var(--text-2); }
	.rowhead { display: flex; justify-content: space-between; align-items: baseline; }
	.rowhead a { font-size: 13px; }
	@media (max-width: 860px) { .rowhead a { display: inline-flex; align-items: center; min-height: 44px; padding: 0 8px; } }
	.prints { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 6px 14px; }
	.dot { width: 28px; height: 28px; border-radius: 50%; border: 1px solid var(--swatch-border); flex: none; object-fit: cover; }
	.ideas { margin-bottom: 18px; }
	.idea { display: flex; align-items: center; min-width: 0; }
	.idea .print { flex: 1; min-width: 0; }
	.star { min-width: 44px; min-height: 44px; border: 1px solid var(--border-strong); border-radius: 50%; background: none; cursor: pointer; filter: grayscale(1); }
	.star.on { filter: none; background: var(--accent-wash); }
	.lasts { margin-top: 16px; }
	.last { display: flex; justify-content: space-between; gap: 10px; padding: 5px 0; font-size: 13px; }
	.ideas .prints { margin-top: 12px; }
	a:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
	@media (max-width: 860px) { .page { padding: 18px 14px 32px; } .stats { grid-template-columns: repeat(2, 1fr); } .cols { grid-template-columns: 1fr; } }
</style>

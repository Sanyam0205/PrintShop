<script lang="ts">
	import { resolve } from '$app/paths';
	import { ideasFetch, type Idea } from '$components/AddIdea.svelte';

	type Order = {
		id: number;
		customer: string;
		item: string;
		colour: string;
		channel: string;
		qty: number;
		price: number | null;
		cost: number | null;
		due: string;
		paid: boolean;
		status: string;
		done_at: string;
	};
	type Summary = {
		sales: number;
		revenue: number;
		profit: number;
		costed: number;
		unpaid: number;
		best: [string, number][];
		channels: [string, number][];
	};

	// The orders API sits next to the ideas API on the bot, so it shares the /ideas-api proxy.
	const api = resolve('/').replace(/\/$/, '') + '/ideas-api/orders';
	const blank = () => ({ item: '', customer: '', colour: '', channel: '', qty: 1, price: '', cost: '', due: '', paid: false, sold: false });
	const rupees = (n: number) => new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(n);

	let orders = $state<Order[]>([]);
	let summary = $state<Summary | null>(null);
	let ideas = $state<Idea[]>([]);
	let form = $state(blank());
	let loading = $state(true);
	let error = $state('');

	async function call(url: string, body?: unknown) {
		const res = await fetch(url, body === undefined ? undefined : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
		const data = await res.json().catch(() => ({}));
		if (!res.ok) throw new Error(data.error ?? `HTTP ${res.status}`);
		return data;
	}

	async function load() {
		try {
			const data = await call(api);
			orders = data.orders;
			summary = data.summary;
			error = '';
		} catch (e) {
			error = e instanceof Error ? e.message : String(e);
		}
		loading = false;
	}
	$effect(() => {
		void load();
		// Only used to suggest item names and costs, so a failure here is not worth an error.
		ideasFetch().then((d) => (ideas = d.ideas), () => {});
	});

	async function send(path: string, body: unknown): Promise<boolean> {
		try {
			await call(api + path, body);
			await load();
			return true;
		} catch (e) {
			error = e instanceof Error ? e.message : String(e);
			return false;
		}
	}

	async function add() {
		const { sold, ...body } = form;
		// Fill the cost from the matching idea if it was left empty.
		const each = ideas.find((i) => i.name.toLowerCase() === body.item.trim().toLowerCase())?.calc?.cost;
		const cost = body.cost === '' && each != null ? Math.round(each * body.qty * 100) / 100 : body.cost;
		if (await send('', { ...body, cost, status: sold ? 'done' : 'open' })) form = blank();
	}

	const open = $derived(orders.filter((o) => o.status === 'open').sort((a, b) => (a.due || '9999').localeCompare(b.due || '9999')));
	const sold = $derived(orders.filter((o) => o.status === 'done'));
	const today = new Date().toLocaleDateString('en-CA'); // YYYY-MM-DD, local time
</script>

<svelte:head><title>Orders</title></svelte:head>

<div class="page">
	<h1>Orders</h1>
	<p class="dim">Customer orders and what you have sold.</p>

	<form
		class="card"
		onsubmit={(e) => {
			e.preventDefault();
			void add();
		}}
	>
		<label>Item <input required maxlength="200" list="idea-names" bind:value={form.item} /></label>
		<datalist id="idea-names">{#each ideas as i (i.id)}<option value={i.name}></option>{/each}</datalist>
		<label>Customer <input maxlength="200" bind:value={form.customer} /></label>
		<label>Colour <input maxlength="200" bind:value={form.colour} /></label>
		<label>Sold on <input maxlength="200" list="channels" bind:value={form.channel} /></label>
		<datalist id="channels"><option value="Instagram"></option><option value="Local"></option><option value="eBay"></option></datalist>
		<label class="short">Quantity <input type="number" min="1" step="1" required bind:value={form.qty} /></label>
		<label class="short">Total price ₹ <input type="number" min="0" step="any" bind:value={form.price} /></label>
		<label class="short">Total cost ₹ <input type="number" min="0" step="any" bind:value={form.cost} /></label>
		<label>Due date <input type="date" bind:value={form.due} /></label>
		<label class="check"><input type="checkbox" bind:checked={form.paid} /> Paid</label>
		<label class="check"><input type="checkbox" bind:checked={form.sold} /> Already delivered</label>
		<button class="primary" type="submit">Add</button>
	</form>

	{#if error}<p class="banner" role="alert">{error}</p>{/if}
	{#if loading}<p class="dim">Loading…</p>{/if}

	{#if summary}
		<div class="stats">
			<div><span>Sales</span><b>{summary.sales}</b></div>
			<div><span>Revenue</span><b>{rupees(summary.revenue)}</b></div>
			<div><span>Profit{summary.costed < summary.sales ? ` (${summary.costed} with cost)` : ''}</span><b>{rupees(summary.profit)}</b></div>
			<div><span>Unpaid</span><b>{rupees(summary.unpaid)}</b></div>
		</div>
	{/if}

	{#snippet row(o: Order)}
		<li>
			<span class="nm">
				<b>{o.qty} × {o.item}</b>
				<small class:late={o.status === 'open' && o.due && o.due < today}>
					{[o.customer, o.colour, o.channel, o.status === 'done' ? `delivered ${o.done_at}` : o.due ? `due ${o.due}` : ''].filter(Boolean).join(' · ')}
				</small>
			</span>
			<span class="price">{o.price != null ? rupees(o.price) : ''}</span>
			<button type="button" class:on={o.paid} aria-pressed={o.paid} onclick={() => send(`/${o.id}`, { paid: !o.paid })}>{o.paid ? 'Paid' : 'Unpaid'}</button>
			{#if o.status === 'open'}
				<button type="button" onclick={() => send(`/${o.id}`, { status: 'done' })}>Delivered</button>
				<button type="button" onclick={() => send(`/${o.id}`, { status: 'cancelled' })}>Cancel</button>
			{:else}
				<button type="button" onclick={() => send(`/${o.id}`, { status: 'open' })}>Reopen</button>
			{/if}
		</li>
	{/snippet}

	<section class="card">
		<h2>Open orders</h2>
		<ul>{#each open as o (o.id)}{@render row(o)}{:else}<li class="dim">No open orders.</li>{/each}</ul>
	</section>

	<section class="card">
		<h2>Sales log</h2>
		<ul>{#each sold as o (o.id)}{@render row(o)}{:else}<li class="dim">Nothing sold yet.</li>{/each}</ul>
	</section>

	{#if summary && summary.best.length}
		<section class="card">
			<h2>Best sellers</h2>
			<ul>{#each summary.best as [item, qty] (item)}<li><span class="nm">{item}</span><b>{qty} sold</b></li>{/each}</ul>
			{#if summary.channels.length}
				<p class="dim">By place: {summary.channels.map(([c, v]) => `${c} ${rupees(v)}`).join(' · ')}</p>
			{/if}
		</section>
	{/if}
</div>

<style>
	.page { padding: 28px 32px 40px; max-width: 1240px; margin: 0 auto; width: 100%; overflow-y: auto; }
	h1 { font-size: 34px; margin: 0; line-height: 1.1; letter-spacing: -0.02em; }
	h2 { font-size: 15px; margin: 0 0 6px; }
	.dim { color: var(--text-dim); font-size: 13px; }
	.card { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-xl); padding: 16px 18px; margin: 16px 0; }
	form { display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end; }
	label { display: flex; flex-direction: column; gap: 3px; font-size: 12px; color: var(--text-dim); flex: 1 1 150px; }
	label.short { flex: 0 1 110px; }
	label.check { flex: none; flex-direction: row; align-items: center; min-height: 40px; font-size: 13px; }
	input:not([type='checkbox']) { width: 100%; min-height: 40px; padding: 6px 10px; border: 1px solid var(--border-strong); border-radius: var(--radius); background: var(--surface); color: var(--text); font: inherit; font-size: 14px; }
	button { min-height: 36px; padding: 6px 12px; border: 1px solid var(--border-strong); border-radius: var(--radius); background: none; color: var(--text); font: inherit; font-size: 13px; cursor: pointer; }
	button.primary, button.on { background: var(--accent-fill); color: var(--on-accent); border-color: transparent; font-weight: 600; }
	.stats { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); background: var(--rail-bg); color: #e7efe9; border-radius: var(--radius-xl); }
	.stats div { display: flex; flex-direction: column; padding: 14px 18px; }
	.stats span { font-size: 12.5px; opacity: 0.75; }
	.stats b { font: 700 24px/1.2 var(--font-display); color: #c5ef3c; }
	ul { list-style: none; margin: 0; padding: 0; }
	li { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; padding: 9px 0; }
	li + li { border-top: 1px solid var(--border-soft); }
	.nm { display: flex; flex-direction: column; flex: 1 1 200px; min-width: 0; overflow-wrap: anywhere; }
	.nm small { color: var(--text-dim); font-size: 12px; }
	.nm small.late { color: var(--danger); }
	.price { font-weight: 600; }
	.banner { padding: 8px 12px; border-radius: var(--radius); background: var(--danger-wash); color: var(--danger); font-size: 13px; }
	@media (max-width: 860px) { .page { padding: 18px 14px 32px; } .stats { grid-template-columns: repeat(2, 1fr); } button { min-height: 44px; } }
</style>

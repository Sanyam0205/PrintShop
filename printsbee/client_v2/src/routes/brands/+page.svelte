<script lang="ts">
	import Swatch from '$components/Swatch.svelte';
	import ConfirmDialog from '$components/ConfirmDialog.svelte';
	import { getJson } from '$lib/api/http';
	import { externalColors, externalDirection, type ExternalFilament } from '$lib/api/external';
	import { spoolSource } from '$lib/api/spoolSource';
	import { ui } from '$lib/stores/ui.svelte';
	import { toasts } from '$lib/stores/toasts.svelte';
	import { loadMaterials, COMMON_MATERIALS, type MaterialList } from '$lib/data/materials';
	import type { Filament, Vendor } from '$lib/types';

	let tab = $state<'catalog' | 'mine'>('catalog');
	// Order and narrow a list by filament type (PLA, PETG, ...). 'type' groups
	// under a heading per material; 'name' is one flat A-Z list.
	let sortBy = $state<'type' | 'name'>('type');
	let matFilter = $state<string>('all');
	const matRank = (m: string) => {
		const i = ['PLA', 'PETG', 'ABS', 'ASA', 'TPU', 'PC', 'PA'].indexOf(m.toUpperCase());
		return i < 0 ? 99 : i;
	};
	function materialsOf<T extends { material: string }>(items: T[]): string[] {
		return [...new Set(items.map((f) => f.material || 'Other'))].sort(
			(a, b) => matRank(a) - matRank(b) || a.localeCompare(b)
		);
	}
	function arrange<T extends { material: string; name: string }>(items: T[]): { title: string | null; items: T[] }[] {
		const list = items.filter((f) => matFilter === 'all' || (f.material || 'Other') === matFilter);
		const byName = (a: T, b: T) => a.name.localeCompare(b.name);
		if (sortBy === 'name') return [{ title: null, items: [...list].sort(byName) }];
		return materialsOf(list).map((mat) => ({
			title: mat,
			items: list.filter((f) => (f.material || 'Other') === mat).sort(byName)
		}));
	}

	// ---- Add from catalog -------------------------------------------------
	let catalog = $state<ExternalFilament[]>([]);
	let catalogLoading = $state(true);
	let catalogError = $state<string | null>(null);
	let have = $state<Record<string, string>>({}); // external id -> local filament id
	let brandQuery = $state('');
	let picked = $state<string | null>(null);
	let skip = $state<Record<string, boolean>>({}); // external id -> unticked
	let adding = $state<{ done: number; total: number } | null>(null);
	let filamentQuery = $state('');

	async function loadCatalog() {
		try {
			const [all, local] = await Promise.all([
				getJson<ExternalFilament[]>('/external/filament'),
				spoolSource.listFilaments(5000)
			]);
			catalog = all;
			indexLocal(local);
		} catch (e) {
			catalogError = e instanceof Error ? e.message : String(e);
		} finally {
			catalogLoading = false;
		}
	}
	function indexLocal(list: Filament[]) {
		const m: Record<string, string> = {};
		for (const f of list) if (f.externalId) m[f.externalId] = f.id;
		have = m;
	}
	$effect(() => {
		void loadCatalog();
	});

	const brands = $derived.by(() => {
		const m = new Map<string, ExternalFilament[]>();
		for (const f of catalog) (m.get(f.manufacturer) ?? m.set(f.manufacturer, []).get(f.manufacturer)!).push(f);
		return [...m.entries()].map(([name, items]) => ({ name, items })).sort((a, b) => a.name.localeCompare(b.name));
	});
	const shownBrands = $derived(
		brands.filter((b) => !brandQuery.trim() || b.name.toLowerCase().includes(brandQuery.trim().toLowerCase()))
	);
	const brand = $derived(brands.find((b) => b.name === picked));
	const brandItems = $derived(
		(brand?.items ?? []).filter((f) => {
			const q = filamentQuery.trim().toLowerCase();
			return !q || `${f.name} ${f.material}`.toLowerCase().includes(q);
		})
	);
	const brandGroups = $derived(arrange(brandItems));
	const brandMats = $derived(materialsOf(brand?.items ?? []));
	const toAdd = $derived((brand?.items ?? []).filter((f) => !have[f.id] && !skip[f.id]));
	const haveCount = $derived((brand?.items ?? []).filter((f) => have[f.id]).length);

	function pick(name: string) {
		picked = name;
		// On a phone the detail panel sits below the list, so bring it into view.
		if (innerWidth <= 860) setTimeout(() => document.querySelector('.detail')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 0);
		matFilter = 'all';
		skip = {};
		filamentQuery = '';
	}
	function setAll(on: boolean) {
		const s: Record<string, boolean> = {};
		if (!on) for (const f of brand?.items ?? []) s[f.id] = true;
		skip = s;
	}

	async function addSelected() {
		const list = toAdd;
		if (!list.length) return;
		adding = { done: 0, total: list.length };
		let failed = 0;
		for (const ext of list) {
			try {
				const f = await spoolSource.importExternalFilament(ext);
				have[ext.id] = f.id;
			} catch {
				failed++;
			}
			adding = { done: adding.done + 1, total: adding.total };
		}
		adding = null;
		if (failed) toasts.error(`${failed} filament${failed === 1 ? '' : 's'} could not be added.`);
		else toasts.success(`Added ${list.length} filament${list.length === 1 ? '' : 's'}. Add spools as you buy them.`);
	}

	// ---- My brands ----------------------------------------------------------
	let vendors = $state<Vendor[]>([]);
	let vendorId = $state<string | null>(null);
	let vFilaments = $state<Filament[]>([]);
	let spoolCount = $state<Record<string, number>>({});
	let ticked = $state<Record<string, boolean>>({});
	let mineLoading = $state(false);
	let confirm = $state<null | 'spools' | 'filaments' | 'brand'>(null);
	let busy = $state(false);

	async function loadVendors() {
		vendors = await spoolSource.listVendors();
	}
	$effect(() => {
		if (tab === 'mine') void loadVendors();
	});
	async function openVendor(id: string) {
		vendorId = id;
		matFilter = 'all';
		ticked = {};
		await reloadVendor();
	}
	async function reloadVendor() {
		if (!vendorId) return;
		mineLoading = true;
		try {
			const list = await spoolSource.listFilamentsByVendor(vendorId);
			const counts = await Promise.all(list.map((f) => spoolSource.countSpoolsOfFilament(f.id)));
			vFilaments = list;
			spoolCount = Object.fromEntries(list.map((f, i) => [f.id, counts[i]]));
		} finally {
			mineLoading = false;
		}
	}
	const vendor = $derived(vendors.find((v) => v.id === vendorId));
	const vGroups = $derived(arrange(vFilaments));
	const vMats = $derived(materialsOf(vFilaments));
	const selected = $derived(vFilaments.filter((f) => ticked[f.id]));
	const selSpools = $derived(selected.reduce((a, f) => a + (spoolCount[f.id] ?? 0), 0));
	const allSpools = $derived(vFilaments.reduce((a, f) => a + (spoolCount[f.id] ?? 0), 0));

	function tickAll(on: boolean) {
		ticked = on ? Object.fromEntries(vFilaments.map((f) => [f.id, true])) : {};
	}

	async function removeSpoolsOf(list: Filament[]) {
		for (const f of list) {
			const spools = await getJson<{ id: number }[]>('/spool', {
				'filament.id': f.id,
				allow_archived: 'true',
				limit: 1000
			});
			for (const s of spools) await spoolSource.deleteSpool(s.id);
		}
	}
	async function run() {
		const what = confirm;
		busy = true;
		try {
			if (what === 'spools') {
				await removeSpoolsOf(selected);
				toasts.success(`Removed ${selSpools} spool${selSpools === 1 ? '' : 's'}.`);
			} else if (what === 'filaments') {
				await removeSpoolsOf(selected);
				for (const f of selected) await spoolSource.deleteFilament(f.id);
				toasts.success(`Removed ${selected.length} filament${selected.length === 1 ? '' : 's'}.`);
			} else if (what === 'brand' && vendor) {
				await removeSpoolsOf(vFilaments);
				for (const f of vFilaments) await spoolSource.deleteFilament(f.id);
				await spoolSource.deleteVendor(vendor.id);
				toasts.success(`Removed ${vendor.name} and everything under it.`);
				vendorId = null;
				vFilaments = [];
			}
			ticked = {};
			confirm = null;
			await loadVendors();
			await reloadVendor();
			indexLocal(await spoolSource.listFilaments(5000));
		} catch (e) {
			toasts.error(e instanceof Error ? e.message : String(e));
		} finally {
			busy = false;
		}
	}

	// ---- New brand / new filament (anything not in the catalog) -------------
	let newBrandOpen = $state(false);
	let newBrandName = $state('');
	let newFilOpen = $state(false);
	let nfName = $state('');
	let nfMaterial = $state('PLA');
	let nfColor = $state('#808080');
	let nfWeight = $state('1000');
	let nfDiameter = $state('1.75');
	let nfPrice = $state('');
	let mats = $state<MaterialList | null>(null);
	let creating = $state(false);
	$effect(() => {
		if (newFilOpen && !mats) loadMaterials().then((l) => (mats = l)).catch(() => {});
	});
	const matNames = $derived(
		mats?.names.length ? mats.names : COMMON_MATERIALS.map((x) => x.name)
	);

	async function createBrand() {
		const name = newBrandName.trim();
		if (!name) return;
		creating = true;
		try {
			const id = await spoolSource.getOrCreateVendor(name);
			await loadVendors();
			newBrandName = '';
			newBrandOpen = false;
			tab = 'mine';
			if (id !== undefined) await openVendor(String(id));
			toasts.success(`Brand ${name} is ready. Add its filaments below.`);
		} catch (e) {
			toasts.error(e instanceof Error ? e.message : String(e));
		} finally {
			creating = false;
		}
	}
	async function createFilament() {
		if (!vendor || !nfName.trim() || !nfMaterial.trim()) return;
		creating = true;
		try {
			const key = nfMaterial.trim().toLowerCase();
			const density =
				mats?.specs[key]?.density ?? COMMON_MATERIALS.find((x) => x.name.toLowerCase() === key)?.density ?? 1.24;
			await spoolSource.createFilament({
				name: nfName.trim(),
				vendorName: vendor.name,
				material: nfMaterial.trim(),
				density,
				diameter: Number(nfDiameter) || 1.75,
				weight: Number(nfWeight) || 1000,
				colors: [nfColor],
				price: nfPrice ? Number(nfPrice) : undefined
			});
			toasts.success(`Added ${nfName.trim()} to ${vendor.name}.`);
			nfName = '';
			newFilOpen = false;
			await reloadVendor();
		} catch (e) {
			toasts.error(e instanceof Error ? e.message : String(e));
		} finally {
			creating = false;
		}
	}
	const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? '' : 's'}`;
	const dialog = $derived.by(() => {
		if (confirm === 'spools')
			return { title: 'Remove spools', label: `Remove ${plural(selSpools, 'spool')}`, lines: [`This deletes ${plural(selSpools, 'spool')} of the ${plural(selected.length, 'ticked filament')}. The filaments stay in your library.`, 'Spool history for these spools is lost. This cannot be undone.'] };
		if (confirm === 'filaments')
			return { title: 'Remove filaments', label: `Remove ${plural(selected.length, 'filament')}`, lines: [`This deletes ${plural(selected.length, 'filament')} and their ${plural(selSpools, 'spool')}.`, 'This cannot be undone.'] };
		return { title: `Remove ${vendor?.name ?? 'brand'}`, label: 'Remove brand and everything', lines: [`This deletes the brand, its ${plural(vFilaments.length, 'filament')} and ${plural(allSpools, 'spool')}.`, 'Printed history keeps its record, but the grams can no longer be deducted from these spools. This cannot be undone.'] };
	});
</script>

<svelte:head><title>Brands</title></svelte:head>

{#snippet typeBar(mats: string[])}
	<div class="typebar">
		<div class="chips" role="group" aria-label="Filter by filament type">
			<button class="chip" class:on={matFilter === 'all'} aria-pressed={matFilter === 'all'} onclick={() => (matFilter = 'all')}>All types</button>
			{#each mats as mat (mat)}
				<button class="chip" class:on={matFilter === mat} aria-pressed={matFilter === mat} onclick={() => (matFilter = mat)}>{mat}</button>
			{/each}
		</div>
		<label class="sortsel">Sort
			<select bind:value={sortBy}>
				<option value="type">By type, then name</option>
				<option value="name">By name</option>
			</select>
		</label>
	</div>
{/snippet}

<div class="page">
	<header>
		<h1>Brands</h1>
		<p class="dim">Add a whole manufacturer's range in one go, then add spools as you buy them. Or clear a brand out.</p>
		<div class="tabs" role="tablist">
			<button role="tab" aria-selected={tab === 'catalog'} class:on={tab === 'catalog'} onclick={() => ((tab = 'catalog'), (matFilter = 'all'))}>Add from catalog</button>
			<button role="tab" aria-selected={tab === 'mine'} class:on={tab === 'mine'} onclick={() => ((tab = 'mine'), (matFilter = 'all'))}>My brands</button>
		</div>
	</header>

	{#if tab === 'catalog'}
		{#if catalogLoading}<p class="dim">Loading the catalog…</p>
		{:else if catalogError}<p class="bad">Could not load the catalog: {catalogError}</p>
		{:else}
			<div class="cols">
				<aside class="list">
					<input type="search" placeholder="Find a brand ({brands.length})" bind:value={brandQuery} aria-label="Find a brand" />
					<button class="link notlisted" onclick={() => { tab = 'mine'; newBrandOpen = true; }}>Brand not listed? Create it</button>
					<ul>
						{#each shownBrands as b (b.name)}
							<li>
								<button class="item" class:on={picked === b.name} onclick={() => pick(b.name)}>
									<span>{b.name}</span><small>{b.items.filter((f) => have[f.id]).length}/{b.items.length}</small>
								</button>
							</li>
						{:else}<li class="dim pad">No brand matches.</li>{/each}
					</ul>
				</aside>
				<section class="detail">
					{#if !brand}
						<p class="dim empty">Pick a brand on the left to see its filaments.</p>
					{:else}
						<div class="bar">
							<div>
								<h2>{brand.name}</h2>
								<p class="dim">{brand.items.length} filaments in the catalog, {haveCount} already in your library.</p>
							</div>
							<button class="btn" disabled={!toAdd.length || !!adding} onclick={addSelected}>
								{adding ? `Adding ${adding.done}/${adding.total}…` : toAdd.length ? `Add ${toAdd.length} to my library` : 'Everything is added'}
							</button>
						</div>
						<div class="bar2">
							<input type="search" placeholder="Filter this brand" bind:value={filamentQuery} aria-label="Filter filaments" />
							<button class="link" onclick={() => setAll(true)}>Tick all</button>
							<button class="link" onclick={() => setAll(false)}>Untick all</button>
						</div>
						{@render typeBar(brandMats)}
						<div class="rows">
							{#each brandGroups as g (g.title ?? 'all')}
								{#if g.title}<h3 class="grp">{g.title} <small>{g.items.length}</small></h3>{/if}
								<ul>
									{#each g.items as f (f.id)}
										<li class="row">
											<label>
												<input type="checkbox" checked={!!have[f.id] || !skip[f.id]} disabled={!!have[f.id]} onchange={(e) => (skip[f.id] = !e.currentTarget.checked)} />
												<Swatch colors={externalColors(f)} direction={externalDirection(f)} size={22} />
												<span class="nm">{f.name}</span>
												<span class="dim">{g.title ? '' : f.material + ' · '}{f.weight} g</span>
											</label>
											{#if have[f.id]}
												<button class="btn ghost sm" onclick={() => ui.openAddModal(have[f.id])}>Add spool</button>
											{/if}
										</li>
									{/each}
								</ul>
							{:else}<p class="dim pad">Nothing matches.</p>{/each}
						</div>
					{/if}
				</section>
			</div>
		{/if}
	{:else}
		<div class="cols">
			<aside class="list">
				{#if newBrandOpen}
					<form class="inline" onsubmit={(e) => { e.preventDefault(); void createBrand(); }}>
						<input type="text" placeholder="Brand name" bind:value={newBrandName} aria-label="Brand name" required />
						<div class="inline-row">
							<button class="btn sm" type="submit" disabled={creating || !newBrandName.trim()}>Create brand</button>
							<button class="btn ghost sm" type="button" onclick={() => (newBrandOpen = false)}>Cancel</button>
						</div>
					</form>
				{:else}
					<button class="btn ghost newbtn" onclick={() => (newBrandOpen = true)}>+ New brand</button>
				{/if}
				<ul>
					{#each vendors as v (v.id)}
						<li><button class="item" class:on={vendorId === v.id} onclick={() => openVendor(v.id)}><span>{v.name}</span></button></li>
					{:else}<li class="dim pad">No brands in your library yet.</li>{/each}
				</ul>
			</aside>
			<section class="detail">
				{#if !vendor}
					<p class="dim empty">Pick a brand to manage its filaments and spools.</p>
				{:else}
					<div class="bar">
						<div>
							<h2>{vendor.name}</h2>
							<p class="dim">{plural(vFilaments.length, 'filament')}, {plural(allSpools, 'spool')} in stock</p>
						</div>
						<div class="acts">
							<button class="btn" onclick={() => (newFilOpen = !newFilOpen)}>+ New filament</button>
							<button class="btn danger" onclick={() => (confirm = 'brand')} disabled={mineLoading}>Remove brand…</button>
						</div>
					</div>
					{#if newFilOpen}
						<form class="nf" onsubmit={(e) => { e.preventDefault(); void createFilament(); }}>
							<label>Name<input type="text" bind:value={nfName} placeholder="e.g. Silk Gold" required /></label>
							<label>Type
								<input type="text" list="mat-names" bind:value={nfMaterial} required />
								<datalist id="mat-names">{#each matNames as n (n)}<option value={n}></option>{/each}</datalist>
							</label>
							<label>Colour<input type="color" bind:value={nfColor} class="clr" /></label>
							<label>Weight (g)<input type="number" min="1" step="1" bind:value={nfWeight} /></label>
							<label>Diameter (mm)<input type="number" min="1" step="0.05" bind:value={nfDiameter} /></label>
							<label>Price (₹)<input type="number" min="0" step="1" bind:value={nfPrice} placeholder="optional" /></label>
							<div class="inline-row">
								<button class="btn" type="submit" disabled={creating || !nfName.trim() || !nfMaterial.trim()}>Add filament</button>
								<button class="btn ghost" type="button" onclick={() => (newFilOpen = false)}>Cancel</button>
							</div>
						</form>
					{/if}
					<div class="bar2">
						<button class="link" onclick={() => tickAll(true)}>Tick all</button>
						<button class="link" onclick={() => tickAll(false)}>Untick all</button>
						<span class="dim">{selected.length} ticked</span>
						<span class="grow"></span>
						<button class="btn ghost sm" disabled={!selSpools} onclick={() => (confirm = 'spools')}>Remove spools ({selSpools})</button>
						<button class="btn ghost sm danger-t" disabled={!selected.length} onclick={() => (confirm = 'filaments')}>Remove filaments ({selected.length})</button>
					</div>
					{@render typeBar(vMats)}
					<div class="rows">
						{#each vGroups as g (g.title ?? 'all')}
							{#if g.title}<h3 class="grp">{g.title} <small>{g.items.length}</small></h3>{/if}
							<ul>
								{#each g.items as f (f.id)}
									<li class="row">
										<label>
											<input type="checkbox" checked={!!ticked[f.id]} onchange={(e) => (ticked[f.id] = e.currentTarget.checked)} />
											<Swatch colors={f.colors} direction={f.multiColorDirection} size={22} />
											<span class="nm">{f.name}</span>
											<span class="dim">{g.title ? '' : f.material}</span>
										</label>
										<span class="cnt">{plural(spoolCount[f.id] ?? 0, 'spool')}</span>
										<button class="btn ghost sm" onclick={() => ui.openAddModal(f.id)}>Add spool</button>
									</li>
								{/each}
							</ul>
						{:else}<p class="dim pad">{mineLoading ? 'Loading…' : 'No filaments under this brand.'}</p>{/each}
					</div>
				{/if}
			</section>
		</div>
	{/if}
</div>

<ConfirmDialog
	open={confirm !== null}
	title={dialog.title}
	lines={dialog.lines}
	confirmLabel={dialog.label}
	onconfirm={run}
	onclose={() => (confirm = null)}
	{busy}
/>

<style>
	.page { padding: 28px 32px 40px; max-width: 1240px; margin: 0 auto; width: 100%; overflow-y: auto; }
	h1 { font-size: 34px; margin: 0; letter-spacing: -0.02em; line-height: 1.1; }
	h2 { font-size: 20px; margin: 0; }
	header p { margin: 6px 0 14px; }
	.dim { color: var(--text-dim); }
	.bad { color: var(--danger); }
	.tabs { display: flex; gap: 6px; margin-bottom: 18px; }
	.tabs button, .link { background: none; border: 1px solid var(--border-strong); color: var(--text-2); border-radius: 999px; padding: 6px 16px; cursor: pointer; font-size: 13px; min-height: 34px; }
	.tabs button.on { background: var(--text); color: var(--bg); border-color: var(--text); font-weight: 600; }
	.link { border: 0; padding: 4px 6px; color: var(--accent-link); min-height: 0; }
	.cols { display: grid; grid-template-columns: 280px minmax(0, 1fr); gap: 18px; align-items: start; }
	.list, .detail { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-xl); padding: 12px; }
	.list ul { list-style: none; margin: 8px 0 0; padding: 0; max-height: 62vh; overflow-y: auto; }
	input[type='search'] { width: 100%; background: var(--input-bg); color: var(--text); border: 1px solid var(--border-input); border-radius: var(--radius-md); padding: 8px 12px; min-height: 38px; font-size: 13.5px; }
	.item { all: unset; box-sizing: border-box; display: flex; justify-content: space-between; gap: 8px; width: 100%; padding: 9px 12px; border-radius: var(--radius-md); cursor: pointer; }
	.item:hover { background: var(--accent-wash-soft); }
	.item.on { background: var(--accent-fill); color: var(--on-accent); font-weight: 600; }
	.item small { opacity: 0.8; }
	.item:focus-visible, button:focus-visible, input:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
	.newbtn { width: 100%; margin-bottom: 6px; }
	.inline { display: grid; gap: 8px; margin-bottom: 8px; }
	.inline-row { display: flex; gap: 8px; flex-wrap: wrap; }
	.acts { display: flex; gap: 8px; flex-wrap: wrap; }
	.notlisted { display: block; margin-top: 6px; padding: 4px 2px; }
	.nf { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 12px; align-items: end; padding: 14px; margin-bottom: 12px; background: var(--surface-2); border: 1px solid var(--border); border-radius: var(--radius-lg); }
	.nf label { display: grid; gap: 4px; font-size: 12px; color: var(--text-dim); }
	.nf input, .inline input[type='text'] { background: var(--input-bg); color: var(--text); border: 1px solid var(--border-input); border-radius: var(--radius); padding: 8px 10px; min-height: 38px; font-size: 13.5px; width: 100%; }
	.nf .clr { padding: 2px; height: 38px; cursor: pointer; }
	.nf .inline-row { grid-column: 1 / -1; }
	.pad { padding: 10px 12px; }
	.empty { padding: 40px 12px; text-align: center; }
	.detail { padding: 18px; }
	.bar { display: flex; justify-content: space-between; align-items: flex-start; gap: 14px; flex-wrap: wrap; margin-bottom: 14px; }
	.bar p { margin: 4px 0 0; font-size: 13px; }
	.bar2 { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 8px; }
	.bar2 input[type='search'] { width: 260px; }
	.grow { flex: 1; }
	.rows { max-height: 58vh; overflow-y: auto; border-top: 1px solid var(--border); }
	.rows ul { list-style: none; margin: 0; padding: 0; }
	.grp { position: sticky; top: 0; z-index: 1; margin: 0; padding: 8px 4px 6px; font: 700 13px var(--font-display); letter-spacing: 0.04em; background: var(--surface); border-bottom: 1px solid var(--border); }
	.grp small { font-weight: 500; color: var(--text-dim); }
	.typebar { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; margin: 6px 0 10px; }
	.chips { display: flex; gap: 6px; flex-wrap: wrap; }
	.chip { background: none; border: 1px solid var(--border-strong); color: var(--text-2); border-radius: 999px; padding: 4px 12px; font-size: 12.5px; cursor: pointer; min-height: 30px; }
	.chip.on { background: var(--text); color: var(--bg); border-color: var(--text); font-weight: 600; }
	.sortsel { display: flex; align-items: center; gap: 8px; font-size: 12.5px; color: var(--text-dim); }
	.sortsel select { background: var(--input-bg); color: var(--text); border: 1px solid var(--border-input); border-radius: var(--radius); padding: 5px 8px; min-height: 32px; }
	.row { display: flex; align-items: center; gap: 12px; padding: 8px 4px; border-bottom: 1px solid var(--border-soft); }
	.row label { display: flex; align-items: center; gap: 10px; flex: 1; min-width: 0; cursor: pointer; }
	.nm { font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
	.cnt { font-size: 12.5px; color: var(--text-muted); white-space: nowrap; }
	.btn { padding: 9px 16px; border-radius: var(--radius); border: 0; background: var(--accent-fill); color: var(--on-accent); font-weight: 600; cursor: pointer; font-size: 13px; min-height: 38px; }
	.btn:hover:not(:disabled) { background: var(--accent-fill-hover); }
	.btn:disabled { opacity: 0.5; cursor: default; }
	.btn.ghost { background: none; color: var(--text); border: 1px solid var(--border-strong); }
	.btn.sm { padding: 5px 12px; min-height: 32px; }
	.btn.danger { background: var(--danger); color: #fff; }
	.btn.danger-t { color: var(--danger); border-color: var(--danger); }
	@media (max-width: 860px) { .page { padding: 18px 14px 32px; } .cols { grid-template-columns: 1fr; } .link, .chip, .tabs button { min-height: 44px; } }
</style>

<script lang="ts">
	// "My brands and filaments": the library organised as brand, then filament type,
	// the same way the Brands page is. Shared by the add-spool and change-filament
	// dialogs so every place that picks a filament shows the same tidy list.
	import { resolve } from '$app/paths';
	import Swatch from './Swatch.svelte';
	import { inventory } from '$lib/stores/inventory.svelte';
	import { weightAuto } from '$lib/utils/format';
	import type { Filament } from '$lib/types';

	interface Props {
		library: Filament[];
		query: string;
		onpick: (f: Filament) => void;
		/** Highlighted as the pending choice. */
		selectedId?: string;
		/** Shown as "current" and not pickable. */
		currentId?: string;
		/** Called when the user follows the Manage brands link. */
		onleave?: () => void;
	}

	let { library, query, onpick, selectedId, currentId, onleave }: Props = $props();

	let folded = $state<Record<string, boolean>>({});
	const rank = (x: string) => {
		const i = ['PLA', 'PETG', 'ABS', 'ASA', 'TPU', 'PC', 'PA'].indexOf(x.toUpperCase());
		return i < 0 ? 99 : i;
	};

	let groups = $derived.by(() => {
		const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
		const brands = new Map<string, Map<string, Filament[]>>();
		for (const f of library) {
			const v = inventory.vendorById(f.vendorId)?.name ?? 'No manufacturer';
			const hay = `${v} ${f.name} ${f.material}`.toLowerCase();
			if (!words.every((w) => hay.includes(w))) continue;
			const mats = brands.get(v) ?? new Map<string, Filament[]>();
			const mat = f.material || 'Other';
			mats.set(mat, [...(mats.get(mat) ?? []), f]);
			brands.set(v, mats);
		}
		return [...brands.entries()]
			.sort((a, b) => a[0].localeCompare(b[0]))
			.map(([brand, mats]) => ({
				brand,
				count: [...mats.values()].reduce((n, l) => n + l.length, 0),
				mats: [...mats.entries()]
					.sort((a, b) => rank(a[0]) - rank(b[0]) || a[0].localeCompare(b[0]))
					.map(([mat, items]) => ({ mat, items: [...items].sort((a, b) => a.name.localeCompare(b.name)) }))
			}));
	});
</script>

<div class="hdr">
	<span>My brands and filaments</span>
	<a href={resolve('/brands')} onclick={onleave}>Manage brands</a>
</div>
{#each groups as b (b.brand)}
	<button class="brand" aria-expanded={!folded[b.brand] || !!query.trim()} onclick={() => (folded[b.brand] = !folded[b.brand])}>
		<span>{b.brand}</span><small>{b.count}</small>
	</button>
	{#if !folded[b.brand] || query.trim()}
		{#each b.mats as g (g.mat)}
			<div class="type">{g.mat}</div>
			{#each g.items as f (f.id)}
				<button class="item" class:sel={selectedId === f.id} disabled={currentId === f.id} onclick={() => onpick(f)}>
					<Swatch colors={f.colors} direction={f.multiColorDirection} size={18} radius={5} />
					<span class="name">{f.name}</span>
					{#if f.weight}<span class="w">{weightAuto(f.weight)}</span>{/if}
					{#if currentId === f.id}<span class="cur">Current</span>{/if}
				</button>
			{/each}
		{/each}
	{/if}
{:else}
	<div class="note">
		{library.length ? 'Nothing in your library matches.' : 'Your library is empty. Add a brand on the Brands page first.'}
	</div>
{/each}

<style>
	.hdr { display: flex; justify-content: space-between; padding: 8px 14px; font-size: 10.5px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--text-muted); }
	.hdr a { text-transform: none; letter-spacing: 0; font-size: 11.5px; color: var(--accent-link); }
	.brand { all: unset; box-sizing: border-box; display: flex; justify-content: space-between; width: 100%; padding: 8px 14px; cursor: pointer; font: 700 13px var(--font-display); background: var(--surface); border-top: 1px solid var(--border-soft); position: sticky; top: 0; z-index: 1; }
	.brand small { color: var(--text-dim); font-weight: 500; }
	.type { padding: 6px 14px 2px 18px; font-size: 11px; font-weight: 700; letter-spacing: 0.06em; text-transform: uppercase; color: var(--text-muted); }
	.item { all: unset; box-sizing: border-box; display: flex; align-items: center; gap: 10px; width: 100%; padding: 7px 14px 7px 18px; cursor: pointer; }
	.item:hover:not(:disabled), .item.sel { background: var(--accent-wash); }
	.item:disabled { opacity: 0.55; cursor: default; }
	.name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 13px; }
	.w, .cur { font-size: 11.5px; color: var(--text-dim); white-space: nowrap; }
	.brand:focus-visible, .item:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
	.note { padding: 16px 14px; font-size: 12.5px; color: var(--text-dim); text-align: center; }
</style>

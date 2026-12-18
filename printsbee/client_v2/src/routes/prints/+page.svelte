<script lang="ts">
	import { resolve } from '$app/paths';
	import { API_BASE } from '$lib/api/config';

	type Status = {
		dry_run: boolean;
		poll_seconds: number;
		printer: string;
		loaded_location: string;
		last_poll: string | null;
		last_error: string | null;
		auth_expired: boolean;
		token_present: boolean;
	};
	type Print = {
		id: string;
		title: string;
		grams: number;
		status: string;
		spool_id: number | null;
		outcome: string;
		seen_at: string;
		grams_used: number | null;
		end_time: string | null;
		filament_type: string | null;
		color: string | null;
	};
	type Spool = {
		id: number;
		location?: string | null;
		remaining_weight?: number | null;
		filament?: { name?: string | null; material?: string | null; vendor?: { name?: string | null } | null };
	};
	type Files = {
		loading: boolean;
		error: string | null;
		file3mf: string | null;
		file3mfError: string | null;
		files: { name: string; url: string }[];
		listed: boolean;
	};
	type Form = { spool: string; grams: string; deduct: boolean; busy: boolean; msg: string | null; ok: boolean };

	const bridge = resolve('/').replace(/\/$/, '') + '/bridge-api';

	let status = $state<Status | null>(null);
	let prints = $state<Print[]>([]);
	let spools = $state<Spool[]>([]);
	let error = $state<string | null>(null);
	let loading = $state(true);

	let filter = $state<'all' | 'review' | 'deducted' | 'none'>('all');
	let query = $state('');
	let open = $state<string | null>(null);
	let forms = $state<Record<string, Form>>({});
	let files = $state<Record<string, Files>>({});

	async function load() {
		try {
			const [s, p, sp] = await Promise.all([
				fetch(`${bridge}/status`),
				fetch(`${bridge}/prints?limit=200`),
				fetch(`${API_BASE}/spool?allow_archived=false&limit=200`)
			]);
			if (!s.ok || !p.ok) throw new Error(`Bridge answered ${s.status}/${p.status}`);
			status = await s.json();
			prints = (await p.json()).prints;
			if (sp.ok) spools = await sp.json();
			error = null;
		} catch (e) {
			error = e instanceof Error ? e.message : String(e);
		} finally {
			loading = false;
		}
	}

	$effect(() => {
		void load();
		const t = setInterval(() => {
			// Don't refresh under someone who is typing in an open row.
			if (!open) void load();
		}, 30000);
		return () => clearInterval(t);
	});

	function spoolLabel(s: Spool): string {
		const f = s.filament ?? {};
		const name = [f.vendor?.name, f.name, f.material].filter(Boolean).join(' ');
		const left = s.remaining_weight != null ? ` · ${Math.round(s.remaining_weight)} g left` : '';
		return `#${s.id} ${name}${left}`;
	}
	function spoolById(id: number | null): Spool | undefined {
		return id == null ? undefined : spools.find((s) => s.id === id);
	}
	function estimate(p: Print): number | null {
		const m = /needs_review_est_([\d.]+)g/.exec(p.outcome);
		return m ? parseFloat(m[1]) : null;
	}
	function label(p: Print): { text: string; tone: 'ok' | 'warn' | 'dim' } {
		const o = p.outcome;
		if (o === 'deducted') return { text: 'Deducted automatically', tone: 'ok' };
		if (o === 'deducted_manual') return { text: 'Deducted (added by you)', tone: 'ok' };
		if (o === 'linked_manual') return { text: 'Spool recorded, not deducted', tone: 'dim' };
		if (o === 'dry_run') return { text: 'Dry run, nothing deducted', tone: 'dim' };
		if (o === 'baseline') return { text: 'Existing history, not deducted', tone: 'dim' };
		const est = estimate(p);
		if (est !== null) return { text: `Unfinished, review (≈ ${est} g used)`, tone: 'warn' };
		if (o.startsWith('needs_review_loaded_spools=')) return { text: 'Review: no spool is set to the printer location', tone: 'warn' };
		if (o.startsWith('needs_review_type_mismatch')) return { text: 'Review: spool material differs from print', tone: 'warn' };
		return { text: o, tone: 'warn' };
	}
	const isDeducted = (p: Print) => p.outcome === 'deducted' || p.outcome === 'deducted_manual';

	function matches(p: Print): boolean {
		if (filter === 'review' && !p.outcome.startsWith('needs_review')) return false;
		if (filter === 'deducted' && !isDeducted(p)) return false;
		if (filter === 'none' && (isDeducted(p) || p.spool_id)) return false;
		const q = query.trim().toLowerCase();
		if (!q) return true;
		const sp = spoolById(p.spool_id);
		const hay = [p.title, p.filament_type, label(p).text, sp ? spoolLabel(sp) : ''].join(' ').toLowerCase();
		return q.split(/\s+/).every((w) => hay.includes(w));
	}
	const shown = $derived(prints.filter(matches));
	const totalGrams = $derived(shown.reduce((a, p) => a + (p.grams_used ?? p.grams ?? 0), 0));
	const reviewCount = $derived(prints.filter((p) => p.outcome.startsWith('needs_review')).length);

	function defaultSpool(p: Print): string {
		if (p.spool_id) return String(p.spool_id);
		const mat = (p.filament_type ?? '').toUpperCase();
		const same = spools.filter((s) => (s.filament?.material ?? '').toUpperCase() === mat);
		const loaded = same.find((s) => s.location === status?.loaded_location);
		return String((loaded ?? same[0] ?? spools[0])?.id ?? '');
	}
	function toggle(p: Print) {
		open = open === p.id ? null : p.id;
		if (open && !forms[p.id]) {
			forms[p.id] = {
				spool: defaultSpool(p),
				grams: String(p.grams_used ?? estimate(p) ?? p.grams),
				deduct: false,
				busy: false,
				msg: null,
				ok: false
			};
		}
	}

	function onKey(e: KeyboardEvent) {
		if (e.key === 'Escape' && open) open = null;
		else if (e.key === '/' && !(e.target instanceof HTMLInputElement || e.target instanceof HTMLSelectElement)) {
			e.preventDefault();
			searchEl?.focus();
		}
	}
	let searchEl = $state<HTMLInputElement>();
	const whenOf = (p: Print) => new Date(p.end_time ?? p.seen_at + 'Z');
	const dayLabel = (p: Print) => whenOf(p).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
	const swatchOf = (p: Print) => (p.color ? '#' + p.color.slice(0, 6) : 'var(--track)');

	async function save(p: Print) {
		const f = forms[p.id];
		f.busy = true;
		f.msg = null;
		try {
			const r = await fetch(`${bridge}/prints/${encodeURIComponent(p.id)}/assign`, {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify({ spool_id: Number(f.spool), grams: Number(f.grams), deduct: f.deduct })
			});
			const j = await r.json().catch(() => ({}));
			if (!r.ok) throw new Error(j.error ?? `Bridge answered ${r.status}`);
			f.ok = true;
			f.msg = f.deduct ? `Deducted ${f.grams} g from the spool.` : 'Spool recorded.';
			await load();
		} catch (e) {
			f.ok = false;
			f.msg = e instanceof Error ? e.message : String(e);
		} finally {
			f.busy = false;
		}
	}

	async function getFiles(p: Print) {
		files[p.id] = { loading: true, error: null, file3mf: null, file3mfError: null, files: [], listed: true };
		try {
			const r = await fetch(`${bridge}/prints/${encodeURIComponent(p.id)}/files`);
			const j = await r.json();
			if (!r.ok) throw new Error(j.error ?? `Bridge answered ${r.status}`);
			files[p.id] = {
				loading: false,
				error: null,
				file3mf: j.file_3mf,
				file3mfError: j.file_3mf_error,
				files: j.files ?? [],
				listed: j.listed
			};
		} catch (e) {
			files[p.id] = {
				loading: false,
				error: e instanceof Error ? e.message : String(e),
				file3mf: null,
				file3mfError: null,
				files: [],
				listed: true
			};
		}
	}
</script>

<svelte:head><title>Prints</title></svelte:head>
<svelte:window onkeydown={onKey} />

<div class="page">
	<header class="head">
		<div>
			<h1>Prints</h1>
			<p class="dim">
				{shown.length} of {prints.length} prints, {Math.round(totalGrams)} g of filament{#if status}{' · '}{status.dry_run ? 'dry run, nothing is subtracted yet' : 'live deduction on'}{/if}
			</p>
		</div>
		<input
			bind:this={searchEl}
			class="search"
			type="search"
			placeholder="Search title, material, spool   ( / )"
			bind:value={query}
			aria-label="Search prints"
		/>
	</header>

	{#if error}
		<p class="banner warn">Can't reach the bridge: {error}</p>
	{:else if loading}
		<p class="dim">Loading…</p>
	{:else if status}
		<div class="strip">
			<span class="pill" class:live={!status.dry_run}>{status.dry_run ? 'Dry run' : 'Live'}</span>
			<span class="pill" class:bad={status.auth_expired || !status.token_present}>
				Bambu {!status.token_present ? 'no token file' : status.auth_expired ? 'token rejected, re-copy it' : 'connected'}
			</span>
			<span class="pill">Checked {status.last_poll ? new Date(status.last_poll).toLocaleTimeString() : 'not yet'}</span>
			<span class="pill">Loaded location {status.loaded_location}</span>
		</div>
		{#if status.last_error}<p class="banner warn">Last error: {status.last_error}</p>{/if}
	{/if}

	<div class="chips" role="group" aria-label="Filter prints">
		{#each [['all', 'All'], ['review', `Needs review (${reviewCount})`], ['deducted', 'Deducted'], ['none', 'No spool yet']] as [k, t] (k)}
			<button type="button" class="chip" class:on={filter === k} aria-pressed={filter === k} onclick={() => (filter = k as typeof filter)}>{t}</button>
		{/each}
	</div>

	<div class="grid">
		{#each shown as p (p.id)}
			{@const l = label(p)}
			{@const sp = spoolById(p.spool_id)}
			<article class="pcard" class:open={open === p.id} class:review={p.outcome.startsWith('needs_review')}>
				<button type="button" class="top" aria-expanded={open === p.id} onclick={() => toggle(p)}>
					<span class="dot" style:background={swatchOf(p)}></span>
					<span class="main">
						<span class="title">{p.title}</span>
						<span class="meta">{dayLabel(p)}{p.filament_type ? ' · ' + p.filament_type : ''}</span>
					</span>
					<span class="grams">{p.grams_used ?? p.grams}<small> g</small></span>
				</button>
				<div class="foot">
					<span class="tone {l.tone}">{l.text}</span>
					<span class="spoolchip">{p.spool_id ? (sp ? spoolLabel(sp) : `#${p.spool_id}`) : 'No spool'}</span>
				</div>
				{#if open === p.id && forms[p.id]}
					{@const f = forms[p.id]}
					{@const fl = files[p.id]}
					<div class="detail">
						<section>
							<h2>Spool used</h2>
							{#if isDeducted(p)}
								<p class="dim">Already deducted ({p.grams_used ?? p.grams} g). Change it in Printsbee if it was wrong.</p>
							{:else}
								<label>Spool
									<select bind:value={f.spool}>
										{#each spools as s (s.id)}<option value={String(s.id)}>{spoolLabel(s)}</option>{/each}
									</select>
								</label>
								<label>Grams used
									<input type="number" min="0" step="0.1" bind:value={f.grams} />
								</label>
								{#if estimate(p) !== null}<p class="dim">Estimated from how long it ran. Sliced weight was {p.grams} g.</p>{/if}
								<label class="check"><input type="checkbox" bind:checked={f.deduct} /> Also deduct these grams from the spool</label>
								<button type="button" class="btn" disabled={f.busy || !f.spool} onclick={() => save(p)}>
									{f.deduct ? 'Save and deduct' : 'Save spool only'}
								</button>
							{/if}
							{#if f.msg}<p class={f.ok ? 'ok' : 'bad'} role="status">{f.msg}</p>{/if}
						</section>
						<section>
							<h2>Print file</h2>
							{#if !fl}
								<button type="button" class="btn ghost" onclick={() => getFiles(p)}>Get download links</button>
								<p class="dim">Links come from Bambu and expire after about an hour.</p>
							{:else if fl.loading}
								<p class="dim">Asking Bambu…</p>
							{:else if fl.error}
								<p class="bad">{fl.error}</p>
							{:else}
								{#if fl.file3mf}
									<p><a class="btn" href={fl.file3mf} target="_blank" rel="noopener">Download .3mf</a></p>
								{:else}
									<p class="dim">Whole .3mf not available{fl.file3mfError ? `: ${fl.file3mfError}` : ''}.</p>
								{/if}
								{#if fl.files.length}
									<p class="dim">Files from the sliced project:</p>
									<ul>
										{#each fl.files as x (x.name)}
											<li><a href={x.url} target="_blank" rel="noopener">{x.name}</a></li>
										{/each}
									</ul>
								{:else if !fl.listed}
									<p class="dim">Bambu no longer lists this older print's files.</p>
								{/if}
							{/if}
						</section>
					</div>
				{/if}
			</article>
		{:else}
			<p class="dim empty">No prints match{query ? ` "${query}"` : ''}.</p>
		{/each}
	</div>
</div>

<style>
	.page { padding: 28px 32px 40px; max-width: 1240px; margin: 0 auto; width: 100%; overflow-y: auto; }
	.head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-end; gap: 14px; margin-bottom: 14px; }
	h1 { font-size: 34px; line-height: 1.1; margin: 0; letter-spacing: -0.02em; }
	.head p { margin: 6px 0 0; font-size: 13.5px; }
	h2 { font-size: 13px; margin: 0 0 8px; font-family: var(--font-display); }
	.search { min-width: min(360px, 100%); background: var(--input-bg); color: var(--text); border: 1px solid var(--border-input); border-radius: var(--radius-md); padding: 9px 14px; font-size: 14px; min-height: 40px; }
	.search:focus-visible, .chip:focus-visible, .top:focus-visible, select:focus-visible, input:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
	.strip { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
	.pill { font-size: 12px; padding: 3px 10px; border-radius: 999px; border: 1px solid var(--border); color: var(--text-muted); background: var(--surface); }
	.pill.live { color: var(--success); border-color: var(--success-border); }
	.pill.bad { color: var(--danger); border-color: var(--danger); }
	.banner { padding: 8px 12px; border-radius: var(--radius); background: var(--accent-wash); margin: 0 0 12px; font-size: 13px; }
	.chips { display: flex; flex-wrap: wrap; gap: 6px; margin: 4px 0 18px; }
	.chip { padding: 6px 14px; border-radius: 999px; border: 1px solid var(--border-strong); background: none; color: var(--text-2); font-size: 13px; cursor: pointer; min-height: 32px; }
	.chip:hover { border-color: var(--text); }
	.chip.on { background: var(--text); color: var(--bg); border-color: var(--text); font-weight: 600; }

	.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(290px, 1fr)); gap: 14px; align-items: start; }
	.pcard { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-xl); overflow: hidden; transition: border-color 0.15s ease, box-shadow 0.2s ease; }
	.pcard:hover { border-color: var(--border-strong); box-shadow: 0 6px 18px rgba(0, 0, 0, 0.08); }
	.pcard.review { border-color: color-mix(in srgb, var(--danger) 45%, var(--border)); }
	.pcard.open { grid-column: 1 / -1; border-color: var(--accent); box-shadow: 0 10px 28px rgba(0, 0, 0, 0.12); }
	.top { all: unset; box-sizing: border-box; display: flex; align-items: center; gap: 12px; width: 100%; padding: 14px 16px 8px; cursor: pointer; }
	.dot { width: 34px; height: 34px; border-radius: 50%; border: 1px solid var(--swatch-border); flex: none; box-shadow: inset 0 0 0 3px var(--surface); }
	.main { display: flex; flex-direction: column; min-width: 0; flex: 1; }
	.title { font: 600 15px/1.25 var(--font-display); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.meta { font-size: 12.5px; color: var(--text-dim); }
	.grams { font: 700 22px/1 var(--font-display); letter-spacing: -0.02em; }
	.grams small { font-size: 12px; font-weight: 500; color: var(--text-dim); }
	.foot { display: flex; justify-content: space-between; gap: 10px; padding: 4px 16px 14px; font-size: 12.5px; }
	.spoolchip { color: var(--text-dim); text-align: right; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
	.tone { font-weight: 600; flex: none; max-width: 60%; }
	.dim { color: var(--text-dim); }
	.ok { color: var(--success); }
	.warn { color: var(--unused-text); }
	.bad { color: var(--danger); }
	.empty { grid-column: 1 / -1; padding: 40px 0; text-align: center; }

	.detail { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 28px; padding: 16px 20px 20px; border-top: 1px solid var(--border); background: var(--surface-2); animation: unfold 0.25s cubic-bezier(0.2, 0.8, 0.2, 1) both; }
	@keyframes unfold { from { opacity: 0; transform: translateY(-6px); } }
	label { display: flex; flex-direction: column; gap: 4px; margin-bottom: 10px; font-size: 12px; color: var(--text-dim); }
	label.check { flex-direction: row; align-items: center; gap: 8px; color: var(--text); }
	select, input[type='number'] { background: var(--input-bg); color: var(--text); border: 1px solid var(--border-input); border-radius: var(--radius); padding: 8px 10px; font-size: 13px; min-height: 38px; }
	.btn { display: inline-flex; align-items: center; padding: 9px 16px; border-radius: var(--radius); border: 0; background: var(--accent-fill); color: var(--on-accent); font-size: 13px; font-weight: 600; cursor: pointer; text-decoration: none; min-height: 38px; }
	.btn:hover { background: var(--accent-fill-hover); }
	.btn.ghost { background: none; color: var(--text); border: 1px solid var(--border-strong); }
	.btn:disabled { opacity: 0.5; cursor: default; }
	ul { margin: 4px 0 0; padding-left: 18px; }
	a:not(.btn) { color: var(--accent-link); }
	@media (max-width: 860px) { .page { padding: 18px 14px 32px; } }
	@media (prefers-reduced-motion: reduce) { .detail { animation: none; } .pcard { transition: none; } }
</style>

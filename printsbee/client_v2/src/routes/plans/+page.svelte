<script lang="ts">
	import { resolve } from '$app/paths';
	import { ideasFetch, type Idea } from '$components/AddIdea.svelte';

	type Step = { text: string; done: boolean };
	type Plan = {
		id: number;
		title: string;
		kind: string;
		stage: string;
		notes: string;
		due: string;
		steps: Step[];
		created: string;
		updated: string;
		done_at: string;
	};

	// Plans live on the bot next to ideas and orders, so they share the /ideas-api proxy.
	const api = resolve('/').replace(/\/$/, '') + '/ideas-api/plans';
	const KINDS: Record<string, string> = { product: 'Product', print: 'Print', idea: 'Idea', plan: 'Plan' };
	const STAGES = [
		{ key: 'todo', label: 'To do', empty: 'Nothing planned.' },
		{ key: 'doing', label: 'Doing', empty: 'Nothing in progress.' },
		{ key: 'done', label: 'Done', empty: 'Nothing finished yet.' }
	];
	const blank = () => ({ title: '', kind: 'product', due: '', steps: '' });

	let plans = $state<Plan[]>([]);
	let ideas = $state<Idea[]>([]);
	let form = $state(blank());
	let newStep = $state<Record<number, string>>({});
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
			plans = (await call(api)).plans;
			error = '';
		} catch (e) {
			error = e instanceof Error ? e.message : String(e);
		}
		loading = false;
	}
	$effect(() => {
		void load();
		// Only used to suggest names, so a failure here is not worth an error.
		ideasFetch().then((d) => (ideas = d.ideas), () => {});
	});

	async function send(path: string, body: unknown): Promise<boolean> {
		try {
			await call(api + path, body);
		} catch (e) {
			// reload anyway, so a checkbox whose save failed goes back to what is stored
			await load();
			error = e instanceof Error ? e.message : String(e);
			return false;
		}
		await load();
		return true;
	}

	async function add() {
		const steps = form.steps.split('\n').map((text) => ({ text: text.trim(), done: false })).filter((s) => s.text);
		if (await send('', { ...form, steps })) form = blank();
	}

	const save = (p: Plan, body: Partial<Plan>) => send(`/${p.id}`, body);
	const toggle = (p: Plan, i: number) => save(p, { steps: p.steps.map((s, j) => (j === i ? { ...s, done: !s.done } : s)) });
	const removeStep = (p: Plan, i: number) => save(p, { steps: p.steps.filter((_, j) => j !== i) });

	async function addStep(p: Plan) {
		const text = (newStep[p.id] ?? '').trim();
		if (text && (await save(p, { steps: [...p.steps, { text, done: false }] }))) newStep[p.id] = '';
	}

	async function remove(p: Plan) {
		if (confirm(`Delete the plan “${p.title}” and its steps? This cannot be undone.`)) await send('/delete', { ids: [p.id] });
	}

	const today = new Date().toLocaleDateString('en-CA'); // YYYY-MM-DD, local time
	// Open plans: soonest due first, then the most recently touched. Done: latest first.
	const column = (stage: string) =>
		plans
			.filter((p) => p.stage === stage)
			.sort((a, b) =>
				stage === 'done'
					? b.done_at.localeCompare(a.done_at)
					: (a.due || '9999').localeCompare(b.due || '9999') || b.updated.localeCompare(a.updated)
			);
</script>

<svelte:head><title>Plans</title></svelte:head>

<div class="page">
	<h1>Plans</h1>
	<p class="dim">What you are working on: ideas, new prints and products, step by step.</p>

	<form
		class="card add"
		onsubmit={(e) => {
			e.preventDefault();
			void add();
		}}
	>
		<label>Plan <input required maxlength="200" list="idea-names" placeholder="Desk organiser" bind:value={form.title} /></label>
		<datalist id="idea-names">{#each ideas as i (i.id)}<option value={i.name}></option>{/each}</datalist>
		<label class="short">
			Kind
			<select bind:value={form.kind}>{#each Object.entries(KINDS) as [key, label] (key)}<option value={key}>{label}</option>{/each}</select>
		</label>
		<label class="short">Due date <input type="date" bind:value={form.due} /></label>
		<label class="wide">Steps, one per line <textarea rows="3" placeholder={'Buy the file\nTest print\nList it'} bind:value={form.steps}></textarea></label>
		<button class="primary" type="submit">Add plan</button>
	</form>

	{#if error}<p class="banner" role="alert">{error}</p>{/if}
	{#if loading}<p class="dim">Loading…</p>{/if}

	{#snippet card(p: Plan)}
		{@const done = p.steps.filter((s) => s.done).length}
		<li class="plan">
			<details>
				<summary>
					<span class="top"><span class="kind">{KINDS[p.kind] ?? p.kind}</span><b>{p.title}</b></span>
					{#if p.steps.length}
						<span class="progress">
							<progress max={p.steps.length} value={done} aria-label="{done} of {p.steps.length} steps done"></progress>
							{done}/{p.steps.length}
						</span>
					{/if}
					<small class:late={p.stage !== 'done' && p.due && p.due < today}>
						{p.stage === 'done' ? `done ${p.done_at}` : [p.due ? `due ${p.due}` : '', `updated ${p.updated}`].filter(Boolean).join(' · ')}
					</small>
				</summary>
				<div class="body">
					{#if p.steps.length}
						<ul class="steps">
							{#each p.steps as s, i}
								<li>
									<label class="check"><input type="checkbox" checked={s.done} onchange={() => toggle(p, i)} /> <span class:struck={s.done}>{s.text}</span></label>
									<button type="button" class="x" aria-label="Remove step {s.text}" onclick={() => removeStep(p, i)}>×</button>
								</li>
							{/each}
						</ul>
					{/if}
					<form
						class="row"
						onsubmit={(e) => {
							e.preventDefault();
							void addStep(p);
						}}
					>
						<input maxlength="200" placeholder="Add a step" aria-label="New step for {p.title}" bind:value={newStep[p.id]} />
						<button type="submit">Add</button>
					</form>
					<label>Notes <textarea rows="3" value={p.notes} onchange={(e) => save(p, { notes: e.currentTarget.value })}></textarea></label>
					<label>Due date <input type="date" value={p.due} onchange={(e) => save(p, { due: e.currentTarget.value })} /></label>
					<div class="row">
						{#each STAGES.filter((s) => s.key !== p.stage) as s (s.key)}
							<button type="button" onclick={() => save(p, { stage: s.key })}>Move to {s.label}</button>
						{/each}
						<button type="button" class="danger" onclick={() => remove(p)}>Delete</button>
					</div>
				</div>
			</details>
		</li>
	{/snippet}

	<div class="board">
		{#each STAGES as s (s.key)}
			{@const list = column(s.key)}
			<section class="col" aria-labelledby="col-{s.key}">
				<h2 id="col-{s.key}">{s.label} <span class="count">{list.length}</span></h2>
				<ul>
					{#each list as p (p.id)}{@render card(p)}{:else}<li class="dim empty">{s.empty}</li>{/each}
				</ul>
			</section>
		{/each}
	</div>
</div>

<style>
	.page { padding: 28px 32px 40px; max-width: 1240px; margin: 0 auto; width: 100%; overflow-y: auto; }
	h1 { font-size: 34px; margin: 0; line-height: 1.1; letter-spacing: -0.02em; }
	h2 { font-size: 15px; margin: 0 0 10px; display: flex; align-items: center; gap: 8px; }
	.count { font-size: 12px; font-weight: 600; color: var(--text-dim); background: var(--surface); border: 1px solid var(--border); border-radius: 999px; padding: 1px 8px; }
	.dim { color: var(--text-dim); font-size: 13px; }
	.card { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-xl); padding: 16px 18px; margin: 16px 0; }
	form.add { display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end; }
	label { display: flex; flex-direction: column; gap: 3px; font-size: 12px; color: var(--text-dim); flex: 1 1 180px; }
	label.short { flex: 0 1 150px; }
	label.wide { flex: 1 1 100%; }
	input:not([type='checkbox']), select, textarea { width: 100%; min-height: 40px; padding: 6px 10px; border: 1px solid var(--border-strong); border-radius: var(--radius); background: var(--surface); color: var(--text); font: inherit; font-size: 14px; }
	textarea { resize: vertical; }
	button { min-height: 36px; padding: 6px 12px; border: 1px solid var(--border-strong); border-radius: var(--radius); background: none; color: var(--text); font: inherit; font-size: 13px; cursor: pointer; }
	button.primary { background: var(--accent-fill); color: var(--on-accent); border-color: transparent; font-weight: 600; }
	button.danger { color: var(--danger); margin-left: auto; }
	.banner { padding: 8px 12px; border-radius: var(--radius); background: var(--danger-wash); color: var(--danger); font-size: 13px; }
	.board { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; align-items: start; }
	.col { background: var(--surface-sunken); border: 1px solid var(--border-soft); border-radius: var(--radius-xl); padding: 14px; }
	ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
	.empty { padding: 6px 2px; }
	.plan { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-lg); }
	summary { padding: 10px 12px; cursor: pointer; overflow-wrap: anywhere; }
	summary small { display: block; color: var(--text-dim); font-size: 12px; margin-top: 4px; }
	summary small.late { color: var(--danger); }
	.top b { font-size: 14px; }
	.kind { display: inline-block; margin-right: 6px; padding: 1px 7px; border-radius: 999px; background: var(--accent-wash); color: var(--text-2); font-size: 11px; font-weight: 600; vertical-align: 1px; }
	.progress { display: flex; align-items: center; gap: 8px; margin-top: 8px; font-size: 12px; color: var(--text-dim); }
	progress { flex: 1; height: 8px; appearance: none; border: none; border-radius: 999px; background: var(--track); overflow: hidden; }
	progress::-webkit-progress-bar { background: var(--track); }
	progress::-webkit-progress-value { background: var(--accent-fill); }
	progress::-moz-progress-bar { background: var(--accent-fill); }
	input[type='checkbox'] { accent-color: var(--accent-fill); width: 16px; height: 16px; }
	.body { display: flex; flex-direction: column; gap: 10px; padding: 0 12px 12px; }
	.body > label { flex: none; }
	.steps { gap: 2px; }
	.steps li { display: flex; align-items: center; gap: 6px; }
	label.check { flex: 1; flex-direction: row; align-items: center; gap: 8px; min-height: 36px; font-size: 13px; color: var(--text); }
	.struck { text-decoration: line-through; color: var(--text-dim); }
	button.x { min-height: 32px; min-width: 32px; padding: 0; border-color: transparent; color: var(--text-dim); font-size: 16px; }
	.row { display: flex; flex-wrap: wrap; gap: 8px; }
	.row input { flex: 1 1 140px; width: auto; }
	@media (max-width: 860px) {
		.page { padding: 18px 14px 32px; }
		.board { grid-template-columns: 1fr; }
		button, button.x, label.check { min-height: 44px; }
		button.x { min-width: 44px; }
	}
</style>

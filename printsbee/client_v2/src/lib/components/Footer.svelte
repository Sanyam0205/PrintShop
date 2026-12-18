<script lang="ts">
	import { getInfo, type Info } from '$lib/api/info';

	let info = $state<Info | null>(null);

	$effect(() => {
		getInfo()
			.then((i) => (info = i))
			.catch((e) => console.error('Failed to load version info', e));
	});
</script>

<footer class="footer">
	<div class="version" title={info?.build_date ?? ''}>
		Printsbee
		{#if info}
			v{info.version}
		{/if}
	</div>
</footer>

<style>
	.footer {
		flex: none;
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 16px;
		padding: 6px 18px;
		background: var(--surface);
		border-top: 1px solid var(--border);
		font-size: 11.5px;
		color: var(--text-faint);
	}
	.version {
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	@media (max-width: 560px) {
		.footer {
			padding: 6px 12px;
		}
	}
</style>

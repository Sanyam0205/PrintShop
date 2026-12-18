<script lang="ts">
	interface Props {
		value: number; // 0-100, how much of the spool is left
		color?: string; // filament colour (any CSS colour)
		size?: number;
		low?: boolean;
		label?: string;
	}

	let { value, color, size = 28, low = false, label }: Props = $props();

	const stroke = $derived(Math.max(3, Math.round(size / 6)));
	const r = $derived((size - stroke) / 2);
	const c = $derived(2 * Math.PI * r);
	const p = $derived(Math.max(0, Math.min(100, value)) / 100);
</script>

<svg
	class="ring"
	class:low
	width={size}
	height={size}
	viewBox="0 0 {size} {size}"
	role="img"
	aria-label={label ?? `${Math.round(p * 100)}% left`}
>
	<g transform="rotate(-90 {size / 2} {size / 2})">
		<circle cx={size / 2} cy={size / 2} {r} fill="none" stroke="var(--track)" stroke-width={stroke} />
		<circle
			cx={size / 2}
			cy={size / 2}
			{r}
			fill="none"
			stroke={color ?? 'var(--accent)'}
			stroke-width={stroke}
			stroke-dasharray="{c * p} {c}"
		/>
	</g>
	<!-- Hairline edges keep pale filaments (white, natural) visible on light grounds. -->
	<circle cx={size / 2} cy={size / 2} r={r + stroke / 2 + 0.5} fill="none" stroke="var(--swatch-border)" />
	<circle cx={size / 2} cy={size / 2} r={Math.max(1, r - stroke / 2 - 0.5)} fill="none" stroke="var(--swatch-border)" />
</svg>

<style>
	.ring {
		flex: none;
		display: block;
	}
	/* Low stock: the outer hairline turns red. */
	.ring.low circle:nth-of-type(3) {
		stroke: var(--danger);
		stroke-width: 1.5;
	}
</style>

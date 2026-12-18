<script lang="ts">
	import Logo from './Logo.svelte';
	import NavTabs from './NavTabs.svelte';
	import SearchBox from './library/SearchBox.svelte';
	import Button from './Button.svelte';
	import * as m from '$lib/paraglide/messages';
	import Plus from '@lucide/svelte/icons/plus';
	import ScanLine from '@lucide/svelte/icons/scan-line';
	import Search from '@lucide/svelte/icons/search';
	import ArrowLeft from '@lucide/svelte/icons/arrow-left';
	import { afterNavigate } from '$app/navigation';

	interface Props {
		onadd?: () => void;
		onscan?: () => void;
	}

	let { onadd, onscan }: Props = $props();

	// On mobile the search field would otherwise need its own row. Instead it
	// collapses to a single icon in the top row and, when tapped, expands into a
	// full-width overlay covering the logo/scan/add controls — so what you type
	// stays fully visible while the top bar keeps to two rows (controls + nav).
	let searchOpen = $state(false);
	let overlayEl = $state<HTMLDivElement>();

	function openSearch() {
		searchOpen = true;
		// Focus the field once the overlay has painted.
		requestAnimationFrame(() => overlayEl?.querySelector('input')?.focus());
	}
	function closeSearch() {
		searchOpen = false;
	}
	// Collapse once a result (or any nav) has been followed.
	afterNavigate(() => (searchOpen = false));
</script>

<header class="topbar">
	<div class="row primary" class:searching={searchOpen}>
		<Logo />
		<div class="nav-desktop"><NavTabs /></div>
		<div class="spacer"></div>
		<button
			class="search-toggle"
			onclick={openSearch}
			aria-label={m['common.search']()}
			title={m['common.search']()}
		>
			<Search size={18} />
		</button>
		<button class="scan-btn" onclick={onscan} aria-label={m['scanner.title']()} title={m['scanner.title']()}>
			<ScanLine size={18} />
		</button>
		<button
			class="add-mobile"
			onclick={onadd}
			aria-label={m['topbar.addSpools']()}
			title={m['topbar.addSpools']()}
		>
			<Plus size={18} />
		</button>
		<div class="search-desktop">
			<SearchBox />
		</div>
		<div class="add-desktop">
			<Button onclick={onadd}><Plus size={15} /> {m['topbar.addSpools']()}</Button>
		</div>

		<!-- Mobile: the expanded search overlays the row so the typed query is visible. -->
		<div class="search-overlay" bind:this={overlayEl}>
			<button class="search-back" onclick={closeSearch} aria-label={m['buttons.close']()}>
				<ArrowLeft size={20} />
			</button>
			<SearchBox fullWidth />
		</div>
	</div>

	<div class="row mobile-nav">
		<NavTabs />
	</div>
</header>

<style>
	.topbar {
		flex: none;
		background: var(--surface);
		border-bottom: 1px solid var(--border);
	}
	.row {
		display: flex;
		align-items: center;
		gap: 20px;
		padding: 0 18px;
	}
	.row.primary {
		height: var(--topbar-h);
	}
	.spacer {
		flex: 1;
	}
	.scan-btn {
		flex: none;
		display: inline-flex;
		align-items: center;
		justify-content: center;
		width: 36px;
		height: 36px;
		border-radius: var(--radius-md);
		border: 1px solid var(--border-strong);
		background: none;
		color: var(--text-2);
		cursor: pointer;
	}
	.scan-btn:hover {
		color: var(--text);
		border-color: var(--accent);
	}

	/* Collapsed mobile search trigger and its expanded overlay: hidden until the
	   mobile breakpoint (desktop uses the always-visible .search-desktop field). */
	.add-mobile,
	.search-toggle,
	.search-overlay {
		display: none;
	}

	.mobile-nav {
		display: none;
	}

	/* Pine rail (desktop): the bar becomes a left sidebar. Custom properties are
	   re-pointed here so every child (tabs, search, buttons) reads as light on
	   pine without each component knowing about the rail. */
	@media (min-width: 861px) {
		.topbar {
			color: #e7efe9;
			width: var(--rail-w);
			background: var(--rail-bg);
			border-bottom: 0;
			border-right: 1px solid var(--border);
			/* Visible, not auto: the search results panel opens over the page to the right. */
			overflow: visible;
			position: relative;
			z-index: 30;
		}
		.search-desktop :global(.search) {
			width: 100%;
		}
		.search-desktop :global(.panel) {
			left: 0;
			right: auto;
			max-width: min(420px, calc(100vw - var(--rail-w) - 28px));
		}
		/* Light-on-pine variables, scoped to the controls that sit directly on the
		   rail. The dropdown menu is not among them: it is a light/dark surface of
		   its own and must keep the theme's normal text colours. */
		.topbar :global(.logo),
		.scan-btn,
		.search-desktop,
		.nav-desktop :global(.tab),
		.nav-desktop :global(.chevron) {
			--text: #e7efe9;
			--text-2: #cfdcd5;
			--text-dim: #bccfc4;
			--text-faint: #a3b9ad;
			--border-strong: #3a5a50;
			--border-input: #3a5a50;
			--input-bg: #0a1914;
			--accent-wash-soft: rgba(255, 255, 255, 0.08);
		}
		.topbar :global(.logo) {
			color: #fff;
		}
		.row.primary {
			flex-direction: column;
			align-items: stretch;
			height: 100%;
			padding: 22px 14px;
			gap: 14px;
		}
		.nav-desktop :global(.tabs) {
			flex-direction: column;
			align-items: stretch;
			gap: 2px;
		}
		.nav-desktop :global(.tab),
		.nav-desktop :global(.split) {
			width: 100%;
		}
		.nav-desktop :global(.tab) {
			padding: 10px 12px;
			border-radius: var(--radius-md);
		}
		.nav-desktop :global(.tab.active),
		.nav-desktop :global(.split.active) {
			background: var(--accent-fill);
		}
		.nav-desktop :global(.tab.active),
		.nav-desktop :global(.split.active .tab),
		.nav-desktop :global(.split.active .chevron) {
			color: var(--on-accent);
		}
		.scan-btn {
			width: 100%;
			color: var(--text-2);
		}
		.add-desktop :global(button) {
			width: 100%;
			justify-content: center;
		}
	}

	@media (max-width: 860px) {
		.nav-desktop,
		.search-desktop,
		.add-desktop {
			display: none;
		}
		.row.primary {
			gap: 12px;
			/* Anchor the absolutely-positioned search overlay. */
			position: relative;
		}
		.spacer {
			flex: 1;
		}

		/* Search and scan are peer secondary actions, so they share the outlined
		   icon-button look; the filled + button stays the primary action. */
		.search-toggle {
			flex: none;
			display: inline-flex;
			align-items: center;
			justify-content: center;
			width: 44px;
			height: 44px;
			border-radius: var(--radius-md);
			border: 1px solid var(--border-strong);
			background: none;
			color: var(--text-2);
			cursor: pointer;
		}
		.search-toggle:hover {
			color: var(--text);
			border-color: var(--accent);
		}
		.scan-btn {
			width: 44px;
			height: 44px;
		}
		.add-mobile {
			flex: none;
			display: inline-flex;
			align-items: center;
			justify-content: center;
			width: 44px;
			height: 44px;
			border-radius: var(--radius-md);
			border: none;
			background: var(--accent-fill);
			color: var(--on-accent);
			cursor: pointer;
		}

		.search-overlay {
			position: absolute;
			inset: 0;
			align-items: center;
			gap: 6px;
			padding: 0 12px;
			background: var(--surface);
			z-index: 5;
		}
		.row.primary.searching .search-overlay {
			display: flex;
		}
		.search-overlay :global(.search-box) {
			flex: 1;
			min-width: 0;
		}
		.search-back {
			flex: none;
			display: inline-flex;
			align-items: center;
			justify-content: center;
			width: 44px;
			height: 44px;
			border: none;
			background: none;
			color: var(--text-2);
			cursor: pointer;
		}
		.search-back:hover {
			color: var(--text);
		}

		.mobile-nav {
			display: flex;
			padding: 0 6px 8px;
			overflow-x: auto;
		}
	}
</style>

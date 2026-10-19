# Official shadcn source and compatibility evidence

Inspected 2026-10-19. Downloaded source is in /tmp/researchpilot-shadcn-research/; only research files were created, no dependency installation or product code edits.

## Sources
- Blocks: https://ui.shadcn.com/blocks
- Sidebar collection: https://ui.shadcn.com/blocks/sidebar
- Vite integration: https://ui.shadcn.com/docs/installation/vite
- Chosen layout: https://ui.shadcn.com/r/styles/new-york/sidebar-07.json
- Sidebar primitive: https://ui.shadcn.com/r/styles/new-york/sidebar.json
- Component registry: https://ui.shadcn.com/r/styles/new-york/{button,tabs,dialog,table,select}.json
- Alternative inspected: https://ui.shadcn.com/r/styles/new-york/dashboard-01.json
- Current Tailwind4 variant inspected: https://ui.shadcn.com/r/styles/new-york-v4/sidebar-07.json
- License: https://raw.githubusercontent.com/shadcn-ui/ui/main/LICENSE.md (MIT, copyright2023shadcn; retain notice).

## Choice
Use sidebar-07's collapsible sidebar/header/content composition, with real task navigation and a table/list instead of sample panels, team switching and account placeholders. Dashboard-01 introduces analytics, chart and drag-and-drop table dependencies not required by this task. Actual official UI source will live under frontend/src/components/ui with documented provenance; this is not a screenshot imitation.

The inspected new-york primitives use React.forwardRef and Radix packages, appropriate to this repository's React18. The newer new-york-v4 primitives omit forwarding refs in ordinary function components. Keep React18 and use the forwardRef-compatible official components, adapting their Tailwind theme plumbing as needed; do not silently migrate React to19 or switch to Next.js. All applicable upstream license notices must remain.

## Integration
Host Node22.22.0/npm11.13.0. Vite6.0.1/React18.3.1/TypeScript5.7.2. Current project has neither Tailwind nor Radix. Official Vite guide uses tailwindcss and @tailwindcss/vite; @tailwindcss/vite4.3.3 metadata accepts Vite^5.2,^6,^7,^8. @radix-ui/react-dialog1.3.1 metadata accepts React/ReactDOM16.8,17,18,19. Implementation resolves and locks a compatible dependency set and validates actual focus/ref behavior; metadata alone is not browser acceptance.

Use a centralized cn helper (clsx+tailwind-merge), cva for official component variants, required Radix primitives and CSS animation utility only if imported components need it. Add only used primitives plus required dependencies. No chart library, dashboard sample data or account UI.

Current unlayered CSS defines global button/input/select/label/heading styles and tokens --border/--muted with meanings conflicting with shadcn. Replace broad legacy control rules and define semantic tokens in one base/theme layer. Keep scientific prose and output/table layout selectors scoped. Do not overlay Tailwind on top of the whole old stylesheet.

## Recorded source digests
SHA256 of downloaded registry response:
- sidebar-07.json:5ecc58badcf64e243732a286e4b0dc1d4cac0996a1b3fd1fca81f20f5d345995
- sidebar.json:602bc47e62f484013c6cf3e9c19ad3c94c367e33a03586c016d9016758c465e5
- sidebar-07-v4.json:54789cc67edf51a0da25a80c4d68910373edb4354142fdc6dcb2c059aed5f11c

Capture final installed/copied sources and documented adaptations in the implementation record; these planning digests establish the inspected source, not an immutable npm release.

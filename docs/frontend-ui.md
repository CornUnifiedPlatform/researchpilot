# Frontend UI

ResearchPilot uses React 18, TypeScript and Vite 6 with Tailwind CSS 4. The interface is built from copied **shadcn/ui new-york** component sources and the official **sidebar-07** block composition. These sources are React 18 `forwardRef` compatible. Component source is maintained in `frontend/src/components/ui/`, rather than imported from a monolithic shadcn package.

## Source and license

Official block: <https://ui.shadcn.com/r/styles/new-york/sidebar-07.json> (also browsable at <https://ui.shadcn.com/blocks/sidebar>). Component registry: `https://ui.shadcn.com/r/styles/new-york/{name}.json`. Sources retrieved on 2026-10-19. Upstream is MIT licensed; the complete copyright/license notice is retained in `frontend/SHADCN-LICENSE.md`.

`App.tsx` adapts sidebar-07's SidebarProvider, collapsible icon sidebar, SidebarInset, header trigger, separator and real menu composition. Demo team/account/project data and dashboard placeholders are replaced by the API's research tasks and connection state. No Next.js dependencies or demo charts are included.

Adaptations to copied component sources:

- Resolve imports through `@/components/ui`, `@/hooks` and `@/lib` in this Vite project; retain `forwardRef` for React 18.
- Translate dialog/sidebar accessible labels to Chinese and provide state-specific sidebar toggle labels. Restore focus to the external sidebar trigger when its controlled mobile Sheet closes, unless another dialog has opened.
- Use Tailwind 4's explicit `var(...)` arbitrary values for CSS custom properties. The Vite plugin and semantic tokens live in `vite.config.ts` and `src/styles.css`.
- Replace sidebar viewport minimums with bounded `100dvh` containers and add `min-height: 0` so nested areas scroll within the shell.
- Keep visible component text at least 14px. Root size is 16px, so `text-sm` is 14px. Smaller upstream labels are changed to `text-sm`.
- Mount sidebar tooltips only on the collapsed desktop rail. Upstream hidden tooltips can intercept Escape when the mobile Sheet autofocuses a menu button.
- Use `tw-animate-css` for the component animation utilities and `tailwind-merge` with `clsx` for `cn`.

The following SHA-256 values identify the original file content from the retrieved registry, before local adaptations:

| Registry component | Original file | SHA-256 |
| --- | --- | --- |
| `sidebar` | `ui/sidebar.tsx` | `3b68133c7293a5ecfca107b8497b1d3e5636e096e5416b4b1ee06be8428abc89` |
| `sheet` | `ui/sheet.tsx` | `363f8e06aa5b53c6475f445117f60fa9294be79e9e4f1f5bf70886800188124e` |
| `tooltip` | `ui/tooltip.tsx` | `ce6afa34fb9dae51053a863b4c3f7c6e55f3da23b00149f31a8e4402bc963be0` |
| `button` | `ui/button.tsx` | `c2b999a96781e6c932632bd089095368e973bf5602e1b1a62156b7d2b43f1e84` |
| `tabs` | `ui/tabs.tsx` | `d41aded0394298102614635e15d709369c6bdae8fe79b918b8341ef39407ee03` |
| `dialog` | `ui/dialog.tsx` | `fe70a91bb924ef3a40b7504e6847ef9a57aed3b503d2a7dbb7610e821ea40b6f` |
| `alert-dialog` | `ui/alert-dialog.tsx` | `0845e13191dd82c1125eed4eb484dcc8afb1e276c3db60327095b9542b7e7eb6` |
| `input` | `ui/input.tsx` | `6299a6a387dc55e528aec4342deaea0b83f1ea3a365c135a31a18ee55334f441` |
| `textarea` | `ui/textarea.tsx` | `ec7c92aaed80f6923a7caa4bfe4eead395b50a7001504fd7fbb0b9381804dae9` |
| `label` | `ui/label.tsx` | `2eac8fbb04002c42b0fbc4062d20d131e421796eaf65c37d2049e29e42ecbc5a` |
| `select` | `ui/select.tsx` | `3d93ae07a8f3fe121ba60f4439e26bd7859f247eb8bfcafcf4b4a8a069888eec` |
| `checkbox` | `ui/checkbox.tsx` | `c9e19d480a43172f9504ac9b22f4a9c149de1d916162f24c62395533b7be19f6` |
| `radio-group` | `ui/radio-group.tsx` | `30c8d8ea431d9480180d47689b5863fc89e649329aa102766db30a2af5fe4ae8` |
| `table` | `ui/table.tsx` | `a4a6972c2d47d465d7f02c1dc4a6cbfeda7a97e46479c1b0cebdaf26bf9b497a` |
| `separator` | `ui/separator.tsx` | `995c54f1c5c688f712a675fe35d55bcada2b31dba561dcc71553a1ad601e59ec` |
| `skeleton` | `ui/skeleton.tsx` | `87608e7cc815ad3d88e0b9de6c402bb37b58ea1b38636cf69709da1baff6e334` |
| `use-mobile` | `hooks/use-mobile.tsx` | `ad0936f84f1df79d3697bfbff9c18f8ad58431c1cbaf2359c6a853b0fcc9f28b` |

## Local conventions

- Compose official primitives for buttons, dialogs, selects, checkboxes, tabs, tables and navigation. Style page layouts with Tailwind utilities; avoid broad unlayered button/input/dialog selectors.
- Ordinary body and controls use 14–16px text, neutral surfaces and semantic tokens. Scientific Markdown retains all server-provided substantive text and safely escapes raw HTML.
- Keep each scrolling layout chain bounded with `min-h-0`, `min-w-0`, and explicit overflow. Mobile navigation is the Sidebar's Sheet; desktop supports expanded and icon states.
- Data/state mutations remain in the existing API clients/hooks. UI mode changes and tab navigation cannot imply research approval.
- Creation owns nested Select open state so Escape closes the active field before the parent Dialog. When the mobile drawer opener has unmounted, closing creation restores focus to the main navigation trigger.
- Scientific check names/details stay plain text to preserve comparisons such as `>=2`; report narrative fragments use safe Markdown.
- Run `npm --prefix frontend run typecheck`, `npm --prefix frontend run build`, and the browser suite after changing primitives or layouts. The lockfile pins exact resolved dependency versions.

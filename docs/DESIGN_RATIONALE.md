# VERIDICT — Design Rationale & Anti-Slop Audit

> **Decision-support demonstration — not a trading or investment instruction.**

This document accompanies the VERIDICT frontend implementation matching [design.md](../design.md), including the anti-slop upgrades applied to elevate the interface from a generic dark SaaS template to an institutional financial control plane.

## 1. Anti-Slop Critique & Upgrades Over `design.md`

Several details in typical "dark cyan institutional" briefs still converge on recognizable AI-template patterns. Four concrete rules were enforced across the build:

1. **95 / 4 / 1 Color Discipline**: Cyan (`#4CC3FF` dark / `#0874A8` light) is *never* used for giant glowing primary buttons or filled backgrounds. Primary buttons are solid **ink-on-surface** (`#E8ECF1` on Ink / `#10151B` on Daylight). Cyan appears strictly on active rail markers, focus rings, links, sort indicators, and the single verified node inside the logo mark.
2. **Asymmetric Editorial Landing vs. Centered Hero + Card Grid**: Instead of a centered headline over three equal rounded feature cards, `LandingView.tsx` uses a 7/5 split thesis + live inspectable ledger specimen plate, a hairline-ruled evaluation gate strip (`Recall@3 100%`, `Prompt Obedience 0%`, `False-Flag 0%`, `Cassette Hit 100%`), a 4-stage horizontal pipeline (`Scout → Quant → Critic → Human Gate`), linked SHA-256 chain blocks, and an RBAC capability table.
3. **Zero Card Soup Inside the App**: Redundant boxed `<Card>` wrappers with `p-6` padding were replaced with continuous `1px` architectural hairlines (`border-b`, `border-r`, `kpi-band`, `ctx-section`) so every pixel holds data or structural separation.
4. **Honest Client-Side Sandbox Mode**: Clicking `"View live demo"` enters an explicitly stamped `DEMO` client-side preview (zero sockets, zero fake backend mutations, dark ink stamp in *both* themes). Signing in through `AuthView.tsx` connects directly to the real FastAPI + PostgreSQL API with Argon2id, HttpOnly cookies, and CSRF checks.

## 2. Geometric Logo Specification

| Deliverable | File | Grid | Stroke | Colors |
| --- | --- | --- | --- | --- |
| Primary mark | `frontend/public/veridict-mark.svg` | `24×24` | Single `2px` square cap / miter join | `#10151B` + `#0874A8` node |
| Monochrome mark | `frontend/public/veridict-mark-mono.svg` | `24×24` | Single `2px` square cap / miter join | `#10151B` only |
| Horizontal lockup | `frontend/public/veridict-lockup.svg` | `156×28` | Single `2px` + mono uppercase wordmark | `#10151B` + `#0874A8` node |
| Favicon | `frontend/public/favicon.svg` | `24×24` | Single `2.1px` on `#0A0C10` (`rx="3"`) | `#E8ECF1` + `#4CC3FF` node |

React component: `frontend/src/components/VeridictLogo.tsx` (`VeridictMark`, `VeridictLockup`), rendering crisply from `16px` favicon scale to hero scale with zero gradients, filters, or raster assets.

## 3. Reference-Site Grammar & Frame-by-Frame Rationale (14 Frames: 7 Screens × Dark/Light)

| Screen | Themes | Source File | Grammar Extracted & Applied |
| --- | --- | --- | --- |
| 1. Landing Page | Ink Dark + Daylight Light | `views/LandingView.tsx` | **Aladdin** restraint & institutional thesis; **OpenBB** tabular mono provenance; **Behavox** WORM/audit posture; **Vanta** control matrix. Standalone marketing surface that does *not* import the app shell. |
| 2. Sign-In | Ink Dark + Daylight Light | `views/AuthView.tsx` | **Stripe** precision split posture plate listing real security controls (`Argon2id`, `HttpOnly + CSRF`, `argus_runtime`, `v1.2.0`) alongside a minimal credential form and optional demo sandbox link. |
| 3. Analyst Workbench | Ink Dark + Daylight Light | `views/InvestigationsView.tsx` | **Bloomberg / OpenBB** density with `224px` rail, `48px` command bar, 4-cell KPI hairline band carrying provenance denominators, sortable table with discrete `S0–S3` 4-bar chips, and `300px` context column (Feeds, Watchlist form, Latest Filings, Loss-by-severity bars, Outcome bars, draggable Saved Views, Scope `<dl>`). |
| 4. Investigation Detail | Ink Dark + Daylight Light | `views/InvestigationDetailView.tsx` | **Chainalysis Reactor** evidence-trail discipline: breadcrumb + `20px/600` headline + right-aligned action group, 3-cell Decimal KPI band, sticky underline tabs (`Evidence / Approvals / Replays / Trace`), and `300px` Issuer Dossier populated from cached `10-K`/`8-K` filings with `Item 1A` locators and cause + next-action empty states. |
| 5. Approver Queue | Ink Dark + Daylight Light | `views/ApproverQueueView.tsx` | **Verafin** alert → case workflow: `Pending / Resolved / All` tabs, bulk selection checkboxes with contextual bulk action bar, `S0–S3` chips, owner + UTC timestamps, RBAC read-only banner for non-approvers, and append-only `ReasonModal` ("no undo" warning, min 8-char rationale). |
| 6. System & Audit | Ink Dark + Daylight Light | `views/SystemStatusView.tsx` | **Behavox** surveillance & WORM posture + **Vanta** verification clarity: KPI band, linked SHA-256 chain blocks with one-time `verify-sweep` animation (honoring `prefers-reduced-motion`), explicit failure state with cause + Retry button, ML singleton thread caps, and `est.` LLM cost ledger. |
| 7. Notifications Slide-Over | Ink Dark + Daylight Light | `views/NotificationsView.tsx` | **Dataminr First Alert** severity discipline: true right-edge slide-over drawer (`max-w-[400px]`), `Today / Yesterday / ISO date` grouping, `All / Unread / Filings / Market / System` filters, pause/resume SSE toggle, mark-read, mark-all-read, dismiss (*hides without deleting*), and inline issuer dossier lookup. |

*(Embedded `Trace` view in `views/TraceView.tsx` follows the same hairline KPI band and Gantt bar table grammar inside both the Detail tab and standalone route.)*

## 4. Dual-Theme Token Parity

| Role | Dark (Ink) | Light (Daylight) |
| --- | --- | --- |
| Canvas | `#0A0C10` | `#F4F6F8` |
| Surface | `#10141B` | `#FFFFFF` |
| Raised | `#1A1F28` | `#EEF1F4` |
| Hairline | `#1C222C` | `#DCE1E7` |
| Hairline (strong) | `#2B3442` | `#C3CBD4` |
| Text / Muted | `#E8ECF1` / `#8B95A5` | `#10151B` / `#5A6673` |
| Signal (cyan) | `#4CC3FF` | `#0874A8` |
| S0 / S1 / S2 / S3 | `#556070` / `#E5A50A` / `#F76B15` / `#FF4D4D` | `#6B7280` / `#9A6B00` / `#B4470A` / `#C22B2B` |
| Success / Security | `#2BD576` / `#E858C8` | `#0E7A44` / `#A3208A` |
| Panel Shadow | `0 1px 2px rgba(0,0,0,0.45)` | `0 1px 2px rgba(16,21,27,0.06)` |

## 5. Automated Anti-Slop Audit (All 14 Frames)

| Criterion | Status | Evidence |
| --- | --- | --- |
| Zero gradient fills on surfaces/text | **PASS** | Automated regex scan over `frontend/src` & `frontend/public`: `0` hits |
| Zero glass / `backdrop-blur` | **PASS** | `0` code hits (`1` comment line in `styles.css` stating prohibition) |
| Zero emoji / pictograph icons | **PASS** | Python Unicode scan over `frontend/src`: `0` hits (Lucide SVG only; `→`, `·`, `—` as text punctuation) |
| Zero equal-card KPI grids | **PASS** | All KPI strips use `.kpi-band` with `1px` hairline cell dividers |
| Zero centered hero inside app | **PASS** | Standalone `LandingView` uses asymmetric 7/5 layout; app uses `224px` rail + `48px` command bar |
| Zero purple / indigo classes | **PASS** | `0` hits (security token `--sec` reserved strictly for security/injection flags) |
| Max `3px` border radius | **PASS** | `0` hits for `rounded-lg/xl/2xl/3xl`; `--radius: 3px` enforced |
| Single shadow level (panels/modals only) | **PASS** | `0` hits for `shadow-md/lg/xl/2xl`; single `--shadow-panel` variable |
| Zero marquee / scrolling tickers | **PASS** | None implemented |
| Zero lorem ipsum / placeholder copy | **PASS** | `0` hits; real issuers `AAPL` (`0000320193`), `TSLA` (`0001318605`), `NVDA` (`0001045810`), `10-K`/`8-K`, `Item 1A`, ISO-8601 UTC, `sha256:` digests, `est.` cost labels |
| `prefers-reduced-motion` honored | **PASS** | Global reduced-motion rule in `styles.css` disables durations |
| Persistent legal disclaimer | **PASS** | Present in Landing footer and App shell footer across all views |
| Production build clean | **PASS** | `tsc --noEmit && vite build` passed (`0` errors) |
| Visual screenshot inspection | **PENDING** | Chrome DevTools remote debugging was unavailable in this session; inspect `http://127.0.0.1:5173` locally in both themes to verify pixel rendering |

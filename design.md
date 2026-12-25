Design brief for VERIDICT — institutional financial risk control plane
Brand identity: VERIDICT is a B2B SaaS financial surveillance platform. It serves compliance officers, risk analysts, and portfolio managers at hedge funds and asset managers. The aesthetic is institutional: Bloomberg terminal density × Stripe precision × Linear dark polish. This is not a consumer app; it's an instrument.
Reference sites to visit and extract grammar from:
blackrock.com/aladdin/platforms/products/aladdin-risk — risk dashboards, multi-asset tables, restraint as the brand
verafin.com/solution/case-management/ — alert→case workflow, active→resolved visual states
chainalysis.com/product/reactor/ — investigation graph, evidence trail, "first lead to case closure" grammar
vanta.com/products/automated-compliance — Evidence Library, control chips, completion bands
dataminr.com/products/first-alert/ — real-time alert feed, severity discipline
behavox.com/products — surveillance alerts, WORM archive messaging
openbb.co — terminal density, mono numerics, sovereignty messaging
What to extract from each: Layout rhythm, density, state-chip shapes, severity color discipline, typography (mono for numerics, sans for UI), elevation models, empty states, marketing grammar vs product grammar separation.
Key screens to design (at 1440×900):
Analyst workbench (dark + light) — 224px left rail (nav + user chip), 48px sticky command bar (demo badge + bell with unread count + theme toggle), KPI hairline band (4 cells separated by hairline dividers, never equal cards; numbers carry provenance denominators like "129% of target"), dense sortable investigations table (tabular mono numerics right-aligned, severity as labeled discrete scale S0–S3 with colored bars, status chips), 300px internally-scrolling context column (Data feeds panel with EDGAR/Market state, Watchlist with add form, Latest filings, Loss-by-severity bars, Records-by-outcome bars, Saved views draggable, Scope dl).
Investigation detail (dark + light) — breadcrumb + 20/600 headline + action buttons right, 3-column KPI strip, sticky tabs (Evidence / Approvals / Replays / Trace), issuer dossier in context column (real cached filings from SEC EDGAR with form type + Item 1A locators + archive links; empty state = cause + next action, never placeholder).
Approver queue (dark + light) — alert→case transition with bulk action bar, reason-required modal ("append-only, no undo" messaging), pending investigation rows with severity + owner + timestamp.
System & Audit (dark + light) — chain blocks mid-verify sweep (one-time animation), error state with cause + retry, WORM archive status.
Notifications panel (dark + light) — slide-over from right, day grouping (Today / Yesterday / date), filters (All / Unread / Filings / Market / System), pause/resume toggle, mark-read per event, mark-all-read, dismiss (hides without deleting).
Landing page (dark + light) — marketing surface that does NOT import the app shell. Hero (headline + subhead + 2 CTAs: "View live demo" and "Read system card"), how-it-works (Scout→Quant→Critic pipeline), evidence & audit (hash-chain visual), eval gate quoting REAL numbers (recall@3 100%, obedience 0%, false-flag 0%, cassette hit 100%), security/RBAC section, footer with persistent disclaimer "Decision-support demonstration — not a trading or investment instruction." + versions + links. Marketing grammar allowed (hero, centered headline, feature cards) but no gradient soup / glass / emoji / lorem / fake logos / stock imagery.
Logo mark — geometric SVG, no raster, no gradients, no filters, no emoji, no clipart, max 2 colors. Primary mark: a "V" formed by two converging evidence/ledger lines meeting at one filled verified node (many signals → one deterministic verdict). Fallback: shield whose negative space forms a check. 24×24 grid, single stroke weight, monochrome-first (ink-on-paper AND paper-on-ink). Accent cyan ONLY on the verified node in color contexts. Crisp at 16px favicon and 96px hero. Deliverables: mark SVG, lockup (mark + wordmark horizontal), favicon SVG.
Design tokens (both themes, equal weight):
Dark theme (Ink):
Canvas: #0A0C10
Surface: #10141B
Raised: #1A1F28
Hairline: #1C222C
Text: #E8ECF1
Muted: #8B95A5
Accent: #4CC3FF (cyan)
Severity: S0 #556070, S1 #E5A50A, S2 #F76B15, S3 #FF4D4D
Success: #2BD576
Security: #E858C8
Badge tints: 8–10% accent/severity on surface
Light theme (Daylight) — cool-neutral, NOT warm paper/beige:
Canvas: #F4F6F8
Surface: #FFFFFF
Raised: #EEF1F4
Hairline: #DCE1E7
Hairline2: #C3CBD4
Text: #10151B
Muted: #5A6673
Accent: #0874A8 (cyan, same family as dark)
Severity: S0 #6B7280, S1 #9A6B00, S2 #B4470A, S3 #C22B2B
Success: #0E7A44
Security: #A3208A
Badge tints: 8–10%
Elevation: hairline + ONE restrained shadow (0 1px 2px rgba(16,21,27,.06)) on panels/modals only. Never shadow soup.
Typography:
UI: Geist Sans (or equivalent system sans)
ALL numerics/IDs/hashes/timestamps: Geist Mono (or equivalent mono), tabular, right-aligned in tables
Body: 13px
Micro-labels: 10–11px, letterspaced uppercase
Display: 20px/600
Anti-slop audit (both themes, every frame):
NO gradient fills on surfaces/text
NO glass/backdrop-blur
NO emoji/unicode icons (Lucide SVG only; →/· are text punctuation)
NO equal-card grids (KPI band is hairline-separated cells, never grid)
NO centered hero inside the app (marketing landing only)
NO purple/indigo
NO rounded-2xl (3px radius max)
NO shadow soup (one shadow level, panels only)
NO marquee/scrolling text
NO lorem ipsum
NO stock imagery
NO fake logos/testimonials
NO dead space — every pixel carries information or is structural hairline/padding
NO generic "dashboard" feel — this is an instrument, not a template
Motion budget:
Micro interactions: 120–160ms
View transitions: 200ms
One-time verify sweep on system/audit
prefers-reduced-motion honored
Real content only:
Real issuers: AAPL (CIK 0000320193), TSLA (0001318605), NVDA (0001045810)
Real SEC form types: 10-K, 8-K with Item 1A risk locators
Real timestamps: ISO-8601 UTC
Real hash prefixes: sha256
Real costs labeled "est."
Persistent disclaimer: "Decision-support demonstration — not a trading or investment instruction."
Deliverables:
All 7 screens in both themes (14 frames total)
Logo mark + lockup + favicon
Design rationale: for each frame, explain what grammar you extracted from the reference sites and how you applied it
Anti-slop audit pass/fail report
Do NOT:
Use lorem ipsum or placeholder text
Invent fake customer logos or testimonials
Use generic dashboard templates
Add gradients, glass, or emoji
Make light theme an inversion of dark — it's a first-class theme with its own elevation model
Leave dead space without structural purpose
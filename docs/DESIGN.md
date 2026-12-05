# EviNexus visual design system

**Product type: enterprise investigation software.** Use the installed `$design-taste-frontend` skill, verified against the `name` field of `/workspace/.agents/skills/design-taste-frontend/SKILL.md`. Apply its software guidance through aligned edges, a sharp radius family, one primary action per region, plain copy and product-led compositions. Use its layout, system, software section and motion guidance as the visual baseline. The approved UX, roles and evidence states control what each screen presents. [UX strategy](UX_STRATEGY.md) · [PRD](PRD.md) · [Security](SECURITY.md)

## Visual identity

Make the product recognizable through a continuous workspace grid, fine horizontal rules, visible sequence numbers and technical data aligned in a consistent monospace column. A narrow cyan edge marks current navigation or a selected view. Amber, red and green convey the meaning of explicit status labels. Reserve generous breathing room for page titles and keep the work itself dense. Align the title, tabs, toolbars and table edges to the same content rails.

Use a plain EviNexus wordmark with the approved capitalization. The landing page leads with “Digital Evidence. Verified Integrity.” and one sentence naming the audience and task. Workspace headings name the investigation, case or evidence item. Buttons use action and object where helpful, such as **Verify and download original**. The identity uses flat fields, the actual product and restrained linework. Keep each surface to two container levels at most. Avoid repeated KPI grids, neon, ambient effects, hacker imagery and ornamental chrome.

## Token source and application

The CSS file is the reference specification. Components consume semantic custom properties with the `--ev-` prefix. Map framework or component-library aliases to these properties at the theme boundary. Set application body text and surface explicitly. Keep dark mode consistent across native inputs and the app. Import the fonts locally through the project’s approved build path and retain fallback stacks. Screenshot tests later should use the loaded fonts. [CSS tokens](design-tokens.css)

| Family | Usage |
| --- | --- |
| Surfaces | Canvas `#090E17` for app ground and gutters. Surface `#111827` for tables, editor regions and sidebar. Raised surface for overlays. Dedicated input, hovered and selected fills. |
| Text | Primary for names and control labels. Secondary for metadata. Muted for supplementary text and placeholders. Placeholder text supplements a visible label. |
| Actions | Approved primary `#06B6D4` with dark foreground. Hover and press change the cyan fill. Secondary buttons use surface, primary text and the control border. Text links use light cyan plus underline where embedded in prose. |
| Boundaries | Quiet divider for redundant row or section separation only. Use the stronger control border for inputs and secondary controls and where an outline identifies selection or an interactive boundary. Use a focus ring independent of hover and selection. Indicators include a programmatic state and a visible cue. |
| Status | Approved success `#10B981`, warning `#F59E0B` and error `#EF4444` serve the icon/rail role. Lighter text variants sit on dedicated solid tinted surfaces. Info and neutral follow the same pairing. A destructive action uses a lighter red fill with a dark label. |
| Layers | No shadow on tables or ordinary sections. Popover and modal shadows supplement a strong edge. Use the layer tokens for sticky content, popovers, modal and notices. An active modal keeps competing toasts out of its focused region. |

Use the tested pairs below. Avoid applying opacity to foreground text or required borders. Place the cyan focus outline outside the component with a 2px canvas-colored gap, so cyan controls retain a distinct ring. On overflow containers, leave room for the ring and offset scroll for sticky areas. In forced-colors mode, use system colors and persistent outlines with the same icon/label meaning. Measure any new pairs before adding them to the theme.

### Contrast verification

Calculated with WCAG relative luminance from the solid sRGB tokens. Rows show the lowest ratio over each role's tested pairings, including hover and selected surfaces. The quiet divider is decorative. Any boundary that is necessary to identify a control uses `control-border`. Ratios verify the specification. Rendered contrast, focus visibility and high-contrast mode still need testing on actual pages. [WCAG 2.2](https://www.w3.org/TR/WCAG22/)

| Role | Lowest pair in set | Measured | Required |
| --- | --- | ---: | ---: |
| Primary text | `text` / `surface-selected` | 12.53:1 | 4.5:1 |
| Secondary text | `text-secondary` / `surface-selected` | 8.62:1 | 4.5:1 |
| Muted text and placeholders | `text-muted` / `surface-selected` | 5.81:1 | 4.5:1 |
| Link default and hover | `link` / `surface-selected` | 9.47:1 | 4.5:1 |
| Primary button label | `on-primary` / `primary-active` | 5.95:1 | 4.5:1 |
| Primary button fill | `primary-active` / `surface-selected` | 4.36:1 | 3:1 |
| Danger button label | `on-error-action` / `error-action` | 6.77:1 | 4.5:1 |
| Danger button fill | `error-action` / `surface-selected` | 4.96:1 | 3:1 |
| Control and selected-cell boundary | `control-border` / `surface-selected` | 3.59:1 | 3:1 |
| Focus ring | `focus` / `surface-selected` | 9.47:1 | 3:1 |
| Chart axis labels | `chart-axis` / `surface-raised` | 6.74:1 | 4.5:1 |
| Chart series marks | `chart-series-3` / `surface-raised` | 8.78:1 | 3:1 |
| Success status label | `success-text` / `success-surface` | 9.64:1 | 4.5:1 |
| Success status icon and rail | `success` / `surface-selected` | 5.41:1 | 3:1 |
| Warning status label | `warning-text` / `warning-surface` | 10.37:1 | 4.5:1 |
| Warning status icon and rail | `warning` / `surface-selected` | 6.39:1 | 3:1 |
| Error status label | `error-text` / `error-surface` | 8.03:1 | 4.5:1 |
| Error status icon and rail | `error` / `surface-selected` | 3.65:1 | 3:1 |
| Info status label | `info-text` / `info-surface` | 11.00:1 | 4.5:1 |
| Info status icon and rail | `info` / `info-surface` | 5.66:1 | 3:1 |
| Neutral status label | `neutral-text` / `neutral-surface` | 8.88:1 | 4.5:1 |
| Neutral status icon and rail | `neutral` / `surface-selected` | 5.81:1 | 3:1 |

### Typography, geometry and icons

- Geist for interface and landing copy, with Inter and system fallbacks. JetBrains Mono for hashes, IDs, UTC timestamps, byte sizes and sequence values. Use tabular numerals in comparisons. Keep status text in sans. Body is 16/24 px, dense table and form support text 14 px with about 20 px leading, and short supporting labels 12 px with about 17 px leading. Section titles are 20 px, app page titles 32 px, landing display 32–64 px. Use 400 body, 500 labels, 600 titles and 700 for short display emphasis. Allow wrapping and browser zoom.
- Base space unit 4 px. Use 8 px for related inline elements, 12–16 px for field and row groups, 24–32 px between app sections, 48–64 px between public sections. Use 1px rules and 4/6/8 px radii for controls, panels and overlays. Chips use 4 px. Avoid shadow stacks and nested rounded boxes.
- Use Lucide icons at 16 px in rows and labels, 20 px for navigation and controls, and 24 px for standalone state illustrations. Use a 1.75 stroke for the family. Decorative icons are hidden from assistive technology. Named icon buttons have an explicit accessible label and an adequate hit area. Keep third-party product marks in their authorized form if genuinely needed. Use generic file icons for evidence types without verified brand identity.

## Shell and responsive layout

| Viewport | Shell | Content and table behavior |
| --- | --- | --- |
| Desktop ≥1200 px | 224 px fixed-width sidebar in layout and 56 px header. Sidebar contains product, active navigation, authorized Administration and Account entry. Header shows context and account controls. Sidebar scrolls independently if needed. | 12 columns, 24 px gap and 32 px outer gutters. Cap workspace inner width at 1536 px. Align report and form blocks to a narrower reading measure without shifting their left edge. Tables fill their region. |
| Tablet 768–1199 px | Collapse persistent sidebar into a labeled navigation drawer. Keep Menu, current context and Account reachable. | 8 columns with 16 px gap and 24 px gutters. Main and supporting detail regions can stack. Keep evidence label, availability and recorded date visible when space allows. Move secondary technical fields to detail. |
| Mobile 320–767 px | Menu, page context and account access in a compact header. Navigation drawer may occupy full width. Wrap titles and prevent sticky regions from hiding focus. | 4 columns, 16 px gap and gutters. One reading column. Actions and filters wrap in order. Use compact evidence summaries or a keyboard-reachable labeled table scroller where comparison requires it. No page-level horizontal scroll. |

Prefer one persistent primary action within the page header, gated by case authority and state. Place breadcrumbs above the title and case-local tabs immediately below it. Use a 2px active tab rule plus type weight and semantic selected state. Give desktop table rows a 44 px minimum and 52 px for a comfortable variant. Use 32 px compact controls only on fine-pointer layouts with sufficient spacing and accessible targets. Touch controls default to 44 px. Provide a real heading or list caption even if visually unobtrusive. Support 320 CSS px and 400% desktop zoom. Avoid a permanent mobile bottom bar that obscures form and dialog content.

## Reusable component inventory

| Component | Anatomy and variants | Visual and interaction criteria |
| --- | --- | --- |
| Shell, sidebar, header, tabs | Wordmark, navigation groups, breadcrumb, title, context/state, one main action | Current nav uses edge + text weight + semantic state. Show scoped case title only after an authorized response. Roles may have different entries. |
| Button and action link | Primary filled, secondary bordered, text link; danger fill only in a confirmed destructive context | Focus outline stays distinct. Pending uses a stable label or an explicit progress label. Secondary action remains readable on hover. Avoid moving controls when content updates. |
| Data table and pagination | Caption, header/sort, cells, row link, menu, page controls | Align text left and numbers right. Show soft row dividers and a more visible selection mark where needed. Use one state/status cell per concept. Only actual sortable columns receive sort controls. Unknown totals stay absent. |
| Field and form group | Label, helper, input, validation and optional reason; textarea, selector, file field | Outline distinguishes form controls from their surface. Error text is visible and attached to the field with a summary for failed submit. Keep work on failure unless the field contains a secret. |
| Dialog | Heading, affected object and expected result, body, Cancel and action | Default max width 560 px and inset edge; reflow into the viewport without hiding actions. Strong border, one shadow and uniform scrim. Move focus into the dialog and return it on close. |
| Drawer | Titled overlay for navigation and supplemental context | Desktop context drawer up to 420 px, full width on compact screens when needed. Avoid an extra modal for a complex form. Use modal focus behavior when the drawer blocks the page. |
| Dropdown | Labeled trigger, list with current item, one-line separators as needed | Align to its trigger, reposition above if space is limited, support keyboard and Escape. Roving focus follows the semantics of the primitive. |
| Tooltip | Brief supplementary text on hover and focus | Never the sole source of a control name, reason, status or full digest. Dismissible and stable on hover. |
| Toast and inline banner | Small status with icon, short text and optional action | Toast for low-risk feedback such as copy complete. Persistent banner for upload failure, expired session, permission change or unsafe state. Announce once and never place chrome over focused controls. |
| Status badge, indicator and progress | Compact outlined or tinted label, meaningful icon and optional UTC observation time | Shape and wording distinguish statuses without color. Indeterminate jobs use a status label, measured sends use determinate progress with a visible phase label. |

### Evidence components

| Component | Display rules |
| --- | --- |
| Hash and ID field | Name the field and source, then show monospace value and explicit Copy. Use leading and trailing segments in narrow summaries with full selectable text in detail. Permit a wrapped hash within the viewport. Keep declared and observed hashes in distinct labeled rows. Put technical identifiers in a consistent column. |
| Metadata and provenance | Use a definition list with short labels and wrapping values. Pair file size with IEC units and an exact byte count in detail. Render submitted strings as plain text. Show only authorized fields and never render active previews or storage paths. |
| Custody and audit timeline | Align authoritative sequence, icon/rail, event, actor, UTC and reason. Distinguish proposals, approvals and acceptance with wording and shapes. A current holder always appears outside the event sequence. Group matching UTC dates visually without reordering events. |
| Verification result | Separate availability from observed integrity. An eligible authoritative MATCH can read “Verified at [UTC]”. “Verification pending” marks an active check without removing historical observations. “Hash mismatch” is failure; “Unable to verify” indicates incomplete observation; “Integrity unknown” indicates insufficient evidence. A red quarantine availability label carries a reason where allowed and does not imply the mismatch was necessarily the reason. |
| Acquisition and processing | Label the phases separately, such as Sending bytes, Finalizing upload and Verifying stored bytes. Only use a determinate bar for known byte movement. Queue, retry wait, unsupported, failed and cancelled each use a distinct text label. Successful analysis is an analysis result and does not promote the integrity badge. |
| Restrictions | Show availability and policy constraint independently. Archived records retain authorized read context. Holds and review requirements use neutral or amber tones. Keep blocked actions noninteractive and explain the reason only if the resource is already visible to the actor. |

### Charts and states

Use tables when exact values or case-by-case actions matter. Add a chart only when a comparable trend or distribution is backed by a scoped, authoritative dataset. A chart title names metric and unit. A supporting label gives time window and last updated UTC. Use the series tokens in order with direct labels, dash patterns or marker shapes. Cyan, light blue, pink and off-white are categorical here. Reserve the status color set for semantic outcomes. Avoid encoding a result in hue alone. Separate adjacent areas with a canvas gap or strong outline. Verify those pairings if a new chart type is introduced. Keep gridlines visually subordinate, provide a textual summary and a keyboard-accessible equivalent table. No dashboard chart is required to fill space.

| State | Composition |
| --- | --- |
| Empty | Keep title, filters and navigation in place. Use one quiet message and the relevant permitted action or filter reset. |
| Loading | Reserve header, rows and panel dimensions with static skeletons and a busy label. No fake evidence IDs, counts or green states. |
| Partial or stale | Preserve readable results, label the affected region, show freshness if known and offer local retry. Withhold dependent actions when their source is unavailable. |
| Error | Place a persistent error block adjacent to the affected task. Red rail plus icon and plain text. Use a safe retry and correlation ID where returned. |
| Restricted access | Use a neutral missing-or-inaccessible screen for out-of-scope links. For a visible restricted record preserve safe context, show the state label and explain available next actions. Clear restricted cached data after revocation. |

## Representative screen compositions

Use these reference layouts at 1440 px. Lines mark alignment and hierarchy, not an extra border on every element. The layouts apply to authorized content, with no sample numbers and no implied change to existing contracts.

```text
COMMAND CENTER
224px navigation    12-column workspace · equal 32px gutters
┌──────────────────┬────────────────────────────────────────────────────────┐
│ EviNexus         │ Workspace                                      Account│
│                  ├────────────────────────────────────────────────────────┤
│ Command center   │ Command center                           [Open cases] │
│ Investigations   │                                                        │
│ Cases            │ Resume work · assigned case list    Workspace links    │
│                  │ 8 columns                            4 columns         │
│ Administration*  │ ────────────────────────────────    ───────────────── │
│                  │ Case name          State     Open   Investigations    │
│                  │ Case name          State     Open   Reports by case   │
│                  │ [Previous] [Next]                   System audit*     │
└──────────────────┴────────────────────────────────────────────────────────┘

EVIDENCE VAULT
┌──────────────────┬────────────────────────────────────────────────────────┐
│ Workspace nav    │ Investigation / Case                                 │
│                  │ Evidence vault                     [Acquire evidence]*│
│ Cases            │ Overview   Evidence   Analysis*   Reports*   Audit*   │
│                  │ ────────────────────────────────────────────────────── │
│                  │ [State] [Creation time sort]      [Find on this page] │
│                  │ Evidence          Availability      Recorded UTC  Size│
│                  │ [Evidence label]  [Available]       date time      size│
│                  │ [Evidence label]  [Quarantined]      date time         │
│                  │ [Previous]                                 [Next]     │
└──────────────────┴────────────────────────────────────────────────────────┘

EVIDENCE DETAILS
┌──────────────────┬────────────────────────────────────────────────────────┐
│ Workspace nav    │ Investigation / Case / Evidence vault                │
│                  │ Evidence label          [Verify and download original]*│
│ Cases            │ Overview · Provenance · Integrity · Custody* · Analysis*│
│                  │ ────────────────────────────────────────────────────── │
│                  │ Verification history (8 cols)    Record summary (4)   │
│                  │ Last applicable result           Availability         │
│                  │ UTC · observed digest [Copy]     Original SHA-256      │
│                  │ Recent check events              Evidence ID / size   │
│                  │ [Request verification]*         Current holder        │
└──────────────────┴────────────────────────────────────────────────────────┘
* Scoped and state-dependent actions or views.
```

At tablet width, supporting columns stack below primary content, with availability repeated in the detail heading where needed for decision-making. At mobile width, header actions wrap below title, tabs remain individually reachable, filters stack, and each evidence summary exposes label, availability and recorded time. Full hash and timeline stay selectable and wrap at detail widths. The vault list does not display verification when the API only returns lifecycle and digest.

## Landing page direction

Use one software hero with aligned typographic and product columns. The first viewport should give the product name, category, a concise audience statement and **Sign in**. Use a single static, full product frame from the genuine Evidence Details screen once that screen exists. If it uses synthetic records, label the sample in the frame and keep it disconnected from private data. Until there is a real product screen, use the intended type hierarchy and a factual static “Acquire · Verify · Review” sequence. This reserves the product role without inventing a successful check or presenting a generic decorative dashboard.

Plan distinct sections around one idea each: product introduction, workflow, then sign-in close. Keep both edges aligned, use solid surfaces and let sections expand with content and zoom. A single typographic close can repeat “Sign in” as the final action. Give the product frame an accessible text equivalent where needed. No fabricated telemetry, customer claims or implied certification.

## Motion

Use one ease-out curve. Keep pointer feedback at roughly 90–150 ms, overlays at 120–200 ms and an optional one-time landing entrance up to 240 ms. Introduce only small opacity or transform changes to communicate action, appearance of an overlay or visual placement. The landing action and title stay available immediately. Regular workspace rows remain stable during polling. The optional landing entrance is the single presentation accent; continuous loops, shaders, parallax, scroll choreography and animated charts have no role in this design. Mid-transition interactions remain interruptible. Reduced motion uses zero-duration transitions with the same state, focus and content. Progress information survives with a text update and static indicator.

Phase 9 applies the existing CSS motion tokens and one ease-out curve. Emil Design Eng guided which interactions needed motion, Animate guided the CSS and pointer feedback, and Choreograph guided timing across each overlay and its scrim.

| Interaction | Timing and behavior |
| --- | --- |
| Button press | The 90 ms token governs a 2% scale change for pointer press on hover-capable devices. Keyboard focus and disabled states appear immediately. |
| Navigation drawer and confirmation dialog | Pointer activation starts the 200 ms panel translation and 120 ms scrim fade together. Focus moves when the panel opens. Keyboard activation and dismissal are immediate, and Radix restores focus on dismissal. The persistent desktop sidebar and active-route indicator stay stable. |
| Form dropdown | The trigger has an immediate hover surface on fine pointers. The browser renders and operates the native choices popup. |
| Clipboard tooltip | Radix manages initial hover delay, immediate keyboard focus reveal and Escape. The first pointer reveal uses a 150 ms opacity and scale entrance. The icon button has its own accessible name, and the copy outcome is announced separately. |
| Validation and processing | Validation errors, security warnings and backend job badges appear immediately. Upload uses plain status text while byte progress is unavailable. Once the browser supplies a byte count, a determinate bar displays the count. Full transfer shows that the browser sent the file and is waiting for the server. Acquisition and verified integrity still come from server results. |
| Custody timeline | Events retain their order and stay visible. Transfer IDs use the shared clipboard control and actions announce the server receipt without moving focus to the timeline. |
| Landing | Only the evidence-lifecycle heading icon receives a 240 ms entrance. The heading, workflow and sign-in remain visible from the start. |

Reduced-motion mode suppresses the pointer effects, overlay entrances, tooltip entrance and landing accent. Form messages, determinate byte counts, job states and custody receipts still update as their data changes.

## Visual acceptance checklist

- [ ] Compare Command Center, Evidence Vault and Evidence Details at 1440, 1200, 1024, 768, 390 and 320 CSS px. Confirm title, actions, tabs and tables share edges. Check at 400% zoom that only labeled table regions scroll sideways.
- [ ] Confirm loaded type, matching 4/6/8 px radii, stable row heights and no layout shift when data arrives or errors expand. Test long case labels and 64-character hashes.
- [ ] Verify measured token pairs against rendered elements, including hover, pressed, selected, dialog, badge and input error states. Confirm the focus ring is visible and unobscured. Check forced-colors, reduced motion and keyboard operation.
- [ ] Compare verification pending, failed, unknown, unavailable and verified side by side without color. Show UTC only for a known observation. Confirm matching transport or parser output never produces a verification badge.
- [ ] Review empty, loading, stale, partial, denied and restricted states with synthetic records. Verify private content clears on access loss and protected controls act only on authorized records.
- [ ] Inspect the landing at desktop and compact widths. The one main action is easy to locate and any shown product view is genuine and safe to publish.
- [ ] Review component reuse and run the applicable Phase 3 frontend acceptance batch when a route exists. Screenshots, accessibility output and browser performance evidence belong to that implementation review.

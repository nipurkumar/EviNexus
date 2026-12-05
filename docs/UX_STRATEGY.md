# EviNexus UX strategy and information architecture

Phase 3 is an interaction specification. Screen labels and wireframes describe planned behavior. Acceptance gates apply when the corresponding API and interface are available. [Product requirements](PRD.md) · [Architecture](ARCHITECTURE.md) · [Database](DATABASE.md) · [API](API.md) · [Security](SECURITY.md)

## Research and decisions

EviNexus is a desktop-first investigation workspace with responsive access for review and handoffs. Its users need to locate the right case, distinguish observations from conclusions, and understand who can take the next action. The planned stack is Next.js. The workspace has no implemented frontend.

Verified the installed skill invocation as `$ui-ux-pro-max` from the `name` in `/workspace/.agents/skills/ui-ux-pro-max/SKILL.md`. Ran its Python search workflow without persisting a generated design system. The system query `enterprise cybersecurity investigation dashboard` with density 8 and motion 2 suggested operations-oriented content and Cyberpunk UI. The narrower `enterprise incident case management` query returned a low-effects dark style. Adopt scan-friendly density and freshness labels. Keep the approved dark canvas, cyan primary, semantic status colors, Geist or Inter, and JetBrains Mono. Reject the suggested neon treatment, palette substitutions, decorative effects and public telemetry.

| Research observation | Selected EviNexus pattern | Alternative rejected and reason |
| --- | --- | --- |
| Sentinel documents an incident detail view that brings related entities and events into a case chronology. [Microsoft Learn](https://learn.microsoft.com/en-us/azure/sentinel/incident-investigation) | Case-first routing with evidence detail and distinct custody and audit timelines. Maintain a stable link to each record. | One chronological feed for every event would obscure which history describes custody and expose unrelated data across roles. |
| NIST distinguishes collection, examination, analysis and reporting and describes maintaining a custody log and verifying integrity. [NIST SP 800-86](https://nvlpubs.nist.gov/nistpubs/legacy/sp/nistspecialpublication800-86.pdf) | Show acquisition, original verification, job output and report publication as separate stages. Each stage has its own timestamps and result. | One success badge would imply that upload, hash comparison and interpretation established the same fact. |
| Local skill queries `keyboard focus modal`, `error summary validation` and `accessible authentication` returned relevant focus, inline-error and password-manager guidance. GOV.UK also pairs a focused summary with field errors. [GOV.UK Error summary](https://design-system.service.gov.uk/components/error-summary/) | Show the correction at the field, focus a linked summary on failed submission, and permit paste and credential autofill. | Toast-only form errors and manually typed password challenges make correction and sign-in harder. |
| Local queries `dense data table sorting` and `upload progress feedback` returned table overflow and progress guidance. The responsive table and step feedback fit. Bulk editing and haptics have no MVP use here. | Semantic tables, bounded pages, responsive visible essentials and separate byte-transfer and verification feedback. | Infinite scroll impedes returning to a specific record. Bulk sensitive actions would hide per-item review and exceed the contract. |
| Status and table-header searches had off-target hits. Narrower searches for `semantic status indicators` and `table accessibility headers` did not supply precise guidance for status semantics or sortable header labeling. The Next.js query `URL filters pagination` and narrower retry `cursor pagination query params` returned generic link or metadata guidance. | Use general skill guidance for labeled states and deep links, plus WAI guidance for actual table and keyboard semantics. Treat URL and cursor behavior below as project design. [WCAG 2.2](https://www.w3.org/TR/WCAG22/) · [WAI sortable table example](https://www.w3.org/WAI/ARIA/apg/patterns/table/examples/sortable-table/) | A keyboard-managed spreadsheet grid adds navigation complexity to a mostly read-only list. |

Personas are role-based design hypotheses. Validate them with synthetic case walkthroughs when a prototype exists.

## Personas and tasks

| Persona | Goal and typical workflow | Needs at decision time |
| --- | --- | --- |
| Administrator | Provision an invited account, issue a private credential token, assign eligible roles or revoke access. Review redacted system audit and policy revisions. | Account status, existing eligibility, session revocation impact, confirmation of token issue and audit reference. Case contents require an independent case membership. |
| Investigator | Start an investigation, create a case, assign eligible members, review evidence and findings, publish a versioned report, then close the case. | Owning investigation, member roles, evidence and check status, report draft/version distinction and blockers to closure. |
| Forensic Analyst | Open assigned evidence, check its availability, run a supported metadata profile, follow queue status, then inspect findings and derived artifacts. | Exact evidence reference, verification time, input digest, profile and tool versions, attempts and limits, and why a result is absent or unsupported. |
| Evidence Custodian | Reserve an upload, record declared source, submit bytes, follow verification, handle restrictions and arrange transfers. Maintain case holds and request archival. | Case state, recorded holder, attempt status and deadline, verification result, recipient and expiry, incident history, approval and hold status. |
| Auditor | Open assigned case, inspect scoped audit or custody sequences and checkpoint references, request a verification, then review a recovery or archival decision if authorized. | Authoritative event order, actors and reason, verified checkpoint coverage, current approval context and published report versions. Original download is outside this case role. |

The effective role comes from the case membership and current eligibility. A person may have distinct roles across cases. Use the server to authorize every read, mutation and download. Preserve useful read-only navigation even when a workflow action is unavailable.

## Sitemap and navigation

```text
Public
├─ Overview (/)
├─ Sign in (/sign-in)
├─ Activate account (/activate)
└─ Reset password (/reset-password)
Workspace (/app)
├─ Command center
├─ Investigations → investigation overview → case
├─ Cases → case workspace
│  ├─ Overview and members
│  ├─ Evidence vault → acquire / attempt status / evidence detail
│  │  └─ Overview | Provenance | Integrity | Custody | Analysis (authorized)
│  ├─ Analysis entry point → select evidence → per-item jobs → findings / artifacts
│  ├─ Reports → draft (Investigator) / published version
│  └─ Audit and checkpoints / Retention and holds (authorized)
├─ Administration (global Administrator)
│  ├─ Accounts and eligibility
│  ├─ System audit
│  └─ Retention policy revisions
└─ Account → session information and sign out
```

Use a persistent workspace nav on wide viewports, a collapsible drawer on narrow ones, and labeled case tabs near the case heading. Show the active case name and state on sensitive screens and confirmations. Breadcrumbs and stable UI URLs preserve orientation across evidence, attempts, jobs and report versions. Verify deep-linked child records through the API and confirm their relationship to the case shown in the URL. Use a generic missing-or-inaccessible view for mismatched parentage, then link back to the authorized case index. Restore safe view state on Back. Keep the account menu distinct from case tools. Pending review links may be opened from an authorized operational handoff. A global review inbox depends on a future read contract.

## Screen specifications

### Public overview and authentication

| Screen | Structure and interaction |
| --- | --- |
| Public overview | Header with product and Sign in. Lead with “Digital Evidence. Verified Integrity.” and a brief explanation of what recorded checks establish. Follow with a static acquire → verify → review flow and the sign-in entry point. If illustrative data is shown, label it as synthetic. No live tenant indicators, public uploads, trial registration or compliance claims. |
| Sign in | Labeled email and password, optional accessible password visibility toggle, Sign in and private credential recovery guidance. Permit autofill, paste and Enter. On failure show a generic error without account enumeration. Retain email and clear password. Use `createSession` and `getSession`. Validate a relative return route and fetch its authority after sign-in. Default to command center. |
| Activate and reset | Explain that tokens come through an approved private channel. Collect token and new password in the form. Submit the token in the request body and keep it out of URLs, logs and local storage. Generic invalid/expired response with a path to request a replacement from an administrator. On success return to sign-in. |
| Session and reauthentication | Show idle and absolute expiry information in Account. If the API requires fresh authentication, preserve permitted non-secret form inputs in memory, prompt for the password and show the action again after successful reauthentication. Use the new CSRF token. On expiration or sign-out clear private cache and abandon uncommitted protected UI. Valid session rotations never extend the absolute deadline. |

### Command center and case setup

Place **Resume work** first, backed by assigned case results. Follow with visible open/closed/archived state and role-appropriate entry points. An Administrator without case access lands on administration links and system audit, with no case counts. A user with no assignments sees a neutral explanation and a return to their account. Where a query shows only one page, label the section accordingly. Service dependencies and outstanding work appear only when the source is authoritative and readable by the user. Scope each module independently so one dependency failure does not blank the rest.

| Screen | Main task and content |
| --- | --- |
| Investigation index/detail | List authorized investigations with state, ordering and open command. The detail shows the parent record, owner context and authorized child cases only. Owners can close, reopen or archive under state rules. Never display hidden case counts as closure explanations. |
| Create investigation | With eligible creation authority, collect title and optional description, review the submission and create using an idempotency key. Open the new investigation from the committed result. A denied creation leaves the user at a safe view with their draft in memory. |
| Create case | Start from the open parent investigation. Show its name before collecting case title/description. Confirm parent and use the case creation receipt to open the case. Explain the initial Investigator membership. Membership management is a separate page. |
| Case overview and members | Header shows case name, parent, state and state-appropriate actions. Investigator membership view displays role, subject and grant time. Grant or revoke with reason and current case ETag. Use a known authorized user identity or explicit user ID until a scoped eligible-user picker is specified. On 412 show the updated case before offering reapply. Archived views retain readable sections with a contextual explanation for unavailable actions. |

### Evidence acquisition

1. Open **Acquire evidence** inside an open case. Show the case name and file limit before file selection. Accept exactly one file via native file input with optional drop enhancement. Show name and size. Provide visible fields for label, declared source, method, optional notes and optional SHA-256. Label that digest **Declared SHA-256** to distinguish a source claim from the server result.
2. Validate required values, bounds, file count, maximum 256 MiB and digest shape. Offer a pre-submit summary of the target case and file. Keep safe inputs after a rejection. Reserve an attempt with an idempotency key. Two reservations or streams per user can be active. Display the server deadline and record ID once reserved. The reserving Custodian and session own the stream.
3. Start the single uninterrupted upload. Show the determinate **File bytes sent** progress bar when the client can measure it. Show a plain status message while byte progress is unavailable. When the body is sent, announce **File bytes sent. Waiting for server status…**. Show **Verifying stored bytes** when the server reports that state. A 202 or 100% sent is still pending. Poll the attempt within a bounded budget and keep a link to its status page when the ID is available. Stop at a terminal response and refresh the parent evidence.
4. If the connection drops or response is lost, show **Checking attempt status** before offering another write. A user revisiting the attempt sees server state. Pause presentation updates when the tab is hidden and refresh on return. Explain that reload during sending may interrupt the attempt. A stop-sending action aborts the client transfer and checks the server. It makes no claim to cancel completed server work.

| Attempt result | Visible copy and permitted next step |
| --- | --- |
| CREATED, STREAMING, VERIFYING | Waiting for file, sending, or verifying stored bytes. If custody review is required, show the deadline and acceptance control for an authorized Custodian. If reconciliation is pending, keep the record restricted and refresh. |
| COMPLETE | Show that stored bytes matched the recorded digest, with evidence link and verification time when supplied. |
| INTERRUPTED or EXPIRED | Explain that this attempt ended. Where the case is open and the record reconciled, offer a fresh attempt from byte zero using the evidence version. Prompt for file reselection. |
| FAILED_PERSISTENCE | Show storage verification could not complete. Preserve the record and correlation ID. Offer a fresh attempt only once the server allows it. |
| MISMATCH | Show the mismatch and quarantine state. Explain that the original attempt stays restricted. A replacement for a prepublication mismatch is a separate evidence record. |

### Evidence vault and detail

Use the case-scoped evidence endpoint. Filter by the one contract-supported lifecycle state and sort by creation time in either direction. Show 50 rows by default with supported page size up to 100, Previous/Next, a clear filter action and explicit end-of-results messaging. Keep case, state, sort, and limit in the URL, keep opaque cursor history scoped to the view, and reset it on scope or query changes. On invalid cursor, offer to return to the first page. Do not calculate a total from a single page. Provide **Find on this page** as an in-memory filter of loaded labels, IDs and visible digests. Show its current-page scope and result count. Clear the input on a scope change and keep sensitive search values out of the URL. Case-wide search, multi-state filtering and sorting by size, label or verification time require a later contract.

Table essentials are evidence label, evidence availability, integrity when sourced, recorded time and a clear link to detail. Secondary fields include byte size and digest, with access to the full value in detail. Treat duplicate results as separate records and link only to authorized matches. Avoid one request per table row for checks. The current list payload supports a lifecycle label and may include a digest. It does not expose current verification or history timestamps. Put those observations in detail until a reviewed server summary exists.

| Detail section | Content and actions |
| --- | --- |
| Overview | Case breadcrumb, label, ID, record state, size and SHA-256 if returned. Show current holder from authoritative data. For available or archived originals, eligible roles use **Verify and download original**. Progress is indeterminate during server preflight. Await a verified attachment. Show failure without creating a partial local file. |
| Provenance | Separate user-declared source/method/note and digest from measured values and acquisition history. Show the known authorized attempt link and its actor, timestamps and lifecycle. If the view has no attempt reference or access, explain the gap. Suppress raw storage keys and version IDs. |
| Integrity | Check list shows state, outcome, observed hash and size, completion time and failures. Authorized requesters trigger reverification once and follow its status. Retain historical match rows during later failures. Restricted states gate original access. |
| Custody | Current holder, open proposal if known, expiry, and chronological events. Distinguish proposed, approved recovery and accepted. Only acceptance changes current holder. Show recipient, proposer, actual holder and reason when returned. Require independent Auditor approval with fresh authentication for recovery. |
| Analysis | Visible to Investigator and Analyst. List jobs, show status and profile, and link to authorized findings and artifacts after success. Explain unsupported inputs and retry rules. |

### Integrity vocabulary

Treat record availability, current verification activity and last completed observation as distinct facts.

| User label | Source and interpretation |
| --- | --- |
| Verified at [time] | Committed published evidence plus an authoritative, applicable MATCH for the original with no newer restriction. Show the time of that comparison. A match establishes byte equality at verification time. |
| Verification pending | Acquisition is VERIFYING or a requested check is queued, running or waiting to retry. Show a prior match as history only. |
| Verification failed | Completed mismatch or an explicitly failed check. Distinguish **Hash mismatch** from **Check failed** and show the next eligible action. A mismatch keeps evidence quarantined until policy permits release. |
| Unable to verify | An unavailable read or dependency failure prevented verification. Keep last known results dated and visibly historical. |
| Integrity unknown | The UI has no applicable verified result, the result could not be loaded, or the contract cannot establish that a historical check applies to the currently published original. Show the reason if known. |
| Quarantined / Archived | Availability or disposition badges, presented separately from hash results. Reverification alone cannot release quarantine when approval rules apply. Archived evidence can still be checked and read by eligible roles. |

Never derive a match from a present hash, completed transport, successful parser job, or an independent audit checkpoint. Archive and hold do not erase history. An archived unavailable record can carry both archived case context and restricted evidence status.

### Analysis, reports, audit, retention and administration

| Screen | Decision and interaction |
| --- | --- |
| Analysis queue | Enter through selected evidence. Filter its paged jobs by supported lifecycle state. Show profile, attempts, timestamps, queued/running/retry wait/succeeded/unsupported/failed/cancelled. Poll visible active items with capped backoff. Analyst can run supported profile, cancel their nonterminal job or request a new job where eligible. A cancellation waits for server confirmation. |
| Findings and artifacts | Present profile version, input hash, tool and version when returned, findings as bounded plain text and derived hashes. Group by signature, MIME, EXIF, PDF metadata or duplicates as available. Flag unsupported, absent and unavailable results separately. Preflight derived downloads and show parent restriction. No executable content or speculative conclusions. |
| Reports | Separate drafts from published versions. Assigned Investigator edits a bounded draft, sees limitations, selects up to 100 distinct case evidence IDs and reviews the proposed scope. Publish with version precondition and idempotency key. View and download a selected immutable version as an offline HTML attachment. Display “As published” status and digest and clearly separate any link to live evidence. |
| Case audit / checkpoint review | Page scoped audit events by sequence. List checkpoint coverage and trusted manifest references. Show signature verification status only from an authorized verification process; a reference alone is not proof. Authorized reviewers can inspect the canonical event in a plain-text disclosure. Never show another case through a shared checkpoint manifest. Administrator sees the separate redacted system stream. |
| Retention and holds | Show policy revision, next review and active holds. Custodian sets/revises with a reason and may request archival of a closed case. Surface unresolved items and approval requirements with links only when scoped data is available. Auditor reviews incident approval tied to current version. A hold survives archive. Never offer delete/dispose in MVP. |
| Administration | Paged accounts with status and eligible roles. Administrator provisions, updates eligibility/creation grant, disables or re-enables and issues time-limited activation/reset tokens after fresh authentication. Token is visible only in the issuing session’s transient receipt, with an explicit copy action and private delivery guidance. Clear it on dismissal and expiry. Use separate policy-revision and redacted system-audit views. Session/account view shows only fields the contract returns. |

## State and interaction conventions

| State | Treatment |
| --- | --- |
| Initial loading | Reserve layout with accessible busy wording and no fake counts or sample records. Leave stable navigation usable. |
| Background refresh | Keep authorized results and mark update status quietly. Preserve scroll, focused row and cursor. Show last refreshed time if data becomes stale. |
| Empty / filtered empty | Distinguish “No evidence acquired” from “No results on this page” and “No records match the state filter.” Show only the eligible create action or reset filter control. |
| Error / unavailable | Give plain-language action, retry and a copyable correlation ID when supplied. Use stable codes to distinguish server unavailability, validation and conflict. Respect Retry-After and avoid unsafe automatic mutation replays. For a lost write response, reuse the same key for the same request or inspect status first. |
| Partial data | Keep sections with successfully authorized data and label the failed or stale section. Missing fields display “Not recorded” where known, or “Unavailable” when fetch failed. Disable actions that require the missing facts, and retry the affected section. |
| Unauthorized / revoked | Generic 404 for missing or inaccessible scope; 403 for a denied action on an already visible record. Clear protected UI caches on revocation and recheck links. On 401 route to sign-in with a safe return target. Do not reveal case titles or contents from a failed request. |
| Conflict / stale version | Refresh authorized context on 409 or 412. For edited drafts, compare with the latest state and let the user consciously reapply. A stale approval cannot submit without review. |

Use short labeled dialogs for discrete high-consequence actions, and a full review step for report publication or a complex archival decision. Show exact action, target ID/name, role/recipient, current state, resulting restrictions or disclosure, and reason field where required. Examples include publish a report, accept a handoff, approve quarantine release, release a hold, archive a case, issue a token or disable a user. Confirm with an action-specific verb. Put initial focus on the heading for complex content or Cancel for a short risky prompt. Download prompts show exact item and verification preflight; add confirmation only when disclosure warrants it. Never show optimistic approval or success. Double-click and Enter repeat stay bound to one command.

### Keyboard, accessibility and responsive behavior

- Target WCAG 2.2 AA. Use landmarks, a skip link, one page heading, natural Tab order, visible focus and semantic controls. Ensure sticky headers and footers never obscure the focused control. No hover-only actions or color-only status. Test ≥4.5:1 for normal text, ≥3:1 for large text and applicable non-text controls. Respect reduced motion and preserve feedback without animation.
- Dialogs move focus in, trap it while modal, close on Escape when safe and restore focus to the opener or the nearest logical control. Focus a new view heading after an intentional route change. Keep keyboard position during polling. Use a polite status region for meaningful changes and milestones, with an alert for blocking errors. Never announce every byte or poll.
- Use visible labels and accessible names for icon actions. Mark required fields in text and link validation summaries to fields. Provide keyboard and touch alternatives for drag. Design touch controls around 44 CSS px where feasible and satisfy WCAG target-size rules even in compact tables.
- Prefer wider desktop tables for comparison. At intermediate widths keep essential columns and expose secondary data via row detail. At 320 CSS px stack summaries and filters. Contain unavoidable tabular overflow in a labeled scroll region reachable by keyboard. The page itself reflows, including at 400% zoom, with sign-in, navigation and primary actions intact. Do not rely on swipe to reveal actions.
- Use semantic table captions and headers with a visible sort control and `aria-sort` on the active sorted column where applicable. Only supported sort controls are interactive. A row's label is a real link and each overflow action has its own target. Dense rows retain comfortable text line-height and a compact/comfortable density choice can follow measured need.
- Show UTC explicitly for durable events. Relative time may supplement absolute UTC and never replace it. Format sizes in IEC units with exact bytes available. Use monospaced tabular text for digests, IDs and sequence. Truncate only in summaries, preserve the full value for selection/copy, and announce copy confirmation. Treat metadata, hashes, notes and report text as plain data.
- Use ordered timelines by authoritative sequence for custody and audit, with date grouping as a visual aid. Each row shows action, actor, time, sequence and reason when returned. Show the current holder separately. Distinguish a missing page, unanchored recent events and a verified gap. Stable record links preserve context in reviews.

## Low-fidelity wireframes

Brackets indicate controls. Labels illustrate placement and order. They contain no real records.

```text
Public / authentication
+--------------------------------------------------------------+
| EviNexus                                            [Sign in] |
| Digital Evidence. Verified Integrity.                         |
| Product explanation                 Acquire · Verify · Review|
| [Sign in]                                                     |
+--------------------------------------------------------------+
| Sign in                                                      |
| Error summary if submitted with errors                       |
| Email [____________________]                                  |
| Password [_________________] [Show]                           |
| [Sign in]                  Private credential recovery help   |
+--------------------------------------------------------------+

Command center / investigation and case
+--------------------------------------------------------------+
| EviNexus     Workspace                                      v |
| Command      Resume work                                     |
| Investigations  Case label        State        [Open]         |
| Cases           Case label        State        [Open]         |
| Admin*       [Open cases]      [New investigation]*           |
+--------------------------------------------------------------+
| Investigations / Investigation name / Case name [Open]        |
| Overview | Evidence | Analysis* | Reports* | Audit*           |
| Case summary | Members* | [Add case / Edit / Close]*           |
+--------------------------------------------------------------+

Evidence vault and acquisition
+--------------------------------------------------------------+
| Case name / Evidence                           [Acquire]*     |
| [State v] [Newest v] [Find on this page________]               |
| Evidence             Availability        Recorded UTC         |
| [File label]         Available           date and time        |
| [File label]         Pending             date and time        |
| [Previous]                                   [Next]           |
+--------------------------------------------------------------+
| Case name / Acquire evidence                                 |
| [Choose file]  Name and bytes                                 |
| Label, declared source, method, optional notes and hash       |
| [Review submission]                                          |
| Attempt ID · Deadline UTC                                     |
| Sending bytes [=====   ]        Verification pending          |
| [Check attempt status]                                        |
+--------------------------------------------------------------+

Evidence detail and handoff
+--------------------------------------------------------------+
| Case / Evidence / File label     [Availability]               |
| Overview | Provenance | Integrity | Custody* | Analysis*      |
| SHA-256 [copy]                    Last observation with time  |
| [Request check]*                       [Verify and download]* |
| Check history: latest result and timestamp                     |
+--------------------------------------------------------------+
| Current holder              Pending recipient and expiry     |
| # Event · Actor · UTC · Reason          [Accept handoff]*    |
| # Previous event                                               |
+--------------------------------------------------------------+

Analysis, reports, audit and administration
+--------------------------------------------------------------+
| Case / Evidence / Analysis     [Run metadata profile]*        |
| Job / profile version      State and attempts    [Open]       |
| Findings                 Tool and input digest                |
| Artifacts                Output hash and [Download]*         |
+--------------------------------------------------------------+
| Case / Reports        Draft* | Published                      |
| Draft scope and limitations     [Review and publish]*         |
| Version          As published UTC          [Download]*        |
+--------------------------------------------------------------+
| Case / Audit           Events | Checkpoint references         |
| Sequence       Action        UTC          [Details]           |
| Case / Retention      Policy revision | Holds | Archive*      |
+--------------------------------------------------------------+
| Administration      Accounts | System audit | Policies        |
| Account       Status       Eligibility        [Manage]        |
| Action review   Effect on access   Reason      [Confirm]      |
+--------------------------------------------------------------+

Narrow workspace
+---------------------------------+
| [Menu] Case name                |
| Evidence         [Acquire]*     |
| [State v] [Newest v]             |
| [File label]                    |
| Availability · recorded UTC     |
| [Open detail]                   |
| [Previous]              [Next]  |
+---------------------------------+
* Role, state and authorization dependent.
```

## Contract boundaries and frontend batches

Keep UI capability hints conservative. Session and case responses do not expose effective action permissions, current role, acquisition history lists or all approval discovery links. Until a permitted read model is agreed, use explicit authorized routes/known IDs, role-independent readable views, and server results for action decisions. Do not probe forbidden resources, synthesize whole-case totals from pages, or infer permissions from Administrator eligibility. Proposed API refinements are a scoped capability projection, attempt history/provenance and incident review links, plus optional case-wide search and consolidated queue summaries. These are future decisions. The Phase 2 API contract remains the baseline. [API](API.md) · [OpenAPI](openapi.json)

| Frontend batch | Measurable acceptance criteria |
| --- | --- |
| A · Public, auth and shell | Complete sign-in, activation, reset and sign-out by keyboard. Password paste/autofill works. Generic errors reveal no account existence. On revoked or expired session, clearing protected results precedes sign-in. At 320 px and 400% zoom, primary actions remain visible and usable. |
| B · Command center, investigations and cases | With synthetic users for all five roles and two cases, verify that direct links and navigation show only authorized cases. Administrator without membership sees no case records or counts. Investigation and case creation preserve input on failure and produce one resource after a repeated request. A stale membership edit requires explicit reapply. |
| C · Evidence vault and acquisition | Verify 256 MiB boundary, third simultaneous reservation rejection, keyboard file selection, status after response loss, interrupted fresh attempt, and quarantine on mismatch. Test at least 101 synthetic rows across pages without inventing a count. Back restores safe filters, and “Find on this page” visibly limits scope. No upload progress state shows verified before a committed result. |
| D · Integrity, custody and retention | Fixture tests cover verified, pending, failed, unavailable, unknown and historical match with newer restriction. No failed verification produces a file. Transfer approval leaves holder unchanged until acceptance. Revoked or stale approvals fail without resetting history. Holds remain visible after archive. Check labels without color and run focus/announcement tests with keyboard and a screen reader. |
| E · Analysis, findings and reporting | Exercise all seven job states and a dependency failure; preserve page focus while polling. A restricted derived file cannot download. Published reports identify a specific version and snapshot time, preserve the historical state, and contain no original bytes. A draft is never revealed to a published-report-only viewer. |
| F · Audit and administration | Page timelines in both directions with stable sequence and accessible headers. Distinguish a listed checkpoint from validated coverage. Test unauthorized deep-link behavior, token receipt expiry/dismissal, role revocation and evidence isolation from the system stream. All sensitive confirmations state scope and restore or redirect focus appropriately. |

Before release, run task walkthroughs with synthetic cases for each role and test keyboard, screen reader, contrast, reduced motion, narrow layout and error recovery on the implemented flows. Capture actual results against these gates.

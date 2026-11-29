# WinUI UX audit and critique

Date: 2026-11-29. Scope: native Windows frontend in `desktop/Program.cs`.
Method: independent source review plus supplied historical captures. No web detector
was used because this is a native WinUI application. This reviewer performed no UI
control, real encoding, build or assistive-technology tests. One configuration-schema
unit test was run during the follow-up review and passed.

## Evidence and limits

- Product direction: `PRODUCT.md`; incumbent system: `DESIGN.md`.
- Historical captures: `.impeccable/review/winui-queue.jpg`,
  `winui-live-idle.jpg`, and `winui-settings.jpg`.
- Captures predate current settings grouping, NumberBox controls and progress fixes.
  Their flat settings layout is not evidence of the final layout.
- Current narrow-window, Windows text scaling, high contrast, Narrator, active
  encoding, validation-error and completion views remain unverified. Final visual
  and accessibility approval is withheld. No numerical quality score is assigned.

## Source fixes verified in follow-up

| Earlier finding | Current source evidence | Disposition |
|---|---|---|
| Fresh configurations omitted advanced settings | Lines 53–58 load a complete default schema and merge saved values. `desktop/default-config.json` equals `asdict(Config())`; targeted unit test passed. | Source/schema fix verified; launch interaction not retested. |
| Live page lacked stop and overall result feedback | Lines 32–33 and 96 add shared summary and stop controls; lines 145–167 share stop handling; lines 239–240 update summary on complete/fatal. | Source fix verified. Controls still participate in page scrolling. |
| Stale progress and misleading sampling ETA | Lines 223–237 reset bars on start, suppress full-video percentage/ETA during sampling, and stop/complete bars on terminal job events. Line 214 stops animation when the worker exits. | Source lifecycle fix verified; active-state capture/test remains needed. |
| Numeric settings accepted malformed values | Lines 123–132 constrain numeric controls; lines 179–183 reject non-finite or fractional integer values. | Numeric source fix verified; enum/cross-field validation remains incomplete. |
| One dispatcher callback per event and one log update per line | Lines 148–158 drain events every 100 ms and batch log changes. Lines 207–208 enqueue events and drop log events once the queue reaches 2,000. | Major source improvement verified; not a strict bound or progress coalescer. |

## Remaining priority findings

### P1 — Complete settings validation still occurs too late

Lanes, GPU preset and several hardware switches remain free-text settings. SaveConfig
writes these without validating the complete backend configuration (lines 177–195).
NumberBox validation resolves numeric syntax/range entry, but not unsupported enum
values or incompatible encoder-specific combinations. An unsupported loaded ComboBox
value can still become `auto` at line 185 rather than remain visibly unsupported.

Use a shared schema for all domains, validate combinations before saving, and show
errors near the affected fields. Preserve unknown saved values visibly instead of
silently substituting them.

### P2 — Stop controls can still scroll out of view

The live page now owns a stop action and result summary, fixing the separation
problem. They are appended after the diagnostic expander (lines 95–96), within the
same ScrollViewer as all page content. Expanding a large diagnostic view can put the
stop action below the viewport, particularly with text scaling.

Keep a compact run toolbar/status area outside the content scroll region, then
verify it at the smallest supported window and largest supported text size.

### P2 — Pending event work is only partially bounded

The timer and batched log updates are an improvement. The condition at line 208
always admits non-log events regardless of queue length, and no per-lane progress
replacement/coalescing exists. The queue can still grow if the UI remains slower
than producers. Line 211 drains the entire remaining queue synchronously on the UI
thread after process exit, which can create a completion-time pause.

Coalesce progress to the latest event per lane, retain terminal events reliably, and
apply a bounded drain policy without an unlimited UI-thread completion loop. Verify
stop and navigation responsiveness during high-volume diagnostics.

### P2 — Queue selection and control availability do not explain their behavior

ListView rows are selectable but have no selected-item remove/retry action. Only
Clear queue exists. Add videos, Clear queue and Choose output folder remain visually
enabled while busy, but their handlers return without action (lines 66, 75 and 81).

Disable unavailable controls with a reason, or support pending-queue edits. Provide
remove/retry actions for selected rows, or make a non-selectable queue if selection
has no function.

### P2 — State announcements and responsive behavior remain unverified

The progress bars have accessible names (lines 104–105), and controls use native
headers. Status and validation TextBlocks still have no explicit live-region
semantics or targeted error associations. The fixed left NavigationView and large
scrolling forms require narrow-window and text-scaling review.

Verify keyboard-only use, Narrator announcements and focus after navigation, Windows
text scaling and high contrast. Do not infer a pass from native controls or compilation.

## Design assessment

Native navigation, Mica/theme resources, selectable wrapped paths, folder picker,
progress indicators and diagnostic disclosure suit a Windows power-user utility.
Source grouping substantially improves the historical flat settings form. The
current summary and stop additions improve task continuity. The next meaningful
quality gain is reliable validation and persistent visibility of run control, rather
than extra decoration.

## Required verification before approval

1. Fresh and legacy config launches expose the same complete settings schema.
2. Sample, encode, fail, stop and complete states show correct bar lifecycle and text.
3. Stop remains reachable with expanded logs at narrow sizes and increased text scale.
4. Invalid and unsupported settings produce local actionable feedback.
5. Keyboard-only, Narrator and high-contrast checks pass.
6. Heavy event streams do not accumulate UI work or delay completion/navigation.

Disposition: principal source defects addressed; remaining material fixes and final
visual/interaction verification are still open. This is not a final approval.
Questions skipped: product direction and implementation scope were already approved
by the user; this review supplies concrete follow-up fixes rather than reopening scope.

## Post-review source fixes

The live stop button now precedes expandable diagnostics. Queue rows have explicit
Remove controls, disabled while encoding; busy queue/destination actions explain
why they are unavailable. Remaining free-text tri-state/NVENC modes are validated
before saving. A final visual/scaling pass remains outstanding after these changes.


## Final implementation and interaction follow-up — 2026-11-29

- Save/start now validate through the shared backend schema before file writes.
- Native test configurations can use KAIZEN_CONFIG without changing normal settings.
- Pending lifecycle/log events use a bounded 512-event channel with backpressure;
  progress is coalesced per lane. Completion yields between bounded drains.
- Actual isolated CPU encoding was observed with a named progress bar at 10.7%,
  an accessible stop button, and subsequent successful completion at 100%.
- Empty destination produced a visible actionable error and left the app usable.
- Local captures: .impeccable/review/final/queue.jpg, live-active.jpg,
  live-completion.jpg and validation-error.jpg. Captures are not pushed because
  they contain local paths. A drag attempt did not establish a narrower viewport;
  narrow/scaling/high-contrast/Narrator verification is still not approved.
- GitHub issue #6 remains the explicit accessibility verification gate.

# Desktop UX audit — implementation checkpoint

Scope: WinUI `desktop/Program.cs`; GTK FFmpeg feature access. Native source review,
unit tests and build verification. This is not a completed visual/accessibility audit.

## Addressed findings

- WinUI destination selection required manual typing: added native FolderPicker.
- Queue presented unstructured full paths: separated filename and wrapped full path.
- Common encoder/preset values required memorisation: added dropdown controls.
- Live view lacked progress indicators: added per-lane progress bars.
- Settings save feedback appeared on another page: added local feedback.
- Diagnostics dominated the live page: moved into an expander.
- GNOME exposed only a fixed option subset: added installed-capability catalog and
  expert argument-array workbench, with no shell expansion.

## Outstanding material findings

- P1: WinUI numeric fields still need inline range validation before saving.
- P1: WinUI sample-stage progress needs explicit stage semantics.
- P1: Expert jobs need saved recipes and structured multi-input visual editors for
  users who cannot author FFmpeg arguments.
- P2: WinUI log updates enqueue individual events and should be coalesced for heavy logs.
- P2: Windows text scaling, high contrast, screen-reader traversal, and narrow-window
  captures have not been verified in this checkpoint.

## Critique disposition

Independent finish reviewer requested current captures covering populated queue,
active encoding, validation errors and completion at representative sizes. Those
are not yet supplied. Final critique disposition is **recapture**, not approved.
PRODUCT.md init awaits the user's product-direction confirmation.

## Verification

49 tests passed; two opt-in real-media tests skipped in the default run. WinUI
Release build passed with zero warnings/errors. Previous real-media and full-length
results are historical evidence, not verification of every new workbench operation.

## Follow-up implementation

The confirmed direction is now in PRODUCT.md. Added multi-input/output visual
composition, typed installed AVOption discovery, and 18 media workflow forms.
Five real-media integration cases passed, including new remux/resize/thumbnail jobs.

WinUI follow-up includes grouped settings, shared defaults with a schema regression
test, bounded numeric fields, named progress bars, phase-aware progress and ETA,
terminal progress cleanup, live stop/status controls, and batched UI event/log
updates. Refer to WINUI_REVIEW.md for the independent review and remaining gaps.
Older unresolved findings above are historical and should be read with this update.

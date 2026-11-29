# FFmpeg feature coverage

Updated 2026-11-29. Installed-build command access and dedicated workflow coverage
are separate from validation of every codec/device/server combination.

| Category | Implemented GUI | Evidence / limits | GitHub |
|---|---|---|---|
| Installed capabilities | Searchable catalog and component help | Reads local build; hardware still needs a device probe | #5 closed |
| CLI/codec options | Typed controls, enums, flags, stream specifiers, scoped/repeatable values | Irregular help can be overridden as a flag or value; expert workbench preserves exact arguments | #5 closed |
| Inputs/outputs | Ordered multi-input/output form | Argument-order tests and real mapped multi-output encoding | #1 closed |
| Complex filters | Node/link form editor, discovered parameter controls, validation, stream maps | Real scale/expression escaping/split/overlay/volume tests; no drag-and-drop canvas | #1 closed |
| Inspection/metadata | FFprobe summary/format/streams/chapters, arbitrary container/stream tags | Real tag/chapter roundtrip, corrupt input and original preservation tests | #2 closed |
| Video/container | Encode, trim, remux, resize, pixel format, bitstream filter forms | Real remux/resize/yuv444p/Annex B tests | #5 closed |
| Audio | Encode/extract, filter chain, loudness, sample format/rate/layout | Real 48k stereo and normalisation outputs | #5 closed |
| Subtitle/image | Subtitle mux/extract and thumbnail forms | Real subtitle and image outputs | #5 closed |
| Concatenation | ffconcat-list form | Real concatenated output test; source streams must match for copy mode | #5 closed |
| Streaming | HLS/RTMP/UDP/SRT forms and installed protocol help | Local HLS and localhost UDP verified; external RTMP/SRT servers untested | #3 closed with limits |
| Capture | Desktop/DirectShow forms, runtime device enumeration | Windows desktop capture and discovery verified; no camera activated | #3 closed with limits |
| Recipes/media I/O | Versioned import/export; binary stdin/stdout files | NUT binary roundtrip, no-overwrite output and graceful MP4 stop tests | #4 closed |
| WinUI UX | Shared-schema validation, bounded events, coalesced progress, isolated test config | Actual active/completion/error interaction captured; scaling/high contrast/Narrator remain open | #6 open |

## Execution model

Every dedicated job is generated for review in the workbench, not automatically
executed. Guided quality checks and the manifest apply only to guided jobs. Expert
jobs can address files, devices and networks and deliberately support FFmpeg's own
options. Binary stdout writes a new chosen file; stdin reads a chosen file. Normal
stop asks FFmpeg to finalize, with bounded termination fallback.

## Verification

99 unit/application tests passed in the latest default run; six explicit opt-in
cases were skipped by default. Five real-media integration cases, plus a separate
opt-in Windows desktop-capture case, passed when enabled. Additional synthetic
integration tests cover metadata, graph compilation, formats, recipes, media pipes,
HLS and localhost UDP. WinUI Release builds cleanly. The full-frame VMAF result in
prior history is evidence for one source/settings combination, not all encoders.

## Remaining gate

https://github.com/SugeethJSA/kaizen/issues/6 tracks actual Windows text scaling,
high contrast and Narrator plus final independent review. The parent coverage
tracker https://github.com/SugeethJSA/kaizen/issues/7 remains open until this gate
has evidence. No claim of tested compatibility with every protocol, codec,
filter combination or physical device is made.

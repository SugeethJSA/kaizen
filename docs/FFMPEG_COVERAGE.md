# FFmpeg feature coverage

Updated 2026-11-30. Installed-build command access and dedicated workflow coverage
are separate from validation of every codec/device/server combination.

| Category | Implemented GUI | Evidence / limits | GitHub |
|---|---|---|---|
| Installed capabilities | Searchable, human-readable catalog: parsed options with type/default/range/choices, plain-language section labels, component help, and a verbatim toggle | Reads the local build's help text; unparsed lines kept verbatim; hardware still needs a compatible device and driver; no claim about every codec or combination | #5 closed |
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

The FFmpeg features page is a read-only explorer of the local build. Its default
view renders the parsed options in plain language (including types, defaults,
ranges, named choices and descriptions) and keeps any line it could not parse
verbatim. Search covers parsed option fields and section-level notes; extra
verbatim notes attached to an individual option are displayed but are not
searched. The "Verbatim FFmpeg output" toggle shows the original text exactly
as printed, section headers included, and searches those raw lines, so nothing
the build reported is hidden. Reading the catalog does not test that a
codec, filter combination or physical device actually works.

## Verification

The central verifier (`tools/verify.py`) is the single gate; its latest recorded
run is in `docs/DRIFT_REGISTER.md` (D-007/D-008: 222 passed, 6 skipped). D-009's
readable catalog was checked locally with `py_compile` on the two changed
modules and a non-GTK import smoke test of `kaizen.capabilities` and
`kaizen.ffmpeg_options`; no GUI session, device probe or full-suite run is
claimed for this documentation update. Five real-media integration cases, plus
a separate opt-in Windows desktop-capture case, passed when enabled in earlier
waves. Additional synthetic integration tests cover metadata, graph
compilation, formats, recipes, media pipes, HLS and localhost UDP. WinUI
Release builds cleanly in earlier waves. The full-frame VMAF result in prior
history is evidence for one source/settings combination, not all encoders.

## Remaining gate

https://github.com/SugeethJSA/kaizen/issues/6 tracks actual Windows text scaling,
high contrast and Narrator plus final independent review. The parent coverage
tracker https://github.com/SugeethJSA/kaizen/issues/7 remains open until this gate
has evidence. The readable catalog reports only what the installed FFmpeg build
prints; no claim of tested compatibility with every protocol, codec, filter
combination or physical device is made.

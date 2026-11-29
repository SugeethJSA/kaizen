# FFmpeg feature coverage

This ledger separates command access from dedicated visual workflow coverage.
The installed FFmpeg build and available devices are the capability authority.

| Category | Catalog / command access | Visual coverage | Verification |
|---|---|---|---|
| Encoder/decoder options | Installed help and workbench | Typed option controls with enum choices | QSV discovery tests; prior CPU/QSV encoding tests |
| Multi-input/output jobs | Exact ordered arguments | Input/output rows and option scope selection | Argument-order unit tests |
| Video encoding and remuxing | Full command access | Dedicated forms | Real remux and resize outputs tested |
| Audio encoding/normalisation | Full command access | Dedicated forms | Argument construction; codec combinations unverified |
| Video/audio filters | Installed filter help and full graph arguments | Chain fields, resize and overlay forms | Resize output tested; node-graph editor not implemented |
| Subtitles/images | Full command access | Extract subtitle / thumbnail forms | Thumbnail output tested; subtitle variants unverified |
| Concatenation | Full command access | ffconcat-list workflow | Argument construction; matching-stream integration pending |
| HLS/RTMP and protocols | Installed protocol catalog and full arguments | HLS and RTMP forms | No network delivery or server compatibility test |
| Devices/capture | Installed device catalog and full arguments | Windows desktop and DirectShow forms | Actual capture-device integration pending |
| Bitstream filters | Installed help and full arguments | Named filter transform form | Codec/container combinations pending |
| Metadata | Full command access | Title form | Arbitrary metadata editor pending |
| Pixel/sample/channel formats | Installed catalog and workbench | Typed option controls where advertised | Per-format integration pending |
| Inspection/analysis | FFmpeg help/workbench; guided FFprobe engine | Catalog | Dedicated FFprobe analysis workspace pending |
| Complex graphs / scripting | Exact command arguments | Expert graph text | Visual node/connection editor pending |

## Limits

Dedicated visual coverage is not complete. Typed controls cover advertised AVOptions;
untyped command flags and build-specific syntax remain available in the workbench.
Filter parameters require filtergraph syntax rather than top-level encoder options;
the option builder prevents that incorrect composition. Arbitrary stdin/stdout media
pipelines and interactive FFmpeg sessions need separate I/O plumbing; the current
workbench is text/diagnostic oriented. No claim of every-feature visual parity is made.

## Verification

72 default tests passed before the latest additional real-media cases. Five opt-in
real-video integration cases passed: CPU, Intel QSV, remux, resize, and thumbnail.
WinUI Release build: zero errors/warnings. Originals remain separate from temporary
integration outputs. Remote streaming and device capture were not executed.

Current follow-up default suite: 73 tests passed; five opt-in integration cases
skipped by default and run separately with five passing. WinUI shared defaults now
have a schema-equivalence unit test. Source review and historical screenshot review
are recorded in WINUI_REVIEW.md; final visual approval remains outstanding.

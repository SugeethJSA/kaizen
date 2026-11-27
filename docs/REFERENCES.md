# References consulted

Online sources used to choose V2 defaults. External claims are treated as
*partially supported* until measured on our own corpus (see `DESIGN.md`).

- FFmpeg wiki, Encode/H.265 — x265 CRF 28 default ≈ x264 CRF 23; CRF/preset/tune guidance.
  https://trac.ffmpeg.org/wiki/Encode/H.265
- ForaSoft, "x264 vs x265 vs AV1 & NVENC: 2026 Quality-Speed Test" — ~38% bitrate saving for x265 at equal VMAF (medium); speed trade-offs; CRF scales differ.
  https://www.forasoft.com/learn/video-quality/articles-vqm/encoder-comparison-x264-x265-svt-av1
- FFmpeg.party, "x265 / HEVC encoder guide" — CRF scale, 23–25 archival, `medium` vs `veryslow` trade-off.
  https://ffmpeg.party/guides/x265
- Streaming Learning Center, "Capped CRF in a Multi-Codec World" — QMAX vs capped CRF; VMAF 93 as a per-title target.
  https://streaminglearningcenter.com/codecs/capped-crf-in-a-multi-codec-world-ffmpeg-and-nvidia-implementations.html
- Scott Stuff, "Video Encoding for the Web in 2026" — 12,292 encodes; quality setting needed for a target VMAF varies widely by codec and source.
  https://scottstuff.net/posts/2026/11/07/video-encoding-2026
- Codec Wiki, SSIMULACRA2 — secondary perceptual metric discussion.
  https://codec.wiki/ssimulacra2/
- FFmpeg filters, `libvmaf` — VMAF measurement via filter graph and JSON log.
  https://ffmpeg.org/ffmpeg-filters.html#libvmaf

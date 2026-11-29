# Kaizen

<!-- impeccable:product-schema 1 -->

## Platform

Native desktop on Windows: GTK 4/libadwaita and WinUI 3 frontends. The GNOME
frontend is the first priority for FFmpeg feature coverage. Both use a shared
Python standard-library engine and external FFmpeg/FFprobe processes.

## Users

Local-first power users managing video collections and advanced multimedia jobs.
Confirmed by the user on 2026-11-29.

## Purpose

Expose complete access to the installed FFmpeg build while retaining guided video
optimisation, low controller overhead, and sustained CPU/GPU operation. CPU and GPU
workers pull separate videos from one shared queue; inputs are not encoded twice.

## Workflows

The user explicitly requested both: (1) a searchable installed-feature catalog and
complete command workbench and (2) dedicated visual controls and workflows across
FFmpeg feature categories. Workbench access is not equivalent to visual coverage.
Guided optimisation introduces the app once, selects videos and destination, shows
live processing/queue controls, and ends with results. Settings remain accessible.

## Constraints

Preserve originals. Keep GUI work on its UI thread, encoding in workers/processes.
Probe actual hardware support rather than trust encoder listings. Show measured
quality/progress honestly; do not infer thermal safety without sensor evidence.
Keep meaningful Git commits, excluding local media, logs, settings and test outputs.
Native GNOME and Windows conventions should be retained in their respective UIs.

## Evidence and open work

Full-length QSV output previously scored VMAF 96.89 for one 322.73-second source;
this is not a general quality guarantee. Temperature sensors were unavailable.
Dedicated visual coverage and final accessibility/interaction audit are ongoing.

# Kaizen desktop design system

## Overview

Two native frontends share a Python/FFmpeg engine. GTK uses libadwaita; Windows
uses WinUI 3. Native toolkit controls and platform semantics are authoritative.
This document describes shipped source, not a promise of completed visual QA.

## Colors

Use native light/dark theme resources. GTK uses Adwaita semantic sidebar colors,
`dim-label`, `suggested-action`, and native progress bars. WinUI uses Mica and
Windows App SDK controls. Do not hardcode foreground/background color pairs.

## Typography

GTK uses native `title-1` and `heading` classes. WinUI page titles are 28 logical
pixels, section headings 18, and path annotations 12. Paths wrap or have a
selectable full representation; logs use a monospace text view in GTK.

## Layout

GTK pages use 24–32px margins, 12–20px related-control spacing, and Adw.Clamp to
limit line width. The sidebar is 210px. WinUI uses 28px page padding, 18px vertical
spacing and a native NavigationView. Pages scroll rather than hide controls.

## Components

GTK: Adw.EntryRow for paths, ComboRow for enumerated settings, SpinRow for numeric
settings, SwitchRow for booleans, boxed lists for queues, ProgressBar for measured
progress, activity mode for sample checks, StatusPage for introduction/results.

WinUI: NavigationView, FileOpenPicker/FolderPicker, ComboBox for common enums,
TextBox for expert values, ToggleSwitch, ProgressBar and Expander diagnostics.
Each navigation page retains one parent container to prevent reparenting crashes.

## Behavior

Guided GTK flow: one-time introduction, videos, destination, live encoding, results.
Settings and expert features remain in the sidebar. Jobs preserve originals.
Full FFmpeg operations are available through a separate JSON-argument workbench;
those jobs explicitly bypass guided queue and quality policies.

## Accessibility

Preserve native keyboard focus, semantic labels and theme contrast. Icon-only
controls need tooltips. Full Windows text-scaling and high-contrast review remains
an open verification item; do not infer a pass from successful compilation.

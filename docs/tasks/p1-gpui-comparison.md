# Add GPUI to the existing desktop comparison

## Goal

GPUI joins the existing comparison as three more candidates of the same
application, measured in one run together with egui, GTK, Slint, Qt and Tauri.
Inaccuracies found in how the existing candidates are compared are fixed before
that run.

## Scope

- Candidates `gpui` (gpui-pre 0.3.16 + gpui-component 0.13.0), `gpui_bare`
  (gpui-pre only), `gpui_fast` (gpui-component on gpui-fast 0.1.22).
- One native comparison run: all eight candidates, Linux, Windows, macOS,
  3 repetitions. Its import replaces the current desktop series; the 2026-11-14
  series stays as retained evidence.
- Audit of the existing comparison for unequal treatment; confirmed issues fixed.

## Steps

1. Audit the existing comparison; fix confirmed issues.
2. Review; dispatch the full run.
3. Import as the current series; update README, results, GPUI page, site.

## Acceptance

- Every candidate passes acceptance and the 120-interval comparison on each OS,
  or its failure is retained with its cause.
- Local tests, matrix and data freshness checks green.

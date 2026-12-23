# Matching accessibility checks for #20

## Repeat the checks

Follow the [renderer setup](../renderer/README.md#build-and-verify), including
the fixture build. Run the following with synthetic data in Electron.

```powershell
node desktop/tests/renderer-design.smoke.cjs
node desktop/tests/renderer-maintenance.smoke.cjs
node desktop/tests/parity.smoke.cjs
```

Check contrast, labels, keyboard focus, Escape, dialogs and status announcements
in both themes. The workflow inspects Chromium’s accessibility tree and measures
layouts down to 683 × 384. Complete the [manual checks](work-pc-setup.md#check-the-react-workspace)
on each intended display with Windows assistive technology.

The following historical results describe the original interface in Edge on
17 December 2026. Use the [current design system](renderer-design-system.md)
for the React controls and measurements.

## Results

The test composites computed CSS background colors in an sRGB canvas and
compares foreground and background relative luminance. It checks the unrounded
ratio against 4.5 to 1 for normal text. These are the lowest ratios by state,
rounded to two decimals.

| Theme | Normal | Hover | Keyboard focus | Import error | Source warning | Low confidence | Urgent flag |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Dark | 5.50 | 6.88 | 5.50 | 6.34 | 9.60 | 4.74 | 4.62 |
| Light | 5.38 | 6.75 | 5.38 | 6.70 | 6.01 | 8.20 | 8.20 |

Names retained the visible action and file context when selection changed.
Tab and Shift+Tab showed focus. Enter and Space opened or toggled controls.
Escape restored focus after the Manage Instructors dialog and review drawer.
The low-confidence badge stayed static with both motion preferences.

Additional axe-core 4.14.1 scans in both themes reported no violations on
Matching, Data & settings, the since-removed default profiles, personality colors, style rankings,
the instructor list, the flagged result and the open review drawer. Pa11y 9.1.1
reported no errors on Matching in Chrome 159.0.8154.59. These source checks
leave screen-reader testing and packaged Windows verification open.

## Desktop stylesheet comparison for #22

The baseline was `74120bc`. The comparison used Windows Edge 159.0.4402.55,
Node 25.2.1 and a fresh application directory with the synthetic
[demo bookings](../examples/demo/README.md#run-headless). Both versions
generated or reopened the same four assignments.

In each theme, check Matching, Results, an open review drawer, Data & settings,
the color editor, color rankings, the Explainability summary and All decisions
with a decision open. Wait for fonts to load before measuring.

| CSS viewport | Device scale factor | Motion preference | Document width before and after |
| --- | --- | --- | --- |
| 1000 × 700 | 1 | Normal | 1000 |
| 1180 × 800 | 1.25 | Reduced | 1180 |
| 1440 × 900 | 1.5 | Normal | 1440 |
| 800 × 600 | 1.25 | Reduced | 980 |

Across the 64 comparisons, sampled headers, navigation, controls, file labels,
results tables and overlays kept their measured dimensions. The shared
workspace stylesheet owns shell sizing, typography and reduced motion. The
1050px header gap and 1180px layout changes still apply. The 800px check
is below the desktop minimum and still requires horizontal scrolling.
Device scale emulation does not cover Windows display settings or an
installed application.

The baseline requested Outfit 400, 500, 600 and 700 and JetBrains Mono 400
and 500. No view requested Outfit 300 and no application rule selected it.
Before cleanup, some controls used Arial, flag codes used system monospace
and ranking numbers requested JetBrains Mono 700. After cleanup, the same
six local files loaded and all sampled text used their available weights.
The calculation dialog used JetBrains Mono 400 and 500 for scores and ranks.

The source accessibility check passed 32 actions per theme, with minimum
contrast of 4.62 to 1 in dark mode and 5.38 to 1 in light mode. Open the
swimmer editor with Enter to check focus after loading. The selector receives
focus when records exist. Close receives focus for empty and failed loads.
Escape returned focus to Edit swimmers in both themes.

A fresh Windows PyInstaller build contained byte-identical copies of the
six font files, both font licenses, the font declarations, the Matching and
Explainability stylesheets and the changed HTML and scripts. This asset
check leaves installer and upgrade verification to #14.

# Matching accessibility checks for #20

On 17 December 2026 the [source smoke test](../desktop/tests/accessibility.smoke.cjs)
checked 33 actions per theme in Edge 159.0.4402.55 with Playwright Core 1.61.1
and Node 24.24.0 on Windows. It used a fresh data directory, an invalid synthetic
bundle name, a simulated history session and a flagged match.

## Repeat the check

Follow the [Windows setup](development.md#windows-contributor-setup). In PowerShell
at the repository root, start the backend with disposable storage.

```powershell
$scratch = Join-Path ([IO.Path]::GetTempPath()) ("aqua-" + [guid]::NewGuid())
python start.py --no-browser --port 19207 --data-dir $scratch
```

In a second PowerShell window at the same root, use the printed URL. This
standalone test runs separately from the desktop unit tests and reads
[`AQUA_SMOKE_URL`](development.md#environment-variables).

```powershell
$env:AQUA_SMOKE_URL = "http://127.0.0.1:19207/"
node desktop/tests/accessibility.smoke.cjs
```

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

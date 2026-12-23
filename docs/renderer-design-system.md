# React renderer design system

Shared shell, components and evidence for the opt-in [React preview](../renderer/README.md),
[Step 9B](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/166).
The [current interface guide](desktop-interface-design-system.md) still governs
the default renderer. No matching rule, API or stored record changes here.

## Where things are

| Need | Source |
| --- | --- |
| Colors, type, spacing, themes | [tokens.css](../renderer/src/tokens.css) |
| Shell, step and Tools entries | [App.tsx](../renderer/src/App.tsx) |
| Addresses and review filters | [navigation.ts](../renderer/src/navigation.ts) |
| Page, card, notice, empty state, button, field, help, menu, dialog, announcements | [ui/](../renderer/src/ui/) |
| Slot rail and selector, table, toolbar, details | [review/](../renderer/src/review/) |
| Finalize, open work and reports | [finish/](../renderer/src/finish/) |
| [Maintenance views](../renderer/maintenance.md) and their list, details, draft and table parts | [maintenance/](../renderer/src/maintenance/) |
| Synthetic examples for browser tests | [fixture/](../renderer/fixture/main.tsx) |

Styles are CSS Modules over the tokens. Colors use `light-dark()`, so each token
holds both themes. The theme follows Windows until the operator chooses one.
The choice uses the existing `aqua_theme` key, which the original app and
explanation dashboard also read. Inter and JetBrains Mono load from the font
files FastAPI already serves.

Native elements come first: `dialog`, `select`, `table`, checkboxes and buttons.
Radix supplies only the menu and tooltip, which need collision-aware positioning
and hover, focus and dismissal rules.

## Add a step or maintenance view

`App` works without props and says that each step is not available. Pass views in.

```tsx
<App
  steps={{
    import: { view: <ImportStep />, done: filesReady },
    review: { view: <ReviewStep />, blocked: hasResult ? undefined : "Match at least one slot first." },
  }}
  tools={[{ id: "history", label: "Teaching history", view: <HistoryView /> }]}
  status={<RunProgress />}
  unsavedChanges={hasEdits}
/>
```

- Return a `Page` from every view. Its heading receives focus on navigation.
  Use `fill` when the content scrolls inside the page.
- `blocked` disables the step, explains why and offers Import if an address opens it.
- Opened views stay mounted. Fields, scroll and running work survive navigation.
  Effects keep running, so scope requests by run and revision.
- `status` stays visible on every page. Use it for progress with a Cancel button.
- `useNavigation()` gives `goTo`, `filters` and `setFilters`. `announce()` speaks a
  status without moving focus, including inside a dialog.

[BookingWorkspace](../renderer/src/review/BookingWorkspace.tsx) is controlled for
slot, open booking and selection, so a shared store can own them. Search text and
the instructor filter are its transient state. `renderDetails` also receives `follow(id)`,
which opens a related booking and adds a way back to the same list. Map validated responses into the
display models in [models.ts](../renderer/src/review/models.ts). Those keep string
IDs, both pair members, unknown age (`null`), missing assessment (`null`) and
measured zero distinct. Eligibility, exceptions and lock origin come from the
backend. `onBulkAction` receives only selected bookings that match the current filters.

Pass `loading` before the first response only. Keep the last valid bookings after
a failed or outdated response and add a `Notice` through `notices`. Use `empty`
for a slot that is blocked, failed, cancelled or not matched.

## Interaction rules

- A row opens details. Its checkbox cell only selects. Up, Down, Home and End move
  between rows, and Tab reaches one row at a time.
- Opening focuses the details heading. Escape or Close returns to the row and the
  earlier scroll position. Menus, help, dialogs and a filled search field use Escape first.
- Search, filter and bulk controls have their own left-aligned toolbar row. Opening
  details cannot move them. Applied filters add a row below the toolbar.
- The slot rail becomes a selector at 1180 pixels. The previous instructor column
  hides when the list is narrower than 58rem, so details must also show it.
- Age never shortens. A long name does, with its full text in the tooltip and details
  heading. Attention labels wrap.
- Only one dialog can be open. Opening another replaces it and keeps the original
  return focus. Going back in history closes it.
- Lists show 20 bookings, then the rest on request.
- The address holds the view and the Show, Type and Lock choices from fixed lists.
  Everything else is dropped. Slot, instructor, search text and record IDs stay out.
- Electron cancels a reload or close without a message when a page asks to confirm
  it, so the renderer does not. After a reload that lost edits, a message says so.
  Confirm before in-app actions that discard changes.

## Checklist record

"Shell" means the default preview. "Fixture" covers the shared components with
synthetic records. Later steps must recheck their own content.

| Item | Result |
| --- | --- |
| Delete text the user can act without | Met. A healthy connection shows no message. |
| Customer words, one term per concept | Met. Step names match the approved flow. `--react-renderer` appears only in restart instructions. |
| Secondary explanations in tooltips | Met. `Help` opens on focus, hover and click. |
| Each fact once per page | Met. |
| One label per input | Met. `Field` adds text only for an error. |
| Plain, literal copy | Met. |
| Buttons name the action | Met, except Filter and Bulk actions, which open choices. |
| No eyebrows, padded numbers or all caps | Met. Step numbers show order. |
| No separator characters | Met. The old window title used one. |
| Minimal page | Met. |
| No low-value data | Met. Filter counts are actionable. Review totals are supplied by the view. |
| Fewest borders, never nested | Met. Row lines only, no card outlines. |
| No colored left border | Met. |
| Badges only for exceptions | Met. `required` attention only. Locks and advisories are plain text. |
| Color only for meaning | Met. |
| No glows, gradients or decorative icons | Met. |
| Matching icons, no sparkles | Met. |
| Hide sections that do not apply | Met. Bulk actions needs a handler. |
| Proximity | Met. |
| Controls beside what they change | Met. |
| Main content above the fold, narrow widths | Met at 1440×900, 1366×768 and 980×768. |
| One dominant element | Met. |
| Shared page container, full width | Met through `Page`. |
| Aligned, equal sibling controls | Met. Controls share one height token. |
| No layout shift | Met for hover, focus, selection, loading and details. Applying a filter adds its removable label below the toolbar. |
| Full row clickable, visible cue | Met. |
| Summary first, capped lists | Met. |
| One matching skeleton, no empty flash | Met. Counts stay blank while loading. |
| One filled primary button per view | Met. A dialog has its own. |
| No nested modals | Met. Replacement is enforced in `Dialog`. A form gives way to its preview, and **Back** restores it. |
| Tabs and filters in the URL | Partly met by design. Slot, instructor and search are excluded for privacy. |
| Reuse components across pages | Met. |
| Simple with one visual anchor | Met. Teal header. |
| Logos instead of words | Not applicable. No integrations are shown. |
| Monospace only for machine text | Met. The restart switch. Use the mono token for record IDs. |
| Straight-line charts | Not applicable. No charts. |
| Critique, then delete more | Done. Removed the connected message, connection explanation and a repeated Filter tooltip. |
| Clean up obsolete code | Done. The 9A page, its styles and its tests were replaced. |

## Evidence

Run the [preview checks](../renderer/README.md#try-it-and-return-to-the-original-app).
The [design smoke](../desktop/tests/renderer-design.smoke.cjs) opens source Electron
with a temporary profile. FastAPI serves the real document, policy and fonts.
The smoke substitutes the fixture script and stylesheet. The
[maintenance smoke](../desktop/tests/renderer-maintenance.smoke.cjs) shares its
[layout checks](../desktop/tests/layout_inspection.cjs). The design smoke checks

- both themes at 1440, 1366 and 980 pixels with details closed and open: no page
  overflow, no covered or unreachable controls, no cut-off ages, qualification
  labels or headings, and an identical search position
- text contrast of at least 4.5 to 1 (lowest measured 5.32)
- row, selection, Escape, scroll, return focus, Back and progressive loading
- live counts, allowed addresses, reload and rejected address values
- menu, page help and dialog help beside their controls and on top
- no policy errors and no injected style elements
- 683 by 384 pixels, equal to 1366 by 768 at 200% scaling, without sideways scrolling

| Behavior | Current renderer | React preview |
| --- | --- | --- |
| Launch | Matching, with source files and matching controls | Import |
| Files, profiles, history, assessments | Several pages | [Guided import](../renderer/README.md#guided-import) |
| Slots and matching | Available | [Select slots](../renderer/README.md#select-slots) |
| Review | Available | [Explains](../renderer/README.md#review) and [changes](../renderer/README.md#change-results) results. |
| Finalize and reports | Available in Slot matching | [Finalize & export](../renderer/README.md#finalize-and-export) |
| Maintenance, explanations, prior results, settings | Available | Available under Tools. See the [comparison](../renderer/maintenance.md#behavior-compared-with-the-original). |
| Heartbeat | Every ten seconds | Unchanged. Failure shows in the status bar and recovery is announced. |
| Theme | Saved choice, then Windows | Same key and order |
| Address | Workspace name | Step or tool name and fixed filter values |
| Missing build | Unaffected | Startup stops with return instructions |
| Return | Not needed | Tools shows the steps. Quit and restart without the switch. |

Reverting this change restores the 9A connection page. It has no migration, saved
record or API to undo. The launch smoke repeats original, preview and original
with one profile.

Not established: Windows scaling and fonts on real displays, screen readers,
forced colors, actual workload density, and packaged builds.

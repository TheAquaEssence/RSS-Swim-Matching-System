# Instructor editor pilot (#50)

Evaluation only. This branch records evidence for the decision in
[#50](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/50) and
is not for merge.

The pilot rebuilds the Manage Instructors editor (list, capability toggles,
staffing overview, edit form, CSV import review and undo) in React and
TypeScript. It keeps the classic editor's element IDs, requests, messages and
styles, so staff see the same screen.

## Switch and rollback

- On: `frontend/index.html` loads `./pilot/instructor-editor.js` as a module.
- Off: delete that one line. `instructor_editor.js` then wires the classic
  dialogs, which are still in `index.html`.
- If the module fails to load, the classic editor still works: it steps aside
  only after the pilot has registered `window.AquaPilot.instructorEditor`.

The desktop shell, preload, bridges, backend, worker and data are unchanged.
The built files are served by FastAPI from `/pilot/` under the existing origin,
launch token and content security policy.

## Layout

- `src/api/`: typed client and runtime decoders. IDs are strings, so `001` and
  `1` stay distinct, and a numeric ID is a contract error.
- `src/components/Dialog.tsx`: native modal `<dialog>` wrapper.
- `src/instructors/`: the editor.
- `src/shell/classic.ts`: typed access to helpers the classic page owns.
- `tests/`: behaviour tests (Vitest, jsdom, Testing Library) and recorded
  FastAPI responses in `tests/contract/`.
- `../frontend/pilot/`: committed build output. React is a separate chunk in
  `vendor/` with its license.

## Commands

```sh
npm ci --ignore-scripts
npm run check   # type check, tests, build into ../frontend/pilot/
```

Refresh the recorded API responses after a backend change:

```sh
AQUA_UPDATE_UI_CONTRACT=1 python -m pytest -q frontend/tests/test_instructor_editor_pilot.py
```

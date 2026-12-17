// Entry for the instructor editor pilot (#50). index.html loads this module;
// removing that one script tag restores the classic editor. If this module
// fails to load, instructor_editor.js wires the classic dialogs as before.
import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";
import { createInstructorApi } from "./api/instructors";
import { InstructorEditor, type EditorController } from "./instructors/InstructorEditor";
import { classicShell } from "./shell/classic";
import "./styles.css";

/** Classic dialogs the pilot replaces. Same IDs, so shell listeners and smoke tests still apply. */
export const REPLACED_DIALOG_IDS = ["instructor-editor-modal", "instructor-edit-form-modal", "instructor-import-review-modal"];
export const OPENER_IDS = ["manageInstructorsButton", "instructorsDbEditorHintLink"];

export function mountInstructorEditorPilot(doc: Document = document, win: Window = window): EditorController {
  if (!import.meta.env.VITEST) {
    // The build emits the pilot's utilities beside this module (same origin, style-src 'self').
    const link = doc.createElement("link");
    link.rel = "stylesheet";
    link.href = new URL(/* @vite-ignore */ "./instructor-editor.css", import.meta.url).href;
    doc.head.append(link);
  }
  for (const id of REPLACED_DIALOG_IDS) doc.getElementById(id)?.remove();
  const host = doc.createElement("div");
  host.id = "instructor-editor-pilot-root";
  doc.body.append(host);

  let controller: EditorController = { open() {} };
  const root = createRoot(host);
  // Render synchronously, before DOMContentLoaded, so classic wiring that runs
  // then (settings_files.js close listener) finds the pilot's dialog.
  flushSync(() =>
    root.render(
      <InstructorEditor
        api={createInstructorApi()}
        shell={classicShell(win)}
        register={(c) => {
          controller = c;
        }}
      />,
    ),
  );
  const open = () => controller.open();
  for (const id of OPENER_IDS) doc.getElementById(id)?.addEventListener("click", open);
  win.AquaPilot = { ...win.AquaPilot, instructorEditor: { open } };
  return { open };
}

if (!import.meta.env.VITEST) mountInstructorEditorPilot();

import { useState } from "react";
import * as api from "../api/generated";
import { openInputFile } from "../api/native";
import { useWorkflow } from "../state/WorkflowProvider";
import { useNavigation } from "../navigation";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import { announce } from "../ui/LiveRegion";
import { Card, Notice, Page } from "../ui/Page";
import { FIELD_NAMES } from "./profileFields";
import {
  ActionError, count, readOperator, ReadStatus, saveOperator, styles, Table, useAction, useCapped, useDraftGuard, useSnapshot,
} from "./shared";

const VIEW = "settings";
const FILES = [
  ["personality_colors", "Colors"],
  ["instructor_styles", "Styles"],
  ["swimmer_types", "Swimmer types"],
  ["swimmer_type_color_rankings", "Color rankings"],
  ["swimmer_type_style_rankings", "Style rankings"],
] as const;

const fileName = (path: string) => path.split(/[\\/]/).at(-1) ?? "";

function poolMessage(pool: api.PoolReadiness) {
  const saved = pool.mode === "database";
  const choose = saved
    ? "Select the available instructors for this slot."
    : "Select a file with full profiles for this slot, or use saved profiles with an ID list.";
  switch (pool.status) {
    case "no_pool": return choose;
    case "demo_pool": return `The selected pool is the demo file. ${choose}`;
    case "invalid_pool": return `The pool file cannot be read. Check its header, rows and blank IDs. ${choose}`;
    case "duplicate_ids": return `Remove duplicate instructor IDs from the pool: ${pool.duplicate_ids.join(", ")}.`;
    case "database_unavailable": return "Saved profiles are unavailable. Restore access to local storage before matching.";
    case "references_unavailable": return "The colors or styles file cannot be read. Check the reference files below.";
    case "empty_database": return "There are no saved profiles. Import them in Instructor profiles.";
    case "csv_needs_profiles": return "This pool lists IDs only. Use saved profiles, or select a file with full profiles.";
    case "complete": return `All ${count(pool.selected_ids.length, "selected instructor")} have complete profiles.`;
    case "needs_completion": return `${pool.complete_ids.length} of ${count(pool.selected_ids.length, "selected instructor")} have complete profiles. The others can teach only bookings whose needed permissions are confirmed.`;
  }
}

function Pool({ pool }: { pool: api.PoolReadiness }) {
  const gaps = [
    ...pool.missing_ids.map((id) => [id, "No saved profile"] as const),
    ...pool.incomplete_ids.map((id) => [
      id, (pool.missing_fields[id] ?? []).map((field) => FIELD_NAMES[field] ?? field).join(", ") || "Values not confirmed",
    ] as const),
  ];
  const [shown, more] = useCapped(gaps, "instructor");
  return (
    <>
      <Notice tone={pool.status === "complete" ? "neutral" : "warning"}><p>{poolMessage(pool)}</p></Notice>
      {gaps.length > 0 && (
        <>
          <Table label="Incomplete instructors in the pool" columns={["Instructor ID", "Not set"]}>
            {shown.map(([id, text]) => <tr key={id}><td><code>{id}</code></td><td>{text}</td></tr>)}
          </Table>
          {more}
        </>
      )}
    </>
  );
}

export function SettingsView() {
  const settings = useSnapshot(VIEW, "settings", (signal) => api.settings({}, signal));
  const pool = useSnapshot(VIEW, "pool", (signal) => api.poolReadiness({}, signal));
  const { goTo } = useNavigation();
  const [savedName, setSavedName] = useState(readOperator);
  const [name, setName] = useState(savedName);
  const [discard] = useDraftGuard(name.trim() !== savedName);
  const saving = useAction();
  const workflow = useWorkflow();
  const { data } = settings;

  async function refresh() {
    saving.clear();
    await Promise.all([settings.reload(), pool.reload()]);
  }

  function choose(purpose: (typeof FILES)[number][0], label: string) {
    void saving.run(async () => {
      const chosen = await openInputFile(purpose);
      if (chosen.cancelled) return;
      workflow.invalidate(true);
      await api.pickFile({ body: { purpose, selected_path: chosen.path } });
      await refresh();
      announce(`${label} file changed.`);
      // A cancelled dialog changes nothing, so the open confirmation ends above instead.
    }, () => {}, undefined, false);
  }

  return (
    <Page title="Settings">
      <ReadStatus of={settings} subject="settings" />
      <ActionError
        of={saving}
        onReload={() => void refresh()}
        texts={{ blocked: "The desktop file dialog is unavailable. Nothing was changed.", invalid: "This file or setting cannot be used. Nothing was changed." }}
      />
      {data && (
        <>
          <Card>
            <section className={styles.section}>
              <h2>Instructor profiles for matching</h2>
              <label className={styles.check}>
                <input
                  type="checkbox"
                  checked={data.use_db_instructors}
                  onChange={(event) => {
                    const enabled = event.target.checked;
                    void saving.run(
                      () => api.useSavedInstructors({ body: { enabled } }), refresh,
                      enabled ? "Matching uses saved profiles." : "Matching uses the selected file.",
                    );
                  }}
                />
                Use saved profiles instead of the profiles in the selected file
              </label>
              <ReadStatus of={pool} subject="the instructor pool" />
              {pool.data && <Pool pool={pool.data} />}
              <div className={styles.actions}>
                <Button onClick={() => goTo(data.use_db_instructors ? "instructors" : "instructor-file")}>
                  {data.use_db_instructors ? "Open instructor profiles" : "Open instructor file"}
                </Button>
                <Button onClick={() => void refresh()}>Check again</Button>
              </div>
            </section>
          </Card>
          <Card>
            <section className={styles.section}>
              <h2>Reference files</h2>
              <Table label="Reference files" columns={["Table", "File", ""]}>
                {FILES.map(([purpose, label]) => {
                  const path = data.last_selected_files[purpose] ?? "";
                  return (
                    <tr key={purpose}>
                      <td>{label}</td>
                      <td title={path}>{fileName(path) || "Not selected"}</td>
                      <td>
                        <div className={styles.actions}>
                          <Button
                            aria-label={`Choose ${label.toLowerCase()} file`}
                            unavailable={saving.busy ? "Wait for the current change." : undefined}
                            onClick={() => choose(purpose, label)}
                          >
                            Choose file…
                          </Button>
                          {path !== data.default_files[purpose] && (
                            <Button
                              aria-label={`Use the default ${label.toLowerCase()} file`}
                              unavailable={saving.busy ? "Wait for the current change." : undefined}
                              onClick={() => void saving.run(
                                () => api.resetFile({ body: { purpose } }), refresh, `${label} file reset.`)}
                            >
                              Use default
                            </Button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </Table>
            </section>
          </Card>
        </>
      )}
      <Card>
        <section className={styles.section}>
          <h2>Your name on saved changes</h2>
          <p>This name applies until you reload or close the app.</p>
          <div className={styles.pair}>
            <Field label="Name">
              {(control) => <input {...control} maxLength={80} value={name} onChange={(event) => setName(event.target.value)} />}
            </Field>
          </div>
          <div className={styles.actions}>
            <Button
              unavailable={name.trim() === savedName ? "No changes to save." : undefined}
              onClick={() => {
                saveOperator(name);
                setSavedName(name.trim());
                announce("Name saved.");
              }}
            >
              Save name
            </Button>
          </div>
        </section>
      </Card>
      {discard}
    </Page>
  );
}

import type { AssessmentImport, AssessmentOutcome, Assessments } from "../api/generated";
import { Button } from "../ui/Button";
import { Page } from "../ui/Page";
import { ActionError, count, Split, styles, Table, useAction, useCapped, useHeadingFocus } from "./shared";

/** Staff choices by file line, sent back for a new preview. */
export type Decisions = Readonly<Record<string, { link?: string; use?: "file" | "saved" }>>;

const RESULTS: Record<AssessmentOutcome["status"], string> = {
  new: "New", newer: "Newer", dated: "Adds a date", duplicate: "Already saved", older: "Older",
  conflict: "Needs a choice", removed: "Needs a choice", suggested: "Confirm the swimmer", unmatched: "Not matched",
  invalid: "Cannot be used", empty: "No result", use_file: "File value chosen", kept: "Saved value kept",
};
const OPEN = new Set(["conflict", "removed"]);

const value = (type?: string | null, date?: string) => (type ? `${type}${date ? `, ${date}` : ""}` : "");

export function AssessmentImportReview({ file, plan, decisions, assessments, action, onChoose, onApply, onCancel, onReload }: {
  file: File;
  plan: AssessmentImport;
  decisions: Decisions;
  assessments: Assessments | undefined;
  action: ReturnType<typeof useAction>;
  onChoose: (decisions: Decisions) => void;
  onApply: () => void;
  onCancel: () => void;
  onReload: () => void;
}) {
  useHeadingFocus();
  // Lines that need staff come first.
  const waiting = (item: AssessmentOutcome) => (OPEN.has(item.status) || item.status === "suggested" ? 0 : 1);
  const [shown, more] = useCapped([...plan.outcomes].sort((a, b) => waiting(a) - waiting(b) || a.line - b.line), "line");
  const open = plan.outcomes.filter(({ status }) => OPEN.has(status));
  const names = new Map(assessments?.assessments.map((item) => [item.swimmer_id, item.name]));
  const choose = (lines: readonly number[], choice: Decisions[string]) => onChoose({
    ...decisions, ...Object.fromEntries(lines.map((line) => [line, { ...decisions[line], ...choice }])),
  });
  const busy = action.busy ? "Checking the file…" : undefined;

  return (
    <Page
      fill
      title="Review assessment import"
      actions={(
        <>
          <Button onClick={onCancel}>Cancel import</Button>
          <Button
            variant="primary"
            unavailable={busy ?? (plan.saving ? undefined : "This file has nothing new to save.")}
            onClick={onApply}
          >
            Save {count(plan.saving, "assessment")}
          </Button>
        </>
      )}
    >
      <Split>
        <ActionError
          of={action}
          onReload={onReload}
          texts={{ outdated: "Saved assessments or swimmers changed after this review. Nothing was saved. Reload the review." }}
        />
        <p><strong>{file.name}</strong>, {count(plan.outcomes.length, "line")}.
          {open.length > 0 && ` ${count(open.length, "line")} ${open.length === 1 ? "keeps" : "keep"} the saved value until you choose.`}</p>
        {open.length > 1 && (
          <div className={styles.actions}>
            <Button unavailable={busy} onClick={() => choose(open.map(({ line }) => line), { use: "saved" })}>
              Keep all {open.length} saved values
            </Button>
            <Button unavailable={busy} onClick={() => choose(open.map(({ line }) => line), { use: "file" })}>
              Use all {open.length} file values
            </Button>
          </div>
        )}
        <Table label="Lines in this file" columns={["Line", "Swimmer", "Saved", "File", "Result", "Choice"]}>
          {shown.map((item) => {
            const decided = item.status === "use_file" || item.status === "kept";
            return (
              <tr key={item.line}>
                <td>{item.line}</td>
                <td>{item.swimmer_id && <>{names.get(item.swimmer_id)} <code>{item.swimmer_id}</code></>}</td>
                <td>{value(item.saved, item.saved_date)}</td>
                <td>{value(item.incoming, item.incoming_date)}</td>
                <td><strong>{RESULTS[item.status]}</strong><br />{item.message}</td>
                <td>
                  <div className={styles.actions}>
                    {item.candidates?.map((id) => (
                      <Button key={id} unavailable={busy} onClick={() => choose([item.line], { link: id })}>
                        Link to {id}
                      </Button>
                    ))}
                    {item.linked && (
                      <Button unavailable={busy} aria-label={`Remove the link on line ${item.line}`} onClick={() => {
                        const { [item.line]: _, ...rest } = decisions;
                        onChoose(rest);
                      }}>Remove link</Button>
                    )}
                    {(OPEN.has(item.status) || decided) && (
                      <>
                        {item.status !== "kept" && (
                          <Button unavailable={busy} aria-label={`Keep the saved value for line ${item.line}`} onClick={() => choose([item.line], { use: "saved" })}>
                            Keep saved
                          </Button>
                        )}
                        {item.status !== "use_file" && (
                          <Button unavailable={busy} aria-label={`Use the file value for line ${item.line}`} onClick={() => choose([item.line], { use: "file" })}>
                            Use file
                          </Button>
                        )}
                      </>
                    )}
                  </div>
                </td>
              </tr>
            );
          })}
        </Table>
        {more}
      </Split>
    </Page>
  );
}

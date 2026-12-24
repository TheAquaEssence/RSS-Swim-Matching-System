import { useEffect, useState } from "react";
import type { Instructor, InstructorApi, InstructorEdit, QualificationField, ReferenceOption } from "../api/instructors";
import { Dialog, ErrorRegion } from "../components/Dialog";
import type { ClassicShell } from "../shell/classic";
import { formatWhen, fullName } from "./profile";

export interface EditRequest {
  instructor: Instructor;
  /** Field ID to focus after opening, for a "not set" badge. */
  focusId?: string;
  /** Changes on every open, so reopening the same row resets the form. */
  serial: number;
}

interface Props {
  request: EditRequest | null;
  colors: ReferenceOption[];
  styles: ReferenceOption[];
  gaps: (inst: Instructor) => string;
  api: InstructorApi;
  shell: ClassicShell;
  onClose(): void;
  onSaved(updated: Instructor | null): void;
}

const TRAITS = [
  { id: "instructor-edit-primary-color", field: "primary_color_id", label: "Primary color", kind: "colors" },
  { id: "instructor-edit-secondary-color", field: "secondary_color_id", label: "Secondary color", kind: "colors" },
  { id: "instructor-edit-primary-style", field: "primary_style_id", label: "Primary style", kind: "styles" },
  { id: "instructor-edit-secondary-style", field: "secondary_style_id", label: "Secondary style", kind: "styles" },
] as const;

const QUALIFICATION_SELECTS: ReadonlyArray<{ id: string; field: QualificationField; label: string }> = [
  { id: "instructor-edit-can-teach-babies", field: "can_teach_babies", label: "Can teach babies" },
  { id: "instructor-edit-can-teach-adults", field: "can_teach_adults", label: "Can teach adults" },
  { id: "instructor-edit-can-teach-adapted", field: "can_teach_adapted", label: "Can teach adapted" },
];

type Values = Record<string, string>;

const asValue = (value: number | string | null) => (value === null ? "" : String(value));
const intOrNull = (value: string | undefined) => (value === undefined || value === "" ? null : parseInt(value, 10));

function initialValues(inst: Instructor): Values {
  return {
    "instructor-edit-first-name": inst.first_name,
    "instructor-edit-last-name": inst.last_name,
    ...Object.fromEntries(TRAITS.map(({ id, field }) => [id, asValue(inst[field])])),
    ...Object.fromEntries(QUALIFICATION_SELECTS.map(({ id, field }) => [id, asValue(inst[field])])),
  };
}

export function EditForm(props: Props) {
  const { request } = props;
  return (
    <Dialog
      id="instructor-edit-form-modal"
      className="rankings-editor-modal instructor-edit-form-modal"
      labelledBy="instructor-edit-form-title"
      open={request !== null}
      onRequestClose={props.onClose}
    >
      {request && <EditBody key={request.serial} {...props} request={request} />}
    </Dialog>
  );
}

function EditBody({ request, colors, styles, gaps, api, shell, onClose, onSaved }: Props & { request: EditRequest }) {
  const inst = request.instructor;
  const [values, setValues] = useState<Values>(() => initialValues(inst));
  const [captain, setCaptain] = useState(Boolean(inst.is_team_captain));
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!request.focusId) return;
    const focusId = request.focusId;
    // After showModal() has moved focus to the first control.
    queueMicrotask(() => document.getElementById(focusId)?.focus());
  }, [request]);

  const close = () => onClose();

  const set = (id: string, value: string) => setValues((current) => ({ ...current, [id]: value }));

  const onCaptainChange = (checked: boolean) => {
    setCaptain(checked);
    // Team captain selects all three capabilities (owner-confirmed rule).
    if (checked) setValues((current) => ({ ...current, ...Object.fromEntries(QUALIFICATION_SELECTS.map(({ id }) => [id, "1"])) }));
  };

  async function save() {
    const fields: InstructorEdit = {
      first_name: (values["instructor-edit-first-name"] ?? "").trim(),
      last_name: (values["instructor-edit-last-name"] ?? "").trim(),
      ...Object.fromEntries(TRAITS.map(({ id, field }) => [field, intOrNull(values[id])])),
      ...Object.fromEntries(QUALIFICATION_SELECTS.map(({ id, field }) => [field, intOrNull(values[id])])),
      is_team_captain: captain ? 1 : 0,
    };
    setSaving(true);
    try {
      const updated = await api.save(inst.instructor_id, fields, shell.operatorName());
      onSaved(updated);
    } catch (e) {
      setError(String(e));
      setSaving(false);
    }
  }

  const options = { colors, styles };
  const gapText = gaps(inst);
  let lastUpdated = "";
  if (inst.updated_at) {
    const when = formatWhen(inst.updated_at);
    lastUpdated = inst.updated_by ? `Last updated by ${inst.updated_by} · ${when}` : `Last updated ${when}`;
  }

  return (
    <>
      <div className="rankings-editor-header">
        <div>
          <h3 className="rankings-editor-title" id="instructor-edit-form-title">
            {`Edit: ${fullName(inst)}`}
          </h3>
          <p className="rankings-editor-subtitle" id="instructor-edit-form-subtitle">
            {`ID: ${inst.instructor_id}`}
          </p>
        </div>
        <button className="drawer-close" id="instructor-edit-form-close" type="button" aria-label="Close instructor edit form" onClick={close}>
          &times;
        </button>
      </div>

      <ErrorRegion id="instructor-edit-form-error" message={error} />

      <div className="instructor-edit-form-body">
        <div className="instructor-defaults-grid">
          {(["first", "last"] as const).map((part) => {
            const id = `instructor-edit-${part}-name`;
            return (
              <label className="instructor-defaults-field" key={id}>
                <span>{part === "first" ? "First name" : "Last name"}</span>
                <input type="text" id={id} className="rankings-editor-input" value={values[id] ?? ""} onChange={(e) => set(id, e.target.value)} />
              </label>
            );
          })}
        </div>

        <div className="instructor-defaults-grid">
          {TRAITS.map(({ id, label, kind }) => (
            <label className="instructor-defaults-field" key={id}>
              <span>{label}</span>
              <select id={id} value={values[id] ?? ""} onChange={(e) => set(id, e.target.value)}>
                <option value="">(none)</option>
                {options[kind].map((o) => (
                  <option key={o.id} value={String(o.id)}>
                    {o.name}
                  </option>
                ))}
              </select>
            </label>
          ))}
        </div>

        <div className="instructor-defaults-grid">
          {QUALIFICATION_SELECTS.map(({ id, label }) => (
            <label className="instructor-defaults-field" key={id}>
              <span>{label}</span>
              <select id={id} value={values[id] ?? ""} onChange={(e) => set(id, e.target.value)}>
                <option value="">Not set</option>
                <option value="1">Yes</option>
                <option value="0">No</option>
              </select>
            </label>
          ))}
        </div>

        <div className="instructor-defaults-checks">
          <label className="instructor-defaults-check">
            <input type="checkbox" id="instructor-edit-team-captain" checked={captain} onChange={(e) => onCaptainChange(e.target.checked)} /> Team captain
          </label>
        </div>

        <div className="file-meta" id="instructor-edit-profile-source-hint">
          {gapText ? `${gapText}. This instructor cannot be matched until it is complete.` : "Profile complete"}
        </div>
        <div className="file-meta" id="instructor-edit-last-updated">
          {lastUpdated}
        </div>
      </div>

      <div className="rankings-editor-actions">
        <button className="button button-ghost" id="instructor-edit-form-cancel" type="button" onClick={close}>
          Cancel
        </button>
        <button className="button button-primary" id="instructor-edit-form-save" type="button" disabled={saving} onClick={() => void save()}>
          Save
        </button>
      </div>
    </>
  );
}

import type { ToolView } from "../App";
import { AssessmentsView } from "./Assessments";
import { ExplanationsView } from "./Explanations";
import { InstructorFileView } from "./InstructorFile";
import { InstructorsView } from "./Instructors";
import { PriorResultsView } from "./PriorResults";
import { RankingsView } from "./Rankings";
import { ReferenceTablesView } from "./ReferenceTables";
import { SettingsView } from "./Settings";
import { useUnsavedChanges } from "./shared";
import { SwimmersView } from "./Swimmers";
import { HistoryView } from "./TeachingHistory";

/** Views under Tools. Each loads its own data when first opened and works without a matching run. */
export const maintenanceTools: readonly ToolView[] = [
  { id: "results", label: "Prior results", view: <PriorResultsView /> },
  { id: "explanations", label: "Explanations", view: <ExplanationsView /> },
  { id: "instructors", label: "Instructor profiles", view: <InstructorsView /> },
  { id: "instructor-file", label: "Instructor file", view: <InstructorFileView /> },
  { id: "swimmers", label: "Swimmer details", view: <SwimmersView /> },
  { id: "assessments", label: "Assessments", view: <AssessmentsView /> },
  { id: "history", label: "Teaching history", view: <HistoryView /> },
  { id: "rankings", label: "Rankings", view: <RankingsView /> },
  { id: "references", label: "Reference tables", view: <ReferenceTablesView /> },
  { id: "settings", label: "Settings", view: <SettingsView /> },
];

/** Props for App. Combine `unsavedChanges` with the matching steps' own. */
export function useMaintenance() {
  return { tools: maintenanceTools, unsavedChanges: useUnsavedChanges() };
}

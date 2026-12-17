// Typed access to helpers the classic page already owns. The pilot reuses them
// so wording and download handling keep one owner during the evaluation.
import type { ReferenceOption } from "../api/instructors";

export interface ClassicShell {
  /** Operator name recorded with edits (app.js getOperatorName). */
  operatorName(): string;
  /** Download through the validated desktop bridge (app.js downloadFile). */
  download(url: string, filename: string): void;
  /** Profile gaps for Not set wording (AquaSettingsFiles). */
  missingProfileFields(profile: object, colors: ReferenceOption[], styles: ReferenceOption[]): string[];
  describeMissingFields(fields: string[]): string;
}

interface SettingsFilesGlobal {
  missingProfileFields(profile: object, colors: ReferenceOption[], styles: ReferenceOption[]): string[];
  describeMissingFields(fields: string[]): string;
}

declare global {
  interface Window {
    AquaSettingsFiles?: SettingsFilesGlobal;
    AquaPilot?: { instructorEditor?: { open(): void } };
    getOperatorName?: () => string;
    downloadFile?: (url: string, filename: string) => void;
  }
}

const OPERATOR_NAME_KEY = "aqua_operator_name";

export function classicShell(win: Window = window): ClassicShell {
  return {
    operatorName() {
      if (typeof win.getOperatorName === "function") return win.getOperatorName();
      try {
        return (win.localStorage.getItem(OPERATOR_NAME_KEY) || "").trim();
      } catch {
        return "";
      }
    },
    download(url, filename) {
      if (typeof win.downloadFile !== "function") throw new Error("Download helper is unavailable");
      win.downloadFile(url, filename);
    },
    missingProfileFields(profile, colors, styles) {
      return settingsFiles(win).missingProfileFields(profile, colors, styles);
    },
    describeMissingFields(fields) {
      return settingsFiles(win).describeMissingFields(fields);
    },
  };
}

function settingsFiles(win: Window): SettingsFilesGlobal {
  const api = win.AquaSettingsFiles;
  if (!api) throw new Error("AquaSettingsFiles is unavailable");
  return api;
}

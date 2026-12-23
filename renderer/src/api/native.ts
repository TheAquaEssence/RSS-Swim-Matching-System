import { z } from "./zod";
import { safeError, validated, WorkflowError } from "./transport";

export const FilePurpose = z.literal([
  "classes", "swimmers", "instructors", "historical_pairings",
  "swimmer_type_color_rankings", "swimmer_type_style_rankings",
  "personality_colors", "instructor_styles", "swimmer_types",
]);
type Purpose = z.infer<typeof FilePurpose>;

const dialog = z.discriminatedUnion("cancelled", [
  z.strictObject({ cancelled: z.literal(true) }),
  z.strictObject({
    cancelled: z.literal(false),
    path: z.string().max(32767).regex(/^(?:[a-z]:[\\/]|\\\\[^\\/]+[\\/][^\\/]+[\\/])[^\0\r\n]+$/i),
  }),
]);

declare global {
  interface Window {
    AquaDesktop?: { dialogs: { openInputFile(purpose: Purpose): Promise<unknown> } };
  }
}

export async function openInputFile(purpose: Purpose) {
  try {
    const bridge = window.AquaDesktop?.dialogs;
    if (!bridge) throw new WorkflowError("blocked");
    const result = validated(dialog, await bridge.openInputFile(validated(FilePurpose, purpose, "invalid")));
    if (!result.cancelled) {
      const allowed = ["classes", "instructors", "swimmers"].includes(purpose) ? /\.(csv|xlsx|xlsm)$/i : /\.csv$/i;
      if (!allowed.test(result.path)) throw new WorkflowError("malformed");
    }
    return result;
  } catch (error) {
    throw safeError(error);
  }
}

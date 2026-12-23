import type { z } from "zod";

const messages = {
  invalid: "Check the selection and try again.",
  malformed: "The local service returned unexpected data. Refresh before continuing.",
  outdated: "The review changed. Reload the current selection before continuing.",
  blocked: "The operation is unavailable. Check the inputs before continuing.",
  busy: "The service is busy. Wait before trying again.",
  failed: "Could not complete the request. Check the local service and refresh.",
  cancelled: "Request cancelled. Refresh to check for changes.",
} as const;

export class WorkflowError extends Error {
  /** `detail` is set only by operations whose server messages are written for the operator. Show it as text, never log it. */
  constructor(readonly kind: keyof typeof messages, readonly detail?: string) {
    super(messages[kind]);
  }
}

export function safeError(error: unknown, signal?: AbortSignal) {
  if (signal?.aborted) return new WorkflowError("cancelled");
  return error instanceof WorkflowError ? error : new WorkflowError("failed");
}

export function validated<T>(schema: z.ZodType<T>, value: unknown, kind: "invalid" | "malformed" = "malformed"): T {
  const parsed = schema.safeParse(value);
  if (!parsed.success) throw new WorkflowError(kind);
  return parsed.data;
}

type Operation = {
  method: "GET" | "POST" | "PATCH" | "DELETE";
  path: string;
  media?: "application/json" | "multipart/form-data";
  files?: string[];
  diagnostics?: boolean;
};

type Input = {
  path?: Record<string, string | number>;
  query?: Record<string, string | number | boolean | null | undefined>;
  body?: Record<string, unknown> | undefined;
};

function address(op: Operation, input: Input) {
  const path = op.path.replace(/\{(\w+)\}/g, (_, key: string) => {
    // Saved IDs may hold spaces or punctuation. A separator or dot segment could reach another route.
    const part = String(input.path?.[key] ?? "");
    if (!part || /[/\\\0]|^\.{1,2}$/.test(part)) throw new WorkflowError("invalid");
    return encodeURIComponent(part);
  });
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(input.query ?? {})) {
    if (value != null) query.set(key, String(value));
  }
  return query.size ? path + "?" + query : path;
}

function payload(op: Operation, { body }: Input): RequestInit {
  if (!body) return {};
  if (op.media === "application/json") {
    return { headers: { "Content-Type": op.media }, body: JSON.stringify(body) };
  }
  const form = new FormData();
  for (const [key, value] of Object.entries(body)) {
    if (value instanceof File || typeof value === "string") form.append(key, value);
    else if (value !== undefined) throw new WorkflowError("invalid");
  }
  return { body: form };
}

/** Keep line breaks, which separate listed rows. Anything else that is not printable goes. */
function operatorText(value: unknown) {
  if (!value || typeof value !== "object" || !("error" in value) || typeof value.error !== "string") return undefined;
  return value.error.replace(/[^\P{C}\n]/gu, "").trim().slice(0, 1000) || undefined;
}

async function readFile(response: Response, media: string, allowed: string[], path: string) {
  const expected = path.endsWith(".pdf") ? "application/pdf" : "text/csv";
  if (!allowed.includes(media) || media !== expected ||
      !/^attachment;/i.test(response.headers.get("content-disposition") ?? "")) {
    throw new WorkflowError("malformed");
  }
  const bytes = await response.arrayBuffer();
  const start = new TextDecoder().decode(bytes.slice(0, 512)).trimStart();
  const looksLikeFile = media === "application/pdf"
    ? start.startsWith("%PDF-")
    : !/^[<{\[]/.test(start) && start.includes(",");
  if (!looksLikeFile) throw new WorkflowError("malformed");
  return new Blob([bytes], { type: media });
}

// Every generated operation passes through the same validation and error boundary.
// A 409 requesting Keep/Reassign is an expected result only on single-slot generation.
export function endpoint<I extends Input, T, C = never>(
  op: Operation,
  input: z.ZodType<I>,
  output: z.ZodType<T>,
  errors: Record<number, z.ZodType>,
  choice?: z.ZodType<C>,
) {
  return async (args: I, signal?: AbortSignal): Promise<T | C> => {
    try {
      const parsed = validated(input, args, "invalid");
      const url = address(op, parsed);
      signal?.throwIfAborted();
      const response = await fetch(url, {
        method: op.method, cache: "no-store", mode: "same-origin", redirect: "error",
        referrerPolicy: "no-referrer", signal: signal ?? null, ...payload(op, parsed),
      });
      const media = response.headers.get("content-type")?.split(";")[0]?.trim().toLowerCase() ?? "";
      if (response.status === 200 && op.files) {
        const file = await readFile(response, media, op.files, url.split("?")[0] ?? "");
        signal?.throwIfAborted();
        return validated(output, file);
      }
      if (media !== "application/json") throw new WorkflowError("malformed");
      const data: unknown = await response.json().catch(() => { throw new WorkflowError("malformed"); });
      signal?.throwIfAborted();
      if (response.status === 200) return validated(output, data);
      if (response.status === 409 && choice) return validated(choice, data);
      const schema = errors[response.status];
      const detail = schema && operatorText(validated(schema, data));
      if (op.diagnostics && detail && (response.status === 400 || response.status === 409)) {
        throw new WorkflowError(response.status === 400 ? "invalid" : "outdated", detail);
      }
      switch (response.status) {
        case 409: throw new WorkflowError("outdated");
        case 429: throw new WorkflowError("busy");
        case 400: case 415: case 422: throw new WorkflowError("invalid");
        case 401: case 404: throw new WorkflowError("blocked");
        default: throw new WorkflowError("failed");
      }
    } catch (error) {
      throw safeError(error, signal);
    }
  };
}

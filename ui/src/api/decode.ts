// Small runtime decoders for API responses. FastAPI returns plain dicts for
// these routes (no response models), so the client checks the shape it relies
// on instead of trusting a type assertion. A failed check is a contract drift.

export class ContractError extends Error {
  constructor(path: string, expected: string, actual: unknown) {
    super(`Unexpected API response at ${path}: expected ${expected}, got ${describe(actual)}`);
    this.name = "ContractError";
  }
}

function describe(value: unknown): string {
  if (value === null) return "null";
  if (Array.isArray(value)) return "array";
  return typeof value;
}

export type Decoder<T> = (value: unknown, path: string) => T;

export const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

export const record: Decoder<Record<string, unknown>> = (value, path) => {
  if (!isRecord(value)) throw new ContractError(path, "object", value);
  return value;
};

/** A record ID. IDs such as "001" and "1" are distinct, so numbers are rejected. */
export const id: Decoder<string> = (value, path) => {
  if (typeof value !== "string") throw new ContractError(path, "string ID", value);
  return value;
};

export const string: Decoder<string> = (value, path) => {
  if (typeof value !== "string") throw new ContractError(path, "string", value);
  return value;
};

export const number: Decoder<number> = (value, path) => {
  if (typeof value !== "number" || !Number.isFinite(value)) throw new ContractError(path, "number", value);
  return value;
};

export const boolean: Decoder<boolean> = (value, path) => {
  if (typeof value !== "boolean") throw new ContractError(path, "boolean", value);
  return value;
};

export const nullable =
  <T>(decoder: Decoder<T>): Decoder<T | null> =>
  (value, path) =>
    value === null || value === undefined ? null : decoder(value, path);

export const optional =
  <T>(decoder: Decoder<T>, fallback: T): Decoder<T> =>
  (value, path) =>
    value === undefined || value === null ? fallback : decoder(value, path);

export const array =
  <T>(decoder: Decoder<T>): Decoder<T[]> =>
  (value, path) => {
    if (!Array.isArray(value)) throw new ContractError(path, "array", value);
    return value.map((item, index) => decoder(item, `${path}[${index}]`));
  };

/** A list the old editor treated as empty when absent or malformed. */
export const lenientArray =
  <T>(decoder: Decoder<T>): Decoder<T[]> =>
  (value, path) =>
    Array.isArray(value) ? array(decoder)(value, path) : [];

type Shape = Record<string, Decoder<unknown>>;
type Decoded<S extends Shape> = { [K in keyof S]: ReturnType<S[K]> };

export const object =
  <S extends Shape>(shape: S): Decoder<Decoded<S>> =>
  (value, path) => {
    const source = record(value, path);
    const out: Record<string, unknown> = {};
    for (const [key, decoder] of Object.entries(shape)) {
      out[key] = decoder(source[key], `${path}.${key}`);
    }
    return out as Decoded<S>;
  };

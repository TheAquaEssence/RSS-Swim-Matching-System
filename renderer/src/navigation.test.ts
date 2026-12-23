import { expect, test } from "vitest";
import { DEFAULT_FILTERS, formatRoute, parseRoute } from "./navigation";

const views = ["import", "slots", "review", "finalize", "history"];

test("round-trips every step and the allowed review filters", () => {
  for (const view of views) {
    const filters = view === "review"
      ? { show: "unassigned", type: "private", lock: "manual" } as const
      : DEFAULT_FILTERS;
    expect(parseRoute(formatRoute({ view, filters }), views)).toEqual({ view, filters });
  }
  expect(formatRoute({ view: "import", filters: DEFAULT_FILTERS })).toBe("");
  expect(formatRoute({ view: "review", filters: DEFAULT_FILTERS })).toBe("#review");
});

test("drops names, IDs, searches and unknown values", () => {
  const route = parseRoute("#review?show=Sage&type=private&id=0042&search=Reid&lock=0042", views);
  expect(route.filters).toEqual({ show: "all", type: "private", lock: "any" });
  expect(formatRoute(route)).toBe("#review?type=private");
  expect(parseRoute("#0042", views).view).toBe("import");
  expect(parseRoute("#constructor", views).view).toBe("import");
});

test("keeps review filters while another view is open", () => {
  const filters = { show: "attention", type: "any", lock: "any" } as const;
  expect(parseRoute("#finalize", views, filters)).toEqual({ view: "finalize", filters });
  expect(formatRoute({ view: "finalize", filters })).toBe("#finalize");
});

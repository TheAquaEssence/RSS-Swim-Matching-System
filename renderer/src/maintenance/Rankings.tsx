import { useLayoutEffect, useRef, useState } from "react";
import * as api from "../api/generated";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import { announce } from "../ui/LiveRegion";
import { Page } from "../ui/Page";
import { ActionError, ReadStatus, Split, styles, useAction, useDraftGuard, useSnapshot } from "./shared";

const VIEW = "rankings";
const KINDS = { swimmer_type_color_rankings: "Colors", swimmer_type_style_rankings: "Styles" };
type Purpose = keyof typeof KINDS;

interface Item { key: string; id: string; name: string; retired: boolean }
/** One shared catalog, and one order of its keys for each swimmer type. */
interface Draft { version: string; items: Readonly<Record<string, Item>>; orders: Readonly<Record<string, readonly string[]>> }

function draftOf(table: api.Rankings): Draft {
  const items = Object.fromEntries(table.swimmer_types.flatMap((type) => type.items).map((item) => (
    [item.client_key, { key: item.client_key, id: item.id, name: item.name, retired: item.retired ?? false }])));
  return {
    version: table.version, items,
    orders: Object.fromEntries(table.swimmer_types.map((type) => [type.id, type.items.map((item) => item.client_key)])),
  };
}

/** Retired items keep their saved ranks. Only the active ones move around them. */
function fill(slots: readonly string[], active: readonly string[], items: Draft["items"]) {
  const next = active.values();
  return slots.map((key) => (items[key]?.retired ? key : next.next().value ?? key));
}

export function RankingsView() {
  const [purpose, setPurpose] = useState<Purpose>("swimmer_type_color_rankings");
  const [typeId, setTypeId] = useState<string>();
  const [draft, setDraft] = useState<Draft>();
  const [adding, setAdding] = useState("");
  const table = useSnapshot(VIEW, purpose, (signal) => api.loadRankings({ body: { purpose } }, signal), !!draft);
  const [discard, guard] = useDraftGuard(!!draft || !!adding.trim());
  const saving = useAction();
  const list = useRef<HTMLOListElement>(null);
  const moved = useRef<string>(undefined);
  const { data } = table;
  const current = draft ?? (data && draftOf(data));
  const type = data?.swimmer_types.find(({ id }) => id === typeId) ?? data?.swimmer_types[0];
  const order = (type && current?.orders[type.id]) ?? [];
  const items = current?.items ?? {};
  const active = order.filter((key) => !items[key]?.retired);

  // Reordering can detach the pressed button, so put focus back on it.
  useLayoutEffect(() => {
    if (!moved.current) return;
    list.current?.querySelector<HTMLElement>(`[data-move="${CSS.escape(moved.current)}"]`)?.focus();
    moved.current = undefined;
  });

  const taken = (name: string, except?: string) =>
    Object.values(items).some((item) => item.key !== except && item.name.trim().toLowerCase() === name.trim().toLowerCase());
  const problem = (item: Item) => (!item.name.trim() ? "Enter a name."
    : taken(item.name, item.key) ? "Another item uses this name." : undefined);
  const invalid = Object.values(items).find((item) => !item.retired && problem(item));

  function move(key: string, by: -1 | 1) {
    const at = active.indexOf(key);
    const other = active[at + by];
    if (!current || !type || !other) return;
    const next = [...active];
    next[at] = other;
    next[at + by] = key;
    const filled = fill(order, next, items);
    moved.current = `${key} ${by}`;
    setDraft({ ...current, orders: { ...current.orders, [type.id]: filled } });
    announce(`${items[key]?.name}, rank ${filled.indexOf(key) + 1} of ${filled.length}`);
  }

  function add() {
    if (!current) return;
    const key = `new-${crypto.randomUUID()}`;
    const catalog = { ...items, [key]: { key, id: "", name: adding.trim(), retired: false } };
    setDraft({
      ...current, items: catalog,
      orders: Object.fromEntries(Object.entries(current.orders).map(([id, keys]) => (
        [id, fill([...keys, key], [key, ...keys.filter((old) => !catalog[old]?.retired)], catalog)]))),
    });
    setAdding("");
    announce(`${adding.trim()} added at the top for every swimmer type.`);
  }

  function reset() {
    saving.clear();
    setDraft(undefined);
    setAdding("");
  }

  function save() {
    if (!draft) return;
    void saving.run(
      () => api.saveRankings({ body: {
        purpose, version: draft.version,
        items: Object.values(draft.items).map(({ key, id, name }) => ({ client_key: key, name: name.trim(), ...(id && { id }) })),
        swimmer_types: Object.entries(draft.orders).map(([id, keys]) => ({ id, item_keys: [...keys] })),
      } }),
      async () => {
        reset();
        await table.reload();
      },
      "Rankings saved.",
    );
  }

  const one = data?.item_singular ?? "item";
  return (
    <Page
      fill
      title="Rankings"
      actions={(
        <>
          {draft && <Button onClick={() => guard(reset)}>Discard changes…</Button>}
          <Button
            variant="primary"
            unavailable={saving.busy ? "Saving…" : !draft ? "No changes to save."
              : adding.trim() ? `Add or clear the new ${one} first.` : invalid && problem(invalid)}
            onClick={save}
          >
            Save {purpose === "swimmer_type_color_rankings" ? "color" : "style"} rankings
          </Button>
        </>
      )}
    >
      <Split>
        <ReadStatus of={table} subject="rankings" />
        <ActionError
          of={saving}
          onReload={() => guard(() => {
            reset();
            void table.reload();
          })}
        />
        <div className={styles.toolbar}>
          <label>
            Rank
            <select value={purpose} onChange={(event) => {
              const next = event.target.value as Purpose;
              guard(() => {
                reset();
                setPurpose(next);
              });
            }}>
              {Object.entries(KINDS).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
            </select>
          </label>
          {data && (
            <label>
              For swimmer type
              <select value={type?.id} onChange={(event) => setTypeId(event.target.value)}>
                {data.swimmer_types.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
              </select>
            </label>
          )}
        </div>
        {data && !type && <p className={styles.none}>Add a swimmer type in Reference tables first.</p>}
        {type && (
          <div className={styles.columns}>
            <section className={styles.section}>
              <h2>Best match first for {type.name}</h2>
              <ol ref={list} className={styles.order}>
                {order.map((key, index) => {
                  const item = items[key];
                  if (!item) return null;
                  const at = active.indexOf(key);
                  return (
                    <li key={key}>
                      <span className={styles.rank}>{index + 1}</span>
                      <span>{item.name || "Unnamed"}</span>
                      {item.retired ? <span className={styles.muted}>Retired, rank kept</span> : (
                        <>
                          <Button
                            data-move={`${key} -1`}
                            aria-label={`Move ${item.name} up`}
                            unavailable={at === 0 ? "Already first." : undefined}
                            onClick={() => move(key, -1)}
                          >
                            Up
                          </Button>
                          <Button
                            data-move={`${key} 1`}
                            aria-label={`Move ${item.name} down`}
                            unavailable={at === active.length - 1 ? "Already last." : undefined}
                            onClick={() => move(key, 1)}
                          >
                            Down
                          </Button>
                        </>
                      )}
                    </li>
                  );
                })}
              </ol>
            </section>
            <section className={styles.section}>
              <h2>{KINDS[purpose]} for every swimmer type</h2>
              {Object.values(items).filter((item) => !item.retired)
                .sort((a, b) => a.id.localeCompare(b.id, undefined, { numeric: true })).map((item) => (
                <Field key={item.key} label={item.id ? `Name for ID ${item.id}` : `Name for new ${one}`} error={problem(item)}>
                  {(control) => (
                    <input
                      {...control}
                      value={item.name}
                      onChange={(event) => current && setDraft({
                        ...current, items: { ...items, [item.key]: { ...item, name: event.target.value } } })}
                    />
                  )}
                </Field>
              ))}
              <Field label={`New ${one} name`} error={adding.trim() && taken(adding) ? "Another item uses this name." : undefined}>
                {(control) => (
                  <input
                    {...control}
                    value={adding}
                    onChange={(event) => setAdding(event.target.value)}
                    onKeyDown={(event) => event.key === "Enter" && adding.trim() && !taken(adding) && add()}
                  />
                )}
              </Field>
              <div className={styles.actions}>
                <Button
                  unavailable={!adding.trim() ? "Enter a name." : taken(adding) ? "Another item uses this name." : undefined}
                  onClick={add}
                >
                  Add {one}
                </Button>
              </div>
            </section>
          </div>
        )}
      </Split>
      {discard}
    </Page>
  );
}

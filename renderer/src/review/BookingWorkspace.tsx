import { useEffect, useEffectEvent, useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { flushSync } from "react-dom";
import { DEFAULT_FILTERS, useNavigation, type Filters } from "../navigation";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { Field } from "../ui/Field";
import { Icon } from "../ui/Icon";
import { announce } from "../ui/LiveRegion";
import { EmptyState } from "../ui/Page";
import { BookingTable, BookingTableSkeleton } from "./BookingTable";
import { DetailsPanel } from "./DetailsPanel";
import { bookingName, count, filterBookings, matchesShow, type BookingItem, type SlotItem } from "./models";
import styles from "./review.module.css";
import { SlotRail, SlotSelect } from "./SlotNavigation";

const PAGE_SIZE = 20;
const SHOW = { all: "All bookings", attention: "Needs attention", unassigned: "Unassigned" };
const NOTHING = {
  all: "No bookings in this slot",
  attention: "Nothing needs attention",
  unassigned: "No unassigned bookings",
};
const TYPES = { any: "Any", private: "Private", "semi-private": "Semi-private", unknown: "Unknown" };
const LOCKS = {
  any: "Any",
  locked: "Locked",
  unlocked: "Not locked",
  kept: "Kept",
  manual: "Manual",
  staff: "Locked by staff",
  confirmed: "Confirmed",
};

/** Where a followed booking link came from, so the way back restores the same list. */
interface ReturnPoint {
  id: string;
  slot: string;
  filters: Filters;
  instructor: string;
  search: string;
  showAll: boolean;
  top: number;
}

interface FilterChoice extends Pick<Filters, "type" | "lock"> {
  instructor: string;
}

function options(labels: Record<string, string>) {
  return Object.entries(labels).map(([value, label]) => <option key={value} value={value}>{label}</option>);
}

function FilterDialog({ value, instructors, onApply, onClose }: {
  value: FilterChoice;
  instructors: ReadonlyMap<string, string>;
  onApply: (value: FilterChoice) => void;
  onClose: () => void;
}) {
  const [draft, setDraft] = useState(value);
  return (
    <Dialog
      title="Filter bookings"
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" onClick={() => onApply(draft)}>Filter bookings</Button>
        </>
      }
    >
      <Field label="Type">
        {(control) => (
          <select
            {...control}
            data-autofocus=""
            value={draft.type}
            onChange={(event) => setDraft({ ...draft, type: event.target.value as Filters["type"] })}
          >
            {options(TYPES)}
          </select>
        )}
      </Field>
      <Field label="Instructor">
        {(control) => (
          <select
            {...control}
            value={draft.instructor}
            onChange={(event) => setDraft({ ...draft, instructor: event.target.value })}
          >
            <option value="">Any</option>
            {[...instructors].map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          </select>
        )}
      </Field>
      <Field label="Lock">
        {(control) => (
          <select
            {...control}
            value={draft.lock}
            onChange={(event) => setDraft({ ...draft, lock: event.target.value as Filters["lock"] })}
          >
            {options(LOCKS)}
          </select>
        )}
      </Field>
    </Dialog>
  );
}

/** Selected rows that match the filters, rows on screen, and every row that matches the filters. */
export type BulkIds = Readonly<Record<"selected" | "visible" | "filtered", readonly string[]>>;

export interface BookingWorkspaceProps {
  slots: readonly SlotItem[];
  bookings: readonly BookingItem[];
  /** "all" or a slot id. */
  slot: string;
  onSlotChange: (slot: string) => void;
  openId: string | null;
  onOpenChange: (id: string | null) => void;
  /** A booking to open now, also when the filters hide it. `onArrive` runs once it was handled. */
  arrival?: string | undefined;
  onArrive?: () => void;
  /** The way back from a booking opened by `arrival`. */
  arrivedFrom?: { name: string; go: () => void };
  /** Hidden rows may stay in this set. Bulk actions receive only rows that match the filters. */
  selected: ReadonlySet<string>;
  onSelectedChange: (selected: ReadonlySet<string>) => void;
  /** Without it the list has no checkboxes. */
  onBulkAction?: (ids: BulkIds) => void;
  /** Why no booking can change now. */
  bulkUnavailable?: string | undefined;
  /**
   * Details body. The workspace supplies the heading, slot and close button. `follow` opens another booking,
   * even one the filters hide. Mark its control with `data-follow` and the booking id, so focus can return to it.
   */
  renderDetails: (booking: BookingItem, follow: (id: string) => void) => ReactNode;
  /** Notice elements for failed, partial, cancelled or outdated slots. */
  notices?: ReactNode;
  /** Replaces the list when the chosen slot has no result, for example when it is blocked. */
  empty?: ReactNode;
  loading?: boolean;
}

/** Slot rail or selector, stable toolbar, grouped table and adjacent details. */
export function BookingWorkspace(props: BookingWorkspaceProps) {
  const { slots, bookings, slot, openId, onOpenChange, selected, onSelectedChange } = props;
  const { filters, setFilters } = useNavigation();
  const [search, setSearch] = useState("");
  const [instructor, setInstructor] = useState("");
  const [showAll, setShowAll] = useState(false);
  const [filtering, setFiltering] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const rows = useRef(new Map<string, HTMLButtonElement>());
  const detailsId = useId();
  const [trail, setTrail] = useState<readonly ReturnPoint[]>([]);
  const restoring = useRef<{ top: number; link: string | null } | null>(null);
  const [arrived, setArrived] = useState<string | null>(null);

  const { show, type, lock } = filters;
  const matching = filterBookings(bookings, { slot, type, lock, instructor, search });
  const visible = matching.filter((booking) => matchesShow(booking, show));
  // Grouping by slot sets the display order that arrow keys and progressive loading follow.
  const ordered = [...Map.groupBy(visible, ({ slotId }) => slotId).values()].flat();
  const listed = showAll ? ordered : ordered.slice(0, PAGE_SIZE);
  const chosen = ordered.filter(({ id }) => selected.has(id)).map(({ id }) => id);
  const open = ordered.find(({ id }) => id === openId);
  const openSlot = slots.find(({ id }) => id === open?.slotId);
  const instructors = new Map(bookings.flatMap(({ instructor: who }) => (who ? [[who.id, who.name] as const] : [])));

  const applied = [
    type !== "any" && { id: "type", label: TYPES[type], remove: () => setFilters({ type: "any" }) },
    instructor && {
      id: "instructor",
      label: instructors.get(instructor) ?? "Unknown instructor",
      remove: () => setInstructor(""),
    },
    lock !== "any" && { id: "lock", label: LOCKS[lock], remove: () => setFilters({ lock: "any" }) },
  ].filter((item) => !!item);

  /** A different list starts at its top. */
  function change(update: () => void) {
    update();
    setTrail([]);
    setShowAll(false);
    if (list.current) list.current.scrollTop = 0;
  }

  const clear = () => change(() => {
    setSearch("");
    setInstructor("");
    setFilters({ ...DEFAULT_FILTERS, show });
  });

  // Speak the new count after typing pauses. Nothing is announced on arrival.
  const message = props.loading ? "Loading bookings" : `${SHOW[show]}: ${count(ordered.length, "booking")}`;
  const spoken = useRef(message);
  useEffect(() => {
    if (spoken.current === message) return;
    const timer = window.setTimeout(() => {
      spoken.current = message;
      if (!root.current?.closest("[hidden]")) announce(message);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [message]);

  // Opening can reflow rows. Closing restores the earlier scroll position and row focus.
  const visibleOpenId = open?.id ?? null;
  const previous = useRef<{ id: string | null; top: number }>({ id: visibleOpenId, top: 0 });
  useLayoutEffect(() => {
    const { id, top } = previous.current;
    if (id === visibleOpenId) return;
    previous.current = { id: visibleOpenId, top };
    const row = rows.current.get(visibleOpenId ?? id ?? "");
    if (!visibleOpenId) {
      if (list.current) list.current.scrollTop = top;
      // Leave focus alone when it is already in the list or toolbar.
      if (document.activeElement === document.body) (row ?? list.current)?.focus({ preventScroll: true });
    }
    if (restoring.current && list.current) list.current.scrollTop = restoring.current.top;
    row?.scrollIntoView?.({ block: "nearest" });
  }, [visibleOpenId]);

  // Runs after the panel focuses its heading. Going back continues at the link that was followed.
  useEffect(() => {
    const link = restoring.current?.link;
    restoring.current = null;
    if (!link) return;
    [...root.current?.querySelectorAll<HTMLElement>("[data-follow]") ?? []].find(({ dataset }) => dataset.follow === link)?.focus();
  }, [visibleOpenId]);

  function openBooking(id: string) {
    if (!visibleOpenId) previous.current.top = list.current?.scrollTop ?? 0;
    setTrail([]);
    onOpenChange(id);
  }

  /** Open a booking even when the filters hide it. */
  function reveal(target: BookingItem) {
    if (!ordered.some(({ id }) => id === target.id)) {
      setSearch("");
      setInstructor("");
      setFilters(DEFAULT_FILTERS);
      if (slot !== "all" && target.slotId !== slot) props.onSlotChange("all");
    }
    setShowAll(true);
    onOpenChange(target.id);
  }

  function follow(id: string) {
    const target = bookings.find((booking) => booking.id === id);
    if (!open || !target || id === open.id) return;
    setTrail([...trail, { id: open.id, slot, filters, instructor, search, showAll, top: list.current?.scrollTop ?? 0 }]);
    reveal(target);
  }

  const { arrival, loading } = props;
  const arrive = useEffectEvent((id: string) => {
    props.onArrive?.();
    const target = bookings.find((booking) => booking.id === id);
    if (!target) return;
    setTrail([]);
    setArrived(id);
    // A booking that is already open keeps its panel, so its heading does not focus itself.
    if (visibleOpenId === id) root.current?.querySelector<HTMLElement>("aside h2")?.focus({ preventScroll: true });
    reveal(target);
  });
  useEffect(() => {
    if (arrival && !loading) arrive(arrival);
  }, [arrival, loading]);

  function restore(point: ReturnPoint) {
    setSearch(point.search);
    setInstructor(point.instructor);
    setFilters(point.filters);
    setShowAll(point.showAll);
    if (point.slot !== slot) props.onSlotChange(point.slot);
  }

  const last = trail.at(-1);
  const origin = last && bookings.find(({ id }) => id === last.id);
  function goBack() {
    if (!last || !origin) return;
    restore(last);
    restoring.current = { top: last.top, link: visibleOpenId };
    setTrail(trail.slice(0, -1));
    onOpenChange(last.id);
  }

  /** Closing after following links returns to the list and row where the first one was opened. */
  function close() {
    const [first] = trail;
    if (first) {
      restore(first);
      previous.current.id = first.id;
      setTrail([]);
    }
    onOpenChange(null);
  }
  const closing = useRef(close);
  useLayoutEffect(() => { closing.current = close; });

  useEffect(() => {
    if (!visibleOpenId) return;
    function closeOnEscape(event: globalThis.KeyboardEvent) {
      const field = event.target instanceof HTMLInputElement && event.target.type === "search" && event.target.value;
      // Overlays and a filled search field use Escape first.
      if (event.key !== "Escape" || event.defaultPrevented || field) return;
      if (document.querySelector("dialog[open]") || root.current?.closest("[hidden]")) return;
      closing.current();
    }
    document.addEventListener("keydown", closeOnEscape);
    return () => document.removeEventListener("keydown", closeOnEscape);
  }, [visibleOpenId]);

  function select(ids: readonly string[], checked: boolean) {
    const next = new Set(selected);
    for (const id of ids) {
      if (checked) next.add(id);
      else next.delete(id);
    }
    onSelectedChange(next);
  }

  function showMore() {
    const next = ordered[PAGE_SIZE]?.id ?? "";
    flushSync(() => setShowAll(true));
    rows.current.get(next)?.focus();
    announce(`${count(ordered.length, "booking")} listed`);
  }

  const slotNavigation = { slots, value: slot, onChange: (id: string) => change(() => props.onSlotChange(id)) };

  function content() {
    if (props.loading) return <BookingTableSkeleton />;
    if (listed.length) {
      return (
        <BookingTable
          caption={SHOW[show]}
          bookings={listed}
          slots={slots}
          openId={visibleOpenId}
          detailsId={detailsId}
          selected={selected}
          onOpen={openBooking}
          onSelect={props.onBulkAction && select}
          rows={rows}
        />
      );
    }
    if (search || applied.length) {
      return <EmptyState title="No bookings found" action={<Button onClick={clear}>Clear search and filters</Button>} />;
    }
    if (props.empty && show === "all") return props.empty;
    return (
      <EmptyState
        title={NOTHING[show]}
        action={show !== "all" && (
          <Button onClick={() => change(() => setFilters({ show: "all" }))}>Show all bookings</Button>
        )}
      />
    );
  }

  return (
    <div ref={root} className={styles.workspace} data-details={open ? "" : undefined}>
      <SlotRail {...slotNavigation} />
      <section className={styles.list} aria-label="Bookings" aria-busy={props.loading}>
        <div className={styles.views} role="group" aria-label="Show">
          {Object.entries(SHOW).map(([value, label]) => (
            <button
              key={value}
              type="button"
              aria-pressed={show === value}
              onClick={() => change(() => setFilters({ show: value as Filters["show"] }))}
            >
              {label}{" "}
              {!props.loading && matching.filter((item) => matchesShow(item, value as Filters["show"])).length}
            </button>
          ))}
        </div>
        <div className={styles.toolbar}>
          <SlotSelect {...slotNavigation} />
          <div className={styles.search}>
            <Icon name="search" />
            <input
              type="search"
              className={styles.control}
              aria-label="Search bookings"
              placeholder="Search"
              value={search}
              onChange={(event) => change(() => setSearch(event.target.value))}
            />
          </div>
          <Button onClick={() => setFiltering(true)}><Icon name="filter" />Filter</Button>
          {props.onBulkAction && (
            <Button
              className={styles.bulk}
              unavailable={props.bulkUnavailable}
              onClick={() => props.onBulkAction?.({ selected: chosen, visible: listed.map(({ id }) => id), filtered: ordered.map(({ id }) => id) })}
            >
              {chosen.length ? `Act on ${chosen.length} selected` : "Bulk actions"}
            </Button>
          )}
        </div>
        {applied.length > 0 && (
          <ul className={styles.applied} aria-label="Applied filters">
            {applied.map(({ id, label, remove }) => (
              <li key={id}>
                <Button aria-label={`Remove filter: ${label}`} onClick={() => change(remove)}>
                  {label}<Icon name="close" />
                </Button>
              </li>
            ))}
          </ul>
        )}
        {props.notices && <div className={styles.notices}>{props.notices}</div>}
        <div ref={list} className={styles.scroll} tabIndex={-1}>
          {content()}
          {!props.loading && ordered.length > listed.length && (
            <div className={styles.more}>
              <Button variant="link" onClick={showMore}>Show {ordered.length - listed.length} more</Button>
            </div>
          )}
        </div>
      </section>
      {open && (
        <DetailsPanel
          key={open.id}
          id={detailsId}
          title={bookingName(open)}
          subtitle={openSlot ? `Slot ${openSlot.name}, ${openSlot.day} ${openSlot.time}` : "Unknown slot"}
          onClose={close}
          back={origin ? { name: bookingName(origin), go: goBack } : arrived === open.id ? props.arrivedFrom : undefined}
        >
          {props.renderDetails(open, follow)}
        </DetailsPanel>
      )}
      {filtering && (
        <FilterDialog
          value={{ type, lock, instructor }}
          instructors={instructors}
          onClose={() => setFiltering(false)}
          onApply={(value) => {
            change(() => {
              setInstructor(value.instructor);
              setFilters({ type: value.type, lock: value.lock });
            });
            setFiltering(false);
          }}
        />
      )}
    </div>
  );
}

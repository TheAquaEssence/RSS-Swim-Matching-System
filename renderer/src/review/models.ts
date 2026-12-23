import type { Filters } from "../navigation";

// Display models only. Map validated API data into these and leave matching rules to the backend.

export interface SlotItem {
  id: string;
  /** Short name shown before the time, such as "A". */
  name: string;
  /** Group heading, such as "Tue 14 Jul". */
  day: string;
  time: string;
  state?: { text: string; tone?: "warning" | "danger" };
}

export interface SwimmerItem {
  id: string;
  name: string;
  /** Null shows "Age unknown". */
  age: string | null;
  /** Null means not assessed. Zero is a measured score. */
  compatibility: number | null;
  previousInstructor: string | null;
}

export interface AttentionItem {
  label: string;
  /** True for exceptions the operator must resolve or acknowledge. */
  required: boolean;
}

export interface BookingItem {
  id: string;
  slotId: string;
  /** One swimmer, or both members of a fixed pair. A held booking can list none or too many. */
  swimmers: readonly SwimmerItem[];
  type: Exclude<Filters["type"], "any">;
  instructor: { id: string; name: string } | null;
  held?: boolean;
  lock: Exclude<Filters["lock"], "any" | "locked" | "unlocked"> | null;
  attention: readonly AttentionItem[];
}

export const bookingName = ({ id, swimmers }: BookingItem) => swimmers.map(({ name }) => name).join(" and ") || `Booking ${id}`;

/** Every lock says who or what set it. */
export const LOCK_ORIGIN = { kept: "Kept", manual: "Manual", staff: "Locked by staff", confirmed: "Confirmed" } as const;

export const count = (total: number, noun: string) => `${total} ${noun}${total === 1 ? "" : "s"}`;

export interface BookingQuery extends Omit<Filters, "show"> {
  /** "all" or a slot id. */
  slot: string;
  /** Empty for any instructor. */
  instructor: string;
  search: string;
}

/** Everything except the All, Needs attention and Unassigned choice, so each keeps a live count. */
export function filterBookings(bookings: readonly BookingItem[], query: BookingQuery) {
  const search = query.search.trim().toLocaleLowerCase();
  return bookings.filter((booking) => {
    const { instructor, lock } = booking;
    if (query.slot !== "all" && booking.slotId !== query.slot) return false;
    if (query.type !== "any" && booking.type !== query.type) return false;
    if (query.instructor && instructor?.id !== query.instructor) return false;
    if (query.lock === "locked" && !lock) return false;
    if (query.lock === "unlocked" && lock) return false;
    if (!["any", "locked", "unlocked"].includes(query.lock) && lock !== query.lock) return false;
    const text = [booking.id, instructor?.name, ...booking.swimmers.flatMap(({ id, name }) => [id, name])];
    return !search || text.join("\n").toLocaleLowerCase().includes(search);
  });
}

export function matchesShow({ attention, instructor, held }: BookingItem, show: Filters["show"]) {
  if (show === "attention") return attention.length > 0;
  if (show === "unassigned") return !instructor && !held;
  return true;
}

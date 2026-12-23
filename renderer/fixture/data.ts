import type { BookingItem, SlotItem, SwimmerItem } from "../src/review/models";

// Invented names and IDs only.
export const slots: readonly SlotItem[] = [
  { id: "slot-a", name: "A", day: "Tue 14 Jul", time: "16:00–16:30" },
  { id: "slot-b", name: "B", day: "Tue 14 Jul", time: "16:30–17:00", state: { text: "2 unassigned", tone: "warning" } },
  { id: "slot-c", name: "C", day: "Wed 15 Jul", time: "16:00–16:30", state: { text: "Outdated", tone: "danger" } },
  { id: "slot-d", name: "D", day: "Wed 15 Jul", time: "16:30–17:00", state: { text: "Blocked", tone: "warning" } },
];

const swimmer = (id: string, name: string, age: string | null, compatibility: number | null, previousInstructor: string | null = null): SwimmerItem =>
  ({ id, name, age, compatibility, previousInstructor });
const tess = { id: "0011", name: "Tess Okafor" };
const bo = { id: "0012", name: "Bo Lindqvist" };
const mina = { id: "0013", name: "Mina Castellanos" };

const named: readonly BookingItem[] = [
  {
    id: "0101", slotId: "slot-a", type: "semi-private", instructor: tess, lock: "kept", attention: [],
    swimmers: [swimmer("0201", "Nia Bergeron", "3 y 1 m", 84, "Tess Okafor"), swimmer("0202", "Theo Bergeron", "2 y 6 m", 81)],
  },
  {
    id: "0102", slotId: "slot-a", type: "semi-private", instructor: bo, lock: null,
    attention: [{ label: "Priority review", required: true }],
    swimmers: [swimmer("0203", "Callum Reid", "8 y", 45), swimmer("0204", "Imogen Reid", "9 y", null)],
  },
  {
    id: "0103", slotId: "slot-a", type: "private", instructor: mina, lock: null, attention: [],
    swimmers: [swimmer("0205", "Dara Quinn", "17 y", 0)],
  },
  {
    id: "0104", slotId: "slot-b", type: "private", instructor: bo, lock: "manual", attention: [],
    swimmers: [swimmer("0206", "Jade Moss", "11 y", 72, "Bo Lindqvist")],
  },
  {
    id: "0105", slotId: "slot-b", type: "private", instructor: null, lock: null,
    attention: [{ label: "Nobody qualified", required: true }],
    swimmers: [swimmer("0207", "Marta Lisle", "36 y", null)],
  },
  {
    id: "0106", slotId: "slot-b", type: "semi-private", instructor: null, lock: null,
    attention: [{ label: "Adult qualification needed", required: true }, { label: "Age missing", required: false }],
    swimmers: [swimmer("0208", "Alexandrina Featherstonehaugh", null, null), swimmer("0209", "Sage Cole", "18 y", null)],
  },
];

const FIRST = ["Ari", "Bea", "Cam", "Dev", "Eli", "Fay", "Gus", "Hana", "Ivo", "June"];
const LAST = ["Alder", "Birch", "Cedar"];
const generated = LAST.flatMap((last, group) => FIRST.map((first, index): BookingItem => {
  const number = group * FIRST.length + index;
  return {
    id: `03${String(number).padStart(2, "0")}`,
    slotId: "slot-c",
    type: "private",
    instructor: { id: `10${String(number).padStart(2, "0")}`, name: `${last} ${first}` },
    lock: null,
    attention: [],
    swimmers: [swimmer(`04${String(number).padStart(2, "0")}`, `${first} ${last}`, `${5 + (index % 8)} y`, 60 + index)],
  };
}));

export const bookings = [...named, ...generated];

import { useState } from "react";
import { Button } from "../ui/Button";
import { Card } from "../ui/Page";
import styles from "./slots.module.css";

const PAGE = 8;

/** Who can be assigned, and the confirmation that all of them can teach the checked slots. */
export function PoolCard({ staff, scope, confirmed, unavailable, onConfirm }: {
  staff: readonly { id: string; name?: string | undefined }[];
  /** Ends the sentence, such as "for slots 1 and 3". */
  scope: string;
  confirmed: boolean;
  /** Why it cannot be confirmed yet. */
  unavailable: string | undefined;
  onConfirm: (confirmed: boolean) => void;
}) {
  const [all, setAll] = useState(false);
  return (
    <Card>
      <h2>Available instructors</h2>
      <label className={styles.confirm}>
        <input type="checkbox" checked={confirmed} disabled={!!unavailable} onChange={(event) => onConfirm(event.target.checked)} />
        {staff.length === 1 ? "This instructor is" : `All ${staff.length} instructors are`} available {scope}
      </label>
      {unavailable && <p className={styles.note}>{unavailable}</p>}
      <ul className={styles.staff}>
        {(all ? staff : staff.slice(0, PAGE)).map(({ id, name }) => <li key={id}>{name} <code>{id}</code></li>)}
      </ul>
      {!all && staff.length > PAGE && <Button variant="link" onClick={() => setAll(true)}>Show all {staff.length} instructors</Button>}
    </Card>
  );
}

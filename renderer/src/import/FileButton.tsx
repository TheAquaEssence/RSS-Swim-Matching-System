import { useRef } from "react";
import { Button } from "../ui/Button";

/** Opens the desktop file dialog. A cancelled dialog changes nothing. */
export function FileButton({ label, name, accept, variant, unavailable, onFile }: {
  label: string;
  /** Accessible name when the visible label repeats across rows. */
  name?: string;
  accept: string;
  variant?: "primary" | "secondary" | "link";
  unavailable?: string | undefined;
  onFile: (file: File) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <Button aria-label={name} variant={variant ?? "secondary"} unavailable={unavailable} onClick={() => input.current?.click()}>
        {label}
      </Button>
      <input
        ref={input}
        type="file"
        hidden
        accept={accept}
        aria-label={`${name ?? label} input`}
        onChange={(event) => {
          const file = event.target.files?.[0];
          // Choosing the same path again must read its latest contents.
          event.target.value = "";
          if (file) onFile(file);
        }}
      />
    </>
  );
}

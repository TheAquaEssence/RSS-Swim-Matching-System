import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import { useRef } from "react";
import styles from "./ui.module.css";

export interface MenuItem {
  id: string;
  label: string;
  onSelect: () => void;
}

export function Menu({ label, items, className }: { label: string; items: readonly MenuItem[]; className?: string | undefined }) {
  const trigger = useRef<HTMLButtonElement>(null);
  const chosen = useRef<(() => void) | null>(null);
  return (
    // modal={false} avoids the scroll lock, which injects a style element.
    <DropdownMenu.Root modal={false}>
      <DropdownMenu.Trigger ref={trigger} className={[styles.button, className].filter(Boolean).join(" ")}>
        {label}
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          className={styles.menu}
          align="end"
          sideOffset={6}
          collisionPadding={8}
          onCloseAutoFocus={(event) => {
            // Run the action after focus returns, so a dialog it opens knows where to go back to.
            const action = chosen.current;
            chosen.current = null;
            if (!action) return;
            event.preventDefault();
            trigger.current?.focus();
            action();
          }}
        >
          {items.map(({ id, label: text, onSelect }) => (
            <DropdownMenu.Item key={id} className={styles.menuItem} onSelect={() => { chosen.current = onSelect; }}>
              {text}
            </DropdownMenu.Item>
          ))}
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}

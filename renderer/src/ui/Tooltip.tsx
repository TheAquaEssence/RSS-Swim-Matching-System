import * as RadixTooltip from "@radix-ui/react-tooltip";
import { createContext, useContext, useState, type ReactElement } from "react";
import { Icon } from "./Icon";
import styles from "./ui.module.css";

/** Overlays inside a modal dialog must join its top layer to stay reachable. */
export const OverlayContainer = createContext<HTMLElement | null>(null);

interface TooltipProps {
  /** Without text the element behaves as if it were not wrapped. */
  text: string | undefined;
  /** Keep the text open after a click, for help and unavailable actions. */
  staysOnClick?: boolean;
  /** One focusable element that accepts a ref and forwards props. */
  children: ReactElement;
}

export function Tooltip({ text, staysOnClick = false, children }: TooltipProps) {
  const container = useContext(OverlayContainer);
  const [open, setOpen] = useState(false);
  const keep = staysOnClick
    ? {
        onPointerDown: (event: React.PointerEvent) => event.preventDefault(),
        onClick: (event: React.MouseEvent) => {
          event.preventDefault();
          setOpen(true);
        },
      }
    : {};
  return (
    <RadixTooltip.Provider delayDuration={300}>
      <RadixTooltip.Root open={open && !!text} onOpenChange={setOpen}>
        <RadixTooltip.Trigger asChild {...keep}>{children}</RadixTooltip.Trigger>
        <RadixTooltip.Portal container={container}>
          <RadixTooltip.Content className={styles.tooltip} side="bottom" sideOffset={6} collisionPadding={8}>
            {text}
          </RadixTooltip.Content>
        </RadixTooltip.Portal>
      </RadixTooltip.Root>
    </RadixTooltip.Provider>
  );
}

/** Secondary explanation. `about` completes the button name, such as "Help with compatibility". */
export function Help({ about, text }: { about: string; text: string }) {
  return (
    <Tooltip text={text} staysOnClick>
      <button type="button" className={styles.help} aria-label={`Help with ${about}`}>
        <Icon name="info" />
      </button>
    </Tooltip>
  );
}

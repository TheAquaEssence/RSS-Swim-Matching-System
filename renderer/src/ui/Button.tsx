import type { ComponentPropsWithRef } from "react";
import { Icon, type IconName } from "./Icon";
import { Tooltip } from "./Tooltip";
import styles from "./ui.module.css";

interface ButtonProps extends Omit<ComponentPropsWithRef<"button">, "type" | "disabled"> {
  /** One primary button per view. */
  variant?: "primary" | "secondary" | "link";
  /** Keeps the button focusable and explains why it does nothing yet. */
  unavailable?: string | undefined;
}

export function Button({ variant = "secondary", unavailable, className, onClick, ...rest }: ButtonProps) {
  // The wrapper is constant, so becoming unavailable does not remount the button and drop focus.
  return (
    <Tooltip text={unavailable} staysOnClick={!!unavailable}>
      <button
        {...rest}
        type="button"
        className={[styles.button, styles[variant], className].filter(Boolean).join(" ")}
        {...(unavailable ? { "aria-disabled": true } : { onClick })}
      />
    </Tooltip>
  );
}

interface IconButtonProps extends Omit<ComponentPropsWithRef<"button">, "type" | "children" | "aria-label"> {
  icon: IconName;
  label: string;
}

export function IconButton({ icon, label, className, ...rest }: IconButtonProps) {
  return (
    <Tooltip text={label}>
      <button
        {...rest}
        type="button"
        aria-label={label}
        // The tooltip repeats the name, so it is not also a description.
        aria-describedby={undefined}
        className={[styles.button, styles.iconButton, className].filter(Boolean).join(" ")}
      >
        <Icon name={icon} />
      </button>
    </Tooltip>
  );
}

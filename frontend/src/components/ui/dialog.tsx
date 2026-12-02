"use client";

import * as Primitive from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import type { ReactNode } from "react";

export function Dialog({
  title,
  description,
  children,
  open,
  onOpenChange,
  drawer = false,
}: {
  title: string;
  description: string;
  children: ReactNode;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  drawer?: boolean;
}) {
  return (
    <Primitive.Root open={open} onOpenChange={onOpenChange}>
      <Primitive.Portal>
        <Primitive.Overlay className="dialog-overlay" />
        <Primitive.Content
          className={drawer ? "dialog-content drawer" : "dialog-content"}
        >
          <Primitive.Title className={drawer ? "sr-only" : ""}>
            {title}
          </Primitive.Title>
          <Primitive.Description className={drawer ? "sr-only" : "muted"}>
            {description}
          </Primitive.Description>
          <Primitive.Close
            className="button button-ghost button-icon dialog-close"
            aria-label="Cerrar"
          >
            <X size={18} />
          </Primitive.Close>
          {children}
        </Primitive.Content>
      </Primitive.Portal>
    </Primitive.Root>
  );
}

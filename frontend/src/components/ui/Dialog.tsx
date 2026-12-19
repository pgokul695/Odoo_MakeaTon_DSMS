"use client";
import { useEffect, useRef } from "react";
import { X } from "lucide-react";

export function Dialog({
  open,
  title,
  description,
  size = "md",
  dirty = false,
  onClose,
  children,
}: {
  open: boolean;
  title: string;
  description?: string;
  size?: "sm" | "md" | "lg" | "xl";
  dirty?: boolean;
  onClose: () => void;
  children: React.ReactNode;
}) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const previousFocus = useRef<HTMLElement | null>(null);

  const handleClose = () => {
    if (dirty && !window.confirm("Discard unsaved changes?")) return;
    onClose();
  };

  useEffect(() => {
    if (!open) return;
    previousFocus.current = document.activeElement as HTMLElement | null;
    dialogRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (dirty && !window.confirm("Discard unsaved changes?")) return;
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      previousFocus.current?.focus();
    };
  }, [open, onClose, dirty]);

  if (!open) return null;

  const maxW =
    size === "sm"
      ? "max-w-sm"
      : size === "lg"
        ? "max-w-2xl"
        : size === "xl"
          ? "max-w-4xl"
          : "max-w-md";

  return (
    <div
      className="fixed inset-0 z-50 grid place-items-center p-4 bg-black/45 overflow-y-auto"
      role="presentation"
      onClick={(e) => {
        if (e.target === e.currentTarget) handleClose();
      }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="dialog-title"
        tabIndex={-1}
        className={`panel w-full ${maxW} min-w-0 overflow-x-hidden shadow-xl grid gap-4 my-auto`}
      >
        <div className="flex items-start justify-between gap-3 min-w-0">
          <div className="min-w-0">
            <h3 id="dialog-title" className="break-words">{title}</h3>
            {description && (
              <p className="text-sm text-muted mt-1 break-words">{description}</p>
            )}
          </div>
          <button
            type="button"
            aria-label="Close dialog"
            className="grid place-items-center size-11 rounded-full text-muted hover:text-primary shrink-0"
            onClick={handleClose}
          >
            <X size={18} />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

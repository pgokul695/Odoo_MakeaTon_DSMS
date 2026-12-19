"use client";
import { useEffect, useRef } from "react";
import { X } from "lucide-react";

export function Drawer({
  open,
  title,
  description,
  onClose,
  children,
}: {
  open: boolean;
  title: string;
  description?: string;
  onClose: () => void;
  children: React.ReactNode;
}) {
  const panelRef = useRef<HTMLDivElement>(null);
  const previousFocus = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!open) return;
    previousFocus.current = document.activeElement as HTMLElement | null;
    panelRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      previousFocus.current?.focus();
    };
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/40"
      role="presentation"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="drawer-title"
        tabIndex={-1}
        className="w-full max-w-md min-w-0 bg-surface border-l border-border h-full overflow-y-auto overflow-x-hidden p-4 sm:p-6 flex flex-col gap-5 shadow-xl"
      >
        <div className="flex items-start justify-between gap-3 border-b border-border pb-4 min-w-0">
          <div className="min-w-0">
            <h2 id="drawer-title" className="text-xl font-semibold break-words">
              {title}
            </h2>
            {description && (
              <p className="text-sm text-muted mt-1 break-words">{description}</p>
            )}
          </div>
          <button
            type="button"
            aria-label="Close panel"
            className="grid place-items-center size-11 rounded-full text-muted hover:text-primary shrink-0"
            onClick={onClose}
          >
            <X size={20} />
          </button>
        </div>
        <div className="flex-1 min-w-0 overflow-x-hidden">{children}</div>
      </div>
    </div>
  );
}

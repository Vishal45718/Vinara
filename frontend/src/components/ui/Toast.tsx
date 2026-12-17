"use client";

import type { ReactNode } from "react";

export type ToastTone = "neutral" | "accent" | "danger";

const TONE_CLASSES: Record<ToastTone, string> = {
  neutral: "border-line bg-surface text-content",
  accent: "border-accent bg-surface text-content",
  danger: "border-danger bg-surface text-danger",
};

export function Toast({
  message,
  tone = "neutral",
  action,
  onDismiss,
}: {
  message: string;
  tone?: ToastTone;
  action?: ReactNode;
  onDismiss?: () => void;
}) {
  return (
    <div
      role="status"
      aria-live="polite"
      className={`flex items-center justify-between gap-3 rounded-card border px-4 py-3 text-sm shadow-lg ${TONE_CLASSES[tone]}`}
    >
      <span>{message}</span>
      <div className="flex items-center gap-2">
        {action}
        {onDismiss ? (
          <button
            type="button"
            onClick={onDismiss}
            aria-label="Dismiss notification"
            className="rounded-control px-2 py-1 text-xs text-muted hover:bg-raised hover:text-content"
          >
            Dismiss
          </button>
        ) : null}
      </div>
    </div>
  );
}

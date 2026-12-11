import type { InputHTMLAttributes } from "react";
import { cn } from "@/lib/cn";

export function Input({
  label,
  id,
  className,
  ...props
}: InputHTMLAttributes<HTMLInputElement> & { label: string; id: string }) {
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-medium text-muted">
        {label}
      </label>
      <input
        id={id}
        className={cn(
          "h-11 rounded-control border border-line bg-raised px-4 text-content placeholder:text-faint hover:border-line-strong",
          className,
        )}
        {...props}
      />
    </div>
  );
}

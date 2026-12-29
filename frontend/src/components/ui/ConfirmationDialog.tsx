import { useEffect, useRef } from "react";
import { AlertTriangle } from "lucide-react";

import { Button } from "@/components/ui/button";

interface ConfirmationDialogProps {
  open: boolean;
  title: string;
  description: string;
  confirmLabel: string;
  pending?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

export function ConfirmationDialog({ open, title, description, confirmLabel, pending = false, onConfirm, onCancel }: ConfirmationDialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
    return () => {
      if (dialog.open) dialog.close();
    };
  }, [open]);

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby="confirmation-dialog-title"
      aria-describedby="confirmation-dialog-description"
      onCancel={(event) => {
        event.preventDefault();
        if (!pending) onCancel();
      }}
      className="w-[min(92vw,28rem)] rounded-2xl border border-border bg-white p-0 text-foreground shadow-2xl backdrop:bg-slate-950/30"
    >
      <div className="p-6">
        <div className="flex size-10 items-center justify-center rounded-xl bg-amber-50 text-amber-800">
          <AlertTriangle className="size-5" aria-hidden="true" />
        </div>
        <h2 id="confirmation-dialog-title" className="mt-4 text-lg font-semibold tracking-tight">{title}</h2>
        <p id="confirmation-dialog-description" className="mt-2 text-sm leading-6 text-muted-foreground">{description}</p>
        <div className="mt-6 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <Button type="button" variant="outline" onClick={onCancel} disabled={pending}>Keep reviewing</Button>
          <Button type="button" onClick={onConfirm} disabled={pending}>
            {pending ? "Submitting…" : confirmLabel}
          </Button>
        </div>
      </div>
    </dialog>
  );
}

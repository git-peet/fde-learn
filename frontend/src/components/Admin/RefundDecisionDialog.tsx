import { useState } from "react"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"

interface RefundDecisionDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  onConfirm: (reason: string) => void
  isPending: boolean
}

export default function RefundDecisionDialog({
  open,
  onOpenChange,
  onConfirm,
  isPending,
}: RefundDecisionDialogProps) {
  const [reason, setReason] = useState("")
  const [touched, setTouched] = useState(false)
  const trimmed = reason.trim()
  const isValid = trimmed.length > 0 && trimmed.length <= 500

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Reject the refund request</DialogTitle>
          <DialogDescription>
            The customer sees this reason. The order returns to the status it
            had before the request.
          </DialogDescription>
        </DialogHeader>
        <div className="flex flex-col gap-2">
          <Label htmlFor="refund-reason">Reason</Label>
          <Input
            id="refund-reason"
            value={reason}
            maxLength={500}
            aria-invalid={touched && !isValid}
            aria-describedby="refund-reason-hint"
            onChange={(event) => setReason(event.target.value)}
            onBlur={() => setTouched(true)}
          />
          <p id="refund-reason-hint" className="text-sm text-muted-foreground">
            {touched && !isValid
              ? "A reason of 1 to 500 characters is required."
              : `${trimmed.length}/500 characters`}
          </p>
        </div>
        <DialogFooter>
          <Button
            type="button"
            variant="outline"
            onClick={() => onOpenChange(false)}
          >
            Keep the request open
          </Button>
          <Button
            type="button"
            variant="destructive"
            disabled={!isValid || isPending}
            onClick={() => {
              if (isValid) onConfirm(trimmed)
            }}
          >
            Reject request
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

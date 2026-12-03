import { useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"

import { OrdersService } from "@/client"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { LoadingButton } from "@/components/ui/loading-button"
import useCustomToast from "@/hooks/useCustomToast"

interface CancelOrderButtonProps {
  orderId: string
}

function errorDetail(error: unknown): string | null {
  const detail = (error as { response?: { data?: { detail?: unknown } } })
    ?.response?.data?.detail
  return typeof detail === "string" ? detail : null
}

export default function CancelOrderButton({ orderId }: CancelOrderButtonProps) {
  const [isOpen, setIsOpen] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const queryClient = useQueryClient()
  const { showSuccessToast } = useCustomToast()

  const cancel = useMutation({
    mutationFn: () =>
      OrdersService.cancelMyOrder({ path: { order_id: orderId } }),
    onSuccess: () => {
      showSuccessToast("Order cancelled")
      setIsOpen(false)
      void queryClient.invalidateQueries({ queryKey: ["orders"] })
      void queryClient.invalidateQueries({ queryKey: ["order", orderId] })
    },
    onError: (error) => {
      setProblem(
        errorDetail(error) ??
          "The order could not be cancelled. Refresh the page and try again.",
      )
    },
  })

  return (
    <Dialog
      open={isOpen}
      onOpenChange={(open) => {
        setIsOpen(open)
        if (!open) setProblem(null)
      }}
    >
      <Button
        type="button"
        variant="outline"
        onClick={() => setIsOpen(true)}
        aria-label="Cancel order"
      >
        Cancel order
      </Button>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Cancel this order?</DialogTitle>
          <DialogDescription>
            The reserved stock and any coupon use are released. This cannot be
            undone.
          </DialogDescription>
        </DialogHeader>

        {problem ? (
          <Alert variant="destructive">
            <AlertTitle>The order was not cancelled</AlertTitle>
            <AlertDescription>{problem}</AlertDescription>
          </Alert>
        ) : null}

        <DialogFooter>
          <Button
            type="button"
            variant="outline"
            onClick={() => setIsOpen(false)}
            disabled={cancel.isPending}
          >
            Keep the order
          </Button>
          <LoadingButton
            type="button"
            variant="destructive"
            loading={cancel.isPending}
            onClick={() => cancel.mutate()}
          >
            Yes, cancel it
          </LoadingButton>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

import { useState } from "react"

import {
  type OrderDetailPublic,
  OrdersService,
  type RefundRequestPublic,
} from "@/client"
import { formatPriceCents } from "@/components/Storefront/ProductCard"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { useAppMutation } from "@/hooks/useAppMutation"

const REQUEST_LABELS: Record<string, string> = {
  requested: "Refund requested",
  approving: "Being processed",
  approved: "Refund approved",
  rejected: "Refund rejected",
  withdrawn: "Withdrawn",
}

// The server enforces the same ceiling; this keeps the form honest.
const MAX_REQUESTS = 2

const ELIGIBLE_STATUSES = ["paid", "shipped", "delivered"]

interface RefundPanelProps {
  order: OrderDetailPublic
  requests: RefundRequestPublic[]
  /** True while the request rows are still loading; the form waits for them. */
  isLoading?: boolean
}

export default function RefundPanel({
  order,
  requests,
  isLoading = false,
}: RefundPanelProps) {
  const [note, setNote] = useState("")
  const [problem, setProblem] = useState<string | null>(null)

  const latest = requests[0]
  const active = latest
    ? latest.status === "requested" || latest.status === "approving"
    : false
  const atLimit = requests.length >= MAX_REQUESTS
  const canRequest =
    ELIGIBLE_STATUSES.includes(order.status) && !active && !atLimit

  const request = useAppMutation({
    mutationFn: () =>
      OrdersService.requestRefund({
        path: { order_id: order.id },
        body: { reason: note.trim() === "" ? null : note.trim() },
      }),
    successMessage: "Refund requested",
    invalidate: [
      ["refund-requests", order.id],
      ["order", order.id],
      ["orders"],
    ],
    fallbackMessage:
      "The refund could not be requested. Refresh the page and try again.",
    onSuccess: () => {
      setProblem(null)
      setNote("")
    },
    onError: setProblem,
  })

  const withdraw = useAppMutation({
    mutationFn: () =>
      OrdersService.withdrawRefundRequest({
        path: { order_id: order.id, request_id: latest?.id ?? "" },
      }),
    successMessage: "Refund request withdrawn",
    invalidate: [
      ["refund-requests", order.id],
      ["order", order.id],
      ["orders"],
    ],
    fallbackMessage:
      "The request could not be withdrawn. Refresh the page and try again.",
    onError: setProblem,
  })

  return (
    <section
      aria-label="Refund"
      className="flex flex-col gap-3 rounded-lg border p-4"
    >
      <h2 className="text-lg font-semibold">Refund</h2>

      {latest ? (
        <div className="flex flex-col gap-3">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex flex-col gap-1">
              <p className="text-sm font-medium">
                {REQUEST_LABELS[latest.status] ?? latest.status}
              </p>
              <p className="text-sm text-muted-foreground">
                {formatPriceCents(latest.amount_cents)} for the full order.
              </p>
            </div>
            {latest.status === "requested" ? (
              <Button
                type="button"
                variant="outline"
                disabled={withdraw.isPending}
                onClick={() => withdraw.mutate()}
              >
                Withdraw request
              </Button>
            ) : null}
          </div>
          {latest.status === "rejected" && latest.decided_reason ? (
            <p className="text-sm text-destructive">
              Reason: {latest.decided_reason}
            </p>
          ) : null}
          {latest.status === "rejected" ? (
            <p className="text-sm text-muted-foreground">
              {atLimit
                ? "You have used both refund requests for this order. Contact support to continue."
                : "You can request a new refund."}
            </p>
          ) : null}
          {latest.status === "withdrawn" ? (
            <p className="text-sm text-muted-foreground">
              You withdrew this request, so the order is back to its previous
              state.
            </p>
          ) : null}
          {latest.status === "approving" && latest.last_error ? (
            <p className="text-sm text-muted-foreground">
              The payment provider did not accept it yet; the shop can retry.
            </p>
          ) : null}
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">
          {canRequest
            ? "You can ask for a full refund of this order."
            : "A refund can be requested once the order is paid."}
        </p>
      )}

      {problem ? (
        <Alert variant="destructive">
          <AlertTitle>The refund was not requested</AlertTitle>
          <AlertDescription>{problem}</AlertDescription>
        </Alert>
      ) : null}

      {!canRequest && !active && atLimit ? (
        <p className="text-sm text-muted-foreground">
          This order has reached the limit of two refund requests. Contact
          support if you need to continue.
        </p>
      ) : null}

      {canRequest ? (
        <div className="flex flex-col gap-2 sm:max-w-sm">
          <Label htmlFor="refund-note">What went wrong? (optional)</Label>
          <Input
            id="refund-note"
            value={note}
            maxLength={500}
            onChange={(event) => setNote(event.target.value)}
          />
          <Button
            type="button"
            className="self-start"
            disabled={request.isPending || isLoading}
            onClick={() => request.mutate()}
          >
            Request refund
          </Button>
        </div>
      ) : null}
    </section>
  )
}

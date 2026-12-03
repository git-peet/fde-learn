import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"

import { type OrderDetailPublic, OrdersService } from "@/client"
import { formatPriceCents } from "@/components/Storefront/ProductCard"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import useCustomToast from "@/hooks/useCustomToast"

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
}

function errorDetail(error: unknown): string | null {
  const detail = (error as { response?: { data?: { detail?: unknown } } })
    ?.response?.data?.detail
  return typeof detail === "string" ? detail : null
}

export default function RefundPanel({ order }: RefundPanelProps) {
  const [note, setNote] = useState("")
  const [problem, setProblem] = useState<string | null>(null)
  const queryClient = useQueryClient()
  const { showSuccessToast } = useCustomToast()

  const requestsQuery = useQuery({
    queryKey: ["refund-requests", order.id],
    queryFn: async () =>
      (
        await OrdersService.readRefundRequests({
          path: { order_id: order.id },
        })
      ).data,
  })

  const requests = requestsQuery.data ?? []
  const latest = requests[0]
  const active = latest
    ? latest.status === "requested" || latest.status === "approving"
    : false
  const atLimit = requests.length >= MAX_REQUESTS
  const canRequest =
    ELIGIBLE_STATUSES.includes(order.status) && !active && !atLimit

  const request = useMutation({
    mutationFn: () =>
      OrdersService.requestRefund({
        path: { order_id: order.id },
        body: { reason: note.trim() === "" ? null : note.trim() },
      }),
    onSuccess: () => {
      setProblem(null)
      setNote("")
      showSuccessToast("Refund requested")
      void queryClient.invalidateQueries({
        queryKey: ["refund-requests", order.id],
      })
      void queryClient.invalidateQueries({ queryKey: ["order", order.id] })
      void queryClient.invalidateQueries({ queryKey: ["orders"] })
    },
    onError: (error) => {
      setProblem(
        errorDetail(error) ??
          "The refund could not be requested. Refresh the page and try again.",
      )
    },
  })

  const withdraw = useMutation({
    mutationFn: () =>
      OrdersService.withdrawRefundRequest({
        path: { order_id: order.id, request_id: latest?.id ?? "" },
      }),
    onSuccess: () => {
      showSuccessToast("Refund request withdrawn")
      void queryClient.invalidateQueries({
        queryKey: ["refund-requests", order.id],
      })
      void queryClient.invalidateQueries({ queryKey: ["order", order.id] })
      void queryClient.invalidateQueries({ queryKey: ["orders"] })
    },
    onError: (error) => {
      setProblem(
        errorDetail(error) ??
          "The request could not be withdrawn. Refresh the page and try again.",
      )
    },
  })

  return (
    <section
      aria-label="Refund"
      className="flex flex-col gap-3 rounded-lg border p-4"
    >
      <h2 className="text-lg font-semibold">Refund</h2>

      {latest ? (
        <div className="flex flex-col gap-1">
          <p className="text-sm font-medium">
            {REQUEST_LABELS[latest.status] ?? latest.status}
          </p>
          <p className="text-sm text-muted-foreground">
            {formatPriceCents(latest.amount_cents)} for the full order.
          </p>
          {latest.status === "requested" ? (
            <p className="text-sm text-muted-foreground">
              Requested {new Date(latest.created_at).toLocaleString()}. The shop
              is reviewing it; you can withdraw it while it is still under
              review.
            </p>
          ) : null}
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
          {latest.status === "requested" ? (
            <Button
              type="button"
              variant="outline"
              className="self-end"
              disabled={withdraw.isPending}
              onClick={() => withdraw.mutate()}
            >
              Withdraw request
            </Button>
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
            disabled={request.isPending}
            onClick={() => request.mutate()}
          >
            Request refund
          </Button>
        </div>
      ) : null}
    </section>
  )
}

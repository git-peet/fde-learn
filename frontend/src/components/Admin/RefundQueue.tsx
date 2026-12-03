import { useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"

import { AdminRefundsService, type RefundRequestPublic } from "@/client"
import { formatPriceCents } from "@/components/Storefront/ProductCard"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import useCustomToast from "@/hooks/useCustomToast"
import RefundDecisionDialog from "./RefundDecisionDialog"

interface RefundQueueProps {
  requests: RefundRequestPublic[]
}

function errorDetail(error: unknown): string | null {
  const detail = (error as { response?: { data?: { detail?: unknown } } })
    ?.response?.data?.detail
  return typeof detail === "string" ? detail : null
}

export default function RefundQueue({ requests }: RefundQueueProps) {
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const [rejecting, setRejecting] = useState<string | null>(null)
  const [failure, setFailure] = useState<string | null>(null)

  const approve = useMutation({
    mutationFn: (requestId: string) =>
      AdminRefundsService.refundsApprove({
        path: { request_id: requestId },
      }),
    onSuccess: () => {
      setFailure(null)
      showSuccessToast("The refund was approved and the payment refunded")
      void queryClient.invalidateQueries({ queryKey: ["admin-refunds"] })
    },
    onError: (error) => {
      // A 502 leaves the request approving so the same button retries it.
      setFailure(
        errorDetail(error) ??
          "The provider did not accept the refund. The request stays open for a retry.",
      )
      void queryClient.invalidateQueries({ queryKey: ["admin-refunds"] })
    },
  })

  const reject = useMutation({
    mutationFn: ({
      requestId,
      reason,
    }: {
      requestId: string
      reason: string
    }) =>
      AdminRefundsService.refundsReject({
        path: { request_id: requestId },
        body: { reason },
      }),
    onSuccess: () => {
      setRejecting(null)
      showSuccessToast("The refund request was rejected")
      void queryClient.invalidateQueries({ queryKey: ["admin-refunds"] })
    },
    onError: (error) => {
      showErrorToast(errorDetail(error) ?? "The rejection failed")
    },
  })

  if (requests.length === 0) {
    return (
      <p className="text-muted-foreground">
        No refund requests match this filter yet.
      </p>
    )
  }

  return (
    <div className="flex flex-col gap-3">
      {failure ? (
        <Alert variant="destructive">
          <AlertTitle>The refund was not completed</AlertTitle>
          <AlertDescription>{failure}</AlertDescription>
        </Alert>
      ) : null}
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Requested</TableHead>
            <TableHead>Order</TableHead>
            <TableHead>Amount</TableHead>
            <TableHead>Was</TableHead>
            <TableHead>Status</TableHead>
            <TableHead className="text-right">Actions</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {requests.map((request) => {
            const open =
              request.status === "requested" || request.status === "approving"
            return (
              <TableRow key={request.id}>
                <TableCell className="whitespace-nowrap">
                  {new Date(request.created_at).toLocaleString()}
                </TableCell>
                <TableCell className="font-mono text-xs">
                  {request.order_id}
                </TableCell>
                <TableCell className="tabular-nums">
                  {formatPriceCents(request.amount_cents)}
                </TableCell>
                <TableCell>{request.previous_order_status}</TableCell>
                <TableCell>
                  <Badge variant="outline">{request.status}</Badge>
                  {request.last_error ? (
                    <p className="text-xs text-destructive">
                      {request.last_error}
                    </p>
                  ) : null}
                </TableCell>
                <TableCell className="text-right">
                  <div className="flex flex-wrap justify-end gap-2">
                    {open ? (
                      <>
                        <Button
                          type="button"
                          size="sm"
                          aria-label={`Approve refund request ${request.id}`}
                          disabled={approve.isPending}
                          onClick={() => approve.mutate(request.id)}
                        >
                          {request.status === "approving" ? "Retry" : "Approve"}
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          aria-label={`Reject refund request ${request.id}`}
                          onClick={() => setRejecting(request.id)}
                        >
                          Reject
                        </Button>
                      </>
                    ) : (
                      <span className="text-sm text-muted-foreground">
                        Decided
                      </span>
                    )}
                  </div>
                </TableCell>
              </TableRow>
            )
          })}
        </TableBody>
      </Table>
      <RefundDecisionDialog
        open={rejecting !== null}
        isPending={reject.isPending}
        onOpenChange={(open) => {
          if (!open) setRejecting(null)
        }}
        onConfirm={(reason) => {
          if (rejecting) reject.mutate({ requestId: rejecting, reason })
        }}
      />
    </div>
  )
}

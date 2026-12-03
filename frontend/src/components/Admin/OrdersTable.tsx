import { useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"

import { AdminOrdersService, type OrderAdminPublic } from "@/client"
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

type Action = "ship" | "deliver" | "cancel"

const ACTION_LABEL: Record<Action, string> = {
  ship: "Ship",
  deliver: "Deliver",
  cancel: "Cancel",
}

/** Which actions the state machine allows from a status. */
function allowedActions(status: string): Action[] {
  if (status === "paid") return ["ship", "cancel"]
  if (status === "shipped") return ["deliver"]
  return []
}

function conflictMessage(error: unknown): string | null {
  const detail = (error as { response?: { data?: { detail?: unknown } } })
    ?.response?.data?.detail
  return typeof detail === "string" ? detail : null
}

interface OrdersTableProps {
  orders: OrderAdminPublic[]
}

export default function OrdersTable({ orders }: OrdersTableProps) {
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const [conflict, setConflict] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)

  const mutation = useMutation({
    mutationFn: async ({
      orderId,
      action,
    }: {
      orderId: string
      action: Action
    }) => {
      const options = { path: { order_id: orderId } }
      if (action === "ship") {
        return (await AdminOrdersService.ordersShip(options)).data
      }
      if (action === "deliver") {
        return (await AdminOrdersService.ordersDeliver(options)).data
      }
      return (await AdminOrdersService.ordersCancel(options)).data
    },
    onSuccess: (_data, variables) => {
      setConflict(null)
      showSuccessToast(
        `Order ${ACTION_LABEL[variables.action].toLowerCase()}ed`,
      )
      void queryClient.invalidateQueries({ queryKey: ["admin-orders"] })
    },
    onError: (error) => {
      const detail = conflictMessage(error)
      if (detail) {
        setConflict(detail)
        return
      }
      showErrorToast(
        error instanceof Error ? error.message : "The action failed",
      )
    },
    onSettled: () => setBusy(null),
  })

  if (orders.length === 0) {
    return (
      <p className="text-muted-foreground">No orders match this filter yet.</p>
    )
  }

  return (
    <div className="flex flex-col gap-3">
      {conflict ? (
        <Alert variant="destructive">
          <AlertTitle>The action was refused</AlertTitle>
          <AlertDescription>{conflict}</AlertDescription>
        </Alert>
      ) : null}
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Created</TableHead>
            <TableHead>Customer</TableHead>
            <TableHead>Items</TableHead>
            <TableHead>Total</TableHead>
            <TableHead>Status</TableHead>
            <TableHead className="text-right">Actions</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {orders.map((order) => {
            const actions = allowedActions(order.status)
            return (
              <TableRow key={order.id}>
                <TableCell className="whitespace-nowrap">
                  {new Date(order.created_at).toLocaleString()}
                </TableCell>
                <TableCell>{order.user_email}</TableCell>
                <TableCell className="tabular-nums">
                  {order.items.reduce((sum, item) => sum + item.quantity, 0)}
                </TableCell>
                <TableCell className="tabular-nums">
                  {formatPriceCents(order.total_cents)}
                </TableCell>
                <TableCell>
                  <Badge variant="outline">{order.status}</Badge>
                </TableCell>
                <TableCell className="text-right">
                  <div className="flex flex-wrap justify-end gap-2">
                    {actions.length === 0 ? (
                      <span className="text-sm text-muted-foreground">
                        No action available
                      </span>
                    ) : null}
                    {actions.map((action) => (
                      <Button
                        key={action}
                        type="button"
                        size="sm"
                        variant={action === "cancel" ? "outline" : "default"}
                        aria-label={`${ACTION_LABEL[action]} order ${order.id}`}
                        disabled={busy === order.id}
                        onClick={() => {
                          setBusy(order.id)
                          mutation.mutate({ orderId: order.id, action })
                        }}
                      >
                        {ACTION_LABEL[action]}
                      </Button>
                    ))}
                  </div>
                </TableCell>
              </TableRow>
            )
          })}
        </TableBody>
      </Table>
    </div>
  )
}

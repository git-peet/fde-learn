import { useQuery } from "@tanstack/react-query"
import { createFileRoute, redirect } from "@tanstack/react-router"
import { useState } from "react"

import { AdminOrdersService, UsersService } from "@/client"
import OrdersTable from "@/components/Admin/OrdersTable"
import { QueryState } from "@/components/Common/QueryState"
import { Button } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Skeleton } from "@/components/ui/skeleton"

const PAGE_SIZE = 50
const STATUSES = [
  "pending",
  "paid",
  "shipped",
  "delivered",
  "cancelled",
  "refund_requested",
  "refunded",
]

export const Route = createFileRoute("/_layout/admin/orders")({
  component: AdminOrders,
  beforeLoad: async () => {
    const { data: user } = await UsersService.readUserMe()
    if (!user.is_superuser) {
      throw redirect({ to: "/" })
    }
  },
  head: () => ({
    meta: [{ title: "Orders - Kade Koffie" }],
  }),
})

function AdminOrders() {
  const [status, setStatus] = useState("all")
  const [page, setPage] = useState(0)

  const ordersQuery = useQuery({
    queryKey: ["admin-orders", status, page],
    queryFn: async () =>
      (
        await AdminOrdersService.ordersListOrders({
          query: {
            status: status === "all" ? null : status,
            skip: page * PAGE_SIZE,
            limit: PAGE_SIZE,
          },
        })
      ).data,
  })

  const orders = ordersQuery.data

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold tracking-tight">Orders</h1>
        <p className="text-muted-foreground">
          Ship, deliver or cancel orders. Only the transitions the shop allows
          are offered, and the API refuses anything else with a 409.
        </p>
      </div>

      <div className="flex flex-col gap-2 sm:max-w-xs">
        <Label htmlFor="order-status">Status</Label>
        <Select
          value={status}
          onValueChange={(value) => {
            setStatus(value)
            setPage(0)
          }}
        >
          <SelectTrigger id="order-status" aria-label="Filter orders by status">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All statuses</SelectItem>
            {STATUSES.map((value) => (
              <SelectItem key={value} value={value}>
                {value}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      <QueryState
        isPending={ordersQuery.isPending}
        isError={ordersQuery.isError}
        error={ordersQuery.error}
        isEmpty={orders?.length === 0}
        emptyTitle="No orders yet"
        emptyHint="Orders appear here as soon as a customer checks out."
        onRetry={() => {
          void ordersQuery.refetch()
        }}
        skeleton={<Skeleton className="h-64 w-full" />}
      >
        {orders ? <OrdersTable orders={orders} /> : null}
      </QueryState>

      <div className="flex items-center gap-2">
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={page === 0}
          onClick={() => setPage((current) => Math.max(0, current - 1))}
        >
          Newer
        </Button>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={!orders || orders.length < PAGE_SIZE}
          onClick={() => setPage((current) => current + 1)}
        >
          Older
        </Button>
        <span className="text-sm text-muted-foreground" aria-live="polite">
          Page {page + 1}
        </span>
      </div>
    </div>
  )
}

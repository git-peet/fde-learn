import { useQuery } from "@tanstack/react-query"
import { createFileRoute, redirect } from "@tanstack/react-router"
import { useEffect } from "react"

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

interface OrdersSearch {
  page: number
  status?: string
}

function positiveInteger(value: unknown): number | undefined {
  const parsed = typeof value === "string" ? Number(value) : value
  if (typeof parsed !== "number" || !Number.isFinite(parsed)) return undefined
  const rounded = Math.floor(parsed)
  return rounded > 0 ? rounded : undefined
}

export const Route = createFileRoute("/_layout/admin/orders")({
  validateSearch: (search: Record<string, unknown>): OrdersSearch => ({
    page: positiveInteger(search.page) ?? 1,
    status:
      typeof search.status === "string" && STATUSES.includes(search.status)
        ? search.status
        : undefined,
  }),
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
  const search = Route.useSearch()
  const navigate = Route.useNavigate()
  const status = search.status ?? "all"
  const skip = (search.page - 1) * PAGE_SIZE

  const ordersQuery = useQuery({
    queryKey: ["admin-orders", status, search.page],
    queryFn: async () =>
      (
        await AdminOrdersService.ordersListOrders({
          query: {
            status: status === "all" ? null : status,
            skip,
            limit: PAGE_SIZE,
          },
        })
      ).data,
  })

  const orders = ordersQuery.data

  // The API exposes no total, so step back when a page runs past the end.
  useEffect(() => {
    if (!ordersQuery.isPending && orders?.length === 0 && search.page > 1) {
      void navigate({
        search: (previous) => ({ ...previous, page: previous.page - 1 }),
        replace: true,
      })
    }
  }, [navigate, orders, ordersQuery.isPending, search.page])

  const goToPage = (page: number) => {
    void navigate({
      search: (previous) => ({ ...previous, page: Math.max(1, page) }),
    })
  }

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
            // A different result set always starts at the first page.
            void navigate({
              search: (previous) => ({
                ...previous,
                status: value === "all" ? undefined : value,
                page: 1,
              }),
            })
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
          disabled={search.page <= 1}
          onClick={() => goToPage(search.page - 1)}
        >
          Newer
        </Button>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={!orders || orders.length < PAGE_SIZE}
          onClick={() => goToPage(search.page + 1)}
        >
          Older
        </Button>
        <span className="text-sm text-muted-foreground" aria-live="polite">
          Page {search.page}
        </span>
      </div>
    </div>
  )
}

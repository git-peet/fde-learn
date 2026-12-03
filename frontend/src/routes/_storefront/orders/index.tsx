import { useQuery } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import { useEffect } from "react"

import { OrdersService } from "@/client"
import { QueryState } from "@/components/Common/QueryState"
import OrderStatusBadge from "@/components/Storefront/OrderStatusBadge"
import { formatPriceCents } from "@/components/Storefront/ProductCard"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"

const PAGE_SIZE = 10

interface OrdersSearch {
  page: number
}

function positiveInteger(value: unknown): number | undefined {
  const parsed = typeof value === "string" ? Number(value) : value
  if (typeof parsed !== "number" || !Number.isFinite(parsed)) return undefined
  const rounded = Math.floor(parsed)
  return rounded > 0 ? rounded : undefined
}

export const Route = createFileRoute("/_storefront/orders/")({
  validateSearch: (search: Record<string, unknown>): OrdersSearch => ({
    page: positiveInteger(search.page) ?? 1,
  }),
  component: OrderList,
  head: () => ({ meta: [{ title: "Orders - Kade Koffie" }] }),
})

function OrderList() {
  const search = Route.useSearch()
  const navigate = Route.useNavigate()

  const ordersQuery = useQuery({
    queryKey: ["orders", search.page],
    queryFn: async () =>
      (
        await OrdersService.readOrders({
          query: { skip: (search.page - 1) * PAGE_SIZE, limit: PAGE_SIZE },
        })
      ).data,
  })

  const orders = ordersQuery.data

  // The API returns no total, so an empty page steps back one page.
  useEffect(() => {
    if (!ordersQuery.isPending && orders?.length === 0 && search.page > 1) {
      void navigate({
        search: (previous) => ({ ...previous, page: previous.page - 1 }),
        replace: true,
      })
    }
  }, [navigate, orders, ordersQuery.isPending, search.page])

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold tracking-tight">Your orders</h1>
        <p className="text-muted-foreground">
          Every order you placed, with its status and total.
        </p>
      </div>

      <QueryState
        isPending={ordersQuery.isPending}
        isError={ordersQuery.isError}
        error={ordersQuery.error}
        isEmpty={orders?.length === 0}
        emptyTitle="No orders yet"
        emptyHint="Orders appear here after you check out."
        onRetry={() => {
          void ordersQuery.refetch()
        }}
        skeleton={<Skeleton className="h-64 w-full" />}
      >
        {orders ? (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Placed</TableHead>
                <TableHead>Order</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Total</TableHead>
                <TableHead className="text-right">
                  <span className="sr-only">Open</span>
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {orders.map((order) => (
                <TableRow key={order.id}>
                  <TableCell className="whitespace-nowrap">
                    {new Date(order.created_at).toLocaleDateString()}
                  </TableCell>
                  <TableCell className="font-mono text-xs">
                    {order.id.slice(0, 8)}
                  </TableCell>
                  <TableCell>
                    <div className="flex flex-wrap items-center gap-2">
                      <OrderStatusBadge status={order.status} />
                      {order.demo ? (
                        <Badge
                          variant="outline"
                          title="Created by the demo seed"
                        >
                          Demo data
                        </Badge>
                      ) : null}
                    </div>
                  </TableCell>
                  <TableCell className="tabular-nums">
                    {formatPriceCents(order.total_cents)}
                  </TableCell>
                  <TableCell className="text-right">
                    <Button asChild variant="outline" size="sm">
                      <Link to="/orders/$id" params={{ id: order.id }}>
                        View
                      </Link>
                    </Button>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        ) : null}
      </QueryState>

      <div className="flex items-center gap-2">
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={search.page <= 1}
          onClick={() =>
            void navigate({
              search: (previous) => ({ ...previous, page: previous.page - 1 }),
            })
          }
        >
          Newer
        </Button>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={!orders || orders.length < PAGE_SIZE}
          onClick={() =>
            void navigate({
              search: (previous) => ({ ...previous, page: previous.page + 1 }),
            })
          }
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

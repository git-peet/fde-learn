import { useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"

import { OrdersService } from "@/client"
import { QueryState } from "@/components/Common/QueryState"
import CancelOrderButton from "@/components/Storefront/CancelOrderButton"
import OrderStatusBadge from "@/components/Storefront/OrderStatusBadge"
import OrderTimeline from "@/components/Storefront/OrderTimeline"
import { formatPriceCents } from "@/components/Storefront/ProductCard"
import RefundPanel from "@/components/Storefront/RefundPanel"
import { Badge } from "@/components/ui/badge"
import { Skeleton } from "@/components/ui/skeleton"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"

export const Route = createFileRoute("/_storefront/orders/$id/")({
  component: OrderDetail,
  head: () => ({ meta: [{ title: "Order - Kade Koffie" }] }),
})

function OrderDetail() {
  const { id } = Route.useParams()
  const orderQuery = useQuery({
    queryKey: ["order", id],
    queryFn: async () =>
      (await OrdersService.readOrder({ path: { order_id: id } })).data,
    retry: false,
  })

  const order = orderQuery.data
  const refundEntries =
    order?.timeline?.filter(
      (entry) => entry.event_type === "refund_requested",
    ) ?? []
  const requestedAt = refundEntries[refundEntries.length - 1]?.created_at

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold tracking-tight">Order details</h1>
        <p className="text-muted-foreground font-mono text-sm">{id}</p>
      </div>

      <QueryState
        isPending={orderQuery.isPending}
        isError={orderQuery.isError}
        error={orderQuery.error}
        onRetry={() => {
          void orderQuery.refetch()
        }}
        skeleton={<Skeleton className="h-64 w-full" />}
      >
        {order ? (
          <div className="flex flex-col gap-6">
            <div className="flex flex-wrap items-center gap-3">
              {order.status === "refund_requested" ? null : (
                <OrderStatusBadge status={order.status} />
              )}
              <span className="text-sm text-muted-foreground">
                Placed {new Date(order.created_at).toLocaleString()}
              </span>
              {order.status === "pending" ? (
                <CancelOrderButton orderId={order.id} />
              ) : null}
            </div>

            <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
              <div className="flex flex-col gap-6">
                <div className="rounded-lg border">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Item</TableHead>
                        <TableHead className="text-right">Qty</TableHead>
                        <TableHead className="text-right">Line</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {order.items.map((item) => (
                        <TableRow key={item.product_id}>
                          <TableCell>{item.name}</TableCell>
                          <TableCell className="text-right tabular-nums">
                            {item.quantity}
                          </TableCell>
                          <TableCell className="text-right tabular-nums">
                            {formatPriceCents(item.line_total_cents)}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>

                {order.status === "refund_requested" ? (
                  <section
                    aria-label="Refund notice"
                    className="flex flex-col gap-2 rounded-lg border p-4"
                  >
                    <Badge variant="secondary" className="self-start">
                      Refund under review
                    </Badge>
                    <p className="text-sm text-muted-foreground">
                      {requestedAt
                        ? `Requested ${new Date(requestedAt).toLocaleString()}. `
                        : ""}
                      The shop is reviewing it; you can withdraw it while it is
                      still under review.
                    </p>
                  </section>
                ) : null}

                <section
                  aria-label="Order timeline"
                  className="flex flex-col gap-3"
                >
                  <h2 className="text-lg font-semibold">History</h2>
                  <OrderTimeline entries={order.timeline} />
                </section>

                <RefundPanel order={order} />
              </div>

              <div className="flex flex-col gap-4">
                <section aria-label="Totals" className="rounded-lg border p-4">
                  <h2 className="text-lg font-semibold">Totals</h2>
                  <dl className="mt-2 flex flex-col gap-1 text-sm">
                    <div className="flex justify-between">
                      <dt className="text-muted-foreground">Subtotal</dt>
                      <dd className="tabular-nums">
                        {formatPriceCents(order.subtotal_cents)}
                      </dd>
                    </div>
                    {order.discount_cents > 0 ? (
                      <div className="flex justify-between">
                        <dt className="text-muted-foreground">
                          Discount
                          {order.coupon_code ? ` (${order.coupon_code})` : ""}
                        </dt>
                        <dd className="tabular-nums">
                          -{formatPriceCents(order.discount_cents)}
                        </dd>
                      </div>
                    ) : null}
                    <div className="flex justify-between">
                      <dt className="text-muted-foreground">Shipping</dt>
                      <dd className="tabular-nums">
                        {formatPriceCents(order.shipping_cents)}
                      </dd>
                    </div>
                    <div className="flex justify-between border-t pt-1 font-medium">
                      <dt>Total</dt>
                      <dd className="tabular-nums">
                        {formatPriceCents(order.total_cents)}
                      </dd>
                    </div>
                  </dl>
                </section>

                <section
                  aria-label="Shipping address"
                  className="rounded-lg border p-4 text-sm"
                >
                  <h2 className="text-lg font-semibold">Shipping address</h2>
                  <address className="mt-2 not-italic text-muted-foreground">
                    {order.shipping_address.full_name}
                    <br />
                    {order.shipping_address.line1}
                    <br />
                    {order.shipping_address.line2 ? (
                      <>
                        {order.shipping_address.line2}
                        <br />
                      </>
                    ) : null}
                    {order.shipping_address.postal_code}{" "}
                    {order.shipping_address.city}
                    <br />
                    {order.shipping_address.country}
                  </address>
                </section>
              </div>
            </div>
          </div>
        ) : null}
      </QueryState>
    </div>
  )
}

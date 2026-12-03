import { useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"

import { OrdersService, ReviewsService } from "@/client"
import { QueryState } from "@/components/Common/QueryState"
import CancelOrderButton from "@/components/Storefront/CancelOrderButton"
import OrderStatusBadge from "@/components/Storefront/OrderStatusBadge"
import OrderTimeline from "@/components/Storefront/OrderTimeline"
import { formatPriceCents } from "@/components/Storefront/ProductCard"
import RefundPanel from "@/components/Storefront/RefundPanel"
import ReviewForm from "@/components/Storefront/ReviewForm"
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

const STATE_MESSAGES: Record<string, string> = {
  pending:
    "Waiting for the payment to complete. Unpaid orders are cancelled automatically.",
  paid: "Paid in full. The shop is preparing your order for shipping.",
  shipped: "Your order has left the shop and is on its way.",
  delivered: "The shop marked this order as delivered.",
  cancelled: "This order was cancelled. Nothing further will be charged.",
  refunded: "The order was refunded. The money is on its way back to you.",
}

function OrderDetail() {
  const { id } = Route.useParams()
  const orderQuery = useQuery({
    queryKey: ["order", id],
    queryFn: async () =>
      (await OrdersService.readOrder({ path: { order_id: id } })).data,
    retry: false,
  })

  const order = orderQuery.data
  // The refund request rows are the record; the outbox timeline is only the
  // history view, so refund state is read from one source here.
  const refundsQuery = useQuery({
    queryKey: ["refund-requests", id],
    queryFn: async () =>
      (
        await OrdersService.readRefundRequests({
          path: { order_id: id },
        })
      ).data,
    enabled: orderQuery.isSuccess,
  })
  const myReviewsQuery = useQuery({
    queryKey: ["reviews", "mine"],
    queryFn: async () => (await ReviewsService.readMyReviews()).data,
    enabled: orderQuery.isSuccess && order?.status === "delivered",
  })
  const requests = refundsQuery.data ?? []
  const latestRequest = requests[0]
  const requestedAt =
    latestRequest?.status === "requested" ? latestRequest.created_at : undefined

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-semibold tracking-tight">Order details</h1>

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

                {order.status === "delivered" ? (
                  <section
                    aria-label="Your reviews"
                    className="flex flex-col gap-4 rounded-lg border p-4"
                  >
                    <h2 className="text-lg font-semibold">Your reviews</h2>
                    {order.items.map((item) => (
                      <div key={item.id} className="flex flex-col gap-2">
                        <p className="text-sm font-medium">{item.name}</p>
                        <ReviewForm
                          orderItemId={item.id}
                          productId={item.product_id}
                          existing={myReviewsQuery.data?.find(
                            (review) => review.order_item_id === item.id,
                          )}
                        />
                      </div>
                    ))}
                  </section>
                ) : null}

                <section
                  aria-label="Order details meta"
                  className="flex flex-col gap-3 rounded-lg border p-4"
                >
                  <dl className="flex flex-col gap-2 text-sm">
                    <div className="flex flex-wrap items-baseline justify-between gap-2">
                      <dt className="text-muted-foreground">Order</dt>
                      <dd className="font-mono text-xs">{order.id}</dd>
                    </div>
                    <div className="flex flex-wrap items-baseline justify-between gap-2">
                      <dt className="text-muted-foreground">Placed</dt>
                      <dd>{new Date(order.created_at).toLocaleString()}</dd>
                    </div>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <dt className="text-muted-foreground">Status</dt>
                      <dd className="flex items-center gap-2">
                        <OrderStatusBadge status={order.status} />
                        {order.demo ? (
                          <Badge
                            variant="outline"
                            title="Created by the demo seed"
                          >
                            Demo data
                          </Badge>
                        ) : null}
                      </dd>
                    </div>
                  </dl>

                  {order.status === "refund_requested" ? (
                    <section
                      aria-label="Refund notice"
                      className="flex flex-col gap-2 border-t pt-3"
                    >
                      <p className="text-sm text-muted-foreground">
                        {requestedAt
                          ? `Requested ${new Date(requestedAt).toLocaleString()}. `
                          : ""}
                        The shop is reviewing it; you can withdraw it while it
                        is still under review.
                      </p>
                    </section>
                  ) : (
                    <p className="border-t pt-3 text-sm text-muted-foreground">
                      {STATE_MESSAGES[order.status] ?? ""}
                    </p>
                  )}

                  {order.status === "pending" ? (
                    <div className="border-t pt-3">
                      <CancelOrderButton orderId={order.id} />
                    </div>
                  ) : null}
                </section>

                <section
                  aria-label="Order timeline"
                  className="flex flex-col gap-3"
                >
                  <h2 className="text-lg font-semibold">History</h2>
                  <OrderTimeline entries={order.timeline} />
                </section>

                <RefundPanel
                  order={order}
                  requests={requests}
                  isLoading={refundsQuery.isPending}
                />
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

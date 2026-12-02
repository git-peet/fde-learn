import { useQuery } from "@tanstack/react-query"
import { createFileRoute, Link, redirect } from "@tanstack/react-router"

import { OrdersService } from "@/client"
import { QueryState } from "@/components/Common/QueryState"
import { formatPriceCents } from "@/components/Storefront/ProductCard"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { isLoggedIn } from "@/hooks/useAuth"

const STATUS_LABELS: Record<string, string> = {
  pending: "Payment pending",
  paid: "Paid",
  cancelled: "Cancelled",
  shipped: "Shipped",
  delivered: "Delivered",
  refund_requested: "Refund requested",
  refunded: "Refunded",
}

export const Route = createFileRoute("/_storefront/orders/$id/confirmation")({
  component: OrderConfirmation,
  beforeLoad: () => {
    if (!isLoggedIn()) {
      throw redirect({ to: "/login" })
    }
  },
  head: () => ({ meta: [{ title: "Order - Kade Koffie" }] }),
})

function OrderConfirmation() {
  const { id } = Route.useParams()

  const orderQuery = useQuery({
    queryKey: ["order", id],
    queryFn: async () =>
      (await OrdersService.readOrder({ path: { order_id: id } })).data,
    retry: false,
  })

  const order = orderQuery.data

  return (
    <div className="flex flex-col gap-6">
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
            <div className="flex flex-col gap-2">
              <p className="text-sm uppercase tracking-wide text-muted-foreground">
                Order placed
              </p>
              <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
                Thank you for your order
              </h1>
              <div className="flex flex-wrap items-center gap-3 text-sm text-muted-foreground">
                <span className="font-mono">{order.id}</span>
                <Badge
                  variant={
                    order.status === "cancelled"
                      ? "destructive"
                      : order.status === "pending"
                        ? "secondary"
                        : "outline"
                  }
                >
                  {STATUS_LABELS[order.status] ?? order.status}
                </Badge>
              </div>
              <p className="text-sm text-muted-foreground">
                The mock payment provider confirms payments asynchronously, so
                the status usually stays “payment pending” here. A successful
                confirmation also empties the cart.
              </p>
            </div>

            <div className="grid gap-8 lg:grid-cols-[2fr_1fr]">
              <section className="flex flex-col gap-3">
                <h2 className="font-semibold">Items</h2>
                <ul className="flex flex-col gap-2 text-sm">
                  {order.items.map((item) => (
                    <li
                      key={item.product_id}
                      className="flex justify-between gap-3 border-b pb-2"
                    >
                      <span>
                        {item.quantity} × {item.name}
                        <span className="block text-xs text-muted-foreground">
                          {formatPriceCents(item.unit_price_cents)} each
                        </span>
                      </span>
                      <span className="tabular-nums">
                        {formatPriceCents(item.line_total_cents)}
                      </span>
                    </li>
                  ))}
                </ul>
                <dl className="flex flex-col gap-1 text-sm">
                  <div className="flex justify-between">
                    <dt className="text-muted-foreground">Subtotal</dt>
                    <dd className="tabular-nums">
                      {formatPriceCents(order.subtotal_cents)}
                    </dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-muted-foreground">
                      Discount
                      {order.coupon_code ? ` (${order.coupon_code})` : ""}
                    </dt>
                    <dd className="tabular-nums">
                      −{formatPriceCents(order.discount_cents)}
                    </dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-muted-foreground">Shipping</dt>
                    <dd className="tabular-nums">
                      {order.shipping_cents === 0
                        ? "Free"
                        : formatPriceCents(order.shipping_cents)}
                    </dd>
                  </div>
                  <div className="flex justify-between border-t pt-2 text-base font-semibold">
                    <dt>Total</dt>
                    <dd className="tabular-nums">
                      {formatPriceCents(order.total_cents)}
                    </dd>
                  </div>
                </dl>
              </section>

              <aside className="flex flex-col gap-2 rounded-lg border p-4 text-sm">
                <h2 className="font-semibold">Shipping to</h2>
                <address className="not-italic text-muted-foreground">
                  {order.shipping_address.full_name}
                  <br />
                  {order.shipping_address.line1}
                  {order.shipping_address.line2 ? (
                    <>
                      <br />
                      {order.shipping_address.line2}
                    </>
                  ) : null}
                  <br />
                  {order.shipping_address.postal_code}{" "}
                  {order.shipping_address.city}
                  <br />
                  {order.shipping_address.country}
                </address>
                <Button asChild variant="outline" className="mt-4">
                  <Link to="/products" search={{ sort: "newest", page: 1 }}>
                    Continue shopping
                  </Link>
                </Button>
              </aside>
            </div>
          </div>
        ) : null}
      </QueryState>
    </div>
  )
}

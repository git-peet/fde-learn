import type { CartPublic } from "@/client"
import { formatPriceCents } from "@/components/Storefront/ProductCard"

interface CartTotalsProps {
  cart: CartPublic
}

export default function CartTotals({ cart }: CartTotalsProps) {
  return (
    <dl className="flex flex-col gap-2 text-sm" aria-label="Cart totals">
      <div className="flex items-center justify-between">
        <dt className="text-muted-foreground">Subtotal</dt>
        <dd className="tabular-nums">
          {formatPriceCents(cart.subtotal_cents)}
        </dd>
      </div>
      {cart.discount_cents > 0 ? (
        <div className="flex items-center justify-between">
          <dt className="text-muted-foreground">
            Discount{cart.coupon ? ` (${cart.coupon.code})` : ""}
          </dt>
          <dd className="tabular-nums">
            −{formatPriceCents(cart.discount_cents)}
          </dd>
        </div>
      ) : null}
      <div className="flex items-center justify-between border-t pt-2 text-base font-semibold">
        <dt>Total</dt>
        <dd className="tabular-nums">{formatPriceCents(cart.total_cents)}</dd>
      </div>
      <p className="text-xs text-muted-foreground">
        Shipping is calculated at checkout: €4.95, free when the discounted
        subtotal is €50.00 or more.
      </p>
    </dl>
  )
}

import { useQuery } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"

import { CartService } from "@/client"
import { QueryState } from "@/components/Common/QueryState"
import CartLine from "@/components/Storefront/CartLine"
import CartTotals from "@/components/Storefront/CartTotals"
import CouponForm from "@/components/Storefront/CouponForm"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { isLoggedIn } from "@/hooks/useAuth"

export const Route = createFileRoute("/_storefront/cart")({
  component: CartPage,
  head: () => ({ meta: [{ title: "Cart - Kade Koffie" }] }),
})

function CartContent() {
  const cartQuery = useQuery({
    queryKey: ["cart"],
    queryFn: async () => (await CartService.readCart()).data,
  })

  const cart = cartQuery.data
  const isEmpty = cart !== undefined && cart.items.length === 0

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
        Your cart
      </h1>

      <QueryState
        isPending={cartQuery.isPending}
        isError={cartQuery.isError}
        error={cartQuery.error}
        isEmpty={isEmpty}
        emptyTitle="Your cart is empty"
        emptyHint="Add a product from the catalogue to get started."
        onRetry={() => {
          void cartQuery.refetch()
        }}
        skeleton={<Skeleton className="h-48 w-full" />}
      >
        {cart ? (
          <div className="grid gap-8 lg:grid-cols-[2fr_1fr]">
            <div className="flex flex-col">
              {cart.items.map((item) => (
                <CartLine key={item.id} item={item} />
              ))}
            </div>

            <aside className="flex flex-col gap-6 rounded-lg border p-4">
              <CouponForm cart={cart} />
              <CartTotals cart={cart} />
              <Button asChild>
                <Link to="/checkout">Proceed to checkout</Link>
              </Button>
              <Button asChild variant="ghost">
                <Link to="/products" search={{ sort: "newest", page: 1 }}>
                  Continue shopping
                </Link>
              </Button>
            </aside>
          </div>
        ) : null}
      </QueryState>
    </div>
  )
}

function CartPage() {
  if (!isLoggedIn()) {
    return (
      <div className="flex flex-col items-start gap-3 rounded-lg border border-dashed p-8">
        <h1 className="text-2xl font-semibold">Log in to see your cart</h1>
        <p className="text-muted-foreground">
          Carts are stored with your account, so there is nothing to show while
          you are logged out.
        </p>
        <Button asChild>
          <Link to="/login">Log in</Link>
        </Button>
      </div>
    )
  }

  return <CartContent />
}

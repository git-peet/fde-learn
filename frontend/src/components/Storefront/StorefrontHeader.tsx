import { useQuery } from "@tanstack/react-query"
import { Link } from "@tanstack/react-router"
import { ShoppingCart } from "lucide-react"

import { CartService } from "@/client"
import { Logo } from "@/components/Common/Logo"
import { isLoggedIn } from "@/hooks/useAuth"

export default function StorefrontHeader() {
  const loggedIn = isLoggedIn()

  const cartQuery = useQuery({
    queryKey: ["cart"],
    queryFn: async () => (await CartService.readCart()).data,
    enabled: loggedIn,
  })
  const cartCount = cartQuery.data?.item_count ?? 0

  return (
    <header className="border-b">
      <div className="mx-auto flex w-full max-w-6xl flex-wrap items-center justify-between gap-4 px-4 py-4 sm:px-6">
        <div className="flex items-center gap-6">
          <Logo />
          <nav aria-label="Storefront" className="flex items-center gap-4">
            <Link
              to="/"
              activeOptions={{ exact: true }}
              className="text-sm font-medium text-muted-foreground hover:text-foreground [&.active]:text-foreground"
            >
              Home
            </Link>
            <Link
              to="/products"
              search={{ sort: "newest", page: 1 }}
              className="text-sm font-medium text-muted-foreground hover:text-foreground [&.active]:text-foreground"
            >
              Products
            </Link>
          </nav>
        </div>
        <div className="flex items-center gap-4">
          {loggedIn ? (
            <Link
              to="/orders"
              search={{ page: 1 }}
              className="text-sm font-medium text-muted-foreground hover:text-foreground"
            >
              Orders
            </Link>
          ) : null}
          {loggedIn ? (
            <Link
              to="/cart"
              className="flex items-center gap-1 text-sm font-medium text-muted-foreground hover:text-foreground"
              aria-label={`Cart, ${cartCount} item${cartCount === 1 ? "" : "s"}`}
            >
              <ShoppingCart className="h-4 w-4" aria-hidden="true" />
              Cart
              {cartCount > 0 ? (
                <span className="rounded-full bg-primary px-1.5 text-xs text-primary-foreground">
                  {cartCount}
                </span>
              ) : null}
            </Link>
          ) : null}
          {loggedIn ? (
            <Link
              to="/dashboard"
              className="text-sm font-medium text-muted-foreground hover:text-foreground"
            >
              Dashboard
            </Link>
          ) : (
            <Link
              to="/login"
              className="text-sm font-medium text-muted-foreground hover:text-foreground"
            >
              Log in
            </Link>
          )}
        </div>
      </div>
    </header>
  )
}

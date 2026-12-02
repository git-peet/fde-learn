import { Link } from "@tanstack/react-router"

import { Logo } from "@/components/Common/Logo"
import { isLoggedIn } from "@/hooks/useAuth"

export default function StorefrontHeader() {
  const loggedIn = isLoggedIn()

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

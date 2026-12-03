import { createFileRoute, Outlet, redirect } from "@tanstack/react-router"

import { isLoggedIn } from "@/hooks/useAuth"

export const Route = createFileRoute("/_storefront/orders")({
  component: OrdersLayout,
  beforeLoad: () => {
    if (!isLoggedIn()) {
      throw redirect({ to: "/login" })
    }
  },
  head: () => ({ meta: [{ title: "Orders - Kade Koffie" }] }),
})

function OrdersLayout() {
  return <Outlet />
}

import { createFileRoute, Outlet } from "@tanstack/react-router"

export const Route = createFileRoute("/_storefront/orders")({
  component: OrdersLayout,
})

function OrdersLayout() {
  return <Outlet />
}

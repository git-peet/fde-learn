import { createFileRoute, Outlet } from "@tanstack/react-router"

export const Route = createFileRoute("/_storefront/products")({
  component: ProductsLayout,
})

function ProductsLayout() {
  return <Outlet />
}

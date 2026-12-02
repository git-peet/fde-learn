import { createFileRoute, Outlet } from "@tanstack/react-router"

import { Footer } from "@/components/Common/Footer"
import StorefrontHeader from "@/components/Storefront/StorefrontHeader"

export const Route = createFileRoute("/_storefront")({
  component: StorefrontLayout,
})

function StorefrontLayout() {
  return (
    <div className="flex min-h-svh flex-col bg-background">
      <StorefrontHeader />
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-8 sm:px-6">
        <Outlet />
      </main>
      <Footer />
    </div>
  )
}

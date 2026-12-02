import { useQuery } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"

import { CatalogService } from "@/client"
import { QueryState } from "@/components/Common/QueryState"
import ProductResults from "@/components/Storefront/ProductResults"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"

export const Route = createFileRoute("/_storefront/")({
  component: StorefrontHome,
  head: () => ({
    meta: [{ title: "Kade Koffie - Coffee and brewing equipment" }],
  }),
})

function StorefrontHome() {
  const categoriesQuery = useQuery({
    queryKey: ["categories"],
    queryFn: async () => (await CatalogService.readCategories()).data,
  })

  return (
    <div className="flex flex-col gap-12">
      <section className="flex flex-col items-start gap-4 rounded-xl border bg-muted/40 p-6 sm:p-10">
        <p className="text-sm font-medium uppercase tracking-wide text-muted-foreground">
          Amsterdam roastery
        </p>
        <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">
          Coffee and brewing equipment for home baristas
        </h1>
        <p className="max-w-2xl text-muted-foreground">
          Freshly roasted beans, brewers, grinders and filters. Everything here
          is a small, hand-picked range — no marketplace, no third-party
          sellers.
        </p>
        <Button asChild>
          <Link to="/products" search={{ sort: "newest", page: 1 }}>
            Browse the catalogue
          </Link>
        </Button>
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="text-xl font-semibold">Shop by category</h2>
        <QueryState
          isPending={categoriesQuery.isPending}
          isError={categoriesQuery.isError}
          error={categoriesQuery.error}
          isEmpty={categoriesQuery.data?.data.length === 0}
          emptyTitle="No categories yet"
          emptyHint="Run the seed script to load the catalogue."
          onRetry={() => {
            void categoriesQuery.refetch()
          }}
          skeleton={
            <div className="flex flex-wrap gap-2">
              {[0, 1, 2, 3, 4, 5].map((index) => (
                <Skeleton key={index} className="h-9 w-28" />
              ))}
            </div>
          }
        >
          <ul className="flex flex-wrap gap-2">
            {categoriesQuery.data?.data.map((category) => (
              <li key={category.id}>
                <Button asChild variant="outline" size="sm">
                  <Link
                    to="/products"
                    search={{
                      category: category.slug,
                      sort: "newest",
                      page: 1,
                    }}
                  >
                    {category.name}
                  </Link>
                </Button>
              </li>
            ))}
          </ul>
        </QueryState>
      </section>

      <section className="flex flex-col gap-4">
        <div className="flex items-baseline justify-between gap-4">
          <h2 className="text-xl font-semibold">New in the shop</h2>
          <Link
            to="/products"
            search={{ sort: "newest", page: 1 }}
            className="text-sm font-medium text-muted-foreground hover:text-foreground"
          >
            See all products
          </Link>
        </div>
        <ProductResults query={{ sort: "newest", limit: 3 }} />
      </section>
    </div>
  )
}

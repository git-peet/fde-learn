import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import { ArrowLeft, Minus, Plus } from "lucide-react"
import { useState } from "react"

import { CartService, CatalogService } from "@/client"
import { QueryState } from "@/components/Common/QueryState"
import {
  formatPriceCents,
  stockLabel,
} from "@/components/Storefront/ProductCard"
import RatingSummary from "@/components/Storefront/RatingSummary"
import ReviewList from "@/components/Storefront/ReviewList"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { LoadingButton } from "@/components/ui/loading-button"
import { Skeleton } from "@/components/ui/skeleton"
import { isLoggedIn } from "@/hooks/useAuth"
import useCustomToast from "@/hooks/useCustomToast"
import { handleError } from "@/utils"

export const Route = createFileRoute("/_storefront/products/$slug")({
  component: ProductDetail,
  head: () => ({
    meta: [{ title: "Product - Kade Koffie" }],
  }),
})

function isNotFound(error: unknown): boolean {
  return (
    typeof error === "object" &&
    error !== null &&
    "response" in error &&
    (error as { response?: { status?: number } }).response?.status === 404
  )
}

function ProductDetail() {
  const { slug } = Route.useParams()
  const loggedIn = isLoggedIn()
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const [quantity, setQuantity] = useState(1)

  // Only signed-in visitors have a server-side cart, so anonymous visitors
  // never issue this request.
  const cartQuery = useQuery({
    queryKey: ["cart"],
    queryFn: async () => (await CartService.readCart()).data,
    enabled: loggedIn,
  })

  const addToCart = useMutation({
    mutationFn: (payload: { productId: string; quantity: number }) =>
      CartService.addCartItem({
        body: { product_id: payload.productId, quantity: payload.quantity },
      }),
    onSuccess: () => {
      showSuccessToast("Added to cart")
      setQuantity(1)
      queryClient.invalidateQueries({ queryKey: ["cart"] })
    },
    onError: handleError.bind(showErrorToast),
  })

  const productQuery = useQuery({
    queryKey: ["product", slug],
    queryFn: async () =>
      (await CatalogService.readProduct({ path: { slug } })).data,
    retry: false,
  })

  const reviewsQuery = useQuery({
    queryKey: ["product-reviews", slug],
    queryFn: async () =>
      (
        await CatalogService.readProductReviews({
          path: { slug },
          query: { skip: 0, limit: 20 },
        })
      ).data,
    retry: false,
  })

  const categoriesQuery = useQuery({
    queryKey: ["categories"],
    queryFn: async () => (await CatalogService.readCategories()).data,
  })

  const product = productQuery.data
  const categoryName = product
    ? categoriesQuery.data?.data.find(
        (category) => category.id === product.category_id,
      )?.name
    : undefined
  const stock = product ? stockLabel(product.stock_qty) : undefined
  const cartQuantity =
    (product
      ? cartQuery.data?.items.find((item) => item.product_id === product.id)
          ?.quantity
      : undefined) ?? 0
  const remaining = product ? Math.max(0, product.stock_qty - cartQuantity) : 0
  // Never offer more than the shop can still supply from this page.
  const maxToAdd = Math.max(1, remaining)
  const chosenQuantity = Math.min(quantity, maxToAdd)
  const cartHasAllStock =
    product !== undefined && product.stock_qty > 0 && remaining === 0

  return (
    <div className="flex flex-col gap-6">
      <Button asChild variant="ghost" size="sm" className="self-start">
        <Link to="/products" search={{ sort: "newest", page: 1 }}>
          <ArrowLeft className="mr-1 h-4 w-4" aria-hidden="true" />
          Back to products
        </Link>
      </Button>

      {isNotFound(productQuery.error) ? (
        <div className="flex flex-col items-start gap-3 rounded-lg border border-dashed p-8">
          <h1 className="text-2xl font-semibold">Product not found</h1>
          <p className="text-muted-foreground">
            This product may have been removed, or it is no longer for sale.
          </p>
          <Button asChild variant="outline">
            <Link to="/products" search={{ sort: "newest", page: 1 }}>
              Browse the catalogue
            </Link>
          </Button>
        </div>
      ) : (
        <QueryState
          isPending={productQuery.isPending}
          isError={productQuery.isError}
          error={productQuery.error}
          onRetry={() => {
            void productQuery.refetch()
          }}
          skeleton={
            <div className="grid gap-8 md:grid-cols-2">
              <Skeleton className="h-72 w-full" />
              <div className="flex flex-col gap-3">
                <Skeleton className="h-8 w-2/3" />
                <Skeleton className="h-4 w-1/3" />
                <Skeleton className="h-24 w-full" />
              </div>
            </div>
          }
        >
          {product ? (
            <div className="grid gap-8 md:grid-cols-2">
              <div
                aria-hidden="true"
                className="flex h-72 items-center justify-center rounded-xl bg-linear-to-br from-amber-100 via-amber-200 to-amber-300 dark:from-amber-950 dark:via-amber-900 dark:to-amber-800"
              >
                <span className="text-5xl font-semibold tracking-wide text-amber-900/70 dark:text-amber-100/80">
                  {product.name.slice(0, 2).toUpperCase()}
                </span>
              </div>

              <div className="flex flex-col gap-4">
                <div className="flex flex-col gap-2">
                  {categoryName ? (
                    <p className="text-sm uppercase tracking-wide text-muted-foreground">
                      {categoryName}
                    </p>
                  ) : null}
                  <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
                    {product.name}
                  </h1>
                  <p className="text-2xl font-semibold">
                    {formatPriceCents(product.price_cents)}
                  </p>
                  {product.rating_average !== undefined ? (
                    <RatingSummary
                      average={product.rating_average}
                      count={product.review_count ?? 0}
                    />
                  ) : null}
                  {stock ? (
                    <Badge variant={stock.variant}>{stock.label}</Badge>
                  ) : null}
                </div>

                {loggedIn ? (
                  <div className="flex flex-col gap-2">
                    <div className="flex items-center gap-2">
                      <div className="flex items-center gap-1">
                        <Button
                          type="button"
                          variant="outline"
                          size="icon"
                          aria-label="Decrease quantity"
                          disabled={
                            addToCart.isPending ||
                            chosenQuantity <= 1 ||
                            remaining <= 0
                          }
                          onClick={() =>
                            setQuantity(Math.max(1, chosenQuantity - 1))
                          }
                        >
                          <Minus className="h-4 w-4" aria-hidden="true" />
                        </Button>
                        <span
                          role="status"
                          className="w-10 text-center tabular-nums"
                          aria-label="Quantity to add"
                        >
                          {chosenQuantity}
                        </span>
                        <Button
                          type="button"
                          variant="outline"
                          size="icon"
                          aria-label="Increase quantity"
                          disabled={
                            addToCart.isPending ||
                            chosenQuantity >= maxToAdd ||
                            remaining <= 0
                          }
                          onClick={() =>
                            setQuantity(Math.min(maxToAdd, chosenQuantity + 1))
                          }
                        >
                          <Plus className="h-4 w-4" aria-hidden="true" />
                        </Button>
                      </div>
                      <LoadingButton
                        type="button"
                        loading={addToCart.isPending}
                        disabled={product.stock_qty <= 0 || remaining <= 0}
                        onClick={() =>
                          addToCart.mutate({
                            productId: product.id,
                            quantity: chosenQuantity,
                          })
                        }
                      >
                        Add to cart
                      </LoadingButton>
                    </div>
                    {product.stock_qty <= 0 ? (
                      <p className="text-sm text-muted-foreground">
                        Out of stock.
                      </p>
                    ) : cartHasAllStock ? (
                      <p className="text-sm text-muted-foreground">
                        All available stock is already in your cart.{" "}
                        <Link to="/cart" className="underline">
                          View cart
                        </Link>
                      </p>
                    ) : (
                      <p className="text-sm text-muted-foreground">
                        {remaining} more can be added.
                      </p>
                    )}
                  </div>
                ) : (
                  <Button asChild variant="outline" className="self-start">
                    <Link to="/login">Log in to add this to your cart</Link>
                  </Button>
                )}

                <div className="flex flex-col gap-3 text-muted-foreground">
                  {product.description
                    .split(/\\n\\n|(?<=[.!?])\\s+(?=[A-Z])/)
                    .map((paragraph, index) => (
                      <p key={index}>{paragraph}</p>
                    ))}
                </div>
              </div>
            </div>
          ) : null}

          <section
            aria-label="Reviews"
            className="flex flex-col gap-4 border-t pt-6"
          >
            <h2 className="text-xl font-semibold">Reviews</h2>
            {reviewsQuery.isPending ? null : (
              <ReviewList reviews={reviewsQuery.data?.data ?? []} />
            )}
          </section>
        </QueryState>
      )}
    </div>
  )
}

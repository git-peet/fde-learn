import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  createFileRoute,
  Link,
  redirect,
  useNavigate,
} from "@tanstack/react-router"
import { useState } from "react"

import {
  AddressesService,
  CartService,
  type CheckoutResult,
  CheckoutService,
} from "@/client"
import { QueryState } from "@/components/Common/QueryState"
import AddressPicker from "@/components/Storefront/AddressPicker"
import CheckoutBlockers from "@/components/Storefront/CheckoutBlockers"
import { formatPriceCents } from "@/components/Storefront/ProductCard"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { LoadingButton } from "@/components/ui/loading-button"
import { Skeleton } from "@/components/ui/skeleton"
import { isLoggedIn } from "@/hooks/useAuth"

const FLAT_SHIPPING_CENTS = 495
const FREE_SHIPPING_THRESHOLD_CENTS = 5000

export const Route = createFileRoute("/_storefront/checkout")({
  component: CheckoutPage,
  beforeLoad: () => {
    if (!isLoggedIn()) {
      throw redirect({ to: "/login" })
    }
  },
  head: () => ({ meta: [{ title: "Checkout - Kade Koffie" }] }),
})

function CheckoutContent() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [addressId, setAddressId] = useState<string | null>(null)
  const [card, setCard] = useState("")
  const [idempotencyKey, setIdempotencyKey] = useState(() =>
    crypto.randomUUID(),
  )
  const [failure, setFailure] = useState<string | null>(null)

  const cartQuery = useQuery({
    queryKey: ["cart"],
    queryFn: async () => (await CartService.readCart()).data,
  })
  const addressesQuery = useQuery({
    queryKey: ["addresses"],
    queryFn: async () => (await AddressesService.readAddresses()).data,
  })

  const addresses = addressesQuery.data?.data ?? []
  const selectedAddress = addressId ?? addresses[0]?.id ?? null
  const cart = cartQuery.data

  const onSubmit = useMutation({
    mutationFn: async () =>
      CheckoutService.checkout({
        headers: { "Idempotency-Key": idempotencyKey },
        body: {
          address_id: selectedAddress as string,
          payment_method: card,
        },
      }),
    onSuccess: (response: { data: CheckoutResult }) => {
      setFailure(null)
      // The cart is only converted once the provider webhook confirms payment.
      queryClient.invalidateQueries({ queryKey: ["cart"] })
      void navigate({
        to: "/orders/$id/confirmation",
        params: { id: response.data.order.id },
      })
    },
    onError: (error) => {
      const detail = (error as { response?: { data?: { detail?: string } } })
        .response?.data?.detail
      setFailure(
        typeof detail === "string"
          ? detail
          : error instanceof Error
            ? error.message
            : "The checkout failed",
      )
      // A new attempt must not replay the failed order.
      setIdempotencyKey(crypto.randomUUID())
    },
  })

  if (cartQuery.isPending || addressesQuery.isPending) {
    return <Skeleton className="h-64 w-full" />
  }

  if (cartQuery.isError || addressesQuery.isError) {
    return (
      <Alert variant="destructive" role="alert">
        <AlertTitle>Checkout is unavailable</AlertTitle>
        <AlertDescription>
          <p>We could not load your cart or your addresses.</p>
          <Button
            variant="outline"
            size="sm"
            className="mt-3"
            onClick={() => {
              void cartQuery.refetch()
              void addressesQuery.refetch()
            }}
          >
            Try again
          </Button>
        </AlertDescription>
      </Alert>
    )
  }

  if (!cart || cart.items.length === 0) {
    return (
      <div className="flex flex-col items-start gap-3 rounded-lg border border-dashed p-8">
        <h1 className="text-2xl font-semibold">Your cart is empty</h1>
        <p className="text-muted-foreground">
          Add something to your cart before checking out.
        </p>
        <Button asChild>
          <Link to="/products" search={{ sort: "newest", page: 1 }}>
            Browse the catalogue
          </Link>
        </Button>
      </div>
    )
  }

  const discounted = cart.subtotal_cents - cart.discount_cents
  const shipping =
    discounted <= 0 || discounted >= FREE_SHIPPING_THRESHOLD_CENTS
      ? 0
      : FLAT_SHIPPING_CENTS
  const total = discounted + shipping
  const cardIsValid = /^\d{16}$/.test(card)
  const stockConflicts = cart.items.filter(
    (item) => item.quantity > item.stock_qty,
  )

  // Every reason the pay button is disabled, in the shopper's words.
  const problems: string[] = []
  if (selectedAddress === null) {
    problems.push("Choose a shipping address.")
  }
  if (!cardIsValid) {
    problems.push(
      `The card number must be 16 digits (you entered ${card.length}).`,
    )
  }
  for (const item of stockConflicts) {
    problems.push(
      `Only ${item.stock_qty} of ${item.name} in stock — reduce the quantity.`,
    )
  }
  if (cart.items.length === 0) {
    problems.push("Your cart is empty.")
  }

  const canSubmit =
    selectedAddress !== null &&
    cardIsValid &&
    stockConflicts.length === 0 &&
    !onSubmit.isPending &&
    cart.items.length > 0

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
        Checkout
      </h1>

      <div className="grid gap-8 lg:grid-cols-[2fr_1fr]">
        <section className="flex flex-col gap-6">
          <QueryState
            isPending={false}
            isError={false}
            onRetry={() => {
              void addressesQuery.refetch()
            }}
          >
            <AddressPicker
              addresses={addresses}
              selectedId={selectedAddress}
              onSelect={setAddressId}
            />
          </QueryState>

          <form
            className="flex flex-col gap-3 rounded-lg border p-4"
            aria-label="Payment"
            onSubmit={(event) => {
              event.preventDefault()
              if (canSubmit) onSubmit.mutate()
            }}
          >
            <Label htmlFor="card-number">Card number</Label>
            <Input
              id="card-number"
              inputMode="numeric"
              autoComplete="cc-number"
              placeholder="4242424242424242"
              value={card}
              onChange={(event) =>
                setCard(event.target.value.replace(/\s/g, ""))
              }
            />
            <p className="text-xs text-muted-foreground">
              Mock provider. <code>4242424242424242</code> succeeds.{" "}
              <code>4000000000000002</code> is declined when the provider
              confirms the payment, so an order placed with it stays pending
              until the webhook cancels and refunds it.
            </p>
          </form>

          {failure ? (
            <Alert variant="destructive" role="alert">
              <AlertTitle>Payment could not be started</AlertTitle>
              <AlertDescription>
                <p>{failure}</p>
                <p className="mt-2">
                  The order was cancelled and your items are still in the cart.
                </p>
              </AlertDescription>
            </Alert>
          ) : null}
        </section>

        <aside className="flex flex-col gap-4 rounded-lg border p-4">
          <h2 className="font-semibold">Order summary</h2>
          <ul className="flex flex-col gap-2 text-sm">
            {cart.items.map((item) => (
              <li key={item.id} className="flex justify-between gap-3">
                <span>
                  {item.quantity} × {item.name}
                </span>
                <span className="tabular-nums">
                  {formatPriceCents(item.line_total_cents)}
                </span>
              </li>
            ))}
          </ul>
          <dl className="flex flex-col gap-1 border-t pt-3 text-sm">
            <div className="flex justify-between">
              <dt className="text-muted-foreground">Subtotal</dt>
              <dd className="tabular-nums">
                {formatPriceCents(cart.subtotal_cents)}
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-muted-foreground">Discount</dt>
              <dd className="tabular-nums">
                −{formatPriceCents(cart.discount_cents)}
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-muted-foreground">Shipping</dt>
              <dd className="tabular-nums">
                {shipping === 0 ? "Free" : formatPriceCents(shipping)}
              </dd>
            </div>
            <div className="flex justify-between border-t pt-2 text-base font-semibold">
              <dt>Total</dt>
              <dd className="tabular-nums">{formatPriceCents(total)}</dd>
            </div>
          </dl>
          <CheckoutBlockers
            problems={problems}
            hasStockConflict={stockConflicts.length > 0}
          />
          <LoadingButton
            type="button"
            loading={onSubmit.isPending}
            disabled={!canSubmit}
            onClick={() => onSubmit.mutate()}
          >
            Pay and place order
          </LoadingButton>
          <Button asChild variant="ghost">
            <Link to="/cart">Back to cart</Link>
          </Button>
        </aside>
      </div>
    </div>
  )
}

function CheckoutPage() {
  return <CheckoutContent />
}

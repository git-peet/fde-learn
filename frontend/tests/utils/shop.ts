import {
  type APIRequestContext,
  expect,
  type Page,
  request as playwrightRequest,
} from "@playwright/test"

import { firstSuperuser, firstSuperuserPassword } from "../config"

export const API = process.env.VITE_API_URL ?? "http://localhost:8100"
export const PASSWORD = "Password123!"

export interface Shopper {
  email: string
  token: string
  headers: { Authorization: string }
}

export function uniqueSuffix(): string {
  return `${Date.now().toString(36)}${Math.floor(Math.random() * 1e6).toString(36)}`
}

async function login(
  api: APIRequestContext,
  email: string,
  password: string,
): Promise<string> {
  const response = await api.post(`${API}/api/v1/login/access-token`, {
    form: { username: email, password },
  })
  expect(response.ok()).toBeTruthy()
  return (await response.json()).access_token
}

async function newApi(): Promise<APIRequestContext> {
  return playwrightRequest.newContext()
}

async function closeApi(api: APIRequestContext, owned: boolean): Promise<void> {
  if (owned) await api.dispose()
}

/**
 * Registers a fresh shopper so a spec never shares a cart, order or refund with
 * another spec. `settling a payment empties the buyer's open cart`, so sharing
 * one account across specs is what produced the "cart is empty" 409s.
 */
export async function registerShopper(
  api: APIRequestContext,
  label = "shopper",
): Promise<Shopper> {
  const email = `${label}-${uniqueSuffix()}@example.com`
  const created = await api.post(`${API}/api/v1/users/signup`, {
    data: { email, password: PASSWORD, full_name: "E2E Shopper" },
  })
  expect(created.ok()).toBeTruthy()
  const token = await login(api, email, PASSWORD)
  return { email, token, headers: { Authorization: `Bearer ${token}` } }
}

export async function superuserHeaders(
  api: APIRequestContext,
): Promise<{ Authorization: string }> {
  const token = await login(api, firstSuperuser, firstSuperuserPassword)
  return { Authorization: `Bearer ${token}` }
}

/**
 * Make a page act as the given shopper instead of the shared storage state.
 * The token is written into localStorage after a first navigation (an init
 * script would re-add it after a test deliberately signs out).
 */
export async function actAs(page: Page, shopper: Shopper): Promise<void> {
  await page.goto("/")
  await page.evaluate(
    (token: string) => window.localStorage.setItem("access_token", token),
    shopper.token,
  )
}

export interface OwnedProduct {
  id: string
  slug: string
  name: string
}

/**
 * Creates a product owned by this spec. The name sorts after the seeded
 * catalogue so page-one assertions in catalogue.spec.ts keep seeing seeded
 * rows; callers remove it again with `removeProduct`.
 */
export async function createProduct(
  api: APIRequestContext,
  admin: { Authorization: string },
  options: { priceCents?: number; stock?: number; label?: string } = {},
): Promise<OwnedProduct> {
  const suffix = uniqueSuffix()
  const label = options.label ?? "item"
  const name = `Zz E2E ${label} ${suffix}`
  const slug = `zz-e2e-${label}-${suffix}`
  const categories = await api.get(`${API}/api/v1/categories`)
  const categoryList = (await categories.json()).data ?? []
  const categoryId = categoryList[0]?.id
  expect(categoryId).toBeTruthy()

  const created = await api.post(`${API}/api/v1/admin/products`, {
    headers: admin,
    data: {
      name,
      slug,
      description: "Created by the E2E suite.",
      price_cents: options.priceCents ?? 1890,
      stock_qty: options.stock ?? 20,
      is_active: true,
      category_id: categoryId,
    },
  })
  expect(created.ok()).toBeTruthy()
  const product = await created.json()
  return { id: product.id, slug: product.slug, name: product.name }
}

export async function setStock(
  api: APIRequestContext,
  admin: { Authorization: string },
  productId: string,
  target: number,
): Promise<void> {
  const current = await api.get(`${API}/api/v1/products/${productId}`)
  if (!current.ok()) return
  const stock = (await current.json()).stock_qty
  if (stock === target) return
  const adjusted = await api.post(
    `${API}/api/v1/admin/products/${productId}/stock`,
    {
      headers: admin,
      data: { delta: target - stock, reason: "manual_adjustment" },
    },
  )
  expect(adjusted.ok()).toBeTruthy()
}

export async function removeProduct(
  api: APIRequestContext,
  admin: { Authorization: string },
  productId: string,
): Promise<void> {
  const response = await api.delete(
    `${API}/api/v1/admin/products/${productId}`,
    {
      headers: admin,
    },
  )
  if (response.ok()) return
  // A product referenced by an order cannot be deleted (409). Leaving it behind
  // leaks catalogue rows into any persistent database, so withdraw it instead.
  if (response.status() === 409) {
    const withdrawn = await api.put(
      `${API}/api/v1/admin/products/${productId}`,
      {
        headers: admin,
        data: { is_active: false },
      },
    )
    if (withdrawn.ok()) return
  }
  throw new Error(
    `removeProduct failed for ${productId}: ${response.status()} ${await response.text()}`,
  )
}

export async function clearCart(
  api: APIRequestContext,
  headers: { Authorization: string },
): Promise<void> {
  const response = await api.get(`${API}/api/v1/cart`, { headers })
  if (!response.ok()) return
  const cart = await response.json()
  for (const item of cart.items ?? []) {
    await api.delete(`${API}/api/v1/cart/items/${item.id}`, { headers })
  }
  if (cart.coupon) {
    await api.delete(`${API}/api/v1/cart/coupon`, { headers })
  }
}

export async function addToCart(
  api: APIRequestContext,
  headers: { Authorization: string },
  productId: string,
  quantity = 1,
): Promise<void> {
  const response = await api.post(`${API}/api/v1/cart/items`, {
    headers,
    data: { product_id: productId, quantity },
  })
  expect(response.ok()).toBeTruthy()
}

export async function createAddress(
  api: APIRequestContext,
  headers: { Authorization: string },
): Promise<string> {
  const response = await api.post(`${API}/api/v1/addresses/`, {
    headers,
    data: {
      full_name: "Sanne de Vries",
      line1: "Keizersgracht 1",
      city: "Amsterdam",
      postal_code: "1015 CJ",
    },
  })
  expect(response.ok()).toBeTruthy()
  return (await response.json()).id
}

export interface PlacedOrder {
  id: string
  status: string
  totalCents: number
  paymentReference?: string
}

export async function placeOrder(
  api: APIRequestContext,
  headers: { Authorization: string },
  productId: string,
  options: { card?: string; couponCode?: string } = {},
): Promise<PlacedOrder> {
  await addToCart(api, headers, productId)
  if (options.couponCode) {
    const applied = await api.post(`${API}/api/v1/cart/coupon`, {
      headers,
      data: { code: options.couponCode },
    })
    expect(applied.ok()).toBeTruthy()
  }
  const addressId = await createAddress(api, headers)
  const response = await api.post(`${API}/api/v1/checkout`, {
    headers: { ...headers, "Idempotency-Key": uniqueSuffix() },
    data: {
      address_id: addressId,
      payment_method: options.card ?? "4242424242424242",
    },
  })
  expect(response.ok()).toBeTruthy()
  const body = await response.json()
  return {
    id: body.order.id,
    status: body.order.status,
    totalCents: body.order.total_cents,
    paymentReference: body.payment?.reference,
  }
}

export async function waitForOrderStatus(
  api: APIRequestContext,
  headers: { Authorization: string },
  orderId: string,
  status: string,
): Promise<void> {
  await expect
    .poll(
      async () => {
        const response = await api.get(`${API}/api/v1/orders/${orderId}`, {
          headers,
        })
        return response.ok() ? (await response.json()).status : "missing"
      },
      { timeout: 15_000 },
    )
    .toBe(status)
}

/** Open a short-lived API context for a spec that does not have a page yet. */
export async function withApi<T>(
  run: (api: APIRequestContext) => Promise<T>,
): Promise<T> {
  const api = await newApi()
  try {
    return await run(api)
  } finally {
    await closeApi(api, true)
  }
}

/** Add one unit of a product from its detail page, as a shopper would. */
export async function addFromDetail(page: Page, slug: string): Promise<void> {
  await page.goto(`/products/${slug}`)
  await page.getByRole("button", { name: "Add to cart" }).click()
  await expect(page.getByText("Added to cart")).toBeVisible()
}

/** Pick the saved address, or create one when the shopper has none. */
export async function selectOrCreateAddress(page: Page): Promise<void> {
  const newAddressForm = page.getByRole("form", { name: "New address" })
  await expect(
    newAddressForm.or(page.getByRole("radio").first()).first(),
  ).toBeVisible({ timeout: 10_000 })

  if (await newAddressForm.isVisible()) {
    await page.getByLabel("Full name").fill("Sanne de Vries")
    await page.getByLabel("Address", { exact: true }).fill("Keizersgracht 1")
    await page.getByLabel("City").fill("Amsterdam")
    await page.getByLabel("Postal code").fill("1015 CJ")
    await page.getByRole("button", { name: "Save address" }).click()
    await expect(page.getByText("Address saved")).toBeVisible()
    return
  }

  const firstAddress = page.getByRole("radio").first()
  if (await firstAddress.isVisible()) {
    await firstAddress.check()
  }
}

/** Place an order for the shopper and wait until the webhook settles it. */
export async function paidOrderFor(
  page: Page,
  shopper: Shopper,
  productId: string,
): Promise<string> {
  const placed = await placeOrder(page.request, shopper.headers, productId)
  await waitForOrderStatus(page.request, shopper.headers, placed.id, "paid")
  return placed.id
}

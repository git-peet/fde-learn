import { expect, type Page, test } from "@playwright/test"

const API = process.env.VITE_API_URL ?? "http://localhost:8100"
const SUCCESS_CARD = "4242424242424242"

async function authHeaders(page: Page): Promise<{ Authorization: string }> {
  const token = await page.evaluate(() => localStorage.getItem("access_token"))
  return { Authorization: `Bearer ${token ?? ""}` }
}

async function clearCart(page: Page): Promise<void> {
  await page.goto("/")
  const headers = await authHeaders(page)
  const response = await page.request.get(`${API}/api/v1/cart`, { headers })
  if (!response.ok()) return
  const cart = await response.json()
  for (const item of cart.items ?? []) {
    await page.request.delete(`${API}/api/v1/cart/items/${item.id}`, {
      headers,
    })
  }
}

async function ensureStock(page: Page, slug: string): Promise<void> {
  // Earlier specs consume the seeded stock, so top the product up first.
  const headers = await authHeaders(page)
  const product = await (
    await page.request.get(`${API}/api/v1/products/${slug}`)
  ).json()
  if (product.stock_qty >= 20) return
  const adjusted = await page.request.post(
    `${API}/api/v1/admin/products/${product.id}/stock`,
    {
      headers,
      data: { delta: 20 - product.stock_qty, reason: "manual_adjustment" },
    },
  )
  expect(adjusted.ok()).toBeTruthy()
}

async function placePaidOrder(page: Page): Promise<string> {
  await ensureStock(page, "espresso-tamper-51mm")
  const headers = await authHeaders(page)
  const product = await (
    await page.request.get(`${API}/api/v1/products/espresso-tamper-51mm`)
  ).json()
  await page.request.post(`${API}/api/v1/cart/items`, {
    headers,
    data: { product_id: product.id, quantity: 1 },
  })
  const address = await page.request.post(`${API}/api/v1/addresses/`, {
    headers,
    data: {
      full_name: "Sanne de Vries",
      line1: "Keizersgracht 1",
      city: "Amsterdam",
      postal_code: "1015 CJ",
    },
  })
  const checkout = await page.request.post(`${API}/api/v1/checkout`, {
    headers: { ...headers, "Idempotency-Key": crypto.randomUUID() },
    data: {
      address_id: (await address.json()).id,
      payment_method: SUCCESS_CARD,
    },
  })
  const orderId = (await checkout.json()).order.id
  await expect
    .poll(
      async () => {
        const response = await page.request.get(
          `${API}/api/v1/orders/${orderId}`,
          { headers },
        )
        return response.ok() ? (await response.json()).status : "missing"
      },
      { timeout: 15_000 },
    )
    .toBe("paid")
  return orderId
}

test.beforeEach(async ({ page }) => {
  await clearCart(page)
})

test("the audit feed shows the recorded actions", async ({ page }) => {
  await placePaidOrder(page)

  await page.goto("/admin/events")
  await expect(page.getByRole("heading", { name: "Events" })).toBeVisible()

  await page.getByLabel("Filter by action or entity").fill("order_created")
  await expect(page.getByText("order_created").first()).toBeVisible()
})

test("the outbox feed shows the published events", async ({ page }) => {
  await placePaidOrder(page)

  await page.goto("/admin/events")
  await page.getByRole("tab", { name: "Outbox events" }).click()
  await page.getByLabel("Filter by event type").fill("order_paid")

  await expect(page.getByText("order_paid").first()).toBeVisible()
  await expect(
    page.getByRole("columnheader", { name: "Sequence" }),
  ).toBeVisible()
})

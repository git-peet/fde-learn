import { expect, type Page, test } from "@playwright/test"

const API = process.env.VITE_API_URL ?? "http://localhost:8100"
const SUCCESS_CARD = "4242424242424242"
const DECLINED_CARD = "4000000000000002"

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

async function placeOrder(page: Page, card: string): Promise<string> {
  await ensureStock(page, "espresso-tamper-51mm")
  const headers = await authHeaders(page)
  const product = await (
    await page.request.get(`${API}/api/v1/products/espresso-tamper-51mm`)
  ).json()
  const added = await page.request.post(`${API}/api/v1/cart/items`, {
    headers,
    data: { product_id: product.id, quantity: 1 },
  })
  expect(added.ok()).toBeTruthy()
  const address = await page.request.post(`${API}/api/v1/addresses/`, {
    headers,
    data: {
      full_name: "Sanne de Vries",
      line1: "Keizersgracht 1",
      city: "Amsterdam",
      postal_code: "1015 CJ",
    },
  })
  expect(address.ok()).toBeTruthy()
  const checkout = await page.request.post(`${API}/api/v1/checkout`, {
    headers: { ...headers, "Idempotency-Key": crypto.randomUUID() },
    data: {
      address_id: (await address.json()).id,
      payment_method: card,
    },
  })
  expect(checkout.ok()).toBeTruthy()
  return (await checkout.json()).order.id
}

async function waitForStatus(
  page: Page,
  orderId: string,
  status: string,
): Promise<void> {
  const headers = await authHeaders(page)
  await expect
    .poll(
      async () => {
        const response = await page.request.get(
          `${API}/api/v1/orders/${orderId}`,
          { headers },
        )
        if (!response.ok()) return "missing"
        return (await response.json()).status
      },
      { timeout: 15_000 },
    )
    .toBe(status)
}

test.beforeEach(async ({ page }) => {
  await clearCart(page)
})

test("a paid order can be shipped and then delivered", async ({ page }) => {
  const orderId = await placeOrder(page, SUCCESS_CARD)
  await waitForStatus(page, orderId, "paid")

  await page.goto("/admin/orders")
  await page.getByLabel("Filter orders by status").click()
  await page.getByRole("option", { name: "paid", exact: true }).click()

  await page.getByRole("button", { name: `Ship order ${orderId}` }).click()

  // The paid filter no longer matches, so follow the order to its new state.
  await page.getByLabel("Filter orders by status").click()
  await page.getByRole("option", { name: "shipped", exact: true }).click()
  await expect(
    page.getByRole("button", { name: `Deliver order ${orderId}` }),
  ).toBeVisible()

  await page.getByRole("button", { name: `Deliver order ${orderId}` }).click()
  await expect(
    page.getByRole("button", { name: `Deliver order ${orderId}` }),
  ).toHaveCount(0)
  await waitForStatus(page, orderId, "delivered")
})

test("a cancelled order offers no actions", async ({ page }) => {
  const orderId = await placeOrder(page, DECLINED_CARD)
  await waitForStatus(page, orderId, "cancelled")

  await page.goto("/admin/orders")
  await page.getByLabel("Filter orders by status").click()
  await page.getByRole("option", { name: "cancelled", exact: true }).click()

  await expect(page.getByText("No action available").first()).toBeVisible()
  await expect(
    page.getByRole("button", { name: `Ship order ${orderId}` }),
  ).toHaveCount(0)
})

test("the status filter narrows the table", async ({ page }) => {
  const paidOrder = await placeOrder(page, SUCCESS_CARD)
  await waitForStatus(page, paidOrder, "paid")
  const cancelledOrder = await placeOrder(page, DECLINED_CARD)
  await waitForStatus(page, cancelledOrder, "cancelled")

  await page.goto("/admin/orders")
  await page.getByLabel("Filter orders by status").click()
  await page.getByRole("option", { name: "paid", exact: true }).click()

  await expect(
    page.getByRole("button", { name: `Ship order ${paidOrder}` }),
  ).toBeVisible()
  await expect(
    page.getByRole("button", { name: `Ship order ${cancelledOrder}` }),
  ).toHaveCount(0)
})

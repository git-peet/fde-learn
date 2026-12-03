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

async function paidOrderWithRefundRequest(page: Page): Promise<string> {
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

  const created = await page.request.post(
    `${API}/api/v1/orders/${orderId}/refund-requests`,
    { headers, data: { reason: "The beans arrived stale." } },
  )
  expect(created.ok()).toBeTruthy()
  return (await created.json()).id
}

async function refundStatus(page: Page, requestId: string): Promise<string> {
  const headers = await authHeaders(page)
  const response = await page.request.get(
    `${API}/api/v1/admin/refund-requests?limit=100`,
    { headers },
  )
  const rows = await response.json()
  return rows.find((row: { id: string }) => row.id === requestId)?.status
}

test.beforeEach(async ({ page }) => {
  await clearCart(page)
})

test("an open refund request can be approved", async ({ page }) => {
  const requestId = await paidOrderWithRefundRequest(page)

  await page.goto("/admin/refunds")
  await page
    .getByRole("button", { name: `Approve refund request ${requestId}` })
    .click()

  await expect
    .poll(async () => refundStatus(page, requestId), { timeout: 15_000 })
    .toBe("approved")
})

test("a refund request needs a reason to be rejected", async ({ page }) => {
  const requestId = await paidOrderWithRefundRequest(page)

  await page.goto("/admin/refunds")
  await page
    .getByRole("button", { name: `Reject refund request ${requestId}` })
    .click()

  const dialog = page.getByRole("dialog")
  await expect(
    dialog.getByRole("heading", { name: "Reject the refund request" }),
  ).toBeVisible()

  const submit = dialog.getByRole("button", { name: "Reject request" })
  // An empty reason keeps the submit disabled and shows the hint on blur.
  await expect(submit).toBeDisabled()
  await dialog.getByLabel("Reason").click()
  await dialog
    .getByRole("heading", { name: "Reject the refund request" })
    .click()
  await expect(
    dialog.getByText("A reason of 1 to 500 characters is required."),
  ).toBeVisible()

  await dialog.getByLabel("Reason").fill("Outside the refund window.")
  await expect(submit).toBeEnabled()
  await submit.click()

  await expect
    .poll(async () => refundStatus(page, requestId), { timeout: 15_000 })
    .toBe("rejected")
})

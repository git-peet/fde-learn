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

async function ensureStock(page: Page): Promise<void> {
  const headers = await authHeaders(page)
  const product = await (
    await page.request.get(`${API}/api/v1/products/espresso-tamper-51mm`)
  ).json()
  if (product.stock_qty >= 20) return
  await page.request.post(`${API}/api/v1/admin/products/${product.id}/stock`, {
    headers,
    data: { delta: 20 - product.stock_qty, reason: "manual_adjustment" },
  })
}

async function paidOrderFor(page: Page, headers: { Authorization: string }) {
  await ensureStock(page)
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
  expect(checkout.ok()).toBeTruthy()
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

test("the list shows only the signed-in user's orders", async ({ page }) => {
  const headers = await authHeaders(page)
  const mine = await paidOrderFor(page, headers)

  // A second account with its own order must never appear in this list.
  const suffix = Date.now().toString(36)
  const other = await page.request.post(`${API}/api/v1/users/`, {
    headers,
    data: {
      email: `other-${suffix}@example.com`,
      password: "Password123!",
      full_name: "Other Shopper",
    },
  })
  if (other.ok()) {
    const login = await page.request.post(`${API}/api/v1/login/access-token`, {
      form: {
        username: `other-${suffix}@example.com`,
        password: "Password123!",
      },
    })
    if (login.ok()) {
      const otherToken = (await login.json()).access_token
      const otherHeaders = { Authorization: `Bearer ${otherToken}` }
      const otherOrder = await paidOrderFor(page, otherHeaders)

      const otherList = await page.request.get(`${API}/api/v1/orders`, {
        headers: otherHeaders,
      })
      const otherIds = (await otherList.json()).map(
        (order: { id: string }) => order.id,
      )
      expect(otherIds).toContain(otherOrder)
      expect(otherIds).not.toContain(mine)
    }
  }

  await page.goto("/orders?page=1")
  await expect(page.getByRole("heading", { name: "Your orders" })).toBeVisible()
  await expect(page.getByRole("cell", { name: mine.slice(0, 8) })).toBeVisible()
})

test("the detail renders the timeline", async ({ page }) => {
  const headers = await authHeaders(page)
  const orderId = await paidOrderFor(page, headers)

  await page.goto(`/orders/${orderId}`)

  await expect(
    page.getByRole("heading", { name: "Order details" }),
  ).toBeVisible()
  await expect(page.getByText("Payment received")).toBeVisible()
  await expect(page.getByText("Order placed")).toBeVisible()
  await expect(page.getByRole("button", { name: "Cancel order" })).toHaveCount(
    0,
  )
  await expect(
    page.getByRole("button", { name: "Request refund" }),
  ).toBeVisible()
})

test("a pending order can be cancelled from the detail", async ({ page }) => {
  const headers = await authHeaders(page)
  const orderId = await paidOrderFor(page, headers)

  // No real pending order exists in the disposable stack, because checkout
  // settles synchronously through the mock self-callback. Stub the reads and
  // the cancel call so the UI wiring is exercised; the real transition is
  // covered by backend tests.
  const response = await page.request.get(`${API}/api/v1/orders/${orderId}`, {
    headers,
  })
  const order = await response.json()
  await page.route(`**/api/v1/orders/${orderId}`, async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ ...order, status: "pending" }),
    })
  })
  await page.route(`**/api/v1/orders/${orderId}/cancel`, async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ ...order, status: "cancelled" }),
    })
  })

  await page.goto(`/orders/${orderId}`)
  await page.getByRole("button", { name: "Cancel order" }).click()
  await page.getByRole("button", { name: "Yes, cancel it" }).click()

  await expect(page.getByText("Order cancelled")).toBeVisible()
})

test("requesting a refund shows the pending state", async ({ page }) => {
  const headers = await authHeaders(page)
  const orderId = await paidOrderFor(page, headers)

  await page.goto(`/orders/${orderId}`)
  await page
    .getByLabel("What went wrong? (optional)")
    .fill("The beans arrived stale.")
  await page.getByRole("button", { name: "Request refund" }).click()

  const panel = page.getByRole("region", { name: "Refund" })
  await expect(panel.getByText("Refund requested")).toBeVisible()
  await expect(
    page.getByRole("button", { name: "Request refund" }),
  ).toHaveCount(0)

  const list = await page.request.get(
    `${API}/api/v1/orders/${orderId}/refund-requests`,
    { headers },
  )
  expect(list.ok()).toBeTruthy()
  const rows = await list.json()
  expect(rows).toHaveLength(1)
  expect(rows[0].status).toBe("requested")
})

test("a rejected refund shows its reason", async ({ page }) => {
  const headers = await authHeaders(page)
  const orderId = await paidOrderFor(page, headers)
  const created = await page.request.post(
    `${API}/api/v1/orders/${orderId}/refund-requests`,
    { headers, data: { reason: "Please refund." } },
  )
  expect(created.ok()).toBeTruthy()
  const requestId = (await created.json()).id
  const rejected = await page.request.post(
    `${API}/api/v1/admin/refund-requests/${requestId}/reject`,
    { headers, data: { reason: "Outside the refund window." } },
  )
  expect(rejected.ok()).toBeTruthy()

  await page.goto(`/orders/${orderId}`)

  const panel = page.getByRole("region", { name: "Refund" })
  await expect(panel.getByText("Refund rejected")).toBeVisible()
  await expect(
    panel.getByText("Reason: Outside the refund window."),
  ).toBeVisible()
})

test("another user's order is not reachable", async ({ page }) => {
  const headers = await authHeaders(page)
  const orderId = await paidOrderFor(page, headers)

  const suffix = Date.now().toString(36)
  const created = await page.request.post(`${API}/api/v1/users/`, {
    headers,
    data: {
      email: `visitor-${suffix}@example.com`,
      password: "Password123!",
      full_name: "Visitor",
    },
  })
  expect(created.ok()).toBeTruthy()
  const login = await page.request.post(`${API}/api/v1/login/access-token`, {
    form: {
      username: `visitor-${suffix}@example.com`,
      password: "Password123!",
    },
  })
  expect(login.ok()).toBeTruthy()
  const token = (await login.json()).access_token

  const attempt = await page.request.get(`${API}/api/v1/orders/${orderId}`, {
    headers: { Authorization: `Bearer ${token}` },
  })

  expect(attempt.status()).toBe(404)
})

test("a refund_requested order is signposted as under review", async ({
  page,
}) => {
  const headers = await authHeaders(page)
  const orderId = await paidOrderFor(page, headers)
  const created = await page.request.post(
    `${API}/api/v1/orders/${orderId}/refund-requests`,
    { headers, data: { reason: "Please review." } },
  )
  expect(created.ok()).toBeTruthy()

  await page.goto("/orders?page=1")
  // Earlier cases also leave requests under review, so scope to this row.
  const row = page.getByRole("row").filter({ hasText: orderId.slice(0, 8) })
  // The status label is the only signpost on the list; no duplicate subtext.
  await expect(row.getByText("Refund under review")).toBeVisible()
  await expect(row.getByText("A refund request is under review.")).toHaveCount(
    0,
  )

  await page.goto(`/orders/${orderId}`)
  // The refund card carries the notice and the requested timestamp; the page
  // must not repeat it in a separate banner.
  const panel = page.getByRole("region", { name: "Refund" })
  await expect(panel.getByText("Refund requested")).toBeVisible()
  await expect(
    panel.getByText(/Requested .*The shop is reviewing/),
  ).toBeVisible()
  await expect(page.getByRole("alert")).toHaveCount(0)
})

test("a customer can withdraw a request that is still under review", async ({
  page,
}) => {
  const headers = await authHeaders(page)
  const orderId = await paidOrderFor(page, headers)
  const created = await page.request.post(
    `${API}/api/v1/orders/${orderId}/refund-requests`,
    { headers, data: { reason: "Changed my mind." } },
  )
  expect(created.ok()).toBeTruthy()

  await page.goto(`/orders/${orderId}`)
  await page.getByRole("button", { name: "Withdraw request" }).click()

  await expect(page.getByText("Refund request withdrawn")).toBeVisible()
  const panel = page.getByRole("region", { name: "Refund" })
  await expect(panel.getByText("Withdrawn")).toBeVisible()
  await expect(
    page.getByRole("button", { name: "Request refund" }),
  ).toBeVisible()

  const rows = await (
    await page.request.get(`${API}/api/v1/orders/${orderId}/refund-requests`, {
      headers,
    })
  ).json()
  expect(rows[0].status).toBe("withdrawn")
})

test("a rejected request offers another attempt until the cap", async ({
  page,
}) => {
  const headers = await authHeaders(page)
  const orderId = await paidOrderFor(page, headers)

  const first = await page.request.post(
    `${API}/api/v1/orders/${orderId}/refund-requests`,
    { headers, data: { reason: "First." } },
  )
  const firstId = (await first.json()).id
  await page.request.post(
    `${API}/api/v1/admin/refund-requests/${firstId}/reject`,
    { headers, data: { reason: "Outside the refund window." } },
  )

  await page.goto(`/orders/${orderId}`)
  const panel = page.getByRole("region", { name: "Refund" })
  await expect(panel.getByText("Refund rejected")).toBeVisible()
  await expect(
    panel.getByText("Reason: Outside the refund window."),
  ).toBeVisible()
  await expect(panel.getByText("You can request a new refund.")).toBeVisible()
  await expect(
    page.getByRole("button", { name: "Request refund" }),
  ).toBeVisible()

  // The second request is accepted, then the cap closes the form.
  await page.getByRole("button", { name: "Request refund" }).click()
  await expect(panel.getByText("Refund requested")).toBeVisible()

  const third = await page.request.post(
    `${API}/api/v1/orders/${orderId}/refund-requests`,
    { headers, data: {} },
  )
  const secondId = (
    await (
      await page.request.get(
        `${API}/api/v1/orders/${orderId}/refund-requests`,
        { headers },
      )
    ).json()
  )[0].id
  await page.request.post(
    `${API}/api/v1/orders/${orderId}/refund-requests/${secondId}/withdraw`,
    { headers },
  )

  await page.goto(`/orders/${orderId}`)
  await expect(
    page.getByText("This order has reached the limit of two refund requests."),
  ).toBeVisible()
  await expect(
    page.getByRole("button", { name: "Request refund" }),
  ).toHaveCount(0)

  expect(third.status()).toBe(409)
})

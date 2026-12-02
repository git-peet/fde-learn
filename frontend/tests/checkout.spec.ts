import { expect, type Page, test } from "@playwright/test"

const API = process.env.VITE_API_URL ?? "http://localhost:8100"
const SEEDED_SLUG = "ethiopia-guji-natural-250g"
const SEEDED_NAME = "Ethiopia Guji Natural 250 g"
const SUCCESS_CARD = "4242424242424242"
const FAILING_CARD = "4000000000000002"

async function authHeaders(page: Page): Promise<{ Authorization: string }> {
  const token = await page.evaluate(() => localStorage.getItem("access_token"))
  return { Authorization: `Bearer ${token ?? ""}` }
}

async function clearCart(page: Page): Promise<void> {
  await page.goto("/")
  const headers = await authHeaders(page)
  const response = await page.request.get(`${API}/api/v1/cart`, { headers })
  const cart = await response.json()
  for (const item of cart.items ?? []) {
    await page.request.delete(`${API}/api/v1/cart/items/${item.id}`, {
      headers,
    })
  }
  if (cart.coupon) {
    await page.request.delete(`${API}/api/v1/cart/coupon`, { headers })
  }
}

async function addProductFromDetail(page: Page, slug: string): Promise<void> {
  await page.goto(`/products/${slug}`)
  await page.getByRole("button", { name: "Add to cart" }).click()
  await expect(page.getByText("Added to cart")).toBeVisible()
}

async function selectOrCreateAddress(page: Page): Promise<void> {
  const newAddressForm = page.getByRole("form", { name: "New address" })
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

test.beforeEach(async ({ page }) => {
  await clearCart(page)
})

test("checkout with the success card reaches the confirmation page", async ({
  page,
}) => {
  await addProductFromDetail(page, SEEDED_SLUG)
  await page.getByRole("link", { name: /^Cart/ }).click()
  await page.getByRole("link", { name: "Proceed to checkout" }).click()

  await expect(page.getByRole("heading", { name: "Checkout" })).toBeVisible()
  await selectOrCreateAddress(page)

  await page.getByLabel("Card number").fill(SUCCESS_CARD)
  await page.getByRole("button", { name: "Pay and place order" }).click()

  await expect(page).toHaveURL(/\/orders\/[0-9a-f-]+\/confirmation$/)
  await expect(
    page.getByRole("heading", { name: "Thank you for your order" }),
  ).toBeVisible()
  // The mock provider posts its own webhook after checkout commits, so the
  // order is paid without any manual step.
  await expect(page.getByText("Paid", { exact: true })).toBeVisible()
  await expect(page.getByText(SEEDED_NAME)).toBeVisible()
})

test("a declined card is cancelled by the provider callback", async ({
  page,
}) => {
  // The mock accepts create_payment for both test cards and declines at
  // confirmation time; its own callback then cancels the order (P3.3/P3.6).
  await addProductFromDetail(page, SEEDED_SLUG)
  await page.goto("/checkout")
  await selectOrCreateAddress(page)

  await page.getByLabel("Card number").fill(FAILING_CARD)
  await page.getByRole("button", { name: "Pay and place order" }).click()

  await expect(page).toHaveURL(/\/orders\/[0-9a-f-]+\/confirmation$/)
  await expect(page.getByText("Cancelled", { exact: true })).toBeVisible()

  // A cancelled order does not convert the cart.
  await page.goto("/cart")
  await expect(page.getByText(SEEDED_NAME)).toBeVisible()
})

test("checkout requires a logged-in user", async ({ page }) => {
  await page.context().clearCookies()
  await page.evaluate(() => localStorage.removeItem("access_token"))
  await page.goto("/checkout")

  await expect(page).toHaveURL(/\/login$/)
})

test("an empty cart cannot be checked out", async ({ page }) => {
  await page.goto("/checkout")

  await expect(
    page.getByRole("heading", { name: "Your cart is empty" }),
  ).toBeVisible()
})

test("checkout explains every missing condition", async ({ page }) => {
  const headers = await authHeaders(page)
  const listing = await page.request.get(`${API}/api/v1/addresses`, { headers })
  for (const address of (await listing.json()).data) {
    await page.request.delete(`${API}/api/v1/addresses/${address.id}`, {
      headers,
    })
  }

  await addProductFromDetail(page, SEEDED_SLUG)
  await page.goto("/checkout")

  const blockers = page
    .getByRole("alert")
    .filter({ hasText: "Before you can pay" })
  await expect(blockers.getByText("Choose a shipping address.")).toBeVisible()
  await expect(
    blockers.getByText(/must be 16 digits \(you entered 0\)/),
  ).toBeVisible()
  await expect(
    page.getByRole("button", { name: "Pay and place order" }),
  ).toBeDisabled()

  await page.getByLabel("Full name").fill("Sanne de Vries")
  await page.getByLabel("Address", { exact: true }).fill("Keizersgracht 1")
  await page.getByLabel("City").fill("Amsterdam")
  await page.getByLabel("Postal code").fill("1015 CJ")
  await page.getByRole("button", { name: "Save address" }).click()
  await expect(page.getByText("Address saved")).toBeVisible()

  await page.getByLabel("Card number").fill("424242424242424")
  await expect(
    blockers.getByText(/must be 16 digits \(you entered 15\)/),
  ).toBeVisible()
  await expect(
    page.getByRole("button", { name: "Pay and place order" }),
  ).toBeDisabled()
})

test("a stock conflict is explained and blocks payment", async ({ page }) => {
  const headers = await authHeaders(page)
  const product = await (
    await page.request.get(`${API}/api/v1/products/espresso-tamper-51mm`)
  ).json()

  await page.request.post(`${API}/api/v1/cart/items`, {
    headers,
    data: { product_id: product.id, quantity: 5 },
  })
  // Stock is authoritative at checkout: reduce it after the cart was filled.
  const adjusted = await page.request.post(
    `${API}/api/v1/admin/products/${product.id}/stock`,
    { headers, data: { delta: -4, reason: "manual_adjustment" } },
  )
  expect(adjusted.ok()).toBeTruthy()

  await page.goto("/checkout")

  const blockers = page
    .getByRole("alert")
    .filter({ hasText: "Before you can pay" })
  await expect(
    blockers.getByText(/Only 1 of Espresso Tamper 51 mm in stock/),
  ).toBeVisible()
  await expect(
    blockers.getByRole("link", { name: "Back to cart" }),
  ).toBeVisible()
  await expect(
    page.getByRole("button", { name: "Pay and place order" }),
  ).toBeDisabled()
})

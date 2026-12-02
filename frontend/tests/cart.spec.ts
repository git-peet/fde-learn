import { expect, type Page, test } from "@playwright/test"

const API = process.env.VITE_API_URL ?? "http://localhost:8100"
const SEEDED_SLUG = "ethiopia-guji-natural-250g"
const SEEDED_NAME = "Ethiopia Guji Natural 250 g"
const COUPON = "E2E10"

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

test.beforeEach(async ({ page }) => {
  await clearCart(page)
})

test("a product can be added from its detail page and appears in the cart", async ({
  page,
}) => {
  await addProductFromDetail(page, SEEDED_SLUG)

  await page.getByRole("link", { name: /^Cart/ }).click()

  await expect(page.getByRole("heading", { name: "Your cart" })).toBeVisible()
  await expect(page.getByText(SEEDED_NAME)).toBeVisible()
  await expect(page.getByText("€18.90").first()).toBeVisible()
})

test("the header cart count follows the server cart", async ({ page }) => {
  await addProductFromDetail(page, SEEDED_SLUG)

  await expect(page.getByRole("link", { name: /^Cart, 1 item/ })).toBeVisible()
})

test("quantities can be increased and decreased", async ({ page }) => {
  await addProductFromDetail(page, SEEDED_SLUG)
  await page.goto("/cart")

  await page
    .getByRole("button", { name: `Increase quantity of ${SEEDED_NAME}` })
    .click()

  await expect(page.getByText("€37.80").first()).toBeVisible()

  await page
    .getByRole("button", { name: `Decrease quantity of ${SEEDED_NAME}` })
    .click()

  await expect(page.getByText("€18.90").first()).toBeVisible()
})

test("a coupon can be applied and removed", async ({ page }) => {
  await addProductFromDetail(page, SEEDED_SLUG)
  await page.goto("/cart")

  await page.getByLabel("Coupon code").fill(COUPON)
  await page.getByRole("button", { name: "Apply" }).click()

  await expect(
    page.getByText(new RegExp(`Coupon ${COUPON} applied`)),
  ).toBeVisible()
  await expect(page.getByText(/Discount/)).toBeVisible()

  await page.getByRole("button", { name: "Remove coupon" }).click()

  await expect(page.getByText(/Coupon E2E10 applied/)).toHaveCount(0)
  await expect(page.getByLabel("Coupon code")).toBeVisible()
})

test("an unknown coupon is refused", async ({ page }) => {
  await addProductFromDetail(page, SEEDED_SLUG)
  await page.goto("/cart")

  await page.getByLabel("Coupon code").fill("NOPE")
  await page.getByRole("button", { name: "Apply" }).click()

  await expect(page.getByRole("alert")).toContainText(/Unknown coupon code/i)
})

test("a line can be removed and the empty state appears", async ({ page }) => {
  await addProductFromDetail(page, SEEDED_SLUG)
  await page.goto("/cart")

  await page.getByRole("button", { name: `Remove ${SEEDED_NAME}` }).click()

  await expect(page.getByText("Your cart is empty")).toBeVisible()
})

test("a line cannot exceed the available stock", async ({ page }) => {
  // "Electric Grinder Pro" is seeded with stock 1.
  await addProductFromDetail(page, "electric-grinder-pro")
  await page.goto("/cart")

  await expect(
    page.getByRole("button", {
      name: "Increase quantity of Electric Grinder Pro",
    }),
  ).toBeDisabled()
  await expect(page.getByText("only 1 in stock")).toBeVisible()
})

test("a logged-out visitor sees a log-in prompt instead of the cart", async ({
  page,
}) => {
  await page.context().clearCookies()
  await page.evaluate(() => localStorage.removeItem("access_token"))
  await page.goto("/cart")

  await expect(
    page.getByRole("heading", { name: "Log in to see your cart" }),
  ).toBeVisible()
})

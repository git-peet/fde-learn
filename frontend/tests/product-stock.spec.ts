import { expect, type Page, test } from "@playwright/test"

const API = process.env.VITE_API_URL ?? "http://localhost:8100"

const SINGLE_STOCK_SLUG = "electric-grinder-pro"
const MULTI_STOCK_SLUG = "espresso-tamper-51mm"
const MULTI_STOCK_NAME = "Espresso Tamper 51 mm"
const OUT_OF_STOCK_SLUG = "kenya-nyeri-aa-250g"

async function authHeaders(page: Page): Promise<{ Authorization: string }> {
  const token = await page.evaluate(() => localStorage.getItem("access_token"))
  return { Authorization: `Bearer ${token ?? ""}` }
}

async function clearCart(page: Page): Promise<void> {
  await page.goto("/")
  const headers = await authHeaders(page)
  const response = await page.request.get(`${API}/api/v1/cart`, { headers })
  if (!response.ok()) {
    return
  }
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

/**
 * The checkout spec lowers this product's stock while testing conflicts, so the
 * cap assertions set the stock explicitly instead of trusting the seed alone.
 */
async function ensureStock(
  page: Page,
  slug: string,
  target: number,
): Promise<void> {
  const headers = await authHeaders(page)
  const product = await (
    await page.request.get(`${API}/api/v1/products/${slug}`)
  ).json()
  if (product.stock_qty === target) {
    return
  }
  const adjusted = await page.request.post(
    `${API}/api/v1/admin/products/${product.id}/stock`,
    {
      headers,
      data: { delta: target - product.stock_qty, reason: "manual_adjustment" },
    },
  )
  expect(adjusted.ok()).toBeTruthy()
}

async function cartQuantity(page: Page, productName: string): Promise<number> {
  const headers = await authHeaders(page)
  const response = await page.request.get(`${API}/api/v1/cart`, { headers })
  const cart = await response.json()
  const line = (cart.items ?? []).find(
    (item: { name: string }) => item.name === productName,
  )
  return line?.quantity ?? 0
}

test.beforeEach(async ({ page }) => {
  await clearCart(page)
})

test("a single unit of stock disables adding after one click", async ({
  page,
}) => {
  await page.goto(`/products/${SINGLE_STOCK_SLUG}`)

  await expect(page.getByText("1 more can be added.")).toBeVisible()

  await page.getByRole("button", { name: "Add to cart" }).click()

  await expect(page.getByText("Added to cart")).toBeVisible()
  await expect(
    page.getByText("All available stock is already in your cart."),
  ).toBeVisible()
  await expect(page.getByRole("button", { name: "Add to cart" })).toBeDisabled()
  await expect(
    page.getByRole("button", { name: "Increase quantity" }),
  ).toBeDisabled()

  // The cart still holds the line; the page refuses to add a second one.
  await page.getByRole("link", { name: "View cart" }).click()
  await expect(page.getByRole("heading", { name: "Your cart" })).toBeVisible()
  await expect(page.getByText("Electric Grinder Pro")).toBeVisible()

  await page.goto(`/products/${SINGLE_STOCK_SLUG}`)
  await expect(page.getByRole("button", { name: "Add to cart" })).toBeDisabled()
})

test("the quantity control stops at the remaining stock", async ({ page }) => {
  await ensureStock(page, MULTI_STOCK_SLUG, 5)
  await page.goto(`/products/${MULTI_STOCK_SLUG}`)

  await expect(page.getByText("5 more can be added.")).toBeVisible()

  const increase = page.getByRole("button", { name: "Increase quantity" })
  for (let i = 0; i < 4; i += 1) {
    await increase.click()
  }
  await expect(
    page.getByRole("status", { name: "Quantity to add" }),
  ).toHaveText("5")
  await expect(increase).toBeDisabled()

  await page.getByRole("button", { name: "Add to cart" }).click()
  await expect(page.getByText("Added to cart")).toBeVisible()
  await expect(
    page.getByText("All available stock is already in your cart."),
  ).toBeVisible()

  expect(await cartQuantity(page, MULTI_STOCK_NAME)).toBe(5)

  // A sixth unit cannot be requested from this page at all.
  await expect(page.getByRole("button", { name: "Add to cart" })).toBeDisabled()
  await expect(
    page.getByRole("button", { name: "Increase quantity" }),
  ).toBeDisabled()
})

test("adding a chosen quantity still reaches the cart", async ({ page }) => {
  await ensureStock(page, MULTI_STOCK_SLUG, 5)
  await page.goto(`/products/${MULTI_STOCK_SLUG}`)

  await page.getByRole("button", { name: "Increase quantity" }).click()
  await page.getByRole("button", { name: "Add to cart" }).click()

  await expect(page.getByText("Added to cart")).toBeVisible()
  expect(await cartQuantity(page, MULTI_STOCK_NAME)).toBe(2)
  await expect(page.getByText("3 more can be added.")).toBeVisible()
})

test("an out-of-stock product stays disabled", async ({ page }) => {
  await page.goto(`/products/${OUT_OF_STOCK_SLUG}`)

  await expect(page.getByText("Out of stock.")).toBeVisible()
  await expect(page.getByRole("button", { name: "Add to cart" })).toBeDisabled()
})

test.describe("anonymous visitors", () => {
  test.use({ storageState: { cookies: [], origins: [] } })

  test("are asked to log in and never request the cart", async ({ page }) => {
    const cartRequests: string[] = []
    page.on("request", (request) => {
      if (request.url().includes("/api/v1/cart")) {
        cartRequests.push(request.url())
      }
    })

    await page.goto(`/products/${MULTI_STOCK_SLUG}`)

    await expect(
      page.getByRole("link", { name: "Log in to add this to your cart" }),
    ).toBeVisible()
    await expect(page.getByRole("button", { name: "Add to cart" })).toHaveCount(
      0,
    )
    expect(cartRequests).toHaveLength(0)
  })
})

import { test as base, expect, type Page } from "@playwright/test"

import {
  API,
  addToCart,
  createAddress,
  createProduct,
  type OwnedProduct,
  registerShopper,
  removeProduct,
  type Shopper,
  superuserHeaders,
  uniqueSuffix,
} from "./utils/shop"

interface Shop {
  shopper: Shopper
  admin: { Authorization: string }
  product: OwnedProduct
  other: OwnedProduct
}

const test = base.extend<Shop>({
  shopper: async ({ request }, use) => {
    await use(await registerShopper(request, "reviews"))
  },
  admin: async ({ request }, use) => {
    await use(await superuserHeaders(request))
  },
  product: async ({ request, admin }, use) => {
    const product = await createProduct(request, admin, { label: "reviewed" })
    await use(product)
    await removeProduct(request, admin, product.id)
  },
  other: async ({ request, admin }, use) => {
    const product = await createProduct(request, admin, { label: "unreviewed" })
    await use(product)
    await removeProduct(request, admin, product.id)
  },
})

/** Place an order and drive it to delivered through the admin API. */
async function deliveredOrder(
  page: Page,
  shopper: Shopper,
  admin: { Authorization: string },
  productId: string,
): Promise<string> {
  await addToCart(page.request, shopper.headers, productId)
  const addressId = await createAddress(page.request, shopper.headers)
  const checkout = await page.request.post(`${API}/api/v1/checkout`, {
    headers: { ...shopper.headers, "Idempotency-Key": uniqueSuffix() },
    data: {
      address_id: addressId,
      payment_method: "4242424242424242",
    },
  })
  expect(checkout.ok()).toBeTruthy()
  const orderId = (await checkout.json()).order.id

  await expect
    .poll(
      async () => {
        const response = await page.request.get(
          `${API}/api/v1/orders/${orderId}`,
          { headers: shopper.headers },
        )
        return response.ok() ? (await response.json()).status : "missing"
      },
      { timeout: 15_000 },
    )
    .toBe("paid")

  const shipped = await page.request.post(
    `${API}/api/v1/admin/orders/${orderId}/ship`,
    { headers: admin },
  )
  expect(shipped.ok()).toBeTruthy()
  const delivered = await page.request.post(
    `${API}/api/v1/admin/orders/${orderId}/deliver`,
    { headers: admin },
  )
  expect(delivered.ok()).toBeTruthy()
  return orderId
}

test("the empty state renders for a product without reviews", async ({
  page,
  other,
}) => {
  await page.goto(`/products/${other.slug}`)

  await expect(
    page.getByText(
      "No reviews yet. Reviews appear here after a delivered order.",
    ),
  ).toBeVisible()
})

test("a delivered purchase can be reviewed and shows on the product page", async ({
  page,
  shopper,
  admin,
  product,
}) => {
  await page.goto("/")
  await page.evaluate(
    (token: string) => localStorage.setItem("access_token", token),
    shopper.token,
  )
  const orderId = await deliveredOrder(page, shopper, admin, product.id)

  await page.goto(`/orders/${orderId}`)
  await page.getByRole("button", { name: "Write a review" }).click()
  await page
    .getByLabel("Your review", { exact: true })
    .fill("Excellent grinder, quiet and precise.")
  await page.getByRole("button", { name: "Save review" }).click()

  await expect(page.getByText("Review saved")).toBeVisible()

  await page.goto(`/products/${product.slug}`)
  await expect(page.getByText("5.0 out of 5")).toBeVisible()
  await expect(
    page.getByText("Excellent grinder, quiet and precise."),
  ).toBeVisible()
})

test("editing a review updates the aggregate", async ({
  page,
  shopper,
  admin,
  product,
}) => {
  await page.goto("/")
  await page.evaluate(
    (token: string) => localStorage.setItem("access_token", token),
    shopper.token,
  )
  const orderId = await deliveredOrder(page, shopper, admin, product.id)

  await page.goto(`/orders/${orderId}`)
  await page.getByRole("button", { name: "Write a review" }).click()
  await page.getByLabel("Your review", { exact: true }).fill("Good.")
  await page.getByRole("button", { name: "Save review" }).click()
  await expect(page.getByText("Review saved")).toBeVisible()

  await page.getByRole("button", { name: "Edit your review" }).click()
  await page.getByLabel("Rating").click()
  await page.getByRole("option", { name: "3 stars" }).click()
  await page.getByRole("button", { name: "Save review" }).click()
  await expect(page.getByText("Review updated")).toBeVisible()

  await page.goto(`/products/${product.slug}`)
  await expect(page.getByText("3.0 out of 5")).toBeVisible()
  await expect(page.getByText("1 review")).toBeVisible()
})

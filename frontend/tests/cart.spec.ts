import { test as base, expect } from "@playwright/test"

import {
  actAs,
  addFromDetail,
  clearCart,
  createProduct,
  type OwnedProduct,
  registerShopper,
  removeProduct,
  type Shopper,
  superuserHeaders,
} from "./utils/shop"

const COUPON = "E2E10"

type Shop = {
  shopper: Shopper
  admin: { Authorization: string }
  product: OwnedProduct
  single: OwnedProduct
}

// Every spec owns its shopper and its products: a settled payment closes and
// empties the buyer's open cart, so a shared account leaks state between specs.
const test = base.extend<Shop>({
  shopper: async ({ request }, use) => {
    await use(await registerShopper(request, "cart"))
  },
  admin: async ({ request }, use) => {
    await use(await superuserHeaders(request))
  },
  product: async ({ request, admin }, use) => {
    const product = await createProduct(request, admin, { label: "cart" })
    await use(product)
    await removeProduct(request, admin, product.id)
  },
  single: async ({ request, admin }, use) => {
    const product = await createProduct(request, admin, {
      label: "single",
      stock: 1,
    })
    await use(product)
    await removeProduct(request, admin, product.id)
  },
})

test.beforeEach(async ({ page, shopper, product }) => {
  await actAs(page, shopper)
  await clearCart(page.request, shopper.headers)
  void product
})

test("a product can be added from its detail page and appears in the cart", async ({
  page,
  product,
}) => {
  await addFromDetail(page, product.slug)

  await page.getByRole("link", { name: /^Cart/ }).click()

  await expect(page.getByRole("heading", { name: "Your cart" })).toBeVisible()
  await expect(page.getByText(product.name)).toBeVisible()
  await expect(page.getByText("€18.90").first()).toBeVisible()
})

test("the header cart count follows the server cart", async ({
  page,
  product,
}) => {
  await addFromDetail(page, product.slug)

  await expect(page.getByRole("link", { name: /^Cart, 1 item/ })).toBeVisible()
})

test("quantities can be increased and decreased", async ({ page, product }) => {
  await addFromDetail(page, product.slug)
  await page.goto("/cart")

  await page
    .getByRole("button", { name: `Increase quantity of ${product.name}` })
    .click()

  await expect(page.getByText("€37.80").first()).toBeVisible()

  await page
    .getByRole("button", { name: `Decrease quantity of ${product.name}` })
    .click()

  await expect(page.getByText("€18.90").first()).toBeVisible()
})

test("a coupon can be applied and removed", async ({ page, product }) => {
  await addFromDetail(page, product.slug)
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

test("an unknown coupon is refused", async ({ page, product }) => {
  await addFromDetail(page, product.slug)
  await page.goto("/cart")

  await page.getByLabel("Coupon code").fill("NOPE")
  await page.getByRole("button", { name: "Apply" }).click()

  await expect(page.getByRole("alert")).toContainText(/Unknown coupon code/i)
})

test("a line can be removed and the empty state appears", async ({
  page,
  product,
}) => {
  await addFromDetail(page, product.slug)
  await page.goto("/cart")

  await page.getByRole("button", { name: `Remove ${product.name}` }).click()

  await expect(page.getByText("Your cart is empty")).toBeVisible()
})

test("a line cannot exceed the available stock", async ({ page, single }) => {
  await addFromDetail(page, single.slug)
  await page.goto("/cart")

  await expect(
    page.getByRole("button", {
      name: `Increase quantity of ${single.name}`,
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

test("a failure without a server detail shows the call-site wording", async ({
  page,
  product,
}) => {
  await addFromDetail(page, product.slug)
  await page.goto("/cart")
  // The coupon form's own sentence must survive a 500 that carries no detail.
  await page.route("**/api/v1/cart/coupon", async (route) => {
    if (route.request().method() === "POST") {
      await route.fulfill({ status: 500, body: "Internal Server Error" })
      return
    }
    await route.continue()
  })

  await page.getByLabel("Coupon code").fill("BOOM500")
  await page.getByRole("button", { name: "Apply" }).click()

  await expect(page.getByText("The coupon was refused")).toBeVisible()
})

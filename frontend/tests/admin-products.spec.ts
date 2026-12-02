import { expect, test } from "@playwright/test"

const FIRST_PAGE_PRODUCT = "AeroPress Clear"

test("admin products table lists seeded products with stock", async ({
  page,
}) => {
  await page.goto("/admin/products")

  await expect(
    page.getByRole("heading", { name: "Products", level: 1 }),
  ).toBeVisible()
  await expect(page.getByText(/products in the catalogue/)).toBeVisible()
  await expect(
    page.getByRole("cell", { name: new RegExp(FIRST_PAGE_PRODUCT) }).first(),
  ).toBeVisible()
  await expect(
    page.getByRole("button", { name: "Adjust stock" }).first(),
  ).toBeVisible()
})

test("an admin can create a product and adjust its stock", async ({ page }) => {
  const suffix = Date.now().toString(36)
  // The table shows ten rows per page in name order, so the created product
  // is named to sort onto the first page.
  const name = `Aaa Playwright Brewer ${suffix}`
  const slug = `aaa-playwright-brewer-${suffix}`

  await page.goto("/admin/products")

  await page.getByRole("button", { name: "Add Product" }).click()
  // Scope to the dialog: the router devtools also expose labels in dev mode.
  const dialog = page.getByRole("dialog")
  await dialog.getByLabel("Name").fill(name)
  await dialog.getByLabel("Slug").fill(slug)
  await dialog.getByLabel("Description").fill("Created by the admin UI test.")
  await dialog.getByLabel("Price (EUR)").fill("12.50")
  await dialog.getByLabel("Initial stock").fill("7")
  await dialog.getByLabel("Category").click()
  await page.getByRole("option", { name: "Brewers", exact: true }).click()
  await dialog.getByRole("button", { name: "Save" }).click()

  await expect(page.getByText("Product created successfully")).toBeVisible()

  const row = page.getByRole("row").filter({ hasText: name })
  await expect(row).toBeVisible()
  await expect(row.getByRole("cell", { name: "€12.50" })).toBeVisible()

  await row.getByRole("button", { name: "Adjust stock" }).click()
  const stockDialog = page.getByRole("dialog")
  await stockDialog.getByLabel("Change").fill("3")
  await stockDialog.getByRole("button", { name: "Apply" }).click()

  await expect(page.getByText(/Stock is now 10/)).toBeVisible()
  // The dialog closes itself on success, so wait for it to go away.
  await expect(stockDialog).toHaveCount(0)
  await expect(
    page
      .getByRole("row")
      .filter({ hasText: name })
      .getByRole("cell", { name: "10" }),
  ).toBeVisible()
})

test("an impossible stock adjustment is refused", async ({ page }) => {
  await page.goto("/admin/products")

  const row = page
    .getByRole("row")
    .filter({ hasText: FIRST_PAGE_PRODUCT })
    .first()
  await row.getByRole("button", { name: "Adjust stock" }).click()
  await page.getByLabel("Change").fill("-100000")
  await page.getByRole("button", { name: "Apply" }).click()

  await expect(page.getByText(/Something went wrong/i)).toBeVisible()
})

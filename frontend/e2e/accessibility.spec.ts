import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'
import { openDay, signIn, venue, venueName } from './helpers'

async function expectAccessible(page: Page, label: string) {
  const scan = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
    .analyze()
  expect(scan.violations.map(({ id, nodes }) => ({
    id, nodes: nodes.map(({ target, failureSummary }) => ({ target, failureSummary })),
  })), label).toEqual([])
}

test('the mobile filter captures and restores keyboard focus, and the date change preserves it', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 })
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/explore')
  await expect(page.getByRole('heading', { level: 1 })).toBeFocused()
  const filters = page.getByRole('button', { name: 'Filtres', exact: true })
  await filters.focus()
  await page.keyboard.press('Enter')
  const dialog = page.getByRole('dialog', { name: 'Filtres', exact: true })
  await expect(dialog.getByRole('button', { name: 'Fermer', exact: true })).toBeFocused()
  await page.keyboard.press('Shift+Tab')
  await expect(dialog.getByRole('button', { name: 'Effacer les filtres' })).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(dialog.getByRole('button', { name: 'Fermer', exact: true })).toBeFocused()
  expect(await dialog.evaluate((element) => getComputedStyle(element).animationName)).toBe('none')
  await expectAccessible(page, 'mobile filter dialogue')
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  await expect(filters).toBeFocused()

  const resource = await venue(page)
  await page.goto('/resources/' + resource.id + '/book?date=' + openDay(3))
  await expect(page.getByRole('heading', { level: 1, name: 'Choisir un créneau' })).toBeFocused()
  const next = page.getByRole('button', { name: 'Jour suivant' })
  await next.focus()
  await page.keyboard.press('Enter')
  await expect(page).not.toHaveURL(new RegExp('date=' + openDay(3) + '$'))
  await expect(next).toBeFocused()
  await expect(page.getByRole('heading', { level: 1 })).toHaveCSS('transform', 'none')
  expect(await page.locator('.page-arrival').evaluate((element) => getComputedStyle(element).animationName)).toBe('none')
  await expectAccessible(page, 'mobile booking calendar')
})

test('public screens fit four widths and pass automated WCAG A/AA checks', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const resource = await venue(page)
  const routes = [
    { path: '/', title: /Votre espace/ },
    { path: '/explore', title: 'Explorer les espaces' },
    { path: '/resources/' + resource.id, title: venueName },
    { path: '/resources/' + resource.id + '/book?date=' + openDay(3), title: 'Choisir un créneau' },
    { path: '/auth', title: 'Connexion' },
  ]
  for (const { path, title } of routes) {
    await page.goto(path)
    await expect(page.getByRole('heading', { level: 1, name: title })).toBeVisible()
    if (path === '/explore') await expect(page.getByRole('link', { name: venueName, exact: true })).toBeVisible()
    const available = page.getByRole('button', { name: /Disponible$/ }).first()
    if (path.includes('/book?')) await expect(available).toBeVisible()
    for (const width of [360, 768, 1280, 1440]) {
      await page.setViewportSize({ width, height: width === 360 ? 800 : 900 })
      await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth), {
        message: 'Document overflow at ' + width + ' px on ' + path,
      }).toBe(width)
    }
    await expectAccessible(page, path)
  }
})

test('manager tables and lab results pass automated WCAG A/AA checks', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/manager')
  await signIn(page, 'manager')
  await expect(page.getByRole('heading', { name: 'Occupation', exact: true })).toBeVisible()
  await expectAccessible(page, 'manager overview')

  for (const path of ['resources', 'bookings', 'audit']) {
    await page.goto('/manager/' + path)
    await expect(page.getByRole('main').getByRole('table')).toBeVisible()
    await expectAccessible(page, 'manager ' + path)
  }
  await page.goto('/manager/calendar')
  const table = page.getByRole('region', { name: 'Créneaux par ressource' })
  await expect(table).toBeVisible()
  await page.setViewportSize({ width: 360, height: 800 })
  await expect.poll(() => table.evaluate((node) => node.scrollWidth > node.clientWidth)).toBe(true)
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBe(360)
  await expectAccessible(page, 'manager calendar')

  await page.getByRole('link', { name: 'Laboratoire', exact: true }).click()
  await page.getByRole('button', { name: 'Lancer', exact: true }).click()
  await expect(page.getByText('Invariants vérifiés', { exact: true })).toBeVisible()
  await expect(page.locator('.lab-evidence')).toHaveCSS('transform', 'none')
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBe(360)
  await expectAccessible(page, 'mobile lab after real result')
})

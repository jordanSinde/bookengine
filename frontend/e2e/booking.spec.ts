import { execFile } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { promisify } from 'node:util'
import { expect, test } from '@playwright/test'
import { continueBooking, demoPassword, expireFixture, openDay, pickSlot, readHold, signIn, venue, venueName } from './helpers'

test('searches, holds, reloads, registers, confirms, finds and cancels a booking', async ({ page }) => {
  const date = openDay(1)
  await page.goto('/')
  await page.getByLabel('Date', { exact: true }).fill(date)
  await page.getByLabel('Type d’espace').selectOption('MEETING_ROOM')
  await page.getByLabel('Participants').fill('4')
  await page.getByRole('button', { name: 'Rechercher', exact: true }).click()
  await expect(page).toHaveURL(/\/explore\?type=MEETING_ROOM/)
  await expect(page.getByRole('link', { name: 'Réserver ' + venueName, exact: true }))
    .toHaveAttribute('href', new RegExp('/book\\?.*date=' + date))
  await page.getByRole('link', { name: venueName, exact: true }).click()
  await expect(page.getByRole('heading', { level: 1, name: venueName })).toBeFocused()
  await page.getByRole('link', { name: 'Choisir un créneau', exact: true }).click()
  await pickSlot(page)
  await continueBooking(page).click()
  await expect(page).toHaveURL(/\/auth\?next=/)
  await expect(page.getByRole('timer')).toBeVisible()

  const target = new URL(page.url()).searchParams.get('next') ?? ''
  const id = target.split('/').at(-1) ?? ''
  expect(id).toMatch(/^[0-9a-f-]{36}$/)
  const hold = await readHold(page, id)
  await page.reload()
  await expect(page.getByRole('timer')).toBeVisible()
  expect((await readHold(page, id)).expires_at).toBe(hold.expires_at)

  await page.getByRole('button', { name: 'Créer un compte', exact: true }).click()
  await page.getByLabel('Nom complet').fill('Cliente Essai')
  await page.getByLabel('Adresse e-mail', { exact: true }).fill('cliente-parcours@example.invalid')
  await page.getByLabel('Mot de passe', { exact: true }).fill(demoPassword())
  await page.getByRole('button', { name: 'Créer mon compte', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(target + '$'))
  await expect(page.getByRole('timer')).toBeVisible()
  expect((await readHold(page, id)).expires_at).toBe(hold.expires_at)

  for (const width of [360, 768, 1280, 1440]) {
    await page.setViewportSize({ width, height: 900 })
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBe(width)
    await expect(page.getByRole('timer')).toBeVisible()
  }

  const confirming = page.waitForResponse((response) =>
    response.url().endsWith('/api/v1/bookings/confirm/') && response.request().method() === 'POST')
  await page.getByRole('button', { name: 'Confirmer la réservation', exact: true }).click()
  expect((await confirming).status()).toBe(201)
  await expect(page.getByRole('heading', { name: 'Réservation confirmée' })).toBeFocused()
  const receipt = page.getByRole('article', { name: 'Justificatif de réservation' })
  await expect(receipt.getByText(/^BE-[A-F0-9]+$/)).toBeVisible()
  const reference = await receipt.getByText(/^BE-[A-F0-9]+$/).innerText()
  await page.emulateMedia({ media: 'print' })
  await expect(receipt).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Navigation principale' })).toBeHidden()
  await expect(receipt.getByRole('button', { name: 'Imprimer le justificatif' })).toBeHidden()
  await page.emulateMedia({ media: 'screen' })

  await page.getByRole('navigation', { name: 'Navigation principale' }).getByRole('link', { name: 'Mes réservations' }).click()
  await expect(page.getByRole('link', { name: venueName, exact: true })).toBeVisible()
  await page.getByRole('link', { name: 'Voir le détail', exact: true }).click()
  await expect(receipt.getByText(reference, { exact: true })).toBeVisible()
  const cancel = page.getByRole('button', { name: 'Annuler la réservation', exact: true })
  await cancel.focus()
  await page.keyboard.press('Enter')
  const dialog = page.getByRole('dialog', { name: 'Annuler cette réservation ?' })
  await expect(dialog).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  await expect(cancel).toBeFocused()
  await cancel.click()
  await dialog.getByRole('button', { name: 'Confirmer l’annulation' }).click()
  await expect(page.getByRole('heading', { name: 'Réservation annulée' })).toBeVisible()

  await page.getByRole('navigation', { name: 'Navigation principale' }).getByRole('link', { name: 'Mes réservations' }).click()
  await page.getByRole('link', { name: 'Annulées', exact: true }).click()
  await expect(page.getByRole('link', { name: venueName, exact: true })).toBeVisible()
})

test('two browser contexts contest the same PostgreSQL slot', async ({ page, browser, baseURL }) => {
  const secondContext = await browser.newContext({ baseURL })
  try {
    const second = await secondContext.newPage()
    const resource = await venue(page)
    const url = '/resources/' + resource.id + '/book?date=' + openDay(4)
    await Promise.all([page.goto(url), second.goto(url)])
    const labels = await Promise.all([pickSlot(page), pickSlot(second)])
    expect(labels[0]).toBe(labels[1])

    let queued = 0
    let release: () => void = () => {}
    const gate = new Promise<void>((resolve) => { release = resolve })
    for (const tab of [page, second]) {
      await tab.route('**/api/v1/holds/', async (route) => {
        if (++queued === 2) release()
        await gate
        await route.continue()
      })
    }
    const observing = [page, second].map((tab) => tab.waitForResponse((response) =>
      response.url().endsWith('/api/v1/holds/') && response.request().method() === 'POST'))
    await Promise.all([continueBooking(page).click(), continueBooking(second).click()])
    const [first, rival] = await Promise.all(observing)
    const codes = [first.status(), rival.status()]
    expect([...codes].sort()).toEqual([201, 409])
    const [winner, loser] = codes[0] === 201 ? [page, second] : [second, page]
    await expect(winner.getByRole('timer')).toBeVisible()
    await expect(loser.getByRole('alert')).toContainText(/créneau/i)
    await expect(loser.getByRole('button', { name: /Bloqué$/ })).toBeVisible()
    await expect(loser).toHaveURL(new RegExp('date=' + openDay(4)))
  } finally {
    await secondContext.close()
  }
})

test('a PostgreSQL fixture expiry returns the customer to the same calendar date', async ({ page }) => {
  await page.goto('/auth')
  await signIn(page, 'alice')
  await expect(page).toHaveURL(/\/bookings$/)
  const resource = await venue(page)
  const date = openDay(7)
  await page.goto('/resources/' + resource.id + '/book?date=' + date)
  const clock = (await pickSlot(page)).split('\n')[0]
  await continueBooking(page).click()
  await expect(page).toHaveURL(/\/checkout\/[0-9a-f-]{36}$/)
  await expect(page.getByRole('button', { name: 'Confirmer la réservation', exact: true })).toBeEnabled()
  const id = new URL(page.url()).pathname.split('/').at(-1) ?? ''
  const python = process.env.BOOKENGINE_E2E_PYTHON ?? ''
  await promisify(execFile)(python, [fileURLToPath(expireFixture), id])
  expect((await readHold(page, id)).status).toBe('EXPIRED')
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Blocage expiré' })).toBeFocused()
  await expect(page.getByRole('button', { name: 'Confirmer la réservation', exact: true })).toHaveCount(0)
  await page.getByRole('link', { name: 'Revenir au calendrier' }).click()
  await expect(page).toHaveURL(new RegExp('date=' + date))
  await expect(page.getByRole('button', { name: clock + ' Disponible', exact: true })).toBeEnabled()
})

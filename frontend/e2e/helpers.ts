import { expect, type Page } from '@playwright/test'
import { shiftDay, today } from '../src/lib/format'
import type { Hold, Page as ApiPage, Resource } from '../src/lib/api'

export const venueName = 'Salle Akwaba'

export function demoPassword() {
  const password = process.env.DEMO_PASSWORD
  if (!password) throw new Error('The Playwright database has no demo password.')
  return password
}

export function openDay(offset: number) {
  const date = shiftDay(today(), offset)
  return new Date(date + 'T12:00:00Z').getUTCDay() === 0 ? shiftDay(date, 1) : date
}

export async function signIn(page: Page, account: 'alice' | 'manager') {
  await page.getByLabel('Adresse e-mail', { exact: true }).fill(account + '@bookengine.example.invalid')
  await page.getByLabel('Mot de passe', { exact: true }).fill(demoPassword())
  await page.getByRole('button', { name: 'Se connecter', exact: true }).click()
}

export async function venue(page: Page) {
  const response = await page.request.get('/api/v1/resources/?type=MEETING_ROOM')
  expect(response.ok()).toBeTruthy()
  const list: ApiPage<Resource> = await response.json()
  const resource = list.results.find((row) => row.name === venueName)
  if (!resource) throw new Error('The Salle Akwaba demo fixture is missing.')
  return resource
}

export async function readHold(page: Page, id: string) {
  const response = await page.request.get('/api/v1/holds/' + id + '/')
  expect(response.ok()).toBeTruthy()
  return await response.json() as Hold
}

export async function pickSlot(page: Page) {
  const slot = page.getByRole('button', { name: /^\d{2}:\d{2} Disponible$/ }).first()
  await expect(slot).toBeVisible()
  const label = await slot.innerText()
  await slot.click()
  await expect(slot).toHaveAttribute('aria-pressed', 'true')
  return label
}

export const continueBooking = (page: Page) => page.getByRole('button', { name: 'Continuer', exact: true })
export const expireFixture = new URL('./fixture.py', import.meta.url)

import { expect, test } from '@playwright/test'
import { shiftDay, today, weekdays } from '../src/lib/format'
import type { LabResult } from '../src/features/lab/api'
import { signIn } from './helpers'

test('a manager creates a resource and opens its real calendar', async ({ page }) => {
  await page.goto('/manager')
  await signIn(page, 'manager')
  await expect(page.getByRole('heading', { name: 'Vue d’ensemble' })).toBeVisible()
  await page.getByRole('navigation', { name: 'Navigation gestionnaire' })
    .getByRole('link', { name: 'Ressources', exact: true }).click()
  await page.getByRole('link', { name: 'Nouvelle ressource' }).click()
  const name = 'Atelier Essai Bonanjo'
  await page.getByLabel('Nom', { exact: true }).fill(name)
  await page.getByLabel('Identifiant (slug)').fill('atelier-essai-bonanjo')
  await page.getByLabel('Lieu').fill('Douala, Bonanjo')
  await page.getByLabel('Description').fill('Espace de réunion pour le parcours de vérification.')
  await page.getByLabel('Capacité', { exact: true }).fill('12')
  await page.getByLabel('Tarif par heure (FCFA)').fill('7000')
  await page.getByRole('button', { name: 'Créer la ressource' }).click()
  await expect(page.getByRole('heading', { level: 1, name })).toBeVisible()

  const day = shiftDay(today(), 1)
  const weekday = weekdays[(new Date(day + 'T12:00:00Z').getUTCDay() + 6) % 7]
  await page.getByRole('checkbox', { name: weekday, exact: true }).check()
  await page.getByLabel('Début ' + weekday).selectOption('10')
  await page.getByLabel('Fin ' + weekday).selectOption('12')
  await page.getByRole('button', { name: 'Enregistrer les horaires' }).click()
  await expect(page.getByText(/Horaires enregistrés/)).toBeVisible()
  await page.getByRole('link', { name: 'Voir le calendrier' }).click()
  await page.getByLabel('Choisir une date').fill(day)
  await page.getByRole('button', { name: 'Afficher', exact: true }).click()
  await page.getByRole('button', { name: 'Jour', exact: true }).click()
  await expect(page.getByRole('button', { name: new RegExp(name + '.*10:00.*Libre') })).toBeVisible()
})

test('the lab renders measured PostgreSQL results and paginates the trace', async ({ page }) => {
  await page.goto('/lab')
  await signIn(page, 'manager')
  const response = page.waitForResponse((item) =>
    item.url().endsWith('/api/v1/lab/runs/') && item.request().method() === 'POST')
  await page.getByRole('button', { name: 'Lancer', exact: true }).click()
  const completed = await response
  expect(completed.ok()).toBeTruthy()
  const data: LabResult = await completed.json()
  expect(data.status).toBe('passed')
  expect(data.request_count).toBe(11)
  expect(data.counts).toEqual({ success: 2, conflict: 9, error: 0 })
  expect(data.active_allocations).toBe(1)
  expect(data.peak_concurrency).toBeGreaterThan(1)
  await expect(page.getByText('Invariants vérifiés', { exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Attendu et mesuré' })).toBeVisible()
  await page.getByRole('button', { name: 'Suivant', exact: true }).click()
  await expect(page.getByText('Page 2', { exact: true })).toBeVisible()
  await expect(page.getByRole('cell', { name: 'Réservation créée', exact: true })).toBeVisible()
})

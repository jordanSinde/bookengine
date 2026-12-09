import { expect, test, vi } from 'vitest'

test('the same hold keeps its key across module reloads until terminal cleanup', async () => {
  const id = crypto.randomUUID()
  const first = await import('../src/lib/format')
  const key = first.confirmationKey(id)
  expect(first.confirmationKey(id)).toBe(key)
  expect(sessionStorage.getItem('bookengine.confirm.' + id)).toBe(key)

  vi.resetModules()
  const reloaded = await import('../src/lib/format')
  expect(reloaded.confirmationKey(id)).toBe(key)

  reloaded.clearConfirmationKey(id)
  expect(sessionStorage.getItem('bookengine.confirm.' + id)).toBeNull()
  expect(reloaded.confirmationKey(id)).not.toBe(key)
  reloaded.clearConfirmationKey(id)
})

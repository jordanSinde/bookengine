import { act, render, screen, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { HoldTimer, useHoldClock } from '../src/components/booking'
import type { TimedHold } from '../src/lib/api'

const initial: TimedHold = {
  observedAt: 0,
  hold: {
    id: 'hold', resource_id: 'venue', resource_name: 'Salle Akwaba', slot_id: 'slot',
    starts_at: '2030-04-02T08:00:00Z', ends_at: '2030-04-02T09:00:00Z',
    price_xaf: 6500, booking_id: null, status: 'HELD',
    server_now: '2030-04-01T12:00:00Z', expires_at: '2030-04-01T12:01:01Z',
  },
}

function Clock({ sample }: { sample: TimedHold }) {
  return <HoldTimer milliseconds={useHoldClock(sample)} />
}

test('counts from the server deadline and announces only the final minute and expiry', () => {
  vi.useFakeTimers({ toFake: ['performance', 'setInterval', 'clearInterval'] })
  render(<Clock sample={initial} />)
  expect(screen.getByRole('timer')).toHaveTextContent('01:01')
  const announcement = screen.getByRole('status')
  expect(announcement).toBeEmptyDOMElement()

  act(() => vi.advanceTimersByTime(1000))
  expect(screen.getByRole('timer')).toHaveTextContent('01:00')
  expect(announcement).toHaveTextContent('Il reste moins d’une minute.')
  act(() => vi.advanceTimersByTime(1000))
  expect(screen.getByRole('timer')).toHaveTextContent('00:59')
  expect(screen.getByRole('status')).toBe(announcement)
  expect(announcement).toHaveTextContent('Il reste moins d’une minute.')

  act(() => vi.advanceTimersByTime(60_000))
  expect(screen.getByRole('timer')).toHaveTextContent('00:00')
  expect(screen.getByRole('progressbar')).toHaveValue(0)
  expect(announcement).toHaveTextContent('Le blocage a expiré.')
})

test('a refreshed server sample keeps the original expiry', () => {
  vi.useFakeTimers({ toFake: ['performance', 'setInterval', 'clearInterval'] })
  const { rerender, container } = render(<Clock sample={initial} />)
  act(() => vi.advanceTimersByTime(30_000))
  const timer = within(container).getByRole('timer')
  expect(timer).toHaveTextContent('00:31')

  rerender(<Clock sample={{
    observedAt: performance.now(),
    hold: { ...initial.hold, server_now: '2030-04-01T12:00:30Z' },
  }} />)
  expect(timer).toHaveTextContent('00:31')
})

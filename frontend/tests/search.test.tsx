import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { FilterPanel, SearchBar, searchValues } from '../src/features/search'
import { shiftDay, today } from '../src/lib/format'

test('an hour without a date is rejected and the correction sends structured criteria', async () => {
  const onSearch = vi.fn()
  const user = userEvent.setup()
  render(<SearchBar onSearch={onSearch} />)
  await user.selectOptions(screen.getByLabelText('Type d’espace'), 'MEETING_ROOM')
  await user.selectOptions(screen.getByLabelText('Heure de début'), '09:00')
  await user.click(screen.getByRole('button', { name: 'Rechercher' }))
  const date = screen.getByLabelText('Date', { exact: true })
  expect(date).toHaveAttribute('aria-invalid', 'true')
  expect(date).toHaveAccessibleDescription('Choisissez une date pour filtrer par heure.')
  expect(onSearch).not.toHaveBeenCalled()

  const day = shiftDay(today(), 1)
  await user.type(date, day)
  await user.type(screen.getByLabelText('Participants'), '4')
  await user.click(screen.getByRole('button', { name: 'Rechercher' }))
  expect(onSearch.mock.calls[0][0].toString()).toBe(
    'type=MEETING_ROOM&date=' + day + '&start=09%3A00&capacity=4',
  )
})

test('editing expanded filters keeps the sort and sends each selected equipment', async () => {
  const user = userEvent.setup()
  const update = vi.fn()
  render(<FilterPanel params={new URLSearchParams('sort=-price_xaf&equipment=wifi&capacity=6')} update={update} />)
  const filter = within(screen.getByRole('complementary', { name: 'Filtres de recherche' }))
  expect(filter.getByRole('checkbox', { name: 'Wi-Fi' })).toBeChecked()
  expect(filter.getByLabelText('Participants')).toHaveValue(6)
  await user.click(filter.getByRole('checkbox', { name: /^Écran$/ }))
  await user.click(filter.getByRole('button', { name: 'Appliquer les filtres' }))
  const sent = update.mock.calls[0][0] as URLSearchParams
  expect(sent.getAll('equipment')).toEqual(['wifi', 'ecran'])
  expect(sent.get('sort')).toBe('-price_xaf')
  expect(searchValues(new URLSearchParams('capacity=-1')).capacity).toBe('')
})

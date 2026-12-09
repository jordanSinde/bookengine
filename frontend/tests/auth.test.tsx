import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { expect, test, vi } from 'vitest'
import { AuthPage } from '../src/features/checkout'
import { api, ApiError, messageFor } from '../src/lib/api'

test('a server registration error is bound to its field while the global error is announced', async () => {
  vi.spyOn(api, 'me').mockResolvedValue(null)
  vi.spyOn(api, 'currentHold').mockResolvedValue(null)
  const signIn = vi.spyOn(api, 'signIn').mockRejectedValue(new ApiError(400, {
    code: 'INVALID_INPUT', message: 'Certains champs sont invalides.',
    fields: { email: ['Cette adresse est déjà utilisée.'] },
  }))
  const user = userEvent.setup()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })
  render(<QueryClientProvider client={queryClient}>
    <MemoryRouter initialEntries={['/auth?mode=register']}><AuthPage /></MemoryRouter>
  </QueryClientProvider>)

  const email = screen.getByLabelText('Adresse e-mail', { exact: true })
  await user.type(screen.getByLabelText('Nom complet'), 'Marie Bassa')
  await user.type(email, 'marie@example.invalid')
  await user.type(screen.getByLabelText('Mot de passe'), 'Example-Strong-Password')
  await user.click(screen.getByRole('button', { name: /^Créer mon compte$/ }))

  expect(await screen.findByRole('alert')).toHaveTextContent('Certains champs sont invalides.')
  expect(email).toHaveAttribute('aria-invalid', 'true')
  expect(email).toHaveAccessibleDescription('Cette adresse est déjà utilisée.')
  expect(email).toHaveAccessibleName('Adresse e-mail')
  expect(signIn).toHaveBeenCalledOnce()
})

test('an offline network error offers a specific recovery message', () => {
  vi.spyOn(window.navigator, 'onLine', 'get').mockReturnValue(false)
  expect(messageFor(new ApiError(0))).toContain('hors connexion')
})

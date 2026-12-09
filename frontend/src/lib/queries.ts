import { useQuery, type QueryClient } from '@tanstack/react-query'
import { api } from './api'

export const userKey = ['account'] as const
export const currentHoldKey = ['current-hold'] as const
export const holdKey = (id: string) => ['hold', id] as const

export const useUser = () => useQuery({ queryKey: userKey, queryFn: ({ signal }) => api.me(signal), staleTime: 0 })
export const useCurrentHold = (enabled = true) => useQuery({
  queryKey: currentHoldKey, queryFn: ({ signal }) => api.currentHold(signal),
  enabled, staleTime: 0, networkMode: 'always',
})
export const useHold = (id: string) => useQuery({
  queryKey: holdKey(id), queryFn: ({ signal }) => api.hold(id, signal),
  enabled: Boolean(id), staleTime: 0, networkMode: 'always',
})
export const useResource = (id: string) => useQuery({
  queryKey: ['resource', id], queryFn: ({ signal }) => api.resource(id, signal), enabled: Boolean(id),
})
export const useSlots = (id: string, date: string, enabled = true) => useQuery({
  queryKey: ['slots', id, date], queryFn: ({ signal }) => api.slots(id, date, signal),
  enabled: enabled && Boolean(id), staleTime: 0, refetchInterval: 15_000,
})
export const invalidateAvailability = (client: QueryClient) => Promise.all([
  client.invalidateQueries({ queryKey: ['slots'] }),
  client.invalidateQueries({ queryKey: ['resources'] }),
  client.invalidateQueries({ queryKey: currentHoldKey }),
])
export function clearSessionQueries(client: QueryClient) {
  for (const root of ['hold', 'current-hold', 'booking', 'bookings', 'slots', 'manager', 'lab-access']) {
    client.removeQueries({ queryKey: [root] })
  }
}

import { useQuery } from '@tanstack/react-query'
import { ApiError, request, writeApi } from '../../lib/api'

export const scenarios = {
  last_slot: {
    label: 'Dernier créneau',
    description: 'Chaque participant a sa propre session. Tous visent le même créneau, puis le gagnant confirme sa réservation.',
    parallel: true,
  },
  double_confirmation: {
    label: 'Double confirmation',
    description: 'Plusieurs demandes confirment le même blocage avec une clé d’idempotence commune.',
    parallel: true,
  },
  expiration: {
    label: 'Reprise après expiration',
    description: 'Deux participants se succèdent sur le créneau. Le laboratoire avance l’échéance de la première fixture pour vérifier la reprise sans worker.',
    parallel: false,
  },
  cancellation: {
    label: 'Annulation et nouvelle réservation',
    description: 'Un participant réserve puis annule. Un second réserve le même créneau et la première réservation reste dans l’historique.',
    parallel: false,
  },
} as const

export type Scenario = keyof typeof scenarios
export type Outcome = 'success' | 'conflict' | 'error'
export type Attempt = {
  participant: number
  operation: 'hold' | 'confirm' | 'cancel'
  outcome: Outcome
  code: string
  started_ms: number | null
  duration_ms: number | null
}
export interface LabResult {
  id: string
  scenario: Scenario
  status: 'passed' | 'failed' | 'timeout'
  participants: number
  request_count: number
  peak_concurrency: number
  max_wave_size: number
  active_allocations: number
  elapsed_ms: number
  p50_ms: number | null
  p95_ms: number | null
  counts: Record<Outcome, number>
  checks: { code: string; expected: number; measured: number; passed: boolean }[]
  attempts: Attempt[]
}

export function useLabAccess(userId: number) {
  return useQuery({
    queryKey: ['lab-access', userId],
    queryFn: async ({ signal }) => {
      try {
        const result = await request<{ enabled: boolean }>('/lab/runs/', { signal })
        return result.enabled ? 'allowed' : 'disabled'
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) return 'disabled'
        if (error instanceof ApiError && error.status === 403) return 'forbidden'
        throw error
      }
    },
    retry: false,
  })
}

export const launchLab = (payload: { scenario: Scenario; participants: number }) =>
  writeApi<LabResult>('/lab/runs/', 'POST', payload)

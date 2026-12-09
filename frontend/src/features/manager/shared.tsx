import { useQuery, type QueryClient } from '@tanstack/react-query'
import { CalendarDays, ChevronLeft, ChevronRight } from 'lucide-react'
import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { useOutletContext, useSearchParams } from 'react-router'
import { EmptyState, Failure, Loading, Pagination } from '../../components/ui'
import { ApiError, type Page, type User } from '../../lib/api'
import { dateLabel, shiftDay, today } from '../../lib/format'
import { invalidateAvailability } from '../../lib/queries'
import { resourceOptions, type ResourceOption } from './api'

export const number = new Intl.NumberFormat('fr-FR')
export const percent = new Intl.NumberFormat('fr-FR', { style: 'percent', maximumFractionDigits: 2 })
export const localStamp = new Intl.DateTimeFormat('fr-FR', {
  dateStyle: 'short', timeStyle: 'short', timeZone: 'Africa/Douala',
})

export const useManager = () => useOutletContext<User>()
export const managerKey = (id: number, ...parts: readonly unknown[]) => ['manager', id, ...parts] as const
export function useResourceOptions() {
  const { id } = useManager()
  return useQuery({ queryKey: managerKey(id, 'resource-options'), queryFn: ({ signal }) => resourceOptions(signal) })
}
export function refreshManager(client: QueryClient, userId: number, resourceId?: string) {
  void client.invalidateQueries({ queryKey: managerKey(userId) })
  void invalidateAvailability(client)
  if (resourceId) void client.invalidateQueries({ queryKey: ['resource', resourceId] })
}

export function ManagerHeading({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    heading.current?.focus({ preventScroll: true })
    document.title = title + ' · BookEngine'
    window.scrollTo(0, 0)
  }, [title])
  return <header className="manager-heading page-arrival" key={title}>
    <div><h1 ref={heading} tabIndex={-1}>{title}</h1>{children && <p>{children}</p>}</div>
    {action}
  </header>
}

export function ResourceOptions({ options, selected }: { options: ResourceOption[]; selected?: string }) {
  const items = selected && !options.some((item) => item.id === selected)
    ? [{ id: selected, name: 'Ressource sélectionnée', is_active: true }, ...options]
    : options
  return <><option value="">Toutes les ressources</option>{items.map((item) =>
    <option value={item.id} key={item.id}>{item.name}{item.is_active ? '' : ' (inactive)'}</option>)}</>
}

export function cleanParams(data: FormData, omit: string[] = []) {
  const params = new URLSearchParams()
  for (const [name, value] of data) {
    if (typeof value === 'string' && value.trim() && !omit.includes(name)) params.set(name, value.trim())
  }
  return params
}

export function useManagerSearch() {
  const [params, setParams] = useSearchParams()
  const rawPage = Number(params.get('page'))
  const page = Number.isSafeInteger(rawPage) && rawPage > 0 ? rawPage : 1
  function paginate(next: number) {
    const query = new URLSearchParams(params)
    if (next > 1) query.set('page', String(next))
    else query.delete('page')
    setParams(query)
  }
  return { params, setParams, page, paginate }
}

type Column<T> = { label: string; cell: (row: T) => ReactNode; numeric?: boolean }
export function DataTable<T extends { id: string }>({ name, columns, rows }: {
  name: string; columns: Column<T>[]; rows: T[]
}) {
  return <div className="manager-table-scroll" role="region" aria-label={name} tabIndex={0}>
    <table className="manager-table">
      <caption className="sr-only">{name}</caption>
      <thead><tr>{columns.map((column) => <th scope="col" key={column.label} className={column.numeric ? 'numeric' : undefined}>{column.label}</th>)}</tr></thead>
      <tbody>{rows.map((row) => <tr key={row.id}>{columns.map((column) => <td key={column.label} className={column.numeric ? 'numeric' : undefined}>{column.cell(row)}</td>)}</tr>)}</tbody>
    </table>
  </div>
}

export function TablePanel<T extends { id: string }>({ title, query, page, onPage, columns, empty }: {
  title: string
  query: { data: Page<T> | undefined; isPending: boolean; isError: boolean; error: unknown; refetch: () => unknown }
  page: number
  onPage: (page: number) => void
  columns: Column<T>[]
  empty: string
}) {
  return <section className="manager-panel list-panel" aria-label={title}>
    {query.isPending && <Loading label={'Chargement · ' + title} className="manager-skeleton" />}
    {query.isError && <Failure error={query.error} retry={() => {
      if (page > 1 && query.error instanceof ApiError && query.error.status === 404) onPage(1)
      else void query.refetch()
    }} />}
    {query.data && <>
      <div className="manager-table-summary" aria-live="polite">{number.format(query.data.count)} résultat{query.data.count === 1 ? '' : 's'}</div>
      {query.data.results.length > 0
        ? <DataTable name={title} columns={columns} rows={query.data.results} />
        : <EmptyState title={empty} message="Modifiez les filtres pour élargir la recherche." />}
      <Pagination page={page} previous={Boolean(query.data.previous)} next={Boolean(query.data.next)} change={onPage} />
    </>}
  </section>
}

const datePattern = /^\d{4}-\d{2}-\d{2}$/
export function isDay(value: string) {
  if (!datePattern.test(value) || value < '1900-01-01' || value > '9999-11-30') return false
  return Number.isFinite(Date.parse(value + 'T12:00:00Z')) && shiftDay(value, 0) === value
}
export function localDay(value: string | null) {
  return value && isDay(value) ? value : today()
}

export function periodLabel(start: string, end: string) {
  return start === end ? dateLabel(start) : 'Du ' + dateLabel(start) + ' au ' + dateLabel(end)
}

export function PeriodToolbar({ start, end, resource, options, optionsProblem, onApply }: {
  start: string; end: string; resource: string; options: ResourceOption[]
  optionsProblem?: ReactNode; onApply: (start: string, end: string, resource: string) => void
}) {
  const [problem, setProblem] = useState('')
  const id = useId()
  return <div className="manager-filter-panel">
    <form key={start + end + resource} className="manager-filter-row" onSubmit={(event) => {
      event.preventDefault()
      const data = new FormData(event.currentTarget)
      const from = String(data.get('start_date') ?? '')
      const to = String(data.get('end_date') ?? '')
      if (!isDay(from) || !isDay(to) || from > to || to > shiftDay(from, 30)) {
        setProblem('Choisissez une période de 1 à 31 jours inclus.')
        return
      }
      setProblem('')
      onApply(from, to, String(data.get('resource_id') ?? ''))
    }} noValidate>
      <label className="field"><span>Début de période</span><input type="date" name="start_date" defaultValue={start} aria-describedby={problem ? id : undefined} /></label>
      <label className="field"><span>Fin de période</span><input type="date" name="end_date" defaultValue={end} aria-describedby={problem ? id : undefined} /></label>
      <label className="field"><span id={id + 'resource'}>Ressource</span><select name="resource_id" aria-labelledby={id + 'resource'} defaultValue={resource}><ResourceOptions options={options} selected={resource} /></select></label>
      <button className="button secondary" type="submit"><CalendarDays size={17} aria-hidden="true" /> Appliquer</button>
    </form>
    {problem && <p id={id} className="field-error" role="alert">{problem}</p>}
    {optionsProblem}
  </div>
}

export function PeriodButtons({ onMove, label, previous = true, next = true }: {
  onMove: (direction: -1 | 1) => void; label: string; previous?: boolean; next?: boolean
}) {
  return <div className="manager-period-buttons">
    <button className="icon-button" type="button" disabled={!previous} aria-label="Période précédente" onClick={() => onMove(-1)}><ChevronLeft size={20} /></button>
    <span>{label}</span>
    <button className="icon-button" type="button" disabled={!next} aria-label="Période suivante" onClick={() => onMove(1)}><ChevronRight size={20} /></button>
  </div>
}

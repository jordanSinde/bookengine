import { useQuery } from '@tanstack/react-query'
import { Activity, ArrowUpRight, CalendarCheck, CalendarX, TriangleAlert, Warehouse } from 'lucide-react'
import { Link, useSearchParams } from 'react-router'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { EmptyState, Failure, Loading } from '../../components/ui'
import { shiftDay, today } from '../../lib/format'
import { managerApi } from './api'
import { isDay, localDay, ManagerHeading, managerKey, number, percent, periodLabel, PeriodToolbar, useManager, useResourceOptions } from './shared'

export function ManagerOverview() {
  const { id } = useManager()
  const [search, setSearch] = useSearchParams()
  const start = localDay(search.get('start_date') ?? today())
  const requestedEnd = search.get('end_date')
  const end = requestedEnd && isDay(requestedEnd) && requestedEnd >= start && requestedEnd <= shiftDay(start, 30)
    ? requestedEnd : shiftDay(start, 6)
  const resource = search.get('resource_id') ?? ''
  const params = new URLSearchParams({ start_date: start, end_date: end })
  if (resource) params.set('resource_id', resource)
  const options = useResourceOptions()
  const stats = useQuery({
    queryKey: managerKey(id, 'stats', params.toString()),
    queryFn: ({ signal }) => managerApi.stats(params, signal),
  })
  const data = stats.data
  const capacity = data ? [
    { label: 'Créneaux ouverts', total: data.open_slots },
    { label: 'Créneaux occupés', total: data.occupied_slots },
  ] : []
  return <>
    <ManagerHeading title="Vue d’ensemble" action={<Link className="button secondary" to={'/manager/calendar?date=' + start + (resource ? '&resource_id=' + encodeURIComponent(resource) : '')}>Voir le calendrier <ArrowUpRight size={17} aria-hidden="true" /></Link>}>
      Suivez les réservations et l’occupation de vos espaces.
    </ManagerHeading>
    <PeriodToolbar start={start} end={end} resource={resource} options={options.data ?? []}
      optionsProblem={options.isError && <Failure error={options.error} retry={() => void options.refetch()} />}
      onApply={(from, to, selected) => setSearch({ start_date: from, end_date: to, ...(selected ? { resource_id: selected } : {}) })} />
    {stats.isPending && <Loading label="Chargement des indicateurs" className="manager-skeleton" />}
    {stats.isError && <Failure error={stats.error} retry={() => void stats.refetch()} />}
    {data && <>
      <section className="manager-metrics" aria-label="Indicateurs">
        {[
          { label: 'Confirmées', total: data.confirmed, icon: CalendarCheck },
          { label: 'Annulations', total: data.cancelled, icon: CalendarX },
          { label: 'Ressources actives', total: data.active_resources, icon: Warehouse },
          { label: 'Conflits', total: data.booking_conflicts, icon: TriangleAlert },
        ].map(({ label, total, icon: Icon }) => <div className="manager-metric" key={label}>
          <div><span>{label}</span><Icon size={18} aria-hidden="true" /></div><strong>{number.format(total)}</strong>
        </div>)}
      </section>
      <section className="manager-panel manager-occupancy" aria-labelledby="occupancy-title">
        <div className="manager-occupancy-summary">
          <Activity size={22} aria-hidden="true" />
          <h2 id="occupancy-title">Occupation</h2>
          <p className="muted">{periodLabel(data.start_date, data.end_date)}</p>
          <strong>{data.occupancy_rate === null ? '—' : percent.format(Number(data.occupancy_rate) / 100)}</strong>
          <p>{number.format(data.occupied_slots)} créneau{data.occupied_slots === 1 ? '' : 'x'} occupé{data.occupied_slots === 1 ? '' : 's'} sur {number.format(data.open_slots)} ouverts</p>
        </div>
        {data.open_slots === 0 && data.occupied_slots === 0
          ? <EmptyState title="Aucun créneau ouvert" message="Sélectionnez une autre période ou ressource." />
          : <div className="manager-chart" role="group" aria-label="Comparaison des créneaux ouverts et occupés">
            <ResponsiveContainer width="100%" height={210} minWidth={0}>
              <BarChart data={capacity} margin={{ top: 12, right: 12, left: 0, bottom: 4 }}>
                <CartesianGrid vertical={false} stroke="var(--border)" />
                <XAxis dataKey="label" tickLine={false} axisLine={false} tick={{ fill: 'var(--muted)', fontSize: 12 }} />
                <YAxis width={45} allowDecimals={false} tickLine={false} axisLine={false} tick={{ fill: 'var(--muted)', fontSize: 12 }} />
                <Tooltip cursor={{ fill: 'var(--primary-soft)' }} formatter={(value) => number.format(Number(value))} />
                <Bar dataKey="total" name="Créneaux" fill="var(--primary)" radius={[4, 4, 0, 0]} maxBarSize={56} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>}
      </section>
    </>}
  </>
}

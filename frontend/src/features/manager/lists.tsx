import { useQuery } from '@tanstack/react-query'
import { ArrowUpRight, Plus, Search } from 'lucide-react'
import { Link } from 'react-router'
import { BookingStatus } from '../../components/booking'
import { Failure } from '../../components/ui'
import { resourceTypes } from '../../lib/api'
import { dateLabel, hoursLabel, money, typeLabels } from '../../lib/format'
import { eventLabels, managerApi } from './api'
import { cleanParams, localStamp, ManagerHeading, managerKey, ResourceOptions, TablePanel, useManager, useManagerSearch, useResourceOptions } from './shared'

export function eventName(type: string) {
  return eventLabels[type as keyof typeof eventLabels] ?? type
}

const resultLabels: Record<string, string> = { SUCCESS: 'Succès', CONFLICT: 'Conflit', IGNORED: 'Ignoré', ERROR: 'Erreur' }
export function eventResult(result: string) {
  return resultLabels[result] ?? (result || '—')
}

function Filters({ path, children, onSubmit, values }: {
  path: string; children: React.ReactNode; onSubmit: (value: URLSearchParams) => void; values: URLSearchParams
}) {
  const key = new URLSearchParams(values)
  key.delete('page')
  return <form key={key.toString()} className="manager-filter-panel manager-filter-row" onSubmit={(event) => {
    event.preventDefault()
    onSubmit(cleanParams(new FormData(event.currentTarget)))
  }}>
    {children}
    <div className="manager-filter-actions">
      <button className="button secondary" type="submit"><Search size={17} aria-hidden="true" /> Filtrer</button>
      {key.size > 0 && <Link className="text-action" to={path}>Effacer</Link>}
    </div>
  </form>
}

export function ManagerResources() {
  const { id } = useManager()
  const { params, setParams, page, paginate } = useManagerSearch()
  const query = useQuery({
    queryKey: managerKey(id, 'resources', params.toString()),
    queryFn: ({ signal }) => managerApi.resources(params, signal),
  })
  return <>
    <ManagerHeading title="Ressources" action={<Link className="button primary" to="/manager/resources/new"><Plus size={19} aria-hidden="true" /> Nouvelle ressource</Link>}>
      Gérez les espaces, leurs tarifs et leurs horaires.
    </ManagerHeading>
    <Filters path="/manager/resources" values={params} onSubmit={setParams}>
      <label className="field manager-search-field"><span>Recherche</span><input type="search" name="search" defaultValue={params.get('search') ?? ''} placeholder="Nom ou lieu" /></label>
      <label className="field"><span>Type</span><select aria-label="Type" name="type" defaultValue={params.get('type') ?? ''}>
        <option value="">Tous les types</option>{resourceTypes.map((type) => <option key={type} value={type}>{typeLabels[type]}</option>)}
      </select></label>
      <label className="field"><span>Statut</span><select aria-label="Statut" name="is_active" defaultValue={params.get('is_active') ?? ''}>
        <option value="">Tous les statuts</option><option value="true">Active</option><option value="false">Inactive</option>
      </select></label>
    </Filters>
    <TablePanel title="Liste des ressources" query={query} page={page} onPage={paginate} empty="Aucune ressource"
      columns={[
        { label: 'Ressource', cell: (item) => <><Link className="manager-row-link" to={'/manager/resources/' + item.id}>{item.name}</Link><small>{item.location}</small></> },
        { label: 'Type', cell: (item) => typeLabels[item.type] },
        { label: 'Capacité', numeric: true, cell: (item) => item.capacity },
        { label: 'Tarif par heure', numeric: true, cell: (item) => money(item.price_xaf) },
        { label: 'Statut', cell: (item) => <span className={'manager-pill ' + (item.is_active ? 'active' : 'inactive')}>{item.is_active ? 'Active' : 'Inactive'}</span> },
        { label: 'Action', cell: (item) => <Link className="manager-action-link" aria-label={'Modifier ' + item.name} to={'/manager/resources/' + item.id}>Modifier <ArrowUpRight size={15} aria-hidden="true" /></Link> },
      ]} />
  </>
}

export function ManagerBookings() {
  const { id } = useManager()
  const { params, setParams, page, paginate } = useManagerSearch()
  const options = useResourceOptions()
  const query = useQuery({
    queryKey: managerKey(id, 'bookings', params.toString()),
    queryFn: ({ signal }) => managerApi.bookings(params, signal),
  })
  return <>
    <ManagerHeading title="Réservations">Retrouvez une réservation par client, référence ou créneau.</ManagerHeading>
    <Filters path="/manager/bookings" values={params} onSubmit={setParams}>
      <label className="field"><span>Recherche</span><input type="search" name="search" defaultValue={params.get('search') ?? ''} placeholder="Client, référence, espace" /></label>
      <label className="field"><span>Référence</span><input name="reference" defaultValue={params.get('reference') ?? ''} placeholder="BE-…" /></label>
      <label className="field"><span>Client</span><input name="client" defaultValue={params.get('client') ?? ''} placeholder="Nom ou e-mail" /></label>
      <label className="field"><span>Ressource</span><select aria-label="Ressource" name="resource_id" defaultValue={params.get('resource_id') ?? ''}><ResourceOptions options={options.data ?? []} selected={params.get('resource_id') ?? ''} /></select></label>
      <label className="field"><span>Date du créneau</span><input type="date" name="date" defaultValue={params.get('date') ?? ''} /></label>
      <label className="field"><span>Statut</span><select aria-label="Statut" name="status" defaultValue={params.get('status') ?? ''}>
        <option value="">Tous les statuts</option><option value="CONFIRMED">Confirmée</option><option value="COMPLETED">Terminée</option><option value="CANCELLED">Annulée</option>
      </select></label>
    </Filters>
    {options.isError && <Failure error={options.error} retry={() => void options.refetch()} />}
    <TablePanel title="Liste des réservations" query={query} page={page} onPage={paginate} empty="Aucune réservation"
      columns={[
        { label: 'Référence', cell: (item) => <Link className="manager-row-link" to={'/manager/bookings/' + item.id}>{item.reference}</Link> },
        { label: 'Client', cell: (item) => <>{item.client_name}<small>{item.client_email}</small></> },
        { label: 'Ressource', cell: (item) => item.resource_name },
        { label: 'Créneau', cell: (item) => <>{dateLabel(item.starts_at)}<small>{hoursLabel(item.starts_at, item.ends_at)}</small></> },
        { label: 'Statut', cell: (item) => <BookingStatus status={item.status} /> },
        { label: 'Total', numeric: true, cell: (item) => money(item.price_xaf) },
      ]} />
  </>
}

export function ManagerAudit() {
  const { id } = useManager()
  const { params, setParams, page, paginate } = useManagerSearch()
  const options = useResourceOptions()
  const names = new Map(options.data?.map((resource) => [resource.id, resource.name]))
  const query = useQuery({
    queryKey: managerKey(id, 'audit', params.toString()),
    queryFn: ({ signal }) => managerApi.audit(params, signal),
  })
  return <>
    <ManagerHeading title="Journal d’audit">Consultez les événements de réservation et les actions de gestion.</ManagerHeading>
    <Filters path="/manager/audit" values={params} onSubmit={setParams}>
      <label className="field"><span>Date de l’événement</span><input type="date" name="date" defaultValue={params.get('date') ?? ''} /></label>
      <label className="field"><span>Type d’événement</span><select aria-label="Type d’événement" name="type" defaultValue={params.get('type') ?? ''}>
        <option value="">Tous les événements</option>{Object.entries(eventLabels).map(([type, label]) => <option value={type} key={type}>{label}</option>)}
      </select></label>
      <label className="field"><span>Ressource</span><select aria-label="Ressource" name="resource_id" defaultValue={params.get('resource_id') ?? ''}>
        <ResourceOptions options={options.data ?? []} selected={params.get('resource_id') ?? ''} />
      </select></label>
    </Filters>
    {options.isError && <Failure error={options.error} retry={() => void options.refetch()} />}
    <TablePanel title="Événements d’audit" query={query} page={page} onPage={paginate} empty="Aucun événement"
      columns={[
        { label: 'Date et heure', cell: (item) => <time dateTime={item.created_at}>{localStamp.format(new Date(item.created_at))}</time> },
        { label: 'Événement', cell: (item) => <strong>{eventName(item.type)}</strong> },
        { label: 'Ressource', cell: (item) => item.resource_id ? <Link className="manager-row-link" to={'/manager/resources/' + item.resource_id}>{names.get(item.resource_id) ?? 'Voir la ressource'}</Link> : '—' },
        { label: 'Réservation', cell: (item) => item.booking_id ? <Link className="manager-row-link" to={'/manager/bookings/' + item.booking_id}>Voir la réservation</Link> : '—' },
        { label: 'Résultat', cell: (item) => eventResult(item.result) },
        { label: 'Corrélation', cell: (item) => <code>{item.correlation_id || '—'}</code> },
      ]} />
  </>
}

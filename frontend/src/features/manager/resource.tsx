import * as Dialog from '@radix-ui/react-dialog'
import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowUpRight, Plus, Trash2 } from 'lucide-react'
import { cloneElement, useId, useState, type ReactElement } from 'react'
import { useFieldArray, useForm } from 'react-hook-form'
import { Link, useLocation, useNavigate, useParams } from 'react-router'
import { z } from 'zod'
import { BackLink, DialogPanel, EmptyState, Failure, Loading } from '../../components/ui'
import { ApiError, resourceTypes } from '../../lib/api'
import { dateLabel, hoursLabel, hourValue, shiftDay, today, typeLabels, weekdays } from '../../lib/format'
import { managerApi, type ManagerResource, type ResourcePayload, type ScheduleRow } from './api'
import { ManagerHeading, managerKey, refreshManager, useManager } from './shared'

const identifier = /^[a-zA-Z0-9_-]+$/
const imagePath = /^(?:[a-zA-Z0-9_-]+\/)*[a-zA-Z0-9_-]+\.(?:jpg|jpeg|png|webp|avif)$/
const splitEquipment = (value: string) => value.split(',').map((part) => part.trim()).filter(Boolean)
const integer = (min: number) => z.string().refine(
  (value) => /^\d+$/.test(value) && Number(value) >= min && Number(value) <= 2_147_483_647,
  'Saisissez un entier entre ' + min + ' et 2 147 483 647.',
)
const resourceSchema = z.object({
  name: z.string().trim().min(1, 'Indiquez le nom.').max(150),
  slug: z.string().trim().max(160).regex(identifier, 'Utilisez des lettres, chiffres, tirets ou caractères de soulignement.'),
  type: z.enum(resourceTypes),
  description: z.string().trim().min(1, 'Décrivez la ressource.').max(4000),
  location: z.string().trim().min(1, 'Indiquez le lieu.').max(200),
  capacity: integer(1),
  price_xaf: integer(0),
  equipment: z.string().refine((value) => {
    const equipment = splitEquipment(value)
    return equipment.length <= 20 && equipment.every((part) => part.length <= 40 && identifier.test(part))
  }, 'Indiquez au plus 20 identifiants de 40 caractères, séparés par des virgules.'),
  images: z.array(z.object({
    path: z.string().trim().max(255).regex(imagePath, 'Indiquez le chemin relatif d’une image locale.'),
    alt: z.string().trim().min(1, 'Décrivez l’image.').max(200),
  })).max(10),
})
type ResourceForm = z.infer<typeof resourceSchema>

function resourceValues(resource?: ManagerResource): ResourceForm {
  return {
    name: resource?.name ?? '',
    slug: resource?.slug ?? '',
    type: resource?.type ?? resourceTypes[0],
    description: resource?.description ?? '',
    location: resource?.location ?? '',
    capacity: resource ? String(resource.capacity) : '1',
    price_xaf: resource ? String(resource.price_xaf) : '0',
    equipment: resource?.equipment.join(', ') ?? '',
    images: resource?.images.map(({ path, alt }) => ({ path, alt })) ?? [],
  }
}

function FormField({ label, error, hint, children, wide = false }: {
  label: string
  error?: string
  hint?: string
  children: ReactElement<{ id?: string; 'aria-describedby'?: string }>
  wide?: boolean
}) {
  const id = useId()
  const description = [hint ? id + '-hint' : '', error ? id + '-error' : ''].filter(Boolean).join(' ') || undefined
  return <div className={'field manager-textarea' + (wide ? ' manager-form-wide' : '')}>
    <label htmlFor={id}>{label}</label>
    {cloneElement(children, { id, 'aria-describedby': description })}
    {hint && <small className="muted" id={id + '-hint'}>{hint}</small>}
    {error && <small className="field-error" id={id + '-error'} role="alert">{error}</small>}
  </div>
}

function errorMessages(value: unknown): string[] {
  if (typeof value === 'string') return [value]
  if (value !== null && typeof value === 'object') return Object.values(value).flatMap(errorMessages)
  return []
}

function ResourceEditor({ resource }: { resource?: ManagerResource }) {
  const { id } = useManager()
  const client = useQueryClient()
  const navigate = useNavigate()
  const imagesId = useId()
  const form = useForm<ResourceForm>({ resolver: zodResolver(resourceSchema), defaultValues: resourceValues(resource), mode: 'onSubmit' })
  const images = useFieldArray({ control: form.control, name: 'images' })
  const { errors, dirtyFields, isDirty } = form.formState
  const save = useMutation({
    mutationFn: (values: ResourceForm) => {
      const payload: Omit<ResourcePayload, 'is_active'> = {
        ...values,
        capacity: Number(values.capacity),
        price_xaf: Number(values.price_xaf),
        equipment: splitEquipment(values.equipment),
        images: values.images.map((photo, position) => ({ ...photo, position })),
      }
      if (!resource) return managerApi.createResource({ ...payload, is_active: true })
      const patch = Object.fromEntries(Object.entries(payload).filter(([key]) => dirtyFields[key as keyof ResourceForm]))
      return managerApi.updateResource(resource.id, patch)
    },
    onSuccess: (saved) => {
      client.setQueryData(managerKey(id, 'resource', saved.id), saved)
      form.reset(resourceValues(saved))
      refreshManager(client, id, saved.id)
      if (!resource) navigate('/manager/resources/' + saved.id, { replace: true, state: { created: true } })
    },
    onError: (error) => {
      if (!(error instanceof ApiError)) return
      const fields = error.body.fields ?? {}
      for (const name of Object.keys(resourceValues()) as (keyof ResourceForm)[]) {
        const message = errorMessages(fields[name]).join(' ')
        if (message) form.setError(name, { type: 'server', message })
      }
    },
  })
  return <form className="manager-panel manager-inset manager-form-panel" noValidate onSubmit={form.handleSubmit((values) => save.mutate(values))}>
    <h2>Informations de la ressource</h2>
    <fieldset className="manager-form-grid" disabled={save.isPending} aria-label="Champs de la ressource">
      <FormField label="Nom" error={errors.name?.message}><input {...form.register('name')} aria-invalid={Boolean(errors.name)} maxLength={150} /></FormField>
      <FormField label="Identifiant (slug)" error={errors.slug?.message}><input {...form.register('slug')} aria-invalid={Boolean(errors.slug)} maxLength={160} placeholder="salle-bonanjo" /></FormField>
      <FormField label="Type" error={errors.type?.message}><select {...form.register('type')} aria-invalid={Boolean(errors.type)}>
        {resourceTypes.map((type) => <option key={type} value={type}>{typeLabels[type]}</option>)}
      </select></FormField>
      <FormField label="Lieu" error={errors.location?.message}><input {...form.register('location')} aria-invalid={Boolean(errors.location)} maxLength={200} /></FormField>
      <FormField label="Capacité" error={errors.capacity?.message}><input {...form.register('capacity')} aria-invalid={Boolean(errors.capacity)} type="number" min={1} step={1} /></FormField>
      <FormField label="Tarif par heure (FCFA)" error={errors.price_xaf?.message}><input {...form.register('price_xaf')} aria-invalid={Boolean(errors.price_xaf)} type="number" min={0} step={1} /></FormField>
      <FormField label="Description" error={errors.description?.message} wide><textarea {...form.register('description')} aria-invalid={Boolean(errors.description)} rows={4} maxLength={4000} /></FormField>
      <FormField label="Équipements" error={errors.equipment?.message} hint="Identifiants séparés par des virgules, par exemple wifi, ecran." wide>
        <input {...form.register('equipment')} aria-invalid={Boolean(errors.equipment)} />
      </FormField>
    </fieldset>
    <fieldset className="manager-images" disabled={save.isPending}>
      <legend>Photos locales</legend>
      <p className="muted">Indiquez le chemin d’une image déjà disponible dans le projet. L’ordre des lignes définit l’ordre d’affichage.</p>
      <datalist id={imagesId}>
        {['meeting', 'cowork', 'event', 'sport'].map((asset) => <option key={asset} value={'demo/' + asset + '.jpg'} />)}
      </datalist>
      {images.fields.map((photo, index) => <div className="manager-image-row" key={photo.id}>
        <FormField label={'Chemin de la photo ' + (index + 1)} error={errors.images?.[index]?.path?.message}>
          <input {...form.register(`images.${index}.path`)} list={imagesId} aria-invalid={Boolean(errors.images?.[index]?.path)} maxLength={255} placeholder="demo/meeting.jpg" />
        </FormField>
        <FormField label={'Texte alternatif ' + (index + 1)} error={errors.images?.[index]?.alt?.message}>
          <input {...form.register(`images.${index}.alt`)} aria-invalid={Boolean(errors.images?.[index]?.alt)} maxLength={200} />
        </FormField>
        <button className="icon-button" type="button" aria-label={'Retirer la photo ' + (index + 1)} onClick={() => images.remove(index)}><Trash2 size={17} /></button>
      </div>)}
      {errors.images?.message && <p className="field-error" role="alert">{errors.images.message}</p>}
      {images.fields.length < 10 && <button className="text-action" type="button" onClick={() => images.append({ path: '', alt: '' })}><Plus size={18} aria-hidden="true" /> Ajouter une photo</button>}
    </fieldset>
    {save.isError && <Failure error={save.error} />}
    {save.isSuccess && !isDirty && <p className="manager-success" role="status">Informations enregistrées.</p>}
    <div className="manager-form-actions">
      <button className="button primary" type="submit" disabled={save.isPending || Boolean(resource && !isDirty)}>
        {save.isPending ? 'Enregistrement…' : resource ? 'Enregistrer les informations' : 'Créer la ressource'}
      </button>
    </div>
  </form>
}

function ResourceAvailability({ resource }: { resource: ManagerResource }) {
  const { id } = useManager()
  const client = useQueryClient()
  const [open, setOpen] = useState(false)
  const update = useMutation({
    mutationFn: (active: boolean) => managerApi.updateResource(resource.id, { is_active: active }),
    onSuccess: (saved) => {
      client.setQueryData(managerKey(id, 'resource', saved.id), saved)
      refreshManager(client, id, saved.id)
      setOpen(false)
    },
    onError: () => refreshManager(client, id, resource.id),
  })
  const action = resource.is_active ? 'Désactiver' : 'Réactiver'
  return <section className="manager-panel manager-inset">
    <h2>Statut</h2>
    <p><span className={'manager-pill ' + (resource.is_active ? 'active' : 'inactive')}>{resource.is_active ? 'Active' : 'Inactive'}</span></p>
    <Dialog.Root open={open} onOpenChange={(next) => {
      if (update.isPending) return
      if (next) update.reset()
      setOpen(next)
    }}>
      <Dialog.Trigger asChild><button className={'button secondary' + (resource.is_active ? ' danger-text' : '')}>{action} la ressource</button></Dialog.Trigger>
      <DialogPanel title={action + ' cette ressource ?'} description={resource.is_active
        ? 'L’espace disparaîtra du catalogue public. Son historique de réservation restera consultable.'
        : 'L’espace redeviendra visible dans le catalogue. Ses horaires déterminent les créneaux réservables.'}>
        {update.isError && <Failure error={update.error} />}
        <div className="dialog-actions">
          <Dialog.Close asChild><button className="button secondary" disabled={update.isPending}>Retour</button></Dialog.Close>
          <button className={'button ' + (resource.is_active ? 'destructive' : 'primary')} disabled={update.isPending} onClick={() => update.mutate(!resource.is_active)}>
            {update.isPending ? 'Mise à jour…' : 'Confirmer'}
          </button>
        </div>
      </DialogPanel>
    </Dialog.Root>
    {update.isSuccess && <p className="manager-success" role="status">Statut mis à jour.</p>}
  </section>
}

type EditableDay = ScheduleRow & { enabled: boolean }
const hours = Array.from({ length: 25 }, (_, index) => index)

function scheduleDays(rows: ScheduleRow[]): EditableDay[] {
  return weekdays.map((_, weekday) => {
    const row = rows.find((item) => item.weekday === weekday)
    return row ? { ...row, enabled: true } : { weekday, enabled: false, start_hour: 8, end_hour: 17 }
  })
}

function ScheduleEditor({ resource }: { resource: ManagerResource }) {
  const { id } = useManager()
  const client = useQueryClient()
  const [rows, setRows] = useState(() => scheduleDays(resource.weekly_schedule))
  const [validation, setValidation] = useState('')
  const [modified, setModified] = useState(false)
  const save = useMutation({
    mutationFn: (intervals: ScheduleRow[]) => managerApi.updateSchedule(resource.id, intervals),
    onSuccess: (saved) => {
      client.setQueryData<ManagerResource>(managerKey(id, 'resource', resource.id), (previous) =>
        previous && { ...previous, weekly_schedule: saved.weekly_schedule })
      setRows(scheduleDays(saved.weekly_schedule))
      setModified(false)
      refreshManager(client, id, resource.id)
    },
    onError: () => refreshManager(client, id, resource.id),
  })
  function change(weekday: number, patch: Partial<EditableDay>) {
    setRows((current) => current.map((row) => row.weekday === weekday ? { ...row, ...patch } : row))
    setModified(true)
    setValidation('')
  }
  return <form className="manager-panel manager-inset manager-form-panel" onSubmit={(event) => {
    event.preventDefault()
    const badDay = rows.find((row) => row.enabled && row.end_hour <= row.start_hour)
    if (badDay) {
      setValidation(weekdays[badDay.weekday] + ' · L’heure de fin doit suivre l’heure de début.')
      return
    }
    save.mutate(rows.filter((row) => row.enabled).map(({ weekday, start_hour, end_hour }) => ({ weekday, start_hour, end_hour })))
  }}>
    <h2>Horaires hebdomadaires</h2>
    <p className="muted">Un intervalle par jour, en heure de Douala.</p>
    <div className="manager-schedule"><div className="manager-schedule-head" aria-hidden="true"><span>Jour</span><span>Début</span><span>Fin</span></div>
      {rows.map((row) => <div className="manager-schedule-row" key={row.weekday}>
        <label><input type="checkbox" checked={row.enabled} disabled={save.isPending} onChange={(event) => change(row.weekday, { enabled: event.target.checked })} />
          {weekdays[row.weekday]}</label>
        <select aria-label={'Début ' + weekdays[row.weekday]} value={row.start_hour} disabled={!row.enabled || save.isPending}
          onChange={(event) => change(row.weekday, { start_hour: Number(event.target.value) })}>
          {hours.slice(0, 24).map((hour) => <option key={hour} value={hour}>{hourValue(hour)}</option>)}
        </select>
        <select aria-label={'Fin ' + weekdays[row.weekday]} value={row.end_hour} disabled={!row.enabled || save.isPending}
          onChange={(event) => change(row.weekday, { end_hour: Number(event.target.value) })}>
          {hours.slice(1).map((hour) => <option key={hour} value={hour}>{hourValue(hour)}</option>)}
        </select>
      </div>)}
    </div>
    {validation && <p className="field-error" role="alert">{validation}</p>}
    {save.isError && <Failure error={save.error} />}
    {save.isSuccess && !modified && <p className="manager-success" role="status">Horaires enregistrés. {save.data.slots_created} créneau(x) créé(s).</p>}
    <div className="manager-form-actions"><button className="button primary" type="submit" disabled={!modified || save.isPending}>{save.isPending ? 'Enregistrement…' : 'Enregistrer les horaires'}</button></div>
  </form>
}

function UpcomingSlots({ resource }: { resource: ManagerResource }) {
  const { id } = useManager()
  const day = today()
  const params = new URLSearchParams({ start_date: day, end_date: shiftDay(day, 6), resource_id: resource.id })
  const calendar = useQuery({
    queryKey: managerKey(id, 'calendar', params.toString()),
    queryFn: ({ signal }) => managerApi.calendar(params, signal),
  })
  const slots = calendar.data?.resources[0]?.slots.filter((slot) => slot.state === 'AVAILABLE').slice(0, 5) ?? []
  return <section className="manager-panel manager-inset">
    <h2>Prochains créneaux libres</h2>
    {calendar.isPending && <Loading label="Chargement des prochains créneaux" />}
    {calendar.isError && <Failure error={calendar.error} retry={() => void calendar.refetch()} />}
    {calendar.data && (slots.length ? <ul className="manager-upcoming">{slots.map((slot) => <li key={slot.id}>
      <strong>{hoursLabel(slot.starts_at, slot.ends_at)}</strong><span>{dateLabel(slot.starts_at)}</span>
    </li>)}</ul> : <p className="muted">Aucun créneau libre dans les sept prochains jours.</p>)}
    <Link className="manager-action-link" to={'/manager/calendar?resource_id=' + resource.id}>Voir le calendrier <ArrowUpRight size={16} aria-hidden="true" /></Link>
  </section>
}

export function ManagerNewResource() {
  return <>
    <BackLink to="/manager/resources">Toutes les ressources</BackLink>
    <ManagerHeading title="Nouvelle ressource">Renseignez les informations qui figureront dans le catalogue.</ManagerHeading>
    <ResourceEditor />
  </>
}

export function ManagerResourcePage() {
  const { resourceId = '' } = useParams()
  const { state } = useLocation()
  const { id } = useManager()
  const resource = useQuery({
    queryKey: managerKey(id, 'resource', resourceId),
    queryFn: ({ signal }) => managerApi.resource(resourceId, signal),
  })
  return <>
    <BackLink to="/manager/resources">Toutes les ressources</BackLink>
    <ManagerHeading title={resource.data?.name ?? 'Détail de la ressource'} />
    {state?.created && <p className="manager-success manager-creation" role="status">Ressource créée. Renseignez ses horaires pour ouvrir les créneaux.</p>}
    {resource.isPending && <Loading label="Chargement de la ressource" className="manager-skeleton" />}
    {resource.isError && (resource.error instanceof ApiError && resource.error.status === 404
      ? <EmptyState title="Ressource introuvable" />
      : <Failure error={resource.error} retry={() => void resource.refetch()} />)}
    {resource.data && <div className="manager-detail-grid" key={resource.data.id}>
      <div className="manager-detail-aside"><ResourceEditor resource={resource.data} /><ScheduleEditor resource={resource.data} /></div>
      <div className="manager-detail-aside"><ResourceAvailability resource={resource.data} /><UpcomingSlots resource={resource.data} /></div>
    </div>}
  </>
}

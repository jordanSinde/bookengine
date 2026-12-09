import { zodResolver } from '@hookform/resolvers/zod'
import * as Dialog from '@radix-ui/react-dialog'
import { CalendarDays, Clock3, MapPin, Search, SlidersHorizontal, UsersRound } from 'lucide-react'
import { useId, useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { DialogPanel } from '../components/ui'
import { resourceTypes } from '../lib/api'
import { equipmentLabels, hourValue, lastDay, today, typeLabels, validDay } from '../lib/format'

const numeric = (min: number, label: string) => z.string().refine(
  (value) => !value || (/^\d+$/.test(value) && Number(value) >= min && Number(value) <= 2_147_483_647),
  label,
)
const searchSchema = z.object({
  type: z.enum(['', ...resourceTypes]),
  date: z.string().refine((value) => !value || validDay(value), 'Choisissez une date dans les 30 prochains jours.'),
  start: z.string().regex(/^(?:(?:[01]\d|2[0-3]):00)?$/, 'Choisissez une heure entière.'),
  end: z.string().regex(/^(?:(?:[01]\d|2[0-4]):00)?$/, 'Choisissez une heure entière.'),
  capacity: numeric(1, 'Indiquez un nombre de personnes supérieur à zéro.'),
  min_price: numeric(0, 'Indiquez un prix entier positif ou nul.'),
  max_price: numeric(0, 'Indiquez un prix entier positif ou nul.'),
  equipment: z.array(z.string().regex(/^[a-zA-Z0-9_-]{1,40}$/)).max(20),
}).superRefine((data, context) => {
  if ((data.start || data.end) && !data.date) {
    context.addIssue({ code: 'custom', path: ['date'], message: 'Choisissez une date pour filtrer par heure.' })
  }
  if (data.end && (!data.start || data.end <= data.start)) {
    context.addIssue({ code: 'custom', path: ['end'], message: 'La fin doit suivre l’heure de début.' })
  }
  if (data.min_price && data.max_price && Number(data.min_price) > Number(data.max_price)) {
    context.addIssue({ code: 'custom', path: ['max_price'], message: 'Le maximum doit couvrir le minimum.' })
  }
})
type SearchValues = z.infer<typeof searchSchema>
const defaultValues: SearchValues = {
  type: '', date: '', start: '', end: '', capacity: '', min_price: '', max_price: '', equipment: [],
}

export function searchValues(params: URLSearchParams) {
  const candidate = {
    ...Object.fromEntries(Object.keys(defaultValues).map((key) => [key, params.get(key) ?? ''])),
    equipment: params.getAll('equipment'),
  }
  const result = searchSchema.safeParse(candidate)
  return result.success ? result.data : defaultValues
}

export function searchParams(values: SearchValues, sort = '') {
  const params = new URLSearchParams()
  const { equipment, ...fields } = values
  for (const [name, value] of Object.entries(fields)) {
    if (value) params.set(name, value)
  }
  for (const value of equipment) params.append('equipment', value)
  if (sort && sort !== 'name') params.set('sort', sort)
  return params
}

const hours = Array.from({ length: 24 }, (_, hour) => hourValue(hour))

function SearchForm({ initial, onSearch, expanded = false }: {
  initial: SearchValues; onSearch: (values: SearchValues) => void; expanded?: boolean
}) {
  const uid = useId()
  const { register, handleSubmit, formState: { errors } } = useForm<SearchValues>({
    resolver: zodResolver(searchSchema), defaultValues: initial,
  })
  function error(name: keyof SearchValues) {
    return errors[name]?.message ? <small className="field-error" id={uid + name}>{errors[name]?.message}</small> : null
  }
  const invalid = (name: keyof SearchValues) => ({
    'aria-labelledby': uid + 'label-' + name,
    'aria-invalid': Boolean(errors[name]), 'aria-describedby': errors[name] ? uid + name : undefined,
  })

  return <form className={expanded ? 'search-form filter-form' : 'search-form quick-search'} onSubmit={handleSubmit(onSearch)} noValidate>
    <label className="field"><span id={uid + 'label-type'}><MapPin aria-hidden="true" size={16} /> Type d’espace</span>
      <select {...register('type')} {...invalid('type')}>
        <option value="">{expanded ? 'Tous les espaces' : 'Tous les types'}</option>
        {resourceTypes.map((type) => <option key={type} value={type}>{typeLabels[type]}</option>)}
      </select>{error('type')}
    </label>
    <label className="field"><span id={uid + 'label-date'}><CalendarDays aria-hidden="true" size={16} /> Date</span>
      <input type="date" min={today()} max={lastDay()} {...register('date')} {...invalid('date')} />{error('date')}
    </label>
    <label className="field"><span id={uid + 'label-start'}><Clock3 aria-hidden="true" size={16} /> Heure de début</span>
      <select {...register('start')} {...invalid('start')}><option value="">{expanded ? 'Toute la journée' : 'Toute heure'}</option>
        {hours.map((hour) => <option key={hour}>{hour}</option>)}
      </select>{error('start')}
    </label>
    {expanded && <label className="field"><span id={uid + 'label-end'}>Heure de fin</span>
      <select {...register('end')} {...invalid('end')}><option value="">Facultative</option>
        {[...hours.slice(1), '24:00'].map((hour) => <option key={hour}>{hour}</option>)}
      </select>{error('end')}
    </label>}
    <label className="field"><span id={uid + 'label-capacity'}><UsersRound aria-hidden="true" size={16} /> Participants</span>
      <input type="number" min="1" step="1" placeholder="Ex. 4" {...register('capacity')} {...invalid('capacity')} />{error('capacity')}
    </label>
    {expanded && <>
      <fieldset className="price-filters"><legend>Prix par heure en XAF</legend>
        <label className="field"><span id={uid + 'label-min_price'}>Minimum</span><input type="number" min="0" placeholder="0" {...register('min_price')} {...invalid('min_price')} />{error('min_price')}</label>
        <label className="field"><span id={uid + 'label-max_price'}>Maximum</span><input type="number" min="0" placeholder="Libre" {...register('max_price')} {...invalid('max_price')} />{error('max_price')}</label>
      </fieldset>
      <fieldset className="equipment-filters"><legend>Équipements</legend>
        {Object.entries(equipmentLabels).map(([value, label]) => <label key={value} className="check-field">
          <input type="checkbox" value={value} {...register('equipment')} /> {label}
        </label>)}
      </fieldset>
    </>}
    <button className="button primary search-submit" type="submit"><Search size={19} aria-hidden="true" />{expanded ? 'Appliquer les filtres' : 'Rechercher'}</button>
  </form>
}

export function SearchBar({ onSearch }: { onSearch: (params: URLSearchParams) => void }) {
  return <SearchForm initial={defaultValues} onSearch={(values) => onSearch(searchParams(values))} />
}

export function FilterPanel({ params, update }: { params: URLSearchParams; update: (p: URLSearchParams) => void }) {
  const [open, setOpen] = useState(false)
  const initial = searchValues(params)
  function apply(values: SearchValues) {
    update(searchParams(values, params.get('sort') ?? ''))
    setOpen(false)
  }
  const formKey = JSON.stringify(initial)
  return <>
    <aside className="filter-aside" aria-label="Filtres de recherche">
      <div className="filter-title"><h2>Filtres</h2><button className="text-action" onClick={() => update(new URLSearchParams())}>Effacer</button></div>
      <SearchForm key={formKey} initial={initial} onSearch={apply} expanded />
    </aside>
    <div className="mobile-filters">
      <Dialog.Root open={open} onOpenChange={setOpen}>
        <Dialog.Trigger asChild><button className="button secondary"><SlidersHorizontal size={17} aria-hidden="true" /> Filtres</button></Dialog.Trigger>
        <DialogPanel title="Filtres" description="Affinez la recherche de créneaux d’une heure." sheet>
          <SearchForm key={formKey} initial={initial} onSearch={apply} expanded />
          <button className="text-action" onClick={() => { update(new URLSearchParams()); setOpen(false) }}>Effacer les filtres</button>
        </DialogPanel>
      </Dialog.Root>
    </div>
  </>
}

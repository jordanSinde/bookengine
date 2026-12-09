import { useQuery } from '@tanstack/react-query'
import { ArrowDown, ArrowRight, MapPin, UsersRound } from 'lucide-react'
import { motion, useReducedMotion } from 'motion/react'
import { useLayoutEffect, useRef } from 'react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router'
import { BackLink, EmptyState, Failure, Loading, PageHeading, Pagination } from '../components/ui'
import { CancellationPolicy, ResourceCard, ResourceGallery } from '../components/resources'
import { api, ApiError } from '../lib/api'
import { dateLabel, equipmentLabel, hourValue, money, timeLabel, today, typeLabels, validDay, weekdays } from '../lib/format'
import { useResource, useSlots } from '../lib/queries'
import { FilterPanel, SearchBar } from './search'

const landingMotion = { initial: { opacity: 0, y: 14 }, animate: { opacity: 1, y: 0 } }

export function HomePage() {
  const navigate = useNavigate()
  const reduceMotion = useReducedMotion()
  const heading = useRef<HTMLHeadingElement>(null)
  useLayoutEffect(() => {
    heading.current?.focus({ preventScroll: true })
  }, [])
  const entrance = reduceMotion ? { initial: false as const } : landingMotion
  const reveal = (y: number) => reduceMotion ? false as const : { y }
  const selection = useQuery({
    queryKey: ['resources', 'selection'],
    queryFn: ({ signal }) => api.resources('page_size=12', signal),
  })
  const types = new Set<string>()
  const featured = selection.data?.results.filter((resource) => {
    if (resource.type === 'PRIVATE_COWORKING' || types.has(resource.type)) return false
    types.add(resource.type)
    return true
  }).slice(0, 3)

  return <>
    <section className="landing" aria-labelledby="landing-title">
      <div className="container">
        <div className="landing-ticket">
          <div className="landing-copy">
            <motion.h1 ref={heading} id="landing-title" tabIndex={-1} initial={reveal(8)} animate={{ y: 0 }} transition={{ duration: .35 }}>Votre espace, <span>à l’heure.</span></motion.h1>
            <motion.p className="hero-description" {...entrance} transition={{ duration: .42, delay: .085 }}>Salles de réunion, coworking, terrains et lieux événementiels. Réservez un créneau d’une heure à Douala.</motion.p>
            <motion.a className="landing-jump" href="#recherche" {...entrance} transition={{ duration: .42, delay: .13 }}><ArrowDown size={17} aria-hidden="true" /> Trouver mon créneau</motion.a>
          </div>
          <motion.figure className="landing-figure" initial={reduceMotion ? false : { opacity: .8, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: .5 }}>
            <img src="/demo/cowork.jpg" alt="Illustration d’un espace de coworking à Douala" width="960" height="640" fetchPriority="high" />
            <figcaption><span>Studio Mboa</span><span>Bonapriso, Douala</span></figcaption>
          </motion.figure>
        </div>
        <motion.div id="recherche" tabIndex={-1} className="search-ticket" {...entrance} transition={{ duration: .45, delay: .16 }}>
          <SearchBar onSearch={(params) => navigate('/explore' + (params.size ? '?' + params : ''))} />
        </motion.div>
      </div>
    </section>
    <section className="container landing-section" aria-labelledby="selection-title">
      <motion.div className="section-heading" initial={reveal(16)} whileInView={{ y: 0 }} viewport={{ once: true }}>
        <div><h2 id="selection-title">Espaces à découvrir</h2><p>Des lieux pour travailler, se retrouver ou jouer.</p></div>
        <Link className="button secondary" to="/explore">Voir tous les espaces <ArrowRight size={17} aria-hidden="true" /></Link>
      </motion.div>
      {selection.isPending && <div className="catalog-grid">{[1, 2, 3].map((item) => <Loading key={item} className="card-skeleton" />)}</div>}
      {selection.isError && <Failure error={selection.error} retry={() => void selection.refetch()} />}
      {featured?.length === 0 && <EmptyState title="Le catalogue est vide" message="Les espaces apparaîtront ici dès leur publication." />}
      {featured && featured.length > 0 && <div className="catalog-grid">
        {featured.map((item, index) => <motion.div key={item.id} initial={reveal(18)} whileInView={{ y: 0 }}
          transition={{ duration: .35, delay: Math.min(index, 2) * .05 }} viewport={{ once: true }}><ResourceCard resource={item} /></motion.div>)}
      </div>}
    </section>
    <section className="container landing-section booking-guide" aria-labelledby="guide-title">
      <div className="guide-inner">
        <motion.h2 id="guide-title" initial={reveal(10)} whileInView={{ y: 0 }} viewport={{ once: true }}>Réserver en<br /> trois étapes</motion.h2>
        <div className="guide-list">
          <motion.article initial={reveal(12)} whileInView={{ y: 0 }} viewport={{ once: true }}><h3>Choisissez votre heure</h3><p>Comparez les espaces et leurs créneaux disponibles.</p></motion.article>
          <motion.article initial={reveal(12)} whileInView={{ y: 0 }} transition={{ delay: .06 }} viewport={{ once: true }}><h3>Bloquez le créneau</h3><p>Vous disposez de cinq minutes pour vous connecter et vérifier votre réservation.</p></motion.article>
          <motion.article initial={reveal(12)} whileInView={{ y: 0 }} transition={{ delay: .12 }} viewport={{ once: true }}><h3>Confirmez</h3><p>Retrouvez votre référence et votre justificatif dans votre compte.</p></motion.article>
        </div>
      </div>
    </section>
  </>
}

export function ExplorePage() {
  const [params, setParams] = useSearchParams()
  const requestedPage = Number(params.get('page'))
  const page = Number.isInteger(requestedPage) && requestedPage > 0 ? requestedPage : 1
  const resources = useQuery({
    queryKey: ['resources', params.toString()],
    queryFn: ({ signal }) => api.resources(params.toString(), signal),
  })

  function sort(value: string) {
    const next = new URLSearchParams(params)
    next.delete('page')
    if (value === 'name') next.delete('sort')
    else next.set('sort', value)
    setParams(next)
  }
  function goTo(newPage: number) {
    const next = new URLSearchParams(params)
    if (newPage === 1) next.delete('page')
    else next.set('page', String(newPage))
    setParams(next)
    document.querySelector<HTMLElement>('.catalog-results')?.focus()
  }

  return <div className="container page-content catalog-page">
    <PageHeading title="Explorer les espaces">Comparez les lieux et trouvez un créneau d’une heure à Douala.</PageHeading>
    <div className="catalog-layout">
      <FilterPanel params={params} update={setParams} />
      <div className="catalog-results" tabIndex={-1}>
        <div className="results-bar">
          <p aria-live="polite">{resources.data ? resources.data.count + (resources.data.count === 1 ? ' espace' : ' espaces') : 'Résultats'}</p>
          <label className="sort-field"><span>Trier par</span><select aria-label="Trier par" value={params.get('sort') ?? 'name'} onChange={(event) => sort(event.target.value)}>
            <option value="name">Nom</option><option value="price_xaf">Prix croissant</option><option value="-price_xaf">Prix décroissant</option>
            <option value="capacity">Capacité croissante</option><option value="-capacity">Capacité décroissante</option>
          </select></label>
        </div>
        {resources.isPending && <div className="catalog-grid compact-grid">{[1, 2, 3].map((item) => <Loading key={item} className="card-skeleton" />)}</div>}
        {resources.isError && <Failure error={resources.error} retry={() => {
          if (page > 1 && resources.error instanceof ApiError && resources.error.status === 404) goTo(1)
          else void resources.refetch()
        }} />}
        {resources.data?.results.length === 0 && <EmptyState title="Aucun espace trouvé" message="Élargissez les filtres ou choisissez une autre date."
          action={<button className="button secondary" onClick={() => setParams(new URLSearchParams())}>Effacer les filtres</button>} />}
        {resources.data && resources.data.results.length > 0 && <>
          <div className="catalog-grid compact-grid">{resources.data.results.map((item) => <ResourceCard key={item.id} resource={item} search={params.size ? '?' + params : ''} compact />)}</div>
          <Pagination page={page} previous={Boolean(resources.data.previous)} next={Boolean(resources.data.next)} change={goTo} />
        </>}
      </div>
    </div>
  </div>
}

export function ResourcePage() {
  const { id = '' } = useParams()
  const { search } = useLocation()
  const params = new URLSearchParams(search)
  const selectedDay = params.get('date') ?? ''
  const day = validDay(selectedDay) ? selectedDay : today()
  const resource = useResource(id)
  const slots = useSlots(id, day, resource.isSuccess)
  const book = '/resources/' + id + '/book' + search
  const costs = resource.data?.price_xaf
  const available = slots.data?.slots.filter((slot) => slot.state === 'AVAILABLE') ?? []

  return <div className="container page-content">
    <BackLink to={'/explore' + search}>Explorer</BackLink>
    {resource.isPending && <Loading className="gallery-skeleton" />}
    {resource.isError && <>
      <PageHeading title={resource.error instanceof ApiError && resource.error.status === 404 ? 'Espace introuvable' : 'Cet espace est inaccessible'} />
      <Failure error={resource.error} retry={() => void resource.refetch()} />
    </>}
    {resource.data && <>
      <PageHeading title={resource.data.name}>{typeLabels[resource.data.type]} · {resource.data.location}</PageHeading>
      <div className="resource-detail-layout">
        <div className="resource-detail-main">
          <ResourceGallery key={resource.data.id} resource={resource.data} />
          <section className="detail-section"><h2>À propos de l’espace</h2><p>{resource.data.description}</p>
            <p className="detail-meta"><UsersRound size={19} aria-hidden="true" /> Jusqu’à {resource.data.capacity} personnes <MapPin size={19} aria-hidden="true" /> {resource.data.location}</p>
          </section>
          {resource.data.equipment.length > 0 && <section className="detail-section"><h2>Équipements</h2>
            <ul className="equipment-list">{resource.data.equipment.map((item) => <li key={item}>{equipmentLabel(item)}</li>)}</ul>
          </section>}
          <section className="detail-section"><h2>Horaires habituels</h2>
            <dl className="schedule-list">{weekdays.map((dayName, weekday) => {
              const schedule = resource.data.weekly_schedule.find((row) => row.weekday === weekday)
              return <div key={dayName}><dt>{dayName}</dt><dd>{schedule ? hourValue(schedule.start_hour) + ' – ' + hourValue(schedule.end_hour) : 'Fermé'}</dd></div>
            })}</dl>
          </section>
        </div>
        <aside className="booking-panel sticky-panel">
          <p className="hourly-rate"><strong>{money(costs ?? 0)}</strong> / heure</p>
          <h2>Disponibilités</h2><p className="muted">{dateLabel(day)} · heure de Douala</p>
          {slots.isPending && <Loading className="short-skeleton" />}
          {slots.isError && <Failure error={slots.error} retry={() => void slots.refetch()} />}
          {slots.isSuccess && (available.length
            ? <ul className="preview-times">{available.slice(0, 4).map((slot) => <li key={slot.id}>{timeLabel(slot.starts_at)}</li>)}</ul>
            : <p className="muted">Aucun créneau disponible ce jour-là.</p>)}
          <Link to={book} className="button primary full">Choisir un créneau <ArrowRight size={18} aria-hidden="true" /></Link>
          <CancellationPolicy />
        </aside>
      </div>
    </>}
  </div>
}

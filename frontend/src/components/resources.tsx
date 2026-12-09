import { ArrowUpRight, CalendarRange, ImageOff, MapPin, UsersRound } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import type { Resource } from '../lib/api'
import { equipmentLabel, money, typeLabels } from '../lib/format'

type ResourceImage = Resource['images'][number]

export function SpaceImage({ photo, eager = false }: { photo?: ResourceImage; eager?: boolean }) {
  const [failed, setFailed] = useState<string>()
  const path = photo?.path
  if (!path || path === failed || !/^(?:[\w-]+\/)*[\w-]+\.(?:jpg|jpeg|png|webp|avif)$/i.test(path)) {
    return <span className="photo-placeholder"><ImageOff size={24} aria-hidden="true" /> Visuel indisponible</span>
  }
  return <img src={'/' + path} alt={photo.alt} width="960" height="640"
    loading={eager ? 'eager' : 'lazy'} decoding={eager ? 'auto' : 'async'} onError={() => setFailed(path)} />
}

export function ResourceCard({ resource, search = '', compact = false }: { resource: Resource; search?: string; compact?: boolean }) {
  const path = '/resources/' + resource.id
  const href = path + search
  return <article className={'resource-card' + (compact ? ' resource-card-compact' : '')}>
    <Link to={href} className="resource-photo" tabIndex={-1} aria-hidden="true"><SpaceImage photo={resource.images[0]} /></Link>
    <div className="resource-body">
      <div className="card-title-row"><h3><Link to={href}>{resource.name}</Link></h3>
        {!compact && <Link to={href} className="card-arrow" aria-label={'Voir ' + resource.name}><ArrowUpRight size={20} aria-hidden="true" /></Link>}
      </div>
      <span className="resource-type">{typeLabels[resource.type]}</span>
      <div className="resource-meta">
        <span><MapPin size={15} aria-hidden="true" />{resource.location}</span>
        <span><UsersRound size={15} aria-hidden="true" />{resource.capacity} pers.</span>
      </div>
      {compact && resource.equipment.length > 0 &&
        <span className="card-equipment">{resource.equipment.slice(0, 2).map(equipmentLabel).join(' · ')}</span>}
      <div className="card-bottom">
        <strong>{money(resource.price_xaf)} <span>/ h</span></strong>
        {compact
          ? <Link className="button primary" to={path + '/book' + search} aria-label={'Réserver ' + resource.name}>Réserver</Link>
          : resource.equipment.length > 0 && <span className="card-equipment">{resource.equipment.slice(0, 2).map(equipmentLabel).join(' · ')}</span>}
      </div>
    </div>
  </article>
}

export function ResourceGallery({ resource }: { resource: Resource }) {
  const [position, setPosition] = useState(0)
  return <div className="resource-gallery" role="group" aria-label={'Photos de ' + resource.name}>
    <figure className="gallery-main"><SpaceImage photo={resource.images[position]} eager /></figure>
    {resource.images.length > 1 && <div className="gallery-thumbs" role="group" aria-label="Choisir une photo">
      {resource.images.map((photo, index) => <button key={photo.path + index} className="gallery-thumb" aria-pressed={position === index}
        aria-label={'Voir la photo ' + (index + 1)} onClick={() => setPosition(index)}><SpaceImage photo={photo} /></button>)}
    </div>}
  </div>
}

export function CancellationPolicy() {
  return <p className="policy"><CalendarRange size={17} aria-hidden="true" /> Annulation gratuite avant le début du créneau.</p>
}

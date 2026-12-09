from datetime import timedelta
from hashlib import sha256
from uuid import NAMESPACE_URL, uuid5

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import DEMO_MANAGER_EMAIL, User
from apps.audit.models import AuditEvent
from apps.bookings.models import HOLD_DURATION, Booking, BookingSession, Hold
from apps.bookings.selectors import active_bookings, active_holds

from .calendar import BOOKING_HORIZON_DAYS, local_date, local_hour
from .models import SLOT_DURATION, Resource, ResourceImage, Slot, WeeklySchedule
from .services import generate_resource_slots

DEMO_ACCOUNTS = (
    ("alice@bookengine.example.invalid", "Alice Démo", User.Role.CLIENT),
    ("samuel@bookengine.example.invalid", "Samuel Démo", User.Role.CLIENT),
    (DEMO_MANAGER_EMAIL, "Gestionnaire Démo", User.Role.MANAGER),
)

DEMO_RESOURCES = (
    (
        "demo-salle-akwaba",
        "Salle Akwaba",
        Resource.Type.MEETING_ROOM,
        "Akwa, Douala",
        8,
        6500,
        ["wifi", "ecran", "tableau"],
        "meeting",
        "Salle lumineuse conçue pour réunions d’équipe et présentations en petit comité.",
    ),
    (
        "demo-studio-mboa",
        "Studio Mboa",
        Resource.Type.PRIVATE_COWORKING,
        "Bonapriso, Douala",
        6,
        5000,
        ["wifi", "prises", "climatisation"],
        "cowork",
        "Bureau privatif avec six postes, prises individuelles et espace de concentration.",
    ),
    (
        "demo-terrain-wouri",
        "Terrain Wouri",
        Resource.Type.SPORTS_FIELD,
        "Bépanda, Douala",
        14,
        12000,
        ["vestiaires", "eclairage", "parking"],
        "sport",
        "Terrain couvert de football à cinq, adapté aux entraînements et matchs entre amis.",
    ),
    (
        "demo-salon-bonanza",
        "Salon Bonanza",
        Resource.Type.EVENT_SPACE,
        "Bonanjo, Douala",
        60,
        32000,
        ["sonorisation", "climatisation", "parking"],
        "event",
        "Espace modulable pour ateliers, réceptions et rencontres professionnelles.",
    ),
    (
        "demo-salle-mangrove",
        "Salle Mangrove",
        Resource.Type.MEETING_ROOM,
        "Deïdo, Douala",
        14,
        9000,
        ["wifi", "projecteur", "tableau"],
        "meeting",
        "Grande table de travail et vidéoprojection pour les formations en petit groupe.",
    ),
    (
        "demo-atelier-sawa",
        "Atelier Sawa",
        Resource.Type.PRIVATE_COWORKING,
        "Bali, Douala",
        4,
        3500,
        ["wifi", "prises"],
        "cowork",
        "Petit atelier calme pour une session de conception, de rédaction ou de mentorat.",
    ),
)


def demo_uuid(label):
    return uuid5(NAMESPACE_URL, f"bookengine.local/demo/{label}")


@transaction.atomic
def _accounts(password):
    clients = []
    created_count = 0
    for email, name, role in DEMO_ACCOUNTS:
        user = User.objects.filter(email=email).first()
        if user is None:
            candidate = User(email=email, name=name, role=role)
            validate_password(password, candidate)
            candidate.set_password(password)
            user, created = User.objects.get_or_create(
                email=email,
                defaults={"name": name, "role": role, "password": candidate.password},
            )
            created_count += created
        if user.role != role:
            raise ValidationError(f"Un compte existant utilise déjà l’adresse démo {email}.")
        if role == User.Role.CLIENT:
            clients.append(user)
    return clients, created_count


@transaction.atomic
def _resource(spec):
    slug, name, kind, location, capacity, price, equipment, photo, description = spec
    pk = demo_uuid(slug)
    resource, created = Resource.objects.get_or_create(
        pk=pk,
        defaults={
            "slug": slug,
            "name": name,
            "type": kind,
            "location": location,
            "capacity": capacity,
            "price_xaf": price,
            "equipment": equipment,
            "description": f"{description} Ressource fictive de démonstration.",
        },
    )
    if created:
        ResourceImage.objects.create(
            resource=resource,
            path=f"demo/{photo}.jpg",
            alt=f"Illustration de démonstration — {name}",
        )
        WeeklySchedule.objects.bulk_create(
            WeeklySchedule(
                resource=resource,
                weekday=day,
                start_hour=8,
                end_hour=18 if day < 5 else 15,
            )
            for day in range(6)
        )
    return resource, created


def _target_start(resource, now, *, offset):
    hours = dict(resource.weekly_schedule.values_list("weekday", "start_hour"))
    direction = 1 if offset > 0 else -1
    day = local_date(now) + timedelta(days=offset)
    for _ in range(7):
        if day.weekday() in hours:
            return local_hour(day, hours[day.weekday()])
        day += timedelta(days=direction)
    return None


@transaction.atomic
def _populate_resource(resource_id, account, status, offset):
    resource = Resource.objects.select_for_update(no_key=True).get(pk=resource_id)
    if not resource.is_active:
        return 0, 0, 0
    now = timezone.now()
    created_slots = generate_resource_slots(resource, now, days=BOOKING_HORIZON_DAYS)
    start = _target_start(resource, now, offset=offset)
    if start is None:
        return created_slots, 0, 0
    if offset < 0:
        Slot.objects.get_or_create(
            resource=resource,
            starts_at=start,
            defaults={"ends_at": start + SLOT_DURATION},
        )
    slot = resource.slots.select_for_update(no_key=True).filter(starts_at=start).first()
    if slot is None or not slot.is_bookable:
        return created_slots, 0, 0
    if active_holds(now).filter(slot=slot).exists() or active_bookings().filter(slot=slot).exists():
        return created_slots, 0, 0

    # A unique fixture identity preserves user edits and cancellations on repeated runs.
    identity = f"{resource.pk}/{start.isoformat()}"
    if status is None:
        marker = demo_uuid(f"closure/{identity}")
        if AuditEvent.objects.filter(pk=marker).exists():
            return created_slots, 0, 0
        slot.is_open = False
        slot.save(update_fields=["is_open"])
        AuditEvent.objects.create(
            pk=marker,
            type=AuditEvent.Type.SLOT_CLOSED,
            slot=slot,
            resource=resource,
            result="DEMO",
        )
        return created_slots, 0, 1

    booking_id = demo_uuid(f"booking/{identity}")
    if Booking.objects.filter(pk=booking_id).exists():
        return created_slots, 0, 0
    session, _ = BookingSession.objects.get_or_create(
        session_digest=sha256(f"demo:{account.pk}".encode()).hexdigest(),
        defaults={"user": account, "revoked_at": now},
    )
    held_at = min(start - timedelta(minutes=35), now - timedelta(seconds=15))
    booked_at = held_at + timedelta(seconds=15)
    hold = Hold.objects.create(
        pk=demo_uuid(f"hold/{identity}"),
        booking_session=session,
        user=account,
        slot=slot,
        status=Hold.Status.CONSUMED,
        created_at=held_at,
        expires_at=held_at + HOLD_DURATION,
        price_xaf=resource.price_xaf,
    )
    cancelled_at = booked_at + timedelta(minutes=1) if status == Booking.Status.CANCELLED else None
    Booking.objects.create(
        pk=booking_id,
        reference=f"BE-{booking_id.hex.upper()}",
        user=account,
        slot=slot,
        hold=hold,
        status=status,
        price_xaf=hold.price_xaf,
        created_at=booked_at,
        cancelled_at=cancelled_at,
        cancellation_reason="Annulation de démonstration" if cancelled_at else "",
    )
    return created_slots, 1, 0


def seed_demo(password):
    clients, accounts_created = _accounts(password)
    resources_created = slots_created = bookings_created = slots_closed = 0
    scenarios = (
        (Booking.Status.CONFIRMED, 1),
        (Booking.Status.CONFIRMED, 2),
        (Booking.Status.COMPLETED, -2),
        (Booking.Status.CANCELLED, -4),
        (None, 2),
        (None, 3),
    )
    for index, (spec, (status, offset)) in enumerate(zip(DEMO_RESOURCES, scenarios, strict=True)):
        resource, created = _resource(spec)
        resources_created += created
        slots, bookings, closed = _populate_resource(
            resource.pk, clients[index % len(clients)], status, offset
        )
        slots_created += slots
        bookings_created += bookings
        slots_closed += closed
    return accounts_created, resources_created, slots_created, bookings_created, slots_closed

from django.db.models import Q

from .models import Booking, Hold


def active_holds(now):
    return Hold.objects.filter(status=Hold.Status.HELD, expires_at__gt=now)


def effective_status(hold, now):
    if hold.status == Hold.Status.HELD and hold.expires_at <= now:
        return Hold.Status.EXPIRED
    return hold.status


def active_bookings():
    return Booking.objects.filter(status__in=[Booking.Status.CONFIRMED, Booking.Status.COMPLETED])


def bookings_with_status(bookings, status, now):
    if status == Booking.Status.COMPLETED:
        return bookings.filter(
            Q(status=Booking.Status.COMPLETED)
            | Q(status=Booking.Status.CONFIRMED, slot__ends_at__lte=now)
        )
    if status == Booking.Status.CONFIRMED:
        return bookings.filter(status=status, slot__ends_at__gt=now)
    return bookings.filter(status=status)


def effective_booking_status(booking, now):
    if booking.status == Booking.Status.CONFIRMED and booking.slot.ends_at <= now:
        return Booking.Status.COMPLETED
    return booking.status

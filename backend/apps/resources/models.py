from datetime import timedelta
from uuid import uuid4

from django.contrib.postgres.fields import ArrayField
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models

SLOT_DURATION = timedelta(hours=1)


class Resource(models.Model):
    class Type(models.TextChoices):
        MEETING_ROOM = "MEETING_ROOM", "Salle de réunion"
        PRIVATE_COWORKING = "PRIVATE_COWORKING", "Coworking privatif"
        SPORTS_FIELD = "SPORTS_FIELD", "Terrain sportif"
        EVENT_SPACE = "EVENT_SPACE", "Espace événementiel"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=160, unique=True)
    type = models.CharField(max_length=20, choices=Type)
    description = models.TextField()
    location = models.CharField(max_length=200)
    capacity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    price_xaf = models.PositiveIntegerField()
    equipment = ArrayField(models.SlugField(max_length=40), default=list, blank=True)
    is_active = models.BooleanField(default=True)
    lab_run_id = models.UUIDField(null=True, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(capacity__gte=1), name="resource_capacity"),
            models.CheckConstraint(
                condition=models.Q(
                    type__in=["MEETING_ROOM", "PRIVATE_COWORKING", "SPORTS_FIELD", "EVENT_SPACE"],
                ),
                name="resource_valid_type",
            ),
        ]

    def __str__(self):
        return self.name


class ResourceImage(models.Model):
    resource = models.ForeignKey(Resource, on_delete=models.PROTECT, related_name="images")
    path = models.CharField(
        max_length=255,
        validators=[
            RegexValidator(
                regex=r"\A(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-]+\.(?:jpg|jpeg|png|webp|avif)\Z",
                message="Utilisez un chemin relatif vers une image locale.",
            )
        ],
    )
    alt = models.CharField(max_length=200)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ("position", "pk")


class WeeklySchedule(models.Model):
    resource = models.ForeignKey(Resource, on_delete=models.PROTECT, related_name="weekly_schedule")
    weekday = models.PositiveSmallIntegerField()
    start_hour = models.PositiveSmallIntegerField()
    end_hour = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ("weekday",)
        constraints = [
            models.UniqueConstraint(
                fields=("resource", "weekday"), name="schedule_resource_weekday_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(weekday__lte=6), name="schedule_valid_weekday"
            ),
            models.CheckConstraint(
                condition=models.Q(end_hour__lte=24, start_hour__lt=models.F("end_hour")),
                name="schedule_valid_hours",
            ),
        ]


class Slot(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    resource = models.ForeignKey(Resource, on_delete=models.PROTECT, related_name="slots")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    is_open = models.BooleanField(default=True)
    is_scheduled = models.BooleanField(default=True)

    @property
    def is_bookable(self):
        return self.is_open and self.is_scheduled

    class Meta:
        ordering = ("starts_at", "pk")
        constraints = [
            models.UniqueConstraint(
                fields=("resource", "starts_at"), name="slot_resource_start_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(
                    starts_at=models.Func(
                        models.Value("hour"),
                        models.F("starts_at"),
                        models.Value("UTC"),
                        function="DATE_TRUNC",
                        output_field=models.DateTimeField(),
                    )
                ),
                name="slot_start_on_hour",
            ),
            models.CheckConstraint(
                condition=models.Q(ends_at=models.F("starts_at") + SLOT_DURATION),
                name="slot_one_hour",
            ),
        ]

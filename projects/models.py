import uuid

from django.conf import settings
from django.db import models


class Project(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    name = models.CharField(max_length=180)
    state = models.JSONField()
    demo = models.BooleanField()
    revision = models.PositiveIntegerField(default=1)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated"]
        indexes = [models.Index(fields=["owner", "-updated"])]


class Activity(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE)
    revision = models.PositiveIntegerField()
    action = models.CharField(max_length=32)
    lead_index = models.PositiveIntegerField(null=True)
    created = models.DateTimeField(auto_now_add=True)

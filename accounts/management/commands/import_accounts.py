"""Restore a local user export without overwriting existing accounts."""
import sys

from django.core import serializers
from django.core.management.base import BaseCommand, CommandError
from django.core.management.color import no_style
from django.db import connection, transaction

from accounts.models import User


class Command(BaseCommand):
    help = "Import a trusted Django JSON user export from standard input."

    @transaction.atomic
    def handle(self, **options):
        if connection.vendor != "postgresql":
            raise CommandError("This import requires PostgreSQL.")
        users = []
        for entry in serializers.deserialize("json", sys.stdin.buffer.read()):
            if type(entry.object) is not User or any((entry.m2m_data or {}).values()):
                raise CommandError("Expected only accounts without custom permissions.")
            users.append(entry.object)

        with connection.cursor() as cursor:
            cursor.execute("LOCK TABLE accounts_user IN EXCLUSIVE MODE")
            if User.objects.exists():
                raise CommandError("Target already contains accounts. No changes made.")
            User.objects.bulk_create(users)
            for sql in connection.ops.sequence_reset_sql(no_style(), [User]):
                cursor.execute(sql)
            if User.objects.count() != len(users):
                raise CommandError("Account count mismatch. Rolling back.")
        self.stdout.write(f"Imported {len(users)} accounts.")

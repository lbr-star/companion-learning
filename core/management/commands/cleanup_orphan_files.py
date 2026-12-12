from django.core.management.base import BaseCommand
from django.utils import timezone

from files.models import StoredFile
from files.services import delete_private_file_safely


class Command(BaseCommand):
    help = 'List or delete old private files that are no longer referenced by submissions.'

    def add_arguments(self, parser):
        parser.add_argument('--older-than-hours', type=int, default=24)
        parser.add_argument('--limit', type=int, default=100)
        parser.add_argument('--delete', action='store_true')

    def handle(self, *args, **options):
        cutoff = timezone.now() - timezone.timedelta(hours=max(options['older_than_hours'], 1))
        limit = min(max(options['limit'], 1), 1000)
        orphan_ids = list(
            StoredFile.objects.filter(
                created_at__lt=cutoff,
                homework_submissions__isnull=True,
            ).order_by('created_at').values_list('id', flat=True)[:limit]
        )
        if not options['delete']:
            self.stdout.write(f'{len(orphan_ids)} orphan file(s) eligible for cleanup')
            return
        deleted = 0
        for stored_file in StoredFile.objects.filter(pk__in=orphan_ids).iterator(chunk_size=50):
            deleted += int(delete_private_file_safely(stored_file))
        self.stdout.write(self.style.SUCCESS(f'Deleted {deleted}/{len(orphan_ids)} orphan file(s)'))

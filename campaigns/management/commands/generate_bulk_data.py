""" Fabrique des collections et templates de test pour la montee en charge.

Par defaut 1000 collections et 300 templates (ca se regle en argument).
Je copie pas les sequences, je fais juste des liens vers les plasmides deja en base.

Usage : python manage.py generate_bulk_data [--collections N] [--templates N] [--reset]
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from campaigns.models import CampaignTemplate
from plasmids.models import Collection, Plasmid

DEFAULT_COLLECTIONS = 1000
DEFAULT_TEMPLATES = 300

COLLECTION_PREFIX = "Collection de test"
TEMPLATE_PREFIX = "Template de test"


class Command(BaseCommand):
    help = "Genere des collections et templates publics pour le test de charge."

    def add_arguments(self, parser):
        parser.add_argument("--collections", type=int, default=DEFAULT_COLLECTIONS)
        parser.add_argument("--templates", type=int, default=DEFAULT_TEMPLATES)
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Supprime les donnees de test precedentes avant de regenerer.",
        )

    def handle(self, *args, **options):
        n_collections = options["collections"]
        n_templates = options["templates"]
        if n_collections < 0 or n_templates < 0:
            raise CommandError("Les nombres doivent etre positifs.")

        plasmid_ids = list(Plasmid.objects.values_list("id", flat=True))
        if not plasmid_ids:
            raise CommandError(
                "Aucun plasmide en base. Lance d'abord import_public_data."
            )
        real_template = CampaignTemplate.objects.filter(is_public=True).first()
        if real_template is None:
            raise CommandError(
                "Aucun template public en base. Lance d'abord import_public_data."
            )
        if not real_template.file:
            raise CommandError(
                "Le template public n'a pas de fichier. Relance import_public_data."
            )

        if options["reset"]:
            Collection.objects.filter(name__startswith=COLLECTION_PREFIX).delete()
            CampaignTemplate.objects.filter(name__startswith=TEMPLATE_PREFIX).delete()

        with transaction.atomic():
            collection_count = self._create_collections(n_collections, plasmid_ids)
            template_count = self._create_templates(n_templates, real_template)

        self.stdout.write(self.style.SUCCESS(
            f"Donnees de test pretes : {collection_count} collections, "
            f"{template_count} templates (sequences reutilisees, pas copiees)."
        ))

    def _create_collections(self, count, plasmid_ids):
        # bulk_create : evite 1000 INSERT un par un.
        existing = set(
            Collection.objects.filter(name__startswith=COLLECTION_PREFIX).values_list(
                "name", flat=True
            )
        )
        to_create = [
            Collection(
                name=f"{COLLECTION_PREFIX} {i:04d}", is_public=True, owner=None
            )
            for i in range(1, count + 1)
            if f"{COLLECTION_PREFIX} {i:04d}" not in existing
        ]
        created = Collection.objects.bulk_create(to_create)

        # Chaque collection pointe vers des plasmides deja la.
        # J'ecris juste la table de liaison, aucune sequence copiee.
        through = Collection.plasmids.through
        links = []
        for collection in created:
            for plasmid_id in plasmid_ids[:20]:
                links.append(
                    through(collection_id=collection.id, plasmid_id=plasmid_id)
                )
        through.objects.bulk_create(links, ignore_conflicts=True)

        self.stdout.write(f"  {len(created)} collections creees")
        return len(created)

    def _create_templates(self, count, source_template):
        existing = set(
            CampaignTemplate.objects.filter(
                name__startswith=TEMPLATE_PREFIX
            ).values_list("name", flat=True)
        )
        to_create = [
            CampaignTemplate(
                name=f"{TEMPLATE_PREFIX} {i:04d}",
                is_public=True,
                owner=None,
                file=source_template.file.name,
            )
            for i in range(1, count + 1)
            if f"{TEMPLATE_PREFIX} {i:04d}" not in existing
        ]
        CampaignTemplate.objects.bulk_create(to_create)
        self.stdout.write(f"  {len(to_create)} templates crees")
        return len(to_create)

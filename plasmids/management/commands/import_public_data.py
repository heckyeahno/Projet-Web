from pathlib import Path
from Bio import SeqIO
from django.conf import settings
from django.core.management.base import BaseCommand
from plasmids.models import Annotation, Collection, MappingEntry, MappingTable, Plasmid
from django.core.files import File
from campaigns.models import CampaignTemplate
from campaigns.services import import_map_from_file

class Command(BaseCommand):
    help = "Importe les collections publiques, les tables de correspondance et le template public."

    def handle(self, *args, **options):
        data = Path(settings.BASE_DIR) / "data"
        for folder in ("pYTK", "pYS", "pMYTK", "pMISC"):
            col, _ = Collection.objects.get_or_create(
                name=folder, owner=None, is_public=True
            )
            for gb in sorted((data / folder).glob("*.gb")):
                plasmid = Plasmid.objects.filter(pid=gb.stem).first()
                if plasmid is None:
                    record = SeqIO.read(str(gb), "genbank")
                    seq = str(record.seq).upper()
                    plasmid = Plasmid.objects.create(
                        pid=gb.stem,
                        sequence=seq,
                        length=len(seq),
                        genbank=gb.read_text(encoding="utf-8", errors="ignore"),
                    )
                    Annotation.objects.bulk_create([
                        Annotation(
                            plasmid=plasmid,
                            feature_type=f.type[:50],
                            label=f.qualifiers.get("label", [""])[0][:200],
                            start=int(f.location.start),
                            end=int(f.location.end),
                            strand=f.location.strand or 1,
                        )
                        for f in record.features
                        if f.type != "source"
                    ])
                col.plasmids.add(plasmid)
            self.stdout.write(f"{folder} : {col.plasmids.count()} plasmides")

        xlsx = data / "Typed_assembly" / "Campaign_display_L1.xlsx"
        tpl, _ = CampaignTemplate.objects.get_or_create(
            name="Campaign_display_L1", owner=None, is_public=True
        )
        if not tpl.file:
            with xlsx.open("rb") as fh:
                tpl.file.save(xlsx.name, File(fh), save=True)
        self.stdout.write(f"Template public : {tpl.name}")
                # --- Import des fichiers de correspondance publics ---
        fichiers = [
            ("iP_mapping_typed", data / "Typed_assembly" / "iP_mapping_typed.csv"),
            ("iP_mapping_Simple", data / "Simple_assembly" / "iP_mapping_Simple.csv"),
        ]
        for nom, chemin in fichiers:
            if MappingTable.objects.filter(name=nom, is_public=True).exists():
                self.stdout.write(f"{nom} : deja importee")
                continue
            with chemin.open("rb") as fh:
                table = import_map_from_file(fh, nom, None)
            table.is_public = True
            table.save()
            self.stdout.write(f"{nom} : {table.entries.count()} correspondances")

        # --- Remplissage du nom des plasmides ---
        noms = {}
        for entry in MappingEntry.objects.filter(table__is_public=True).order_by("id"):
            if entry.pid not in noms:
                noms[entry.pid] = entry.name

        total = 0
        for plasmid in Plasmid.objects.filter(name=""):
            if plasmid.pid in noms:
                plasmid.name = noms[plasmid.pid]
                plasmid.save()
                total += 1
        self.stdout.write(f"Noms renseignes : {total} plasmides")

import re
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from plasmids.models import Collection, Plasmid


class Command(BaseCommand):
    help = "Importe les collections publiques pYTK et pYS."

    def handle(self, *args, **options):
        data = Path(settings.BASE_DIR) / "data"
        for folder in ("pYTK", "pYS"):
            col, _ = Collection.objects.get_or_create(
                name=folder, owner=None, is_public=True
            )
            for gb in sorted((data / folder).glob("*.gb")):
                raw = gb.read_text(encoding="utf-8", errors="ignore")
                m = re.search(r"ORIGIN\s*(.*?)//", raw, re.S)
                seq = re.sub(r"[^A-Za-z]", "", m.group(1)).upper() if m else ""
                p, _ = Plasmid.objects.get_or_create(
                    pid=gb.stem,
                    defaults={"sequence": seq, "length": len(seq), "genbank": raw},
                )
                col.plasmids.add(p)
            self.stdout.write(f"{folder} : {col.plasmids.count()} plasmides")
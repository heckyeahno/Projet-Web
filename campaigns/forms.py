import json
import re
import tarfile
import zipfile
from pathlib import Path

from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

from plasmids.models import Collection, MappingTable

from .models import CampaignTemplate, Simulation
from .services import import_col_from_arch, import_map_from_file, is_seq_file

TPL_EXTS = {".xlsx", ".xls", ".ods"}
MAP_EXTS = {".csv", ".tsv", ".txt"}
CONC_EXTS = {".csv", ".tsv", ".txt", ".xlsx"}
PRIM_EXTS = {".csv", ".tsv", ".txt"}


class MultiFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultiFileField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultiFileInput())
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        clean_one = super().clean
        if not data:
            return []
        if isinstance(data, (list, tuple)):
            return [clean_one(d, initial) for d in data if d]
        return [clean_one(data, initial)]


def _val_arch(f) -> None:
    if f.size == 0:
        raise ValidationError("L'archive de la collection de plasmides est vide.")

    exts = (".zip", ".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tar.xz")
    if not (f.name or "").lower().endswith(exts):
        raise ValidationError("Formats d'archive acceptés : .zip, .tar, .tar.gz, .tgz.")

    f.seek(0)
    try:
        if zipfile.is_zipfile(f):
            f.seek(0)
            with zipfile.ZipFile(f, "r") as zf:
                n = 0
                for m in zf.infolist():
                    if m.is_dir():
                        continue
                    mp = Path(m.filename)
                    if mp.is_absolute() or ".." in mp.parts:
                        raise ValidationError(f"Chemin interdit dans le ZIP : '{m.filename}'.")
                    if is_seq_file(m.filename):
                        n += 1
                if n == 0:
                    raise ValidationError("Aucune séquence de plasmide reconnue dans l'archive.")
            return

        f.seek(0)
        try:
            with tarfile.open(fileobj=f, mode="r:*") as tf:
                n = 0
                for m in tf.getmembers():
                    if not m.isfile():
                        continue
                    mp = Path(m.name)
                    if mp.is_absolute() or ".." in mp.parts:
                        raise ValidationError(f"Chemin interdit dans le TAR : '{m.name}'.")
                    if is_seq_file(m.name):
                        n += 1
                if n == 0:
                    raise ValidationError("Aucune séquence de plasmide reconnue dans l'archive.")
            return
        except tarfile.TarError:
            raise ValidationError("Archive ZIP ou TAR invalide.")
    finally:
        f.seek(0)


def _parse_kv_map(raw: str, *, allow_zero: bool = False, lbl: str = "paramètre") -> dict[str, float]:
    txt = (raw or "").strip()
    if not txt:
        return {}

    out: dict[str, float] = {}
    if txt.startswith("{"):
        try:
            data = json.loads(txt)
        except json.JSONDecodeError as exc:
            raise ValidationError(f"JSON invalide ({lbl}) : {exc.msg}")
        if not isinstance(data, dict):
            raise ValidationError(f"Objet JSON clé/valeur attendu ({lbl}).")
        items = data.items()
    else:
        items = []
        for idx, line in enumerate(txt.splitlines(), start=1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            parts = re.split(r"\s*[=,:;\t]\s*", s, maxsplit=1)
            if len(parts) != 2 or not parts[0] or not parts[1]:
                raise ValidationError(f"Ligne {idx} invalide ('{s}'). Format : cle=valeur.")
            items.append((parts[0], parts[1]))

    for k, rv in items:
        ck = str(k).strip()
        if not ck:
            raise ValidationError(f"Clé vide ({lbl}).")
        try:
            v = float(str(rv).replace(",", "."))
        except (TypeError, ValueError):
            raise ValidationError(f"Valeur invalide pour '{ck}' : '{rv}'.")
        if allow_zero and v < 0:
            raise ValidationError(f"La valeur pour '{ck}' doit être >= 0.")
        if not allow_zero and v <= 0:
            raise ValidationError(f"La valeur pour '{ck}' doit être > 0.")
        out[ck] = v
    return out


class SimForm(forms.ModelForm):
    public_template = forms.ModelChoiceField(
        queryset=CampaignTemplate.objects.none(),
        required=False,
        label="Template de campagne existant",
    )
    collections = forms.ModelMultipleChoiceField(
        queryset=Collection.objects.none(),
        required=False,
        label="Collections de plasmides existantes",
    )
    new_col_f = forms.FileField(
        required=False,
        label="Importer une archive de plasmides (.zip, .tar.gz)",
    )
    new_col_name = forms.CharField(
        max_length=200,
        required=False,
        label="Nom de la nouvelle collection (optionnel)",
    )

    mapping_tables = forms.ModelMultipleChoiceField(
        queryset=MappingTable.objects.none(),
        required=False,
        label="Tables de correspondance existantes (nom → identifiant)",
    )
    new_map_fs = MultiFileField(
        required=False,
        label="Importer une ou plusieurs correspondances (.csv, .tsv, .xlsx)",
    )
    new_map_name = forms.CharField(
        max_length=200,
        required=False,
        label="Nom de la nouvelle correspondance (optionnel)",
    )

    plasmid_C_txt = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "pYTK001=150\npYTK002=85.5"}),
        label="Concentrations spécifiques (ng/µL)",
    )
    extra_dil = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "well_volume=200"}),
        label="Autres paramètres de dilution (optionnel)",
    )

    class Meta:
        model = Simulation
        fields = [
            "name",
            "filled_template",
            "collections",
            "mapping_tables",
            "enzymes",
            "primers",
            "primers_f",
            "conc_f",
            "default_concentration",
            "expectd_C_out",
            "out_V",
            "enz_buf_V",
            "min_punc_V",
            "punc_V_10x",
            "min_rem_V",
        ]
        labels = {
            "name": "Nom de la simulation",
            "filled_template": "Template de campagne rempli (.xlsx)",
            "enzymes": "Enzymes de restriction (gels)",
            "primers": "Paires d'amorces PCR (gels)",
            "primers_f": "Fichier des amorces PCR (.csv)",
            "conc_f": "Fichier des concentrations (.csv, .xlsx)",
            "default_concentration": "Concentration par défaut (ng/µL)",
            "expectd_C_out": "Concentration cible en sortie (fmol/µL)",
            "out_V": "Volume final attendu (µL)",
            "enz_buf_V": "Volume enzyme et tampon (µL)",
            "min_punc_V": "Volume minimal de prélèvement (µL)",
            "punc_V_10x": "Volume de prélèvement dilution 10x (µL)",
            "min_rem_V": "Volume minimal restant par puits (µL)",
        }

    UPLOAD_FIELDS = (
        "new_col_f",
        "new_col_name",
        "new_map_fs",
        "new_map_name",
        "primers_f",
        "conc_f",
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.is_authenticated = bool(
            user is not None and getattr(user, "is_authenticated", False)
        )
        if self.is_authenticated:
            q = Q(owner=user) | Q(is_public=True)
            self.fields["filled_template"].required = False
        else:
            q = Q(is_public=True)
            for fname in self.UPLOAD_FIELDS:
                self.fields.pop(fname, None)
            self.fields["filled_template"].required = False
            self.fields["public_template"].required = False
            self.fields["public_template"].label = "Template de campagne public"
            self.fields["collections"].required = True
            self.fields["mapping_tables"].required = True

        self.fields["public_template"].queryset = (
            CampaignTemplate.objects.filter(q).exclude(file="").distinct().order_by("name")
        )
        self.fields["collections"].queryset = Collection.objects.filter(q).distinct()
        self.fields["mapping_tables"].queryset = MappingTable.objects.filter(q).distinct()
        self.fields["name"].widget.attrs["placeholder"] = "Campagne ..."

    def clean_filled_template(self):
        f = self.cleaned_data.get("filled_template")
        if not f:
            return None
        if f.size == 0:
            raise ValidationError("Le fichier template est vide.")
        suf = Path(f.name).suffix.lower()
        if suf not in TPL_EXTS:
            raise ValidationError(f"Format non pris en charge ('{suf}').")
        return f

    def clean_new_col_f(self):
        f = self.cleaned_data.get("new_col_f")
        if f:
            _val_arch(f)
        return f

    def clean_new_map_fs(self):
        fs = self.cleaned_data.get("new_map_fs") or []
        for f in fs:
            if f.size == 0:
                raise ValidationError(f"Le fichier '{f.name}' est vide.")
            if Path(f.name).suffix.lower() not in MAP_EXTS:
                raise ValidationError(f"Format non supporté pour '{f.name}'.")
        return fs

    def clean_primers(self):
        raw = (self.cleaned_data.get("primers") or "").strip()
        if not raw:
            return ""
        for chunk in re.split(r"[;\n]+", raw):
            c = chunk.strip()
            if not c:
                continue
            parts = [p.strip() for p in re.split(r"[,:\s]+", c) if p.strip()]
            if len(parts) != 2:
                raise ValidationError(f"Paire d'amorces invalide : '{c}'.")
        return raw

    def clean_primers_f(self):
        f = self.cleaned_data.get("primers_f")
        if f:
            if f.size == 0:
                raise ValidationError("Le fichier d'amorces est vide.")
            if Path(f.name).suffix.lower() not in PRIM_EXTS:
                raise ValidationError("Format d'amorces non supporté (.csv, .tsv, .txt).")
        return f

    def clean_conc_f(self):
        f = self.cleaned_data.get("conc_f")
        if f:
            if f.size == 0:
                raise ValidationError("Le fichier de concentrations est vide.")
            if Path(f.name).suffix.lower() not in CONC_EXTS:
                raise ValidationError("Format de concentrations non supporté.")
        return f

    def clean_plasmid_C_txt(self):
        return _parse_kv_map(
            self.cleaned_data.get("plasmid_C_txt"),
            allow_zero=False,
            lbl="concentrations",
        )

    def clean_extra_dil(self):
        return _parse_kv_map(
            self.cleaned_data.get("extra_dil"),
            allow_zero=True,
            lbl="dilutions",
        )

    def _chk_pos(self, cd, name: str, zero: bool = False):
        v = cd.get(name)
        if v is None:
            return
        if zero and v < 0:
            self.add_error(name, "Doit être >= 0.")
        elif not zero and v <= 0:
            self.add_error(name, "Doit être > 0.")

    def clean(self):
        cd = super().clean()

        if not self.is_authenticated:
            interdits = set(self.files) - {"filled_template"}
            if interdits:
                raise ValidationError(
                    "Sans compte, seul le template rempli peut être téléversé."
                )

        if self.is_authenticated:
            if not cd.get("filled_template") and not cd.get("public_template"):
                self.add_error(
                    "filled_template",
                    "Téléversez un template rempli ou sélectionnez un template existant.",
                )
        else:
            pub_tpl = cd.get("public_template")
            if not cd.get("filled_template") and not (pub_tpl and pub_tpl.file):
                self.add_error(
                    "public_template",
                    "Sélectionnez un template public ou téléversez votre template rempli.",
                )

        cols = cd.get("collections")
        if (not cols or len(cols) == 0) and not cd.get("new_col_f"):
            raise ValidationError(
                "Sélectionnez au moins une collection."
                if not self.is_authenticated
                else "Sélectionnez au moins une collection ou importez une archive."
            )

        maps = cd.get("mapping_tables")
        if (not maps or len(maps) == 0) and not (cd.get("new_map_fs") or []):
            raise ValidationError(
                "Sélectionnez au moins une table de correspondance."
                if not self.is_authenticated
                else "Sélectionnez ou importez au moins une table de correspondance."
            )

        self._chk_pos(cd, "default_concentration", zero=False)
        self._chk_pos(cd, "expectd_C_out", zero=False)
        self._chk_pos(cd, "out_V", zero=False)
        self._chk_pos(cd, "enz_buf_V", zero=True)
        self._chk_pos(cd, "min_punc_V", zero=False)
        self._chk_pos(cd, "punc_V_10x", zero=False)
        self._chk_pos(cd, "min_rem_V", zero=True)

        ov, ev = cd.get("out_V"), cd.get("enz_buf_V")
        if ov is not None and ev is not None and ev >= ov:
            self.add_error("enz_buf_V", "Doit être inférieur au volume final attendu.")

        return cd

    def save_all(self, user=None) -> Simulation:
        is_auth = bool(user is not None and getattr(user, "is_authenticated", False))
        owner = user if is_auth else None
        with transaction.atomic():
            sim: Simulation = super().save(commit=False)
            sim.user = owner
            if not sim.filled_template:
                pub_tpl = self.cleaned_data.get("public_template")
                if pub_tpl and pub_tpl.file:
                    sim.filled_template.name = pub_tpl.file.name
            sim.plasmid_C = self.cleaned_data.get("plasmid_C_txt") or {}
            sim.dil_params = self.cleaned_data.get("extra_dil") or {}
            sim.save()

            cols = list(self.cleaned_data.get("collections") or [])
            if is_auth:
                cf = self.cleaned_data.get("new_col_f")
                if cf is not None:
                    cname = (self.cleaned_data.get("new_col_name") or "").strip() or Path(cf.name).stem
                    new_col = import_col_from_arch(cf, cname, owner)
                    self.n_dup = new_col.n_dup
                    cols.append(new_col)
            sim.collections.set(cols)

            maps = list(self.cleaned_data.get("mapping_tables") or [])
            if is_auth:
                mfs = self.cleaned_data.get("new_map_fs") or []
                m_pfx = (self.cleaned_data.get("new_map_name") or "").strip()
                for idx, mf in enumerate(mfs, start=1):
                    if m_pfx:
                        mname = m_pfx if len(mfs) == 1 else f"{m_pfx} ({idx})"
                    else:
                        mname = Path(mf.name).stem
                    maps.append(import_map_from_file(mf, mname, owner))
            sim.mapping_tables.set(maps)

            return sim

import re

from django import forms

from .models import Annotation, MappingEntry

SANS_TYPE = "__sans_type__"


def choix_types():
    types = (
        MappingEntry.objects
        .exclude(type="")
        .values_list("type", flat=True)
        .distinct()
        .order_by("type")
    )
    choix = [(t, t) for t in types]
    choix.append((SANS_TYPE, "Sans type"))
    return choix


def choix_sites():
    labels = (
        Annotation.objects
        .filter(feature_type="protein_bind")
        .exclude(label="")
        .values_list("label", flat=True)
        .distinct()
    )
    noms = {re.sub(r"\(\d+\)$", "", lab).strip() for lab in labels}
    return [(n, n) for n in sorted(noms)]


class PlasmidSearchForm(forms.Form):
    nom = forms.CharField(
        required=False,
        label="Nom ou identifiant",
    )
    motif = forms.CharField(
        required=False,
        label="Motif de sequence",
    )
    types = forms.MultipleChoiceField(
        required=False,
        choices=[],
        label="Types",
    )
    sites = forms.MultipleChoiceField(
        required=False,
        choices=[],
        widget=forms.CheckboxSelectMultiple,
        label="Sites de fixation",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["types"].choices = choix_types()
        self.fields["sites"].choices = choix_sites()

    def clean_motif(self):
        motif = (self.cleaned_data.get("motif") or "").strip().upper()
        if not motif:
            return ""
        if len(motif) < 3:
            raise forms.ValidationError(
                "Le motif doit faire au moins 3 caracteres."
            )
        return motif
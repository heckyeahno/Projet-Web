import re
import tempfile
from pathlib import Path

from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, render

from campaigns.services import _export_cols, _zip_dir
from .forms import SANS_TYPE, PlasmidSearchForm
from .models import Collection, MappingEntry, Plasmid
from .visualisation import build_sequence_view, type_affiche

def _accessible_collections(user):
    if user.is_authenticated:
        if user.is_staff:
            return Collection.objects.all()
        return Collection.objects.filter(Q(is_public=True) | Q(owner=user))
    return Collection.objects.filter(is_public=True)


def _accessible_plasmids(user):
    if user.is_authenticated:
        if user.is_staff:
            return Plasmid.objects.all()
        return Plasmid.objects.filter(
            Q(collections__is_public=True) | Q(collections__owner=user)
        ).distinct()
    return Plasmid.objects.filter(collections__is_public=True).distinct()


def plasmid_list(request):
    form = PlasmidSearchForm(request.GET)
    plasmids = _accessible_plasmids(request.user)

    if form.is_valid():
        nom = form.cleaned_data["nom"].strip()
        motif = form.cleaned_data["motif"]
        types = form.cleaned_data["types"]
        sites = form.cleaned_data["sites"]

        if nom:
            plasmids = plasmids.filter(
                Q(pid__icontains=nom) | Q(name__icontains=nom)
            )

        if motif:
            plasmids = plasmids.filter(sequence__icontains=motif)

        if types:
            condition = Q()
            choisis = [t for t in types if t != SANS_TYPE]
            if choisis:
                pids = MappingEntry.objects.filter(
                    type__in=choisis
                ).values_list("pid", flat=True)
                condition = condition | Q(pid__in=list(pids))
            if SANS_TYPE in types:
                avec_type = MappingEntry.objects.exclude(
                    type=""
                ).values_list("pid", flat=True)
                condition = condition | ~Q(pid__in=list(avec_type))
            plasmids = plasmids.filter(condition)

        if sites:
            for site in sites:
                plasmids = plasmids.filter(
                    annotations__feature_type="protein_bind",
                    annotations__label__icontains=site,
                )
            plasmids = plasmids.distinct()

    page = Paginator(plasmids.order_by("pid"), 25).get_page(
        request.GET.get("page")
    )
    return render(
        request, "plasmids/plasmid_list.html", {"page": page, "form": form}
    )

def plasmid_detail(request, pk):
    plasmid = get_object_or_404(_accessible_plasmids(request.user), pk=pk)
    annotations = list(plasmid.annotations.all())
    for a in annotations:
        a.feature_type = type_affiche(a)  
    seq_lines, legend = build_sequence_view(plasmid.sequence, annotations)
    return render(
        request,
        "plasmids/plasmid_detail.html",
        {
            "plasmid": plasmid,
            "annotations": annotations,
            "seq_lines": seq_lines,
            "legend": legend,
        },
    )


def collection_list(request):
    collections = (
        _accessible_collections(request.user)
        .select_related("owner")
        .order_by("name")
    )
    page = Paginator(collections, 25).get_page(request.GET.get("page"))
    return render(request, "plasmids/collection_list.html", {"page": page})


def collection_detail(request, pk):
    collection = get_object_or_404(_accessible_collections(request.user), pk=pk)
    page = Paginator(collection.plasmids.order_by("pid"), 25).get_page(
        request.GET.get("page")
    )
    return render(
        request,
        "plasmids/collection_detail.html",
        {"collection": collection, "page": page},
    )

def collection_download(request, pk):
    collection = get_object_or_404(_accessible_collections(request.user), pk=pk)
    if not collection.plasmids.exists():
        raise Http404("Cette collection ne contient aucun plasmide.")

    with tempfile.TemporaryDirectory() as tmp:
        dossier = Path(tmp) / "collection"
        _export_cols([collection], dossier)
        archive = _zip_dir(dossier)

    nom = re.sub(r"[^A-Za-z0-9_.-]+", "_", collection.name)
    if not nom:
        nom = f"collection_{collection.pk}"
    reponse = HttpResponse(archive, content_type="application/zip")
    reponse["Content-Disposition"] = f'attachment; filename="{nom}.zip"'
    return reponse
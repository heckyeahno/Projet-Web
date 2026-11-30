from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, render

from .models import Collection, Plasmid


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
    q = request.GET.get("q", "").strip()
    plasmids = _accessible_plasmids(request.user)
    if q:
        plasmids = plasmids.filter(Q(pid__icontains=q) | Q(name__icontains=q))
    page = Paginator(plasmids.order_by("pid"), 25).get_page(request.GET.get("page"))
    return render(request, "plasmids/plasmid_list.html", {"page": page, "q": q})


def plasmid_detail(request, pk):
    plasmid = get_object_or_404(_accessible_plasmids(request.user), pk=pk)
    return render(request, "plasmids/plasmid_detail.html", {"plasmid": plasmid})


def collection_list(request):
    collections = _accessible_collections(request.user).order_by("name")
    return render(
        request, "plasmids/collection_list.html", {"collections": collections}
    )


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
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, render

from .models import Collection, Plasmid


@login_required
def plasmid_list(request):
    q = request.GET.get("q", "").strip()
    plasmids = Plasmid.objects.all()
    if q:
        plasmids = plasmids.filter(Q(pid__icontains=q) | Q(name__icontains=q))
    page = Paginator(plasmids.order_by("pid"), 25).get_page(request.GET.get("page"))
    return render(request, "plasmids/plasmid_list.html", {"page": page, "q": q})


@login_required
def plasmid_detail(request, pk):
    plasmid = get_object_or_404(Plasmid, pk=pk)
    return render(request, "plasmids/plasmid_detail.html", {"plasmid": plasmid})


@login_required
def collection_list(request):
    collections = Collection.objects.filter(
        Q(is_public=True) | Q(owner=request.user)
    ).order_by("name")
    return render(
        request, "plasmids/collection_list.html", {"collections": collections}
    )


@login_required
def collection_detail(request, pk):
    collection = get_object_or_404(
        Collection.objects.filter(Q(is_public=True) | Q(owner=request.user)), pk=pk
    )
    page = Paginator(collection.plasmids.order_by("pid"), 25).get_page(
        request.GET.get("page")
    )
    return render(
        request,
        "plasmids/collection_detail.html",
        {"collection": collection, "page": page},
    )
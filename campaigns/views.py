from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import SimForm
from .models import CampaignTemplate, Simulation
from .services import SimulationError, list_res_files, run_sim


@login_required
def sim_list(req):
    sims = (
        Simulation.objects.filter(user=req.user)
        .prefetch_related("collections", "mapping_tables")
    )
    return render(req, "campaigns/simulation_list.html", {"sims": sims})


@login_required
def sim_create(req):
    if req.method == "POST":
        form = SimForm(req.POST, req.FILES, user=req.user)
        if form.is_valid():
            sim = form.save_all(user=req.user)
            try:
                run_sim(sim)
                messages.success(req, f"Simulation #{sim.pk} terminée.")
            except SimulationError as exc:
                messages.error(req, f"Simulation #{sim.pk} échouée : {exc}")
            return redirect("campaigns:simulation_detail", pk=sim.pk)
    else:
        form = SimForm(user=req.user)

    return render(req, "campaigns/simulation_form.html", {"form": form})


@login_required
def sim_detail(req, pk):
    sim = get_object_or_404(
        Simulation.objects.prefetch_related("collections", "mapping_tables"),
        pk=pk,
        user=req.user,
    )
    return render(
        req,
        "campaigns/simulation_detail.html",
        {
            "sim": sim,
            "enzs": sim.get_enzymes(),
            "pairs": sim.get_primers(),
            "dil": sim.get_dil_kwargs(),
            "res_files": list_res_files(sim),
        },
    )


@login_required
def sim_dl(req, pk):
    sim = get_object_or_404(Simulation, pk=pk, user=req.user)
    if not sim.result:
        raise Http404("Aucun résultat disponible.")
    return FileResponse(
        sim.result.open("rb"),
        as_attachment=True,
        filename=Path(sim.result.name).name,
    )


@login_required
@require_POST
def sim_rerun(req, pk):
    sim = get_object_or_404(Simulation, pk=pk, user=req.user)
    try:
        run_sim(sim)
        messages.success(req, f"Simulation #{sim.pk} relancée.")
    except SimulationError as exc:
        messages.error(req, f"Échec simulation #{sim.pk} : {exc}")
    return redirect("campaigns:simulation_detail", pk=sim.pk)


@login_required
def tpl_list(req):
    tpls = CampaignTemplate.objects.filter(
        Q(is_public=True) | Q(owner=req.user)
    ).order_by("name")
    return render(req, "campaigns/template_list.html", {"tpls": tpls})


@login_required
def tpl_dl(req, pk):
    tpl = get_object_or_404(
        CampaignTemplate.objects.filter(Q(is_public=True) | Q(owner=req.user)), pk=pk
    )
    if not tpl.file:
        raise Http404("Aucun fichier associé à ce template.")
    return FileResponse(
        tpl.file.open("rb"),
        as_attachment=True,
        filename=Path(tpl.file.name).name,
    )

import io
from pathlib import Path
from django.core.paginator import Paginator
from django.contrib import messages
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from .forms import SimForm
from .models import CampaignTemplate, Simulation
from .services import (
    SimulationError,
    analyze_result,
    build_produced_plasmids_zip,
    list_res_files,
    run_sim,
)

ANON_SIM_SESSION_KEY = "anon_sim_ids"


def _anon_sim_ids(req) -> list[int]:
    return list(req.session.get(ANON_SIM_SESSION_KEY, []))


def _remember_anon_sim(req, sim_id: int) -> None:
    ids = _anon_sim_ids(req)
    if sim_id not in ids:
        ids.append(sim_id)
        req.session[ANON_SIM_SESSION_KEY] = ids


def _accessible_sims(req):
    if req.user.is_authenticated:
        return Simulation.objects.filter(user=req.user)
    ids = _anon_sim_ids(req)
    if not ids:
        return Simulation.objects.none()
    return Simulation.objects.filter(user__isnull=True, pk__in=ids)


def _accessible_tpls(user):
    if user.is_authenticated:
        return CampaignTemplate.objects.filter(Q(is_public=True) | Q(owner=user))
    return CampaignTemplate.objects.filter(is_public=True)


def sim_list(req):
    sims = _accessible_sims(req).prefetch_related("collections", "mapping_tables")
    page = Paginator(sims, 25).get_page(req.GET.get("page"))
    return render(req, "campaigns/simulation_list.html", {"page": page})

def sim_create(req):
    if req.method == "POST":
        form = SimForm(req.POST, req.FILES, user=req.user)
        if form.is_valid():
            sim = form.save_all(user=req.user)
            n_dup = getattr(form, "n_dup", 0)
            if n_dup:
                messages.warning(
                    req,
                    f"{n_dup} séquence(s) de l'archive existaient déjà en base : "
                    "les plasmides existants ont été réutilisés.",
                )
            if not req.user.is_authenticated:
                _remember_anon_sim(req, sim.pk)
            try:
                run_sim(sim)
                messages.success(req, f"Simulation #{sim.pk} terminée.")
            except SimulationError as exc:
                messages.error(req, f"Simulation #{sim.pk} échouée : {exc}")
            return redirect("campaigns:simulation_detail", pk=sim.pk)
    else:
        form = SimForm(user=req.user)

    return render(req, "campaigns/simulation_form.html", {"form": form})


def sim_detail(req, pk):
    sim = get_object_or_404(
        _accessible_sims(req).prefetch_related("collections", "mapping_tables"),
        pk=pk,
    )
    analysis = analyze_result(sim)
    plasmid_page = None
    if analysis and analysis["plasmids"]:
        plasmid_page = Paginator(analysis["plasmids"], 25).get_page(req.GET.get("p"))
    return render(
        req,
        "campaigns/simulation_detail.html",
        {
            "sim": sim,
            "enzs": sim.get_enzymes(),
            "pairs": sim.get_primers(),
            "dil": sim.get_dil_kwargs(),
            "res_files": list_res_files(sim),
            "analysis": analysis,
            "plasmid_page": plasmid_page,
        },
    )
    
@require_POST
def sim_rename(req, pk):
    sim = get_object_or_404(_accessible_sims(req), pk=pk)
    sim.name = (req.POST.get("name") or "").strip()[:200]
    sim.save(update_fields=["name"])
    messages.success(req, "Nom de la simulation mis à jour.")
    return redirect("campaigns:simulation_detail", pk=sim.pk)


def sim_dl(req, pk):
    sim = get_object_or_404(_accessible_sims(req), pk=pk)
    if not sim.result:
        raise Http404("Aucun résultat disponible.")
    return FileResponse(
        sim.result.open("rb"),
        as_attachment=True,
        filename=Path(sim.result.name).name,
    )

def sim_dl_plasmids(req, pk):
    sim = get_object_or_404(_accessible_sims(req), pk=pk)
    try:
        data = build_produced_plasmids_zip(sim)
    except SimulationError as exc:
        raise Http404(str(exc))
    return FileResponse(
        io.BytesIO(data),
        as_attachment=True,
        filename=f"simulation_{sim.pk}_plasmids.zip",
        content_type="application/zip",
    )

@require_POST
def sim_rerun(req, pk):
    sim = get_object_or_404(_accessible_sims(req), pk=pk)
    try:
        run_sim(sim)
        messages.success(req, f"Simulation #{sim.pk} relancée.")
    except SimulationError as exc:
        messages.error(req, f"Échec simulation #{sim.pk} : {exc}")
    return redirect("campaigns:simulation_detail", pk=sim.pk)


def tpl_list(req):
    tpls = _accessible_tpls(req.user).order_by("name")
    page = Paginator(tpls, 25).get_page(req.GET.get("page"))
    return render(req, "campaigns/template_list.html", {"page": page})

def tpl_dl(req, pk):
    tpl = get_object_or_404(_accessible_tpls(req.user), pk=pk)
    if not tpl.file:
        raise Http404("Aucun fichier associé à ce template.")
    return FileResponse(
        tpl.file.open("rb"),
        as_attachment=True,
        filename=Path(tpl.file.name).name,
    )

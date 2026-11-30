from functools import wraps

from django.contrib import messages
from django.contrib.auth import authenticate, login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import InscriptionForm
from .models import User


def staff_required(view_func):
    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied
        return view_func(request, *args, **kwargs)

    return _wrapped


def login_user(request):
    if request.method == 'POST':
        email = request.POST.get("email", "")
        password = request.POST.get("password", "")
        user = authenticate(request, username=email, password=password)
        if user is not None:
            login(request, user)
            return redirect('accueil')
        else:
            messages.error(request, 'Adresse email ou mot de passe incorrect.')
    return render(request, 'login.html')


def Inscription(request):
    if request.user.is_authenticated:
        return redirect('accueil')
    form = InscriptionForm()
    if request.method == 'POST':
        form = InscriptionForm(request.POST)
        if form.is_valid():
            form.save()
            email = form.cleaned_data.get('email')
            password = form.cleaned_data.get('password1')
            # connecter l'utilisateur après l'inscription
            user = authenticate(request, username=email, password=password)
            login(request, user)
            return redirect('accueil')
        else:
            messages.error(request, "Veuillez corriger les erreurs dans le formulaire.")
    else:
        form = InscriptionForm()
    return render(request, 'register.html', {'form': form})


@staff_required
def admin_user_list(request):
    q = request.GET.get("q", "").strip()
    users = User.objects.all()
    if q:
        users = users.filter(
            Q(username__icontains=q)
            | Q(last_name__icontains=q)
            | Q(first_name__icontains=q)
            | Q(email__icontains=q)
        )
    users = users.order_by("-is_staff", "email")
    return render(request, "accounts/user_list.html", {"users": users, "q": q})


@staff_required
@require_POST
def toggle_admin_user(request, pk):
    target = get_object_or_404(User, pk=pk)
    if target == request.user:
        messages.error(
            request,
            "Vous ne pouvez pas modifier votre propre statut d'administratrice.",
        )
        return redirect("admin_user_list")

    label = target.username or target.email
    if target.is_staff:
        target.is_staff = False
        target.is_superuser = False
        target.save(update_fields=["is_staff", "is_superuser"])
        messages.success(
            request,
            f"Les droits d'administratrice ont été retirés à {label}.",
        )
    else:
        target.is_staff = True
        target.is_superuser = True
        target.save(update_fields=["is_staff", "is_superuser"])
        messages.success(
            request,
            f"{label} a été promue au rang d'administratrice.",
        )
    return redirect("admin_user_list")
    
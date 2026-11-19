from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login
from django.contrib import messages
from .forms import InscriptionForm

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
            #connecter l'utilisateur après l'inscription
            user = authenticate(request, username=email, password=password)
            login(request, user)
            return redirect('accueil')
        else:
            messages.error(request, "Le mot de passe ou l'adresse email est incorrect.")
    else:
        form = InscriptionForm()
    return render(request, 'register.html', {'form': form})
    
from django.urls import path
from django.contrib.auth import views as auth_views
from . import views


urlpatterns = [
    path('login/', views.login_user, name='login_user'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('register/', views.Inscription, name='Inscription'),
    path('administration/', views.admin_user_list, name='admin_user_list'),
    path(
        'administration/utilisatrices/<int:pk>/toggle-admin/',
        views.toggle_admin_user,
        name='toggle_admin_user',
    ),
]
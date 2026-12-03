from django.urls import path

from . import views

app_name = "campaigns"

urlpatterns = [
    path("", views.sim_list, name="simulation_list"),
    path("simulate/", views.sim_create, name="simulation_create"),
    path("simulations/<int:pk>/", views.sim_detail, name="simulation_detail"),
    path("simulations/<int:pk>/download/", views.sim_dl, name="simulation_download_result"),
    path("simulations/<int:pk>/rerun/", views.sim_rerun, name="simulation_rerun"),
    path("simulations/<int:pk>/rename/", views.sim_rename, name="simulation_rename"),
    path("templates/", views.tpl_list, name="template_list"),
    path("templates/<int:pk>/download/", views.tpl_dl, name="template_download"),
    path("simulations/<int:pk>/download-plasmids/", views.sim_dl_plasmids, name="simulation_download_plasmids"),
    path("simulations/<int:pk>/gel/", views.sim_gel_undigested, name="simulation_gel_undigested"),
    path("simulations/<int:pk>/gel-file/<str:filename>", views.sim_gel_file, name="simulation_gel_file"),
]

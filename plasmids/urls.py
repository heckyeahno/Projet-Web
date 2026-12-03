from django.urls import path

from . import views

app_name = "plasmids"

urlpatterns = [
    path("", views.plasmid_list, name="plasmid_list"),
    path("<int:pk>/", views.plasmid_detail, name="plasmid_detail"),
    path("collections/", views.collection_list, name="collection_list"),
    path("collections/<int:pk>/", views.collection_detail, name="collection_detail"),
    path("collections/<int:pk>/download/", views.collection_download, name="collection_download"),
]
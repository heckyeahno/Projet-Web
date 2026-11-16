from django.conf import settings
from django.db import models

from plasmids.models import Collection, MappingTable


class CampaignTemplate(models.Model):
    name = models.CharField(max_length=200)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="templates",
        null=True,
        blank=True,
    )
    is_public = models.BooleanField(default=False)
    file = models.FileField(upload_to="templates/")

    def __str__(self):
        return self.name


class Simulation(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="simulations"
    )
    filled_template = models.FileField(upload_to="simulations/")
    collections = models.ManyToManyField(Collection, related_name="simulations")
    mapping_tables = models.ManyToManyField(MappingTable, related_name="simulations")
    enzymes = models.CharField(max_length=200, blank=True)
    primers = models.CharField(max_length=200, blank=True)
    default_concentration = models.FloatField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    result = models.FileField(upload_to="results/", blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Simulation {self.id}"
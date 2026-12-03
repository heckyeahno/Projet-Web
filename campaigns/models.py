import re

from django.conf import settings
from django.core.validators import MinValueValidator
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
    class Status(models.TextChoices):
        PENDING = "pending", "En attente"
        RUNNING = "running", "En cours"
        SUCCESS = "success", "Terminée"
        FAILED = "failed", "Échec"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="simulations",
        null=True,
        blank=True,
    )
    name = models.CharField("nom", max_length=200, blank=True)
    filled_template = models.FileField(upload_to="simulations/")
    collections = models.ManyToManyField(Collection, related_name="simulations")
    mapping_tables = models.ManyToManyField(MappingTable, related_name="simulations")

    enzymes = models.CharField(max_length=200, blank=True)
    primers = models.CharField(max_length=200, blank=True)
    primers_f = models.FileField(upload_to="simulations/primers/", null=True, blank=True)

    conc_f = models.FileField(upload_to="simulations/concentrations/", null=True, blank=True)
    plasmid_C = models.JSONField(default=dict, blank=True)
    default_concentration = models.FloatField(
        null=True, blank=True, validators=[MinValueValidator(0.0)]
    )

    expectd_C_out = models.FloatField(
        null=True, blank=True, validators=[MinValueValidator(0.0)]
    )
    out_V = models.FloatField(
        null=True, blank=True, validators=[MinValueValidator(0.0)]
    )
    enz_buf_V = models.FloatField(
        null=True, blank=True, validators=[MinValueValidator(0.0)]
    )
    min_punc_V = models.FloatField(
        null=True, blank=True, validators=[MinValueValidator(0.0)]
    )
    punc_V_10x = models.FloatField(
        null=True, blank=True, validators=[MinValueValidator(0.0)]
    )
    min_rem_V = models.FloatField(
        null=True, blank=True, validators=[MinValueValidator(0.0)]
    )
    dil_params = models.JSONField(default=dict, blank=True)

    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    err_msg = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    result = models.FileField(upload_to="results/", blank=True)

    @property
    def label(self):
        return self.name or f"Simulation #{self.pk}"

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Simulation {self.id}"

    def get_enzymes(self) -> list[str]:
        if not self.enzymes:
            return []
        return [x.strip() for x in re.split(r"[,;\n]+", self.enzymes) if x.strip()]

    def get_primers(self) -> list[tuple[str, str]]:
        if not self.primers:
            return []
        pairs: list[tuple[str, str]] = []
        for chunk in re.split(r"[;\n]+", self.primers):
            c = chunk.strip()
            if not c:
                continue
            parts = [p.strip() for p in re.split(r"[,:\s]+", c) if p.strip()]
            if len(parts) == 2:
                pairs.append((parts[0], parts[1]))
        return pairs

    def get_dil_kwargs(self) -> dict[str, float]:
        p: dict[str, float] = {}
        if isinstance(self.dil_params, dict):
            p.update(self.dil_params)
        fields = {
            "default_mass_concentration": self.default_concentration,
            "expected_concentration_in_output": self.expectd_C_out,
            "output_plasmid_expected_volume": self.out_V,
            "enzyme_and_buffer_volume": self.enz_buf_V,
            "minimal_puncture_volume": self.min_punc_V,
            "puncture_volume_10x": self.punc_V_10x,
            "minimal_remaining_well_volume": self.min_rem_V,
        }
        for k, v in fields.items():
            if v is not None:
                p[k] = v
        return p

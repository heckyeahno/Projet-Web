from django.conf import settings
from django.db import models


class Plasmid(models.Model):
    pid = models.CharField(max_length=50, db_index=True)
    name = models.CharField(max_length=100, blank=True, db_index=True)
    sequence = models.TextField()
    length = models.PositiveIntegerField()
    genbank = models.TextField(blank=True)

    def __str__(self):
        return self.pid


class Annotation(models.Model):
    plasmid = models.ForeignKey(
        Plasmid, on_delete=models.CASCADE, related_name="annotations"
    )
    feature_type = models.CharField(max_length=50, db_index=True)
    label = models.CharField(max_length=200, blank=True, db_index=True)
    start = models.PositiveIntegerField()
    end = models.PositiveIntegerField()
    strand = models.SmallIntegerField(default=1)

    def __str__(self):
        return f"{self.feature_type} {self.label}"


class Collection(models.Model):
    name = models.CharField(max_length=200)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="collections",
        null=True,
        blank=True,
    )
    is_public = models.BooleanField(default=False)
    plasmids = models.ManyToManyField(Plasmid, related_name="collections", blank=True)

    def __str__(self):
        return self.name


class MappingTable(models.Model):
    name = models.CharField(max_length=200)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="mapping_tables",
        null=True,
        blank=True,
    )
    is_public = models.BooleanField(default=False)

    def __str__(self):
        return self.name


class MappingEntry(models.Model):
    table = models.ForeignKey(
        MappingTable, on_delete=models.CASCADE, related_name="entries"
    )
    pid = models.CharField(max_length=50, db_index=True)
    name = models.CharField(max_length=100, db_index=True)
    type = models.CharField(max_length=50, blank=True)

    class Meta:
        unique_together = ("table", "pid")

    def __str__(self):
        return f"{self.pid} → {self.name}"
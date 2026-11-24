from django.contrib import admin

from .models import Annotation, Collection, MappingEntry, MappingTable, Plasmid


class AnnotationInline(admin.TabularInline):
    model = Annotation
    extra = 0


@admin.register(Plasmid)
class PlasmidAdmin(admin.ModelAdmin):
    list_display = ("pid", "name", "length")
    search_fields = ("pid", "name")
    inlines = [AnnotationInline]


@admin.register(Collection)
class CollectionAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "is_public")
    list_filter = ("is_public",)
    search_fields = ("name",)
    filter_horizontal = ("plasmids",)


class MappingEntryInline(admin.TabularInline):
    model = MappingEntry
    extra = 0


@admin.register(MappingTable)
class MappingTableAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "is_public")
    list_filter = ("is_public",)
    search_fields = ("name",)
    inlines = [MappingEntryInline]
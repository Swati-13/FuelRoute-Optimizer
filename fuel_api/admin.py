from django.contrib import admin
from django.contrib.admin import ModelAdmin

# Register your models here.
from fuel_api.models import FuelStation


class FuelStationAdmin(ModelAdmin):
    list_display = ["opis_id", "name", "city", "latitude", "longitude"]


admin.site.register(FuelStation, FuelStationAdmin)

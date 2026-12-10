from django.urls import path

from .views import SimulationDetailView, SimulationSubmitView

urlpatterns = [
    path("simulations/", SimulationSubmitView.as_view(), name="simulation-submit"),
    path("simulations/<uuid:run_id>/", SimulationDetailView.as_view(), name="simulation-detail"),
]

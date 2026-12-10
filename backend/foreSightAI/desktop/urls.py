from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="desktop-home"),
    path("projects/new/", views.create_project, name="desktop-create"),
    path("projects/<uuid:project_id>/", views.project_detail, name="desktop-project"),
    path("projects/<uuid:project_id>/actions/", views.project_action, name="desktop-action"),
    path("projects/<uuid:project_id>/reports/<int:job_id>/", views.report_detail, name="desktop-report"),
]

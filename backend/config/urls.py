from django.contrib import admin
from django.urls import include, path

from apps.accounts.views import LoginView, MeView

admin.site.site_header = "Доска заказов"
admin.site.site_title = "Доска заказов"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/auth/login/", LoginView.as_view()),
    path("api/me/", MeView.as_view()),
    path("api/", include("apps.boards.urls")),
]

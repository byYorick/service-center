from django.urls import path

from apps.quality.views import ProtocolView, TemplateView

urlpatterns = [
    path("quality/templates/", TemplateView.as_view(), name="quality-templates"),
    path("orders/<int:order_id>/quality/", ProtocolView.as_view(), name="order-quality"),
]

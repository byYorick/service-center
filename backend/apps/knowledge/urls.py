from django.urls import path

from apps.knowledge.views import RepairCaseListView, RepairCasePublishView

urlpatterns = [
    path("repair-cases/", RepairCaseListView.as_view(), name="repair-cases"),
    path(
        "orders/<int:order_id>/repair-case/",
        RepairCasePublishView.as_view(),
        name="order-repair-case",
    ),
]

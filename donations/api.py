from django.db import transaction

from rest_framework import views
from rest_framework import status
from rest_framework.response import Response

from donations.models import PopupDismissCount, PopupViewCount


class CountPopupDismissView(views.APIView):
    def post(self, request):
        with transaction.atomic():
            dismiss_count = PopupDismissCount.objects.first()
            if not dismiss_count:
                dismiss_count = PopupDismissCount.objects.create(count=1)
            else:
                dismiss_count.count += 1
                dismiss_count.save()
            return Response({"message": "Dismiss Recorded"}, status=status.HTTP_200_OK)


class CountPopupView(views.APIView):
    def post(self, request):
        with transaction.atomic():
            if url := request.data.get("url", None):
                view_count, created = PopupViewCount.objects.get_or_create(
                    url=url, defaults={"count": 1}
                )
                if not created:
                    view_count.count += 1
                    view_count.save()
                return Response({"message": "View Recorded"}, status=status.HTTP_200_OK)
            else:
                return Response(
                    {"error": "URL Required"}, status=status.HTTP_400_BAD_REQUEST
                )

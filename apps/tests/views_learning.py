"""Learning path API: goals, progress, recommendations and spaced-repetition review."""

from __future__ import annotations

from django.utils.dateparse import parse_date
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.tests import learning_service as svc
from apps.tests.models import ReviewCard


def _subject(request) -> str:
    subject = (request.GET.get("subject") or request.data.get("subject") or "").strip().lower()
    if subject not in svc.SUBJECTS:
        profile = getattr(request.user, "profile", None)
        subject = getattr(profile, "active_subject", "") or "uzbek"
    return subject if subject in svc.SUBJECTS else "uzbek"


@api_view(["GET", "PUT"])
@permission_classes([IsAuthenticated])
def learning_overview_view(request):
    subject = _subject(request)
    if request.method == "PUT":
        raw_date = request.data.get("target_date")
        target_date = parse_date(str(raw_date)) if raw_date else None
        if raw_date and target_date is None:
            return Response({"detail": "Invalid date."}, status=400)
        try:
            svc.save_goal(request.user, subject, target_percentage=int(request.data.get("target_percentage", 0)),
                          weekly_tests=int(request.data.get("weekly_tests", 0)), target_date=target_date)
        except (TypeError, ValueError) as exc:
            return Response({"detail": str(exc)}, status=400)
    svc.sync_review_cards(request.user, subject)
    return Response(svc.learning_overview(request.user, subject))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def review_due_view(request):
    subject = _subject(request)
    svc.sync_review_cards(request.user, subject)
    return Response({"results": svc.due_cards(request.user, subject)})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def review_answer_view(request, card_id: int):
    choice_ids = request.data.get("choice_ids") or []
    if not isinstance(choice_ids, list) or not all(type(i) is int for i in choice_ids):
        return Response({"detail": "choice_ids must be a list of IDs."}, status=400)
    try:
        return Response(svc.answer_card(request.user, card_id, choice_ids=choice_ids,
                                        text=str(request.data.get("text") or "")[:255]))
    except ReviewCard.DoesNotExist:
        return Response(status=404)
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=409)

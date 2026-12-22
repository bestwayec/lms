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
    raw_subject = (request.GET.get("subject") or "").strip().lower()
    subject = "" if raw_subject == "all" else _subject(request)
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


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def subject_center_view(request, subject: str = "uzbek"):
    """Rasch subject center (uzbek, chemistry, biology, law) from the student's own released records."""
    from apps.tests.subject_center import subject_center

    subj = (subject or "uzbek").strip().lower()
    if subj not in ("uzbek", "chemistry", "biology", "law"):
        return Response(
            {
                "code": "unsupported_rasch_subject_center",
                "detail": "Rasch subject centers support uzbek, chemistry, biology, and law. English uses its dedicated English Center.",
            },
            status=400,
        )
    svc.sync_review_cards(request.user, subj)
    return Response(subject_center(request.user, subj))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def uzbek_center_view(request):
    """Ona tili va adabiyot subject center from the student's own released records."""
    from apps.tests.subject_center import uzbek_center

    svc.sync_review_cards(request.user, "uzbek")
    return Response(uzbek_center(request.user))


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def bookmark_view(request):
    """Save an answered question from a released result to the revision deck."""
    from apps.tests.subject_center import bookmark_question

    question_id = request.data.get("question_id")
    if type(question_id) is not int or not 0 < question_id < 2**63:
        return Response({"detail": "question_id is required."}, status=400)
    try:
        card, created = bookmark_question(request.user, question_id)
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=404)
    return Response({"card_id": card.pk, "created": created}, status=201 if created else 200)

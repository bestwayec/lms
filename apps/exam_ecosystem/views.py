"""API views for SubjectExamProfile admin registry, UnifiedExamResult, and Center Overview."""

from __future__ import annotations

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import AdministrativeAuditEvent

from .i18n import eco_msg, resolve_lang
from .models import SubjectExamProfile, UnifiedExamResult
from .permissions import IsEcosystemSuperadmin
from .profiles import (
    ensure_default_subject_profiles,
    list_subject_profiles,
    normalize_subject_code,
    serialize_subject_profile,
)
from .services import ResultQueryService, serialize_unified_result


def _apply_profile_patch(profile: SubjectExamProfile, data: dict, actor_id: int, lang: str) -> tuple[dict | None, int]:
    """Validate and apply a Superadmin PATCH onto SubjectExamProfile with audit logging."""
    updates: dict = {}
    before: dict = {}
    after: dict = {}

    if "default_rasch_duration_minutes" in data:
        try:
            dur = int(data["default_rasch_duration_minutes"])
        except (TypeError, ValueError):
            return {"code": "INVALID_DURATION", "detail": eco_msg("INVALID_DURATION", lang)}, 400
        if dur < 5 or dur > 360:
            return {"code": "INVALID_DURATION", "detail": eco_msg("INVALID_DURATION", lang)}, 400
        before["default_rasch_duration_minutes"] = profile.default_rasch_duration_minutes
        updates["default_rasch_duration_minutes"] = dur
        after["default_rasch_duration_minutes"] = dur

    if "allowed_duration_presets" in data:
        raw_presets = data["allowed_duration_presets"]
        if not isinstance(raw_presets, list) or not raw_presets:
            return {"code": "INVALID_PRESETS", "detail": eco_msg("INVALID_PRESETS", lang)}, 400
        clean_presets: list[int] = []
        for item in raw_presets:
            try:
                val = int(item)
            except (TypeError, ValueError):
                return {"code": "INVALID_PRESETS", "detail": eco_msg("INVALID_PRESETS", lang)}, 400
            if val < 5 or val > 360:
                return {"code": "INVALID_PRESETS", "detail": eco_msg("INVALID_PRESETS", lang)}, 400
            if val not in clean_presets:
                clean_presets.append(val)
        clean_presets.sort()
        before["allowed_duration_presets"] = profile.allowed_duration_presets
        updates["allowed_duration_presets"] = clean_presets
        after["allowed_duration_presets"] = clean_presets

    for bool_field in (
        "allow_custom_duration",
        "allow_unlimited_practice",
        "has_essay_module",
        "is_active",
    ):
        if bool_field in data:
            val = bool(data[bool_field])
            before[bool_field] = getattr(profile, bool_field)
            updates[bool_field] = val
            after[bool_field] = val

    for str_field in ("title_uz", "title_ru", "title_en"):
        if str_field in data and str(data[str_field] or "").strip():
            val = str(data[str_field]).strip()[:120]
            before[str_field] = getattr(profile, str_field)
            updates[str_field] = val
            after[str_field] = val

    for json_field in ("cbt_tools_json", "exam_structure_json"):
        if json_field in data and isinstance(data[json_field], dict):
            before[json_field] = getattr(profile, json_field)
            merged = dict(getattr(profile, json_field) or {})
            merged.update(data[json_field])
            updates[json_field] = merged
            after[json_field] = merged

    if "sort_order" in data:
        try:
            so = max(0, min(999, int(data["sort_order"])))
            updates["sort_order"] = so
            after["sort_order"] = so
        except (TypeError, ValueError):
            pass

    if not updates:
        return serialize_subject_profile(profile, lang=lang), 200

    for k, v in updates.items():
        setattr(profile, k, v)
    profile.save(update_fields=[*updates.keys(), "updated_at"])

    AdministrativeAuditEvent.objects.create(
        actor_id=actor_id,
        subject_id=profile.pk,
        action="subject_profile_update",
        reason=f"Updated {profile.subject_code}",
        details={"subject_code": profile.subject_code, "before": before, "after": after},
    )
    return serialize_subject_profile(profile, lang=lang), 200


class PanelSubjectProfilesView(APIView):
    permission_classes = [IsEcosystemSuperadmin]

    def get(self, request: Request) -> Response:
        lang = resolve_lang(request)
        ensure_default_subject_profiles()
        return Response(
            {"results": list_subject_profiles(include_inactive=True, lang=lang)},
            status=status.HTTP_200_OK,
        )

    def patch(self, request: Request) -> Response:
        lang = resolve_lang(request)
        ensure_default_subject_profiles()
        data = request.data if isinstance(request.data, dict) else {}
        items = data.get("profiles")
        if not isinstance(items, list):
            # Support single-object patch when subject_code is provided in body.
            code = normalize_subject_code(str(data.get("subject_code") or ""))
            if not code:
                return Response(
                    {"code": "SUBJECT_NOT_FOUND", "detail": eco_msg("SUBJECT_NOT_FOUND", lang)},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            items = [data]

        updated: list[dict] = []
        for entry in items:
            if not isinstance(entry, dict):
                continue
            code = normalize_subject_code(str(entry.get("subject_code") or ""))
            if not code:
                return Response(
                    {"code": "SUBJECT_NOT_FOUND", "detail": eco_msg("SUBJECT_NOT_FOUND", lang)},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            profile = get_object_or_404(SubjectExamProfile, subject_code=code)
            res, code_status = _apply_profile_patch(profile, entry, request.user.pk, lang)
            if code_status >= 400:
                return Response(res, status=code_status)
            if res is not None:
                updated.append(res)
        return Response({"results": updated}, status=status.HTTP_200_OK)


class PanelSubjectProfileDetailView(APIView):
    permission_classes = [IsEcosystemSuperadmin]

    def get(self, request: Request, subject_code: str) -> Response:
        lang = resolve_lang(request)
        ensure_default_subject_profiles()
        norm = normalize_subject_code(subject_code) or subject_code
        profile = get_object_or_404(SubjectExamProfile, subject_code=norm)
        return Response(serialize_subject_profile(profile, lang=lang), status=status.HTTP_200_OK)

    def patch(self, request: Request, subject_code: str) -> Response:
        lang = resolve_lang(request)
        ensure_default_subject_profiles()
        norm = normalize_subject_code(subject_code) or subject_code
        profile = get_object_or_404(SubjectExamProfile, subject_code=norm)
        data = request.data if isinstance(request.data, dict) else {}
        res, code_status = _apply_profile_patch(profile, data, request.user.pk, lang)
        return Response(res, status=code_status)


class ResultsSummaryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        lang = resolve_lang(request)
        subject_param = request.query_params.get("subject")
        payload = ResultQueryService.get_summary(request.user, subject_code=subject_param, lang=lang)
        return Response(payload, status=status.HTTP_200_OK)


class ResultsHistoryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        lang = resolve_lang(request)
        subject_param = request.query_params.get("subject")
        try:
            limit = int(request.query_params.get("limit") or 50)
        except (TypeError, ValueError):
            limit = 50
        payload = ResultQueryService.get_history(
            request.user,
            subject_code=subject_param,
            limit=limit,
            lang=lang,
        )
        return Response(payload, status=status.HTTP_200_OK)


class ResultDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request, result_id: int) -> Response:
        lang = resolve_lang(request)
        row = get_object_or_404(
            UnifiedExamResult.objects.select_related("user", "exam", "center", "teacher", "group"),
            pk=result_id,
        )
        if not ResultQueryService.can_view_result(request.user, row):
            return Response(
                {"code": "RESULT_ACCESS_DENIED", "detail": eco_msg("RESULT_ACCESS_DENIED", lang)},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(serialize_unified_result(row, lang=lang, include_detail=True), status=status.HTTP_200_OK)


class CenterOverviewView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        lang = resolve_lang(request)
        raw_cid = request.query_params.get("center_id")
        center_id = None
        if raw_cid not in (None, ""):
            try:
                center_id = int(raw_cid)
            except (TypeError, ValueError):
                return Response(
                    {"code": "CENTER_ACCESS_DENIED", "detail": eco_msg("CENTER_ACCESS_DENIED", lang)},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        payload, code_status = ResultQueryService.get_center_overview(
            request.user,
            center_id=center_id,
            lang=lang,
        )
        return Response(payload, status=code_status)


class PanelEcosystemAuditEventsView(APIView):
    """Superadmin-only bounded read-only AdministrativeAuditEvent trail (latest <=100)."""

    permission_classes = [IsEcosystemSuperadmin]

    def get(self, request: Request) -> Response:
        from apps.accounts.models import User

        action_filter = str(request.query_params.get("action") or "").strip()
        try:
            limit = int(request.query_params.get("limit") or 100)
        except (TypeError, ValueError):
            limit = 100
        limit = max(1, min(limit, 100))

        qs = AdministrativeAuditEvent.objects.order_by("-created_at", "-id")
        if action_filter:
            qs = qs.filter(action=action_filter)
        rows = list(qs[:limit])

        actor_ids = {r.actor_id for r in rows if r.actor_id}
        actors = {
            u.pk: u
            for u in User.objects.filter(pk__in=actor_ids).only("id", "email", "first_name", "last_name")
        }
        available_actions = list(
            AdministrativeAuditEvent.objects.values_list("action", flat=True).distinct().order_by("action")[:100]
        )

        results = []
        for r in rows:
            actor = actors.get(r.actor_id)
            actor_name = (actor.get_full_name() or actor.email) if actor is not None else f"#{r.actor_id}"
            results.append(
                {
                    "id": r.pk,
                    "action": r.action,
                    "actor_id": r.actor_id,
                    "actor_name": actor_name,
                    "actor_email": actor.email if actor is not None else "",
                    "subject_id": r.subject_id,
                    "reason": r.reason,
                    "details": r.details if isinstance(r.details, dict) else {},
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
            )

        return Response(
            {
                "count": len(results),
                "available_actions": available_actions,
                "results": results,
            },
            status=status.HTTP_200_OK,
        )


"""
Telegram Mini App views — auto-login, auto-register, TMA page.

Flow:
    1. User opens TMA in Telegram → Telegram sends initData
    2. Backend validates HMAC-SHA256 hash
    3. If user exists → auto-login, return JWT
    4. If user doesn't exist → auto-register + auto-login
    5. Render TMA HTML with JWT token
"""

from __future__ import annotations

import logging

from django.conf import settings
from django.contrib.auth import get_user_model, login
from django.http import HttpRequest, HttpResponse
from django.middleware.csrf import get_token
from django.shortcuts import redirect
from django.views.decorators.clickjacking import xframe_options_exempt
from django.views.decorators.csrf import csrf_exempt, ensure_csrf_cookie
from rest_framework import status
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from apps.accounts.services.session_tokens import SessionRefreshToken
from apps.core.spa import serve_spa_shell

from .services import TMA_DATA_MAX_AGE, TelegramMiniAppService
from apps.accounts.services.telegram_identity import (
    TelegramIdentityUnverified,
    get_or_create_telegram_user,
)
from apps.payments.entitlements import (
    QuotaDenied,
    commit_usage,
    enforce_essay_quota,
    release_usage,
)
from apps.payments.models import SubscriptionUsage

User = get_user_model()
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Auto Login / Register (API)
# ---------------------------------------------------------------------------


def _get_client_ip(request: Request) -> str:
    xff = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "unknown")


# Authentication is verified via Telegram HMAC-SHA256 initData, not cookies.
# Clearing authentication_classes prevents DRF SessionAuthentication from
# enforcing CSRF against a stale sessionid cookie on WebView reopen.
@csrf_exempt
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def tma_auth_view(request: Request) -> Response:
    """
    POST /api/telegram/auth/

    Telegram Mini App auth endpoint.

    Request body:
    {
        "init_data": "query_id=...&user={...}&auth_date=...&hash=..."
    }

    Response:
    {
        "success": true,
        "user": {"id": 1, "email": "...", "full_name": "..."},
        "tokens": {"access": "eyJ...", "refresh": "eyJ..."},
        "is_new_user": false
    }
    """
    from django.core.cache import cache

    # Throttle credential issuance: 60/min per IP
    ip = _get_client_ip(request)
    tkey = f"tma-auth:{ip}"
    cnt = cache.get(tkey, 0)
    if cnt >= 60:
        return Response(
            {
                "success": False,
                "error": "Juda ko'p so'rov. Bir ozdan keyin urinib ko'ring.",
            },
            status=status.HTTP_429_TOO_MANY_REQUESTS,
        )
    try:
        cache.incr(tkey)
    except ValueError:
        cache.set(tkey, 1, timeout=60)

    init_data = request.data.get("init_data") or request.data.get("initData") or ""
    if not isinstance(init_data, str) or len(init_data) > 8192:
        return Response(
            {"success": False, "error": "initData juda uzun."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Validate Telegram initData
    telegram_user = TelegramMiniAppService.validate_init_data(init_data)

    if not telegram_user or type(telegram_user.get("id")) is not int:
        return Response(
            {"success": False, "error": "Telegram autentifikatsiya xatoligi."},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    # The signature is canonical even if the same signed fields are reordered.
    # Atomic cache.add protects concurrent requests across production workers.
    if not cache.add(f"tma-auth-used:{telegram_user['_signature']}", True, TMA_DATA_MAX_AGE + 300):
        return Response(
            {"success": False, "error": "Telegram launch already used. Reopen GRANDEC from Telegram."},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    tg_id = telegram_user["id"]
    first_name = telegram_user.get("first_name", "")
    last_name = telegram_user.get("last_name", "")
    username = telegram_user.get("username", "")

    try:
        user, is_new_user = get_or_create_telegram_user(
            {
                "id": tg_id,
                "first_name": first_name,
                "last_name": last_name,
                "username": username,
            }
        )
    except TelegramIdentityUnverified as exc:
        return Response(
            {"success": False, "error": str(exc)},
            status=status.HTTP_409_CONFLICT,
        )
    except ValueError:
        return Response(
            {"success": False, "error": "Telegram ID noto'g'ri."},
            status=status.HTTP_401_UNAUTHORIZED,
        )
    if is_new_user:
        logger.info("New TMA user registered: tg_id=%d, user_id=%d", tg_id, user.id)

    if not user.is_active:
        return Response(
            {"success": False, "error": "Hisob faol emas."},
            status=status.HTTP_403_FORBIDDEN,
        )

    # Generate JWT tokens
    refresh = SessionRefreshToken.for_user(user)
    access_token = str(refresh.access_token)
    refresh_token = str(refresh)

    # Also login via Django session (for template rendering / session bridge)
    # and issue a CSRF token cookie so WebView session calls never fail CSRF.
    login(request, user)
    get_token(request)

    from apps.accounts.access import is_platform_admin

    return Response(
        {
            "success": True,
            "user": {
                "id": user.id,
                "email": user.email,
                "full_name": user.get_full_name(),
                "role": user.role,
                "first_name": user.first_name,
                "last_name": user.last_name,
                "is_staff": user.is_staff,
                "is_superuser": user.is_superuser,
                "is_platform_admin": is_platform_admin(user),
                "plan": getattr(getattr(user, "profile", None), "plan", "free"),
                "active_subject": getattr(getattr(user, "profile", None), "active_subject", "uzbek"),
                "telegram_chat_id": user.telegram_chat_id,
            },
            "start_param": telegram_user.get("start_param", ""),
            "tokens": {
                "access": access_token,
                "refresh": refresh_token,
            },
            "is_new_user": is_new_user,
        },
        status=status.HTTP_200_OK,
    )


# ---------------------------------------------------------------------------
# TMA Main Page
# ---------------------------------------------------------------------------


@xframe_options_exempt
@ensure_csrf_cookie
def tma_index_view(request: HttpRequest) -> HttpResponse:
    """Serve the Mini App shell on both entry paths with its own frame policy."""
    response = serve_spa_shell(request, fallback=request.path)
    if request.path == "/tma/" and response.status_code == 302:
        # Preserve the unbaked route fallback. Bare /tma falls through to the
        # normal missing-shell handling instead of redirecting back here.
        query = request.META.get("QUERY_STRING", "")
        response = redirect(f"/tma?{query}" if query else "/tma")
    response["Cache-Control"] = "no-store"
    policy = "frame-ancestors https://web.telegram.org"
    if not settings.DEBUG:
        policy += (
            "; default-src 'self'; script-src 'self' https://accounts.google.com https://telegram.org"
            "; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https:"
            "; media-src 'self' blob:; connect-src 'self' wss: https://accounts.google.com https://api.telegram.org"
            "; frame-src 'self' https://accounts.google.com; font-src 'self' data:; object-src 'none'; base-uri 'self'"
        )
    response["Content-Security-Policy"] = policy
    return response


# ---------------------------------------------------------------------------
# TMA Profile (requires JWT)
# ---------------------------------------------------------------------------


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def tma_profile_view(request: Request) -> Response:
    """GET /api/telegram/profile/ — Current user profile for TMA."""
    user = request.user
    from django.core.cache import cache

    cache_key = f"tma_prof_stats:{user.id}"
    cached_stats = cache.get(cache_key)

    if cached_stats is None:
        from apps.results.models import Result, Certificate
        from apps.games.models import UserGameScore
        from apps.essays.models import EssaySubmission
        from django.db.models import Count, Q, Sum

        result_agg = Result.objects.filter(student=user).aggregate(
            taken=Count("id"),
            passed=Count("id", filter=Q(is_passed=True)),
        )
        total_xp = (
            UserGameScore.objects.filter(user=user).aggregate(total=Sum("total_xp"))["total"]
            or 0
        )
        profile = getattr(user, "profile", None)
        profile_xp = getattr(profile, "xp_points", 0)
        streak = getattr(profile, "current_streak", 0)
        w_xp = getattr(profile, "weekly_xp", 0)
        w_league = getattr(profile, "weekly_league", "bronze")

        cached_stats = {
            "tests_taken": result_agg["taken"] or 0,
            "tests_passed": result_agg["passed"] or 0,
            "certificates": Certificate.objects.filter(student=user).count(),
            "total_xp": max(total_xp, profile_xp),
            "essays_written": EssaySubmission.objects.filter(student=user).count(),
            "current_streak": streak,
            "weekly_xp": w_xp,
            "weekly_league": w_league,
            "leaderboard_opt_in": bool(getattr(profile, "leaderboard_opt_in", False)),
            "leaderboard_pseudonym": getattr(profile, "leaderboard_pseudonym", ""),
            "streak_opt_in": bool(getattr(profile, "streak_opt_in", True)),
        }
        cache.set(cache_key, cached_stats, timeout=60)

    return Response(
        {
            "user": {
                "id": user.id,
                "email": user.email,
                "full_name": user.get_full_name(),
                "role": user.role,
            },
            "stats": cached_stats,
        }
    )


# -----------------------------------------------------------------------
# TMA Arena (API) — live stats, leaderboard, pending invites
# -----------------------------------------------------------------------


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def tma_arena_view(request: Request) -> Response:
    """
    GET /api/telegram/arena/

    Combined payload for the Mini App arena screen:
        stats      — my ELO rating, W/L/D, win streak, accuracy, XP/coins
        leaderboard — top 20 players by ELO rating
        invites    — my pending custom-room invite codes
    """
    from apps.arena import services
    from apps.arena.models import ArenaProfile, ArenaRoom

    user = request.user
    profile = services.get_or_create_profile(user)
    rank = (
        ArenaProfile.objects.filter(
            user__is_bot=False, rating__gt=profile.rating
        ).count()
        + 1
    )

    xp = coins = 0
    try:
        score = user.game_scores.filter(game__slug=services.ARENA_GAME_SLUG).first()
        if score:
            xp, coins = score.total_xp, score.total_coins
    except Exception:
        pass

    leaderboard = [
        {
            "rank": i + 1,
            "user_id": r.user_id,
            "name": r.user.get_full_name() or r.user.email,
            "rating": r.rating,
            "wins": r.wins,
            "losses": r.losses,
            "current_win_streak": r.current_win_streak,
            "accuracy": r.accuracy,
        }
        for i, r in enumerate(
            ArenaProfile.objects.filter(user__is_bot=False)
            .select_related("user")
            .order_by("-rating")[:20]
        )
    ]

    invites = [
        {
            "room_code": room.room_code,
            "url": f"/arena/{room.room_code}/",
        }
        for room in ArenaRoom.objects.filter(
            player1=user,
            mode=ArenaRoom.Mode.CUSTOM,
            status=ArenaRoom.Status.WAITING,
        ).order_by("-created_at")
    ]

    return Response(
        {
            "stats": {
                "rating": profile.rating,
                "rank": rank,
                "wins": profile.wins,
                "losses": profile.losses,
                "draws": profile.draws,
                "duels_played": profile.duels_played,
                "current_win_streak": profile.current_win_streak,
                "best_win_streak": profile.best_win_streak,
                "accuracy": profile.accuracy,
                "win_rate": profile.win_rate,
                "xp": xp,
                "coins": coins,
            },
            "leaderboard": leaderboard,
            "invites": invites,
        }
    )


# -----------------------------------------------------------------------
# TMA Tests List (API)
# -----------------------------------------------------------------------


def invalidate_tma_tests_cache():
    """Global invalidation helper for TMA test catalog cache."""
    from django.core.cache import cache

    try:
        cache.incr("tma_tests_global_version")
    except Exception:
        cache.set("tma_tests_global_version", 2, timeout=None)


def _tma_user_cache_key(user) -> str:
    """Generate a cache key that changes immediately if the user's permissions,
    enrolled groups, homework assignments, or subscription status change."""
    from django.core.cache import cache
    from apps.courses.models import Homework, StudentGroup
    from apps.tests.access_policy import premium_test_subjects

    global_ver = cache.get("tma_tests_global_version", 1)
    is_adm = int(bool(getattr(user, "is_superuser", False) or getattr(user, "role", "") == "admin"))
    is_stf = int(bool(getattr(user, "is_staff", False) or getattr(user, "role", "") == "teacher"))
    premium_subjects = premium_test_subjects(user)

    my_group_ids = tuple(
        StudentGroup.objects.filter(students=user, status=StudentGroup.Status.ACTIVE)
        .order_by("id")
        .values_list("id", flat=True)
    )
    hw_test_ids = tuple(
        Homework.objects.filter(
            Homework.recipient_q(user),
            test__isnull=False,
        )
        .exclude(status=Homework.Status.CANCELLED)
        .order_by("test_id")
        .values_list("test_id", flat=True)
        .distinct()
    )

    state_sig = f"{global_ver}_{is_adm}_{is_stf}_{hash((premium_subjects, my_group_ids, hw_test_ids))}"
    return f"tma_tests_u_{user.id}_{state_sig}"


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def tma_tests_view(request: Request) -> Response:
    """GET /api/telegram/tests/[?subject=uzbek|chemistry|biology|law|english] — All-subject TMA tests."""
    from django.core.cache import cache
    from django.db.models import Count
    from apps.tests.models import Test
    from apps.tests.rash_architecture import assessment_subject, is_english_assessment
    from apps.tests.views import visible_tests

    user = request.user
    subject_filter = (request.query_params.get("subject") or "").strip().lower()
    cache_key = _tma_user_cache_key(user)
    tests_payload = cache.get(cache_key)

    if tests_payload is None:
        qs = visible_tests(
            Test.objects.filter(is_active=True)
            .select_related("course", "rash_package")
            .annotate(total_questions=Count("questions", filter=Test.counted_questions_q())),
            user,
        ).order_by("-created_at")[:100]

        tests_payload = []
        for t in qs:
            english = is_english_assessment(t)
            canon_subject = assessment_subject(t)
            has_rash_pkg = (not english) and getattr(t, "rash_package", None) is not None
            tests_payload.append(
                {
                    "id": t.id,
                    "title": t.title,
                    "description": t.description,
                    "course": t.course.title if t.course else "",
                    "time_limit_minutes": t.time_limit_minutes,
                    "is_timed": bool(t.time_limit_minutes and t.time_limit_minutes > 0),
                    "assessment_category": t.assessment_category or "classroom_quiz",
                    "subject": canon_subject,
                    "exam_type": t.exam_type,
                    "is_english": english,
                    "scoring_mode": "english_skill" if english else ("rasch" if has_rash_pkg else "standard"),
                    "total_questions": t.total_questions,
                    "difficulty": t.difficulty,
                    "audience_mode": t.audience_mode,
                }
            )
        cache.set(cache_key, tests_payload, timeout=30)

    if subject_filter and subject_filter != "all":
        filtered = [t for t in tests_payload if t.get("subject") == subject_filter]
    else:
        filtered = tests_payload

    return Response({"tests": filtered})


# -----------------------------------------------------------------------
# TMA Results List (API)
# -----------------------------------------------------------------------


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def tma_results_view(request: Request) -> Response:
    """GET /api/telegram/results/[?subject=...] — All-subject TMA result cards (Rasch vs English skill)."""
    from django.db.models import Prefetch
    from apps.results.models import Result
    from apps.tests.models import RashResultRevision
    from apps.tests.rasch_core import resolve_scoring_state
    from apps.tests.rash_architecture import assessment_subject, assessment_subject_filter, is_english_assessment
    from apps.tests.rash_results import assessment_payload

    subject_filter = (request.query_params.get("subject") or "").strip().lower()
    revisions_prefetch = Prefetch(
        "rash_revisions",
        queryset=RashResultRevision.objects.select_related("calibration").order_by("-number", "-pk"),
        to_attr="ordered_rash_revisions",
    )
    qs = (
        Result.objects.filter(
            student=request.user,
            attempt__is_preview=False,
            attempt__voided_at__isnull=True,
        )
        .select_related("test", "course", "attempt")
        .prefetch_related(revisions_prefetch)
        .order_by("-calculated_at")
    )
    if subject_filter and subject_filter != "all":
        qs = qs.filter(assessment_subject_filter(subject_filter, "test__"))
    results = list(qs[:20])

    payload = []
    for r in results:
        test_obj = r.test
        english = bool(test_obj and is_english_assessment(test_obj))
        canon_subject = assessment_subject(test_obj) if test_obj else ""
        revs = getattr(r, "ordered_rash_revisions", [])
        latest_rev = None if english else (revs[0] if revs else None)
        is_rash = (not english) and (r.scoring_version.startswith("rash:") or latest_rev is not None)

        if english:
            scoring_state = None
            rash_assessment = None
            att = r.attempt
            english_skills = {
                "band_score": float(att.band_score) if (att and att.band_score is not None) else None,
                "cefr_level": (att.cefr_level or "") if att else "",
                "section_scores": dict(att.section_scores or {}) if att else {},
            }
            card_type = "english_skill"
        else:
            if latest_rev is not None:
                scoring_state = resolve_scoring_state(
                    scoring_tier=latest_rev.scoring_tier or "",
                    official_national_equivalence=bool(latest_rev.official_national_equivalence),
                )
            else:
                scoring_state = resolve_scoring_state(
                    rasch_mode=r.rasch_mode or "",
                    official_national_equivalence=False,
                    has_rasch_score=bool(float(r.rasch_score or 0) > 0),
                )
            rash_assessment = assessment_payload(latest_rev)
            english_skills = None
            card_type = "rash" if is_rash else "standard"

        payload.append(
            {
                "id": r.id,
                "attempt_id": r.attempt_id,
                "subject": canon_subject,
                "is_english": english,
                "is_rash": is_rash,
                "result_card_type": card_type,
                "grading_status": r.grading_status,
                "scoring_state": scoring_state,
                "rash_assessment": rash_assessment,
                "english_skills": english_skills,
                "test_title": test_obj.title if test_obj else "",
                "course_title": r.course.title if r.course else "",
                "percentage": r.percentage,
                "is_passed": r.is_passed,
                "correct_answers": r.correct_answers,
                "total_questions": r.total_questions,
                "calculated_at": r.calculated_at.isoformat() if r.calculated_at else None,
            }
        )

    return Response({"results": payload})


# -----------------------------------------------------------------------
# TMA Essay Topics (API)
# -----------------------------------------------------------------------


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def tma_essay_topics_view(request: Request) -> Response:
    """GET /api/telegram/essays/topics/?subject=uzbek|english&category=ielts|multilevel — Essay topics for TMA & Web."""
    from apps.essays.models import EssayTopic, EssaySubmission
    from apps.tests.views_placement import ensure_multi_subject_seed_data
    from django.db.models import Q

    ensure_multi_subject_seed_data()
    subject_filter = (request.query_params.get("subject") or "").strip().lower()
    category_filter = (request.query_params.get("category") or "").strip().lower()
    topics_qs = EssayTopic.objects.filter(is_active=True)

    if subject_filter == "english":
        topics_qs = topics_qs.filter(
            Q(subject="english")
            | Q(category__in=["ielts_task1", "ielts_task2", "multilevel"])
            | Q(rubric_type__in=["ielts_task1", "ielts_task2"])
            | Q(title__icontains="IELTS")
            | Q(title__icontains="Multi-level")
            | Q(title__icontains="CEFR")
        )
        if category_filter == "ielts":
            topics_qs = topics_qs.filter(
                Q(category__in=["ielts_task1", "ielts_task2"])
                | Q(rubric_type__in=["ielts_task1", "ielts_task2"])
                | Q(title__icontains="IELTS")
            ).exclude(Q(category="multilevel") | Q(title__icontains="Multi-level"))
        elif category_filter in ("multilevel", "multi-level", "cefr"):
            topics_qs = topics_qs.filter(
                Q(category="multilevel")
                | Q(title__icontains="Multi-level")
                | Q(title__icontains="CEFR")
            ).exclude(
                Q(category__in=["ielts_task1", "ielts_task2"])
                | Q(title__icontains="IELTS")
            )
    elif subject_filter == "uzbek":
        topics_qs = topics_qs.filter(
            Q(subject="uzbek") | Q(subject="") | Q(subject__isnull=True)
        ).exclude(
            Q(category__in=["ielts_task1", "ielts_task2", "multilevel"])
            | Q(rubric_type__in=["ielts_task1", "ielts_task2"])
            | Q(title__icontains="IELTS")
            | Q(title__icontains="Multi-level")
            | Q(title__icontains="CEFR")
        )

    topics = topics_qs.order_by("-created_at")

    # User's submissions per topic
    user_subs = {}
    for submission in EssaySubmission.objects.filter(
        student=request.user,
    ).select_related("topic").only(
        "id",
        "topic_id",
        "status",
        "total_score",
        "updated_at",
        "password_verified_at",
        "topic__id",
        "topic__time_limit_minutes",
    ):
        current = user_subs.get(submission.topic_id)
        if current is None:
            user_subs[submission.topic_id] = submission
            continue
        if (current.is_expired and not submission.is_expired) or (
            current.is_expired == submission.is_expired
            and submission.updated_at > current.updated_at
        ):
            user_subs[submission.topic_id] = submission

    return Response(
        {
            "topics": [
                {
                    "id": t.id,
                    "subject": t.subject,
                    "rubric_type": t.rubric_type,
                    "category": t.category,
                    "title": t.title,
                    "description": t.description,
                    "sample_outline": t.sample_outline,
                    "word_limit_min": t.word_limit_min,
                    "word_limit_max": t.word_limit_max,
                    "time_limit_minutes": t.time_limit_minutes,
                    "has_password": bool(t.password),
                    "user_status": (
                        {
                            "submission_id": user_subs[t.id].id,
                            "status": user_subs[t.id].status,
                            "total_score": float(user_subs[t.id].total_score)
                            if user_subs[t.id].total_score
                            else None,
                        }
                        if t.id in user_subs
                        else None
                    ),
                }
                for t in topics
            ],
        }
    )


# -----------------------------------------------------------------------
# TMA Essay Submissions List (API)
# -----------------------------------------------------------------------


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def tma_essay_submissions_view(request: Request) -> Response:
    """GET /api/telegram/essays/?subject=uzbek|english&category=ielts|multilevel — User's essay submissions for TMA & Web."""
    from apps.essays.models import EssaySubmission
    from django.db.models import Q

    subject_filter = (request.query_params.get("subject") or "").strip().lower()
    category_filter = (request.query_params.get("category") or "").strip().lower()
    qs = EssaySubmission.objects.filter(student=request.user).select_related("topic")

    if subject_filter == "english":
        qs = qs.filter(
            Q(topic__subject="english")
            | Q(topic__category__in=["ielts_task1", "ielts_task2", "multilevel"])
            | Q(topic__rubric_type__in=["ielts_task1", "ielts_task2"])
            | Q(topic__title__icontains="IELTS")
            | Q(topic__title__icontains="Multi-level")
            | Q(topic__title__icontains="CEFR")
        )
        if category_filter == "ielts":
            qs = qs.filter(
                Q(topic__category__in=["ielts_task1", "ielts_task2"])
                | Q(topic__rubric_type__in=["ielts_task1", "ielts_task2"])
                | Q(topic__title__icontains="IELTS")
            ).exclude(
                Q(topic__category="multilevel")
                | Q(topic__title__icontains="Multi-level")
            )
        elif category_filter in ("multilevel", "multi-level", "cefr"):
            qs = qs.filter(
                Q(topic__category="multilevel")
                | Q(topic__title__icontains="Multi-level")
                | Q(topic__title__icontains="CEFR")
            ).exclude(
                Q(topic__category__in=["ielts_task1", "ielts_task2"])
                | Q(topic__title__icontains="IELTS")
            )
    elif subject_filter == "uzbek":
        qs = qs.filter(
            Q(topic__subject="uzbek")
            | Q(topic__subject="")
            | Q(topic__subject__isnull=True)
        ).exclude(
            Q(topic__category__in=["ielts_task1", "ielts_task2", "multilevel"])
            | Q(topic__rubric_type__in=["ielts_task1", "ielts_task2"])
            | Q(topic__title__icontains="IELTS")
            | Q(topic__title__icontains="Multi-level")
            | Q(topic__title__icontains="CEFR")
        )

    submissions = qs.order_by("-updated_at")[:20]

    return Response(
        {
            "submissions": [
                {
                    "id": s.id,
                    "topic_id": s.topic_id,
                    "topic_title": s.topic.title if s.topic else (s.custom_title or ""),
                    "subject": s.topic.subject if s.topic else "uzbek",
                    "updated_at": s.updated_at.isoformat() if s.updated_at else None,
                    "category": s.topic.category if s.topic else "",
                    "rubric_type": s.topic.rubric_type if s.topic else "bmb_12",
                    "status": s.status,
                    "total_score": float(s.total_score)
                    if s.total_score is not None
                    else None,
                    "max_score": s.max_score,
                    "converted_score": s.converted_score,
                    "overall_band": (
                        float(s.total_score)
                        if (
                            s.topic
                            and s.topic.subject == "english"
                            and s.total_score is not None
                        )
                        else None
                    ),
                    "cefr_level": (s.raw_result or {}).get("cefr_level")
                    if isinstance(s.raw_result, dict)
                    else None,
                    "word_count": s.word_count,
                    "graded_at": s.graded_at.isoformat() if s.graded_at else None,
                    "is_off_topic": s.is_off_topic,
                    "is_completely_off_topic": getattr(s, "is_completely_off_topic", False),
                    "topic_status": getattr(s, "topic_status", "on_topic"),
                }
                for s in submissions
            ],
        }
    )


# -----------------------------------------------------------------------
# TMA Essay Start (password gate + create submission)
# -----------------------------------------------------------------------


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def tma_essay_start_view(request: Request, topic_id: int) -> Response:
    """
    POST /api/telegram/essays/{topic_id}/start/

    Start essay — verify password (if needed) and create submission.
    Request body: {"password": "..."} (optional)
    """
    from apps.essays.models import EssayTopic, EssaySubmission
    from django.utils import timezone

    try:
        topic = EssayTopic.objects.get(id=topic_id, is_active=True)
    except EssayTopic.DoesNotExist:
        return Response({"error": "Mavzu topilmadi"}, status=404)

    # Password check
    if topic.password:
        entered = request.data.get("password", "")
        if not topic.check_password(entered):
            return Response({"error": "Noto'g'ri parol"}, status=403)

    candidates = EssaySubmission.objects.filter(
        student=request.user,
        topic=topic,
        password_verified_at__isnull=False,
    ).order_by("-password_verified_at", "-id")
    existing = None
    latest_expired = None
    for sub in candidates:
        if not sub.is_expired:
            existing = sub
            break
        if latest_expired is None:
            latest_expired = sub

    if existing is None:
        if latest_expired is not None:
            return Response(
                {"error": "Vaqt tugagan", "submission_id": latest_expired.id},
                status=410,
            )
        existing = None

    topic_payload = {
        "id": topic.id,
        "subject": topic.subject,
        "rubric_type": topic.rubric_type,
        "category": topic.category,
        "title": topic.title,
        "description": topic.description,
        "sample_outline": topic.sample_outline,
        "word_limit_min": topic.word_limit_min,
        "word_limit_max": topic.word_limit_max,
        "time_limit_minutes": topic.time_limit_minutes,
    }

    if existing:
        return Response(
            {
                "submission_id": existing.id,
                "topic": topic_payload,
                "remaining_seconds": existing.remaining_seconds,
                "essay_text": existing.essay_text,
                "word_count": existing.word_count,
                "has_password": bool(topic.password),
            }
        )

    # Create new submission
    submission = EssaySubmission.objects.create(
        student=request.user,
        topic=topic,
        max_score=9 if topic.subject == "english" else 20,
        status=EssaySubmission.Status.DRAFT,
        password_verified_at=timezone.now(),
        source=EssaySubmission.Source.TMA,
    )

    return Response(
        {
            "submission_id": submission.id,
            "topic": topic_payload,
            "remaining_seconds": submission.remaining_seconds,
            "essay_text": "",
            "word_count": 0,
            "has_password": bool(topic.password),
        }
    )


# -----------------------------------------------------------------------
# TMA Essay Submit
# -----------------------------------------------------------------------


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@throttle_classes([ScopedRateThrottle])
def tma_essay_submit_view(request: Request, submission_id: int) -> Response:
    # throttle_scope wired via function attribute below
    """
    POST /api/telegram/essays/{submission_id}/submit/

    Submit essay for AI grading.
    Request body: {"essay_text": "..."}

    ASYNC contract (Cloudflare/Daphne timeout himoyasi):
        Response DARHOL qaytadi — LLM chaqiruvi Celery worker'da (yoki broker
        tushgan bo'lsa background thread'da) bajariladi. Native TMA polling
        bilan: GET /api/telegram/essays/{id}/result/ status "pending" bo'lsa
        baholash hali davom etyapti demakdir.

        202 Accepted: {"status": "processing", "submission_id": ...,
                       "poll_after": 3, "result_url": ...}
        400/410:      {"error": "..."} — validatsiya xatolari
    """
    from apps.essays.models import EssaySubmission
    from apps.essays.services import WordCounter, essay_has_grade_result, start_grading

    try:
        submission = EssaySubmission.objects.get(
            id=submission_id,
            student=request.user,
        )
    except EssaySubmission.DoesNotExist:
        return Response({"error": "Submission topilmadi"}, status=404)

    # Allaqachon ishlanmoqda — ikkinchi marta queue qilmaslik
    if submission.status == EssaySubmission.Status.PENDING:
        return Response(
            {
                "status": "processing",
                "submission_id": submission.id,
                "poll_after": 3,
                "result_url": f"/api/telegram/essays/{submission.id}/result/",
            },
            status=202,
        )

    # Allaqachon TO'LIQ baholangan (natija bazada) — qayta yuborish shart
    # emas; natijani ko'rsatamiz. ERROR/pending_teacher bo'lsa pastga tushib,
    # qayta baholashga yuboramiz.
    if essay_has_grade_result(submission):
        return Response(
            {
                "status": "graded",
                "submission_id": submission.id,
                "result_url": f"/api/telegram/essays/{submission.id}/result/",
            },
            status=200,
        )

    essay_text = str(request.data.get("essay_text", "") or "").strip()
    if not essay_text:
        return Response({"error": "Esse matni bo'sh"}, status=400)

    from apps.essays.views import MAX_ESSAY_LENGTH as _MAXLEN

    if len(essay_text) > _MAXLEN:
        return Response(
            {"error": f"Esse juda uzun ({len(essay_text)}). Maksimal {_MAXLEN}."},
            status=400,
        )

    # Save text (grading background'da shu matn ustida ishlaydi)
    submission.essay_text = essay_text
    submission.word_count = WordCounter.count(essay_text)

    # Time check
    if submission.password_verified_at and submission.is_expired:
        # The browser countdown can race the server clock by a few seconds.
        # Keep ordinary late submits rejected, but let the explicit client
        # timeout path persist the final text and enter background grading.
        if (
            request.data.get("auto_submit") is not True
            or submission.status != EssaySubmission.Status.DRAFT
        ):
            return Response({"error": "Vaqt tugagan"}, status=410)

    # Word count check
    min_words = submission.topic.word_limit_min if submission.topic else 50
    if submission.word_count < min_words:
        return Response(
            {
                "error": f"Kamida {min_words} so'z kerak. Hozir: {submission.word_count}",
            },
            status=400,
        )

    # Instant Pre-validation Filter (word count >= 60, anti-gibberish, lexical check)
    from apps.essays.pre_validation import PreValidationError, pre_validate_essay

    topic_min = submission.topic.word_limit_min if submission.topic else 60
    effective_min = min(60, topic_min) if (topic_min and topic_min > 0) else 60
    try:
        topic_title = submission.topic.title if submission.topic else ""
        pre_validate_essay(
            essay_text,
            topic_title=topic_title,
            min_words=effective_min,
        )
    except PreValidationError as e:
        return Response({"error": str(e)}, status=400)

    submission.save(update_fields=["essay_text", "word_count", "updated_at"])

    # --- Tijoriy kvota (TEXT_ESSAY) -----------------------------------------
    # Validatsiyadan o'tgan, haqiqiy yangi baholash ishi uchun limit
    # sarflanadi. Idempotentlik kaliti submission'ga bog'langan — shu sababli
    # bir xil submission veb yoki TMA orqali takror yuborilsa ham faqat bir
    # marta hisoblanadi. Allaqachon baholangan / PENDING holatlar yuqorida
    # erta qaytadi va hech narsa sarflamaydi.
    try:
        reservation = enforce_essay_quota(
            request.user,
            SubscriptionUsage.Kind.TEXT_ESSAY,
            idempotency_key=f"essay:{submission.pk}",
            source="tma",
        )
    except QuotaDenied as exc:
        return Response(
            {
                "detail": "LIMIT_EXCEEDED",
                "error": exc.message,
                "message": exc.message,
                "code": exc.code,
                "upgrade_url": "/pricing",
                "retry_after": exc.retry_after_seconds,
                "remaining": exc.remaining,
            },
            status=status.HTTP_403_FORBIDDEN,
        )

    # AI baholashni FONDA boshlash — broker (Celery) ishlab tursa worker'da,
    # aks holda background thread'da. Request hech qachon LLM'ni kutmaydi.
    dispatch = start_grading(
        submission,
        fail_status=(
            EssaySubmission.Status.PENDING_TEACHER
            if request.data.get("auto_submit") is True
            else EssaySubmission.Status.ERROR
        ),
    )
    if not dispatch.get("success"):
        # Baholash navbatga qo'yilmadi → ajratilgan limitni qaytaramiz.
        release_usage(reservation)
        return Response(
            {
                "status": "error",
                "error": dispatch.get("error") or "AI baholash boshlanmadi.",
            },
            status=503,
        )

    # Baholash qabul qilindi va navbatga qo'yildi → limit bir marta sarflandi.
    commit_usage(reservation)

    return Response(
        {
            "status": "processing",
            "submission_id": submission.id,
            "poll_after": 3,
            "result_url": f"/api/telegram/essays/{submission.id}/result/",
        },
        status=202,
    )


tma_essay_submit_view.throttle_scope = "tma-essay-submit"  # type: ignore[attr-defined]


# -----------------------------------------------------------------------
# TMA Essay Result
# -----------------------------------------------------------------------


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def tma_essay_result_view(request: Request, submission_id: int) -> Response:
    """
    GET /api/telegram/essays/{submission_id}/result/

    Get essay grading result.
    """
    from apps.essays.models import EssaySubmission
    from apps.essays.services import (
        essay_has_grade_result,
        expire_overdue_pending_grading,
    )

    try:
        submission = EssaySubmission.objects.get(
            id=submission_id,
            student=request.user,
        )
    except EssaySubmission.DoesNotExist:
        return Response({"error": "Submission topilmadi"}, status=404)

    expire_overdue_pending_grading(submission)
    criteria = list(submission.criteria.all().order_by("criterion_id"))
    # Evidence snippets ("errors") live in raw_result JSON (no DB column) —
    # merge them by criterion id so the UI can show deduction proof.
    raw_errors_by_id: dict[int, list] = {}
    try:
        for rc in (submission.raw_result or {}).get("criteria", []):
            if isinstance(rc, dict) and isinstance(rc.get("id"), int):
                errs = rc.get("errors", [])
                raw_errors_by_id[rc["id"]] = errs if isinstance(errs, list) else []
    except (AttributeError, TypeError):
        raw_errors_by_id = {}

    from apps.essays.models import EssayCriterionScore
    from apps.essays.services import is_ielts_submission

    raw_res = submission.raw_result or {}
    spelling_errors = raw_res.get("spelling_errors", [])
    strengths = raw_res.get("strengths", [])
    weaknesses = raw_res.get("weaknesses", [])
    teacher_recommendation = raw_res.get("teacher_recommendation", "")
    improved_text = (
        raw_res.get("improved_text")
        or getattr(submission, "improved_content", "")
        or ""
    )
    crit_maxes = EssayCriterionScore.CRITERION_MAX_SCORES
    ielts_mode = is_ielts_submission(submission) or raw_res.get("rubric_type") in (
        "ielts_task1",
        "ielts_task2",
        "ielts",
    )

    response = {
        "id": submission.id,
        "topic_id": submission.topic_id,
        "topic_title": submission.topic.title if submission.topic else "",
        "subject": submission.topic.subject
        if submission.topic
        else ("english" if ielts_mode else "uzbek"),
        "rubric_type": (
            submission.topic.rubric_type
            if submission.topic
            else (raw_res.get("rubric_type") or "bmb_12")
        ),
        "overall_band": (
            float(raw_res.get("overall_band") or submission.total_score)
            if ielts_mode and submission.total_score is not None
            else None
        ),
        "cefr_level": raw_res.get("cefr_level") if ielts_mode else None,
        "status": submission.status,
        "total_score": float(submission.total_score)
        if submission.total_score is not None
        else None,
        "max_score": 9 if ielts_mode else submission.max_score,
        "converted_score": submission.converted_score,
        "score_percentage": submission.score_percentage,
        "summary": submission.summary,
        "error": submission.error_message
        if submission.status == EssaySubmission.Status.ERROR
        else None,
        "can_retry": (
            submission.status == EssaySubmission.Status.ERROR
            and not essay_has_grade_result(submission)
        ),
        "essay_text": submission.essay_text,
        "word_count": submission.word_count,
        "is_off_topic": submission.is_off_topic,
        "is_completely_off_topic": getattr(submission, "is_completely_off_topic", False),
        "topic_status": getattr(submission, "topic_status", "on_topic"),
        "topic_match_reason": submission.topic_match_reason,
        "spelling_errors": spelling_errors,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "teacher_recommendation": teacher_recommendation,
        "improved_text": improved_text,
        "grading_source": submission.grading_source,
        "cached": submission.grading_source == EssaySubmission.GradingSource.CACHE,
        "graded_at": submission.graded_at.isoformat() if submission.graded_at else None,
        "final_score": float(submission.final_score)
        if submission.final_score is not None
        else None,
        "appeal_status": getattr(submission, "appeal_status", "none"),
        "appeal_reason": getattr(submission, "appeal_reason", "") or getattr(submission, "teacher_review_reason", ""),
        "teacher_comments": (
            submission.teacher_review.teacher_comments
            if hasattr(submission, "teacher_review") and submission.teacher_review
            else ""
        ),
        "has_voice_feedback": bool(
            hasattr(submission, "teacher_review")
            and submission.teacher_review
            and submission.teacher_review.voice_feedback
        ),
        "voice_feedback_url": (
            f"/api/classroom/essays/{submission.id}/voice/"
            if (
                hasattr(submission, "teacher_review")
                and submission.teacher_review
                and submission.teacher_review.voice_feedback
            )
            else None
        ),
        "criteria": [
            {
                "id": c.criterion_id,
                "name": c.name,
                "score": float(c.score),
                "max_score": 9.0
                if ielts_mode
                else float(crit_maxes.get(c.criterion_id, 2.0)),
                "reason": c.reason,
                "errors": raw_errors_by_id.get(c.criterion_id, []),
            }
            for c in criteria
        ],
    }
    # Real writing time (timer start → submit). Omitted when either end is
    # unknown or implausible (a draft left open for days is not "time spent").
    time_spent = None
    if submission.password_verified_at and submission.submitted_at:
        seconds = int(
            (submission.submitted_at - submission.password_verified_at).total_seconds()
        )
        if 0 < seconds <= 6 * 3600:
            time_spent = seconds
    response["time_spent_seconds"] = time_spent
    if submission.status == EssaySubmission.Status.PENDING:
        response["poll_after"] = 3
    return Response(response)


# -----------------------------------------------------------------------
# TMA Certificates List (API)
# -----------------------------------------------------------------------


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def tma_certificates_view(request: Request) -> Response:
    """GET /api/telegram/certificates/ — User's earned certificates."""
    from apps.results.models import Certificate
    from apps.certificates.services.generation import generate_certificate

    certs = (
        Certificate.objects.filter(student=request.user)
        .select_related("result__test", "result__course")
        .order_by("-issued_at")[:20]
    )

    data = []
    for c in certs:
        if not c.file and c.result:
            try:
                generate_certificate(c.result)
                c.refresh_from_db()
            except Exception:
                pass

        title = (
            c.result.course.title
            if (c.result and c.result.course)
            else (c.result.test.title if (c.result and c.result.test) else "Kurs")
        )
        data.append(
            {
                "id": c.id,
                "certificate_number": c.certificate_number,
                "title": title,
                "issued_at": c.issued_at.isoformat() if c.issued_at else None,
                "download_url": c.file.url if c.file else None,
                "score": float(c.result.score)
                if c.result and c.result.score is not None
                else None,
                "percentage": float(c.result.percentage)
                if c.result and c.result.percentage is not None
                else None,
            }
        )

    return Response({"certificates": data})


# -----------------------------------------------------------------------
# TMA My Plan / Entitlements (API)
# -----------------------------------------------------------------------


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def tma_myplan_view(request: Request) -> Response:
    """GET /api/telegram/myplan/ — User's active subscription and limits."""
    from apps.payments.entitlements import get_effective_entitlement

    entitlement = get_effective_entitlement(request.user)
    return Response(
        {
            "plan_name": entitlement.plan_name,
            "source": entitlement.source,
            "is_sponsored": entitlement.is_sponsored,
            "expires_at": entitlement.expires_at.isoformat()
            if entitlement.expires_at
            else None,
        }
    )


# -----------------------------------------------------------------------
# TMA My Tuition / Invoices (API)
# -----------------------------------------------------------------------


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def tma_mytuition_view(request: Request) -> Response:
    """GET /api/telegram/mytuition/ — User's tuition and invoice status."""
    from apps.tuition.services import (
        children_tuition_overview,
        student_tuition_overview,
    )

    user = request.user
    if user.role == "parent":
        rows = [
            {**child, "is_child": True} for child in children_tuition_overview(user)
        ]
    elif user.role == "student":
        rows = [{**student_tuition_overview(user, limit=12), "is_child": False}]
    else:
        rows = []

    return Response({"tuition": rows})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def tma_insights_view(request: Request) -> Response:
    """GET /tma/api/insights/ — Data-grounded student learning insights for TMA."""
    from apps.results.services.insights import build_student_insights

    return Response(build_student_insights(request.user))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def tma_english_hub_view(request: Request) -> Response:
    """GET /tma/api/english/ — Role-aware English Learning Hub for Telegram Mini App."""
    from apps.notifications.bot.english_commands import build_english_bot_payload

    return Response(build_english_bot_payload(request.user))

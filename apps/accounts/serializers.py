"""
Accounts serializers — Register, JWT Login, Profile, Telegram connection.

Architecture:
    - CustomTokenObtainPairSerializer overrides the default SimpleJWT
      serializer to inject extra claims (role, full_name) into the token.
    - RegisterSerializer handles user creation with role validation.
    - ProfileReadSerializer / ProfileUpdateSerializer follow the
      read vs. write serializer separation principle.
"""

from __future__ import annotations

from typing import Any

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework_simplejwt.exceptions import InvalidToken
from rest_framework_simplejwt.serializers import (
    TokenObtainPairSerializer,
    TokenRefreshSerializer,
)

from .models import Profile
from .services.auth_rules import user_authentication_rule
from .services.session_tokens import SessionRefreshToken, verify_session_version

User = get_user_model()


# ---------------------------------------------------------------------------
# JWT Serializers
# ---------------------------------------------------------------------------


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    """
    Custom JWT login serializer.

    Extends the default to add:
        - `user_id`  — integer PK
        - `email`    — login identifier
        - `role`     — student | teacher | admin
        - `full_name` — first + last name

    These claims are embedded in the access token payload so the
    frontend can display role-based UI without an extra API call.
    """

    token_class = SessionRefreshToken

    @classmethod
    def get_token(cls, user: Any) -> dict[str, Any]:
        """
        Generate JWT token with custom claims.

        Args:
            user: Authenticated User instance.

        Returns:
            Token dict with standard + custom claims.
        """
        token = super().get_token(user)

        # Custom claims — payload ga qo'shiladi
        token["user_id"] = user.pk
        token["email"] = user.email
        token["role"] = user.role
        token["full_name"] = user.get_full_name()

        return token


# ---------------------------------------------------------------------------
# Register Serializer
# ---------------------------------------------------------------------------


class RegisterSerializer(serializers.ModelSerializer):
    """
    User registration serializer.

    Public registration always creates a student. Privileged roles are managed
    only through the administrator panel.

    Validations:
        - Password must pass Django's password validators.
        - The role is never accepted from public input.
    """

    password = serializers.CharField(
        write_only=True,
        min_length=8,
        style={"input_type": "password"},
        help_text="Kamida 8 ta belgi bo'lishi kerak.",
    )
    password_confirm = serializers.CharField(
        write_only=True,
        style={"input_type": "password"},
        help_text="Parolni qaytadan kiriting.",
    )

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "password",
            "password_confirm",
            "first_name",
            "last_name",
            "role",
        ]
        read_only_fields = ["id", "role"]

    def validate_email(self, value: str) -> str:
        """Case-insensitive uniqueness check — friendly 400 before DB constraint."""
        email = (value or "").strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError("Bu email allaqachon ro'yxatdan o'tgan.")
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Parollar mos ekanligini va rolni tekshirish."""
        # Xavfsizlik: ochiq ro\'yxatdan o\'tishda rol har doim STUDENT
        attrs["role"] = User.Role.STUDENT

        password = attrs.get("password")
        password_confirm = attrs.get("password_confirm")

        if password != password_confirm:
            raise serializers.ValidationError(
                {"password_confirm": "Parollar mos kelmaydi."}
            )

        # Django password validators ni ishga tushirish
        try:
            validate_password(
                password,
                user=User(
                    **{
                        k: v
                        for k, v in attrs.items()
                        if k not in ("password_confirm", "role")
                    }
                ),
            )
        except DjangoValidationError as e:
            raise serializers.ValidationError({"password": list(e.messages)})

        return attrs

    def create(self, validated_data: dict[str, Any]) -> Any:
        validated_data.pop("password_confirm", None)
        password = validated_data.pop("password")
        validated_data.pop("role", None)
        # Ochiq ro\'yxatdan o\'tishda har doim faqat STUDENT yaratiladi
        user = User(role=User.Role.STUDENT, **validated_data)

        user.set_password(password)
        user.save()

        return user


# ---------------------------------------------------------------------------
# Profile Serializers
# ---------------------------------------------------------------------------


class UserProfileSerializer(serializers.ModelSerializer):
    """
    Read-only profile serializer — profile sahifasi uchun.

    User va Profile ma'lumotlarini birlashtirib chiqaradi.
    """

    # Profile maydonlari — nested
    phone = serializers.CharField(source="profile.phone", read_only=True)
    bio = serializers.CharField(source="profile.bio", read_only=True)
    avatar = serializers.ImageField(source="profile.avatar", read_only=True)
    date_of_birth = serializers.DateField(
        source="profile.date_of_birth",
        read_only=True,
    )
    plan = serializers.SerializerMethodField()
    is_paid = serializers.SerializerMethodField()
    tariff = serializers.SerializerMethodField()
    is_premium = serializers.SerializerMethodField()
    has_pro_access = serializers.SerializerMethodField()
    has_custom_limit = serializers.SerializerMethodField()

    def get_plan(self, obj) -> str:
        """Plan code from the one canonical tier (no stale receipts/profile)."""
        if obj and (
            getattr(obj, "is_superuser", False)
            or getattr(obj, "role", "") in ("admin", "center_admin")
        ):
            return "ADMIN_UNLIMITED"
        from apps.payments.ai_quota import get_display_tier

        return get_display_tier(obj)[0].upper()

    def get_has_custom_limit(self, obj) -> bool:
        """An administrator set a manual limit for this student (shown beside the plan, not instead of it)."""
        from apps.payments.ai_quota import get_display_tier

        try:
            return get_display_tier(obj)[1]
        except Exception:
            return False

    def get_is_paid(self, obj) -> bool:
        if obj and (
            getattr(obj, "is_superuser", False)
            or getattr(obj, "role", "") in ("admin", "center_admin")
        ):
            return True
        try:
            return self.get_plan(obj) != "FREE"
        except Exception:
            return False

    def get_tariff(self, obj) -> str:
        if obj and (
            getattr(obj, "is_superuser", False)
            or getattr(obj, "role", "") in ("admin", "center_admin")
        ):
            return "ADMIN"
        return self.get_plan(obj)

    def get_is_premium(self, obj) -> bool:
        if obj and (
            getattr(obj, "is_superuser", False)
            or getattr(obj, "role", "") in ("admin", "center_admin")
        ):
            return True
        return self.get_is_paid(obj)

    def get_has_pro_access(self, obj) -> bool:
        if obj and (
            getattr(obj, "is_superuser", False)
            or getattr(obj, "role", "") in ("admin", "center_admin")
        ):
            return True
        return getattr(obj, "has_pro_access", False)
    active_subject = serializers.CharField(
        source="profile.active_subject",
        read_only=True,
        default="uzbek",
    )
    english_track = serializers.CharField(
        source="profile.english_track",
        read_only=True,
        default="ielts_academic",
    )
    target_band = serializers.DecimalField(
        source="profile.target_band",
        max_digits=3,
        decimal_places=1,
        read_only=True,
        allow_null=True,
    )
    target_cefr_level = serializers.CharField(
        source="profile.target_cefr_level",
        read_only=True,
        default="",
    )
    exam_target = serializers.CharField(
        source="profile.exam_target",
        read_only=True,
        default="undecided",
    )
    target_timeline_months = serializers.IntegerField(
        source="profile.target_timeline_months",
        read_only=True,
        default=3,
    )
    target_grade = serializers.CharField(
        source="profile.target_grade",
        read_only=True,
        default="A",
    )
    placement_score = serializers.DecimalField(
        source="profile.placement_score",
        max_digits=5,
        decimal_places=2,
        read_only=True,
        allow_null=True,
    )
    onboarding_completed = serializers.BooleanField(
        source="profile.onboarding_completed",
        read_only=True,
        default=False,
    )
    referral_source = serializers.CharField(
        source="profile.referral_source",
        read_only=True,
        default="",
    )
    main_goal = serializers.CharField(
        source="profile.main_goal",
        read_only=True,
        default="",
    )
    target_exam = serializers.CharField(
        source="profile.target_exam",
        read_only=True,
        default="",
    )
    sub_subject = serializers.CharField(
        source="profile.sub_subject",
        read_only=True,
        default="",
    )
    level = serializers.CharField(
        source="profile.level",
        read_only=True,
        default="beginner",
    )
    daily_goal_minutes = serializers.IntegerField(
        source="profile.daily_goal_minutes",
        read_only=True,
        default=15,
    )
    reminder_slot = serializers.CharField(
        source="profile.reminder_slot",
        read_only=True,
        default="evening",
    )
    daily_plan_summary = serializers.JSONField(
        source="profile.daily_plan_summary",
        read_only=True,
        default=dict,
    )
    is_platform_admin = serializers.SerializerMethodField()
    telegram_linked = serializers.SerializerMethodField()
    has_usable_password = serializers.SerializerMethodField()
    subscription_expires_at = serializers.SerializerMethodField()
    days_until_expiration = serializers.SerializerMethodField()
    is_expiring_soon = serializers.SerializerMethodField()
    primary_group_id = serializers.SerializerMethodField()
    enrolled_subjects = serializers.SerializerMethodField()
    active_subject_code = serializers.SerializerMethodField()
    subject_capabilities = serializers.SerializerMethodField()

    def get_active_subject_code(self, obj) -> str:
        try:
            from apps.exam_ecosystem.profiles import resolve_user_active_subject_code

            return resolve_user_active_subject_code(obj)
        except Exception:
            return "ona_tili"

    def get_subject_capabilities(self, obj) -> dict[str, Any]:
        try:
            from apps.core.locale import resolve_lang
            from apps.exam_ecosystem.profiles import get_subject_capabilities

            req = self.context.get("request")
            lang = resolve_lang(req or obj)
            return get_subject_capabilities(obj, lang=lang)
        except Exception:
            return {"subject_code": "ona_tili", "has_essay_module": True}

    def get_primary_group_id(self, obj) -> int | None:
        try:
            grp = obj.student_groups.only("id").first()
            return grp.id if grp else None
        except Exception:
            return None

    def get_enrolled_subjects(self, obj) -> list[str]:
        try:
            return sorted(
                {
                    s
                    for s in obj.student_groups.filter(status="active").values_list("subject", flat=True)
                    if s
                }
            )
        except Exception:
            return []

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "first_name",
            "last_name",
            "role",
            "phone",
            "bio",
            "avatar",
            "date_of_birth",
            "plan",
            "is_paid",
            "tariff",
            "is_premium",
            "has_pro_access",
            "has_custom_limit",
            "active_subject",
            "english_track",
            "target_band",
            "target_cefr_level",
            "exam_target",
            "target_timeline_months",
            "target_grade",
            "placement_score",
            "onboarding_completed",
            "referral_source",
            "main_goal",
            "target_exam",
            "sub_subject",
            "level",
            "daily_goal_minutes",
            "reminder_slot",
            "daily_plan_summary",
            "telegram_chat_id",
            "telegram_username",
            "telegram_linked",
            "has_usable_password",
            "telegram_identity_verified_at",
            "created_at",
            "language",
            "is_staff",
            "is_superuser",
            "is_platform_admin",
            "subscription_expires_at",
            "days_until_expiration",
            "is_expiring_soon",
            "primary_group_id",
            "enrolled_subjects",
            "active_subject_code",
            "subject_capabilities",
        ]
        read_only_fields = fields  # Hammasi read-only

    def get_is_platform_admin(self, obj: Any) -> bool:
        from apps.accounts.access import is_platform_admin

        return is_platform_admin(obj)

    def get_telegram_linked(self, obj: Any) -> bool:
        return bool(getattr(obj, "telegram_chat_id", None))

    def get_has_usable_password(self, obj: Any) -> bool:
        try:
            from apps.accounts.services.telegram_auth import can_user_unlink_telegram

            return can_user_unlink_telegram(obj)
        except Exception:
            return bool(obj.has_usable_password())

    def get_subscription_expires_at(self, obj: Any) -> str | None:
        if obj and (
            getattr(obj, "is_superuser", False)
            or getattr(obj, "role", "") in ("admin", "center_admin")
        ):
            return None
        try:
            from django.utils import timezone
            from apps.payments.models import UserSubscription
            sub = UserSubscription.objects.filter(
                user=obj,
                status=UserSubscription.Status.ACTIVE,
                expires_at__gt=timezone.now(),
            ).order_by("-expires_at").first()
            if sub and sub.expires_at:
                return sub.expires_at.isoformat()
        except Exception:
            pass
        return None

    def get_days_until_expiration(self, obj: Any) -> int | None:
        if obj and (
            getattr(obj, "is_superuser", False)
            or getattr(obj, "role", "") in ("admin", "center_admin")
        ):
            return None
        try:
            import math
            from django.utils import timezone
            from apps.payments.models import UserSubscription
            sub = UserSubscription.objects.filter(
                user=obj,
                status=UserSubscription.Status.ACTIVE,
                expires_at__gt=timezone.now(),
            ).order_by("-expires_at").first()
            if sub and sub.expires_at:
                delta = sub.expires_at - timezone.now()
                if delta.total_seconds() > 0:
                    return max(1, math.ceil(delta.total_seconds() / 86400))
        except Exception:
            pass
        return None

    def get_is_expiring_soon(self, obj: Any) -> bool:
        if obj and (
            getattr(obj, "is_superuser", False)
            or getattr(obj, "role", "") in ("admin", "center_admin")
        ):
            return False
        try:
            import math
            from django.utils import timezone
            from apps.payments.models import UserSubscription
            sub = UserSubscription.objects.filter(
                user=obj,
                status=UserSubscription.Status.ACTIVE,
                expires_at__gt=timezone.now(),
            ).order_by("-expires_at").first()
            if sub and sub.expires_at:
                delta = sub.expires_at - timezone.now()
                if delta.total_seconds() > 0:
                    days = math.ceil(delta.total_seconds() / 86400)
                    return 1 <= days <= 5
        except Exception:
            pass
        return False


class ProfileUpdateSerializer(serializers.ModelSerializer):
    """
    Write serializer — profile ma'lumotlarini tahrirlash.

    User modelning o'zini (first_name, last_name) va
    Profile modelni (phone, bio, avatar, date_of_birth, active_subject) yangilaydi.
    """

    # Profile maydonlari
    phone = serializers.CharField(
        source="profile.phone",
        required=False,
        allow_blank=True,
    )
    bio = serializers.CharField(
        source="profile.bio",
        required=False,
        allow_blank=True,
    )
    avatar = serializers.ImageField(
        source="profile.avatar",
        required=False,
        allow_null=True,
    )
    date_of_birth = serializers.DateField(
        source="profile.date_of_birth",
        required=False,
        allow_null=True,
    )
    active_subject = serializers.CharField(
        source="profile.active_subject",
        required=False,
    )
    english_track = serializers.ChoiceField(
        source="profile.english_track",
        choices=Profile.EnglishTrack.choices,
        required=False,
    )
    target_band = serializers.DecimalField(
        source="profile.target_band",
        max_digits=3,
        decimal_places=1,
        required=False,
        allow_null=True,
    )
    target_cefr_level = serializers.CharField(
        source="profile.target_cefr_level",
        required=False,
        allow_blank=True,
        max_length=8,
    )
    exam_target = serializers.CharField(
        source="profile.exam_target",
        required=False,
    )
    target_timeline_months = serializers.IntegerField(
        source="profile.target_timeline_months",
        required=False,
    )
    target_grade = serializers.CharField(
        source="profile.target_grade",
        required=False,
    )
    onboarding_completed = serializers.BooleanField(
        source="profile.onboarding_completed",
        required=False,
    )
    referral_source = serializers.CharField(
        source="profile.referral_source",
        required=False,
        allow_blank=True,
    )
    main_goal = serializers.CharField(
        source="profile.main_goal",
        required=False,
        allow_blank=True,
    )
    target_exam = serializers.CharField(
        source="profile.target_exam",
        required=False,
        allow_blank=True,
    )
    sub_subject = serializers.CharField(
        source="profile.sub_subject",
        required=False,
        allow_blank=True,
    )
    level = serializers.CharField(
        source="profile.level",
        required=False,
        allow_blank=True,
    )
    daily_goal_minutes = serializers.IntegerField(
        source="profile.daily_goal_minutes",
        required=False,
    )
    reminder_slot = serializers.CharField(
        source="profile.reminder_slot",
        required=False,
        allow_blank=True,
    )
    daily_plan_summary = serializers.JSONField(
        source="profile.daily_plan_summary",
        required=False,
    )

    class Meta:
        model = User
        fields = [
            "first_name",
            "last_name",
            "language",
            "phone",
            "bio",
            "avatar",
            "date_of_birth",
            "active_subject",
            "english_track",
            "target_band",
            "target_cefr_level",
            "exam_target",
            "target_timeline_months",
            "target_grade",
            "onboarding_completed",
            "referral_source",
            "main_goal",
            "target_exam",
            "sub_subject",
            "level",
            "daily_goal_minutes",
            "reminder_slot",
            "daily_plan_summary",
            "role",
            "is_staff",
            "is_superuser",
        ]
        read_only_fields = ["role", "is_staff", "is_superuser"]

    def validate_avatar(self, value):
        if value is None:
            return None
        from apps.core.validators import (
            MAX_IMAGE_SIZE,
            read_uploaded_bytes_capped,
            validate_image_upload,
            validate_safe_image_bytes,
        )

        validate_image_upload(value)
        try:
            raw = read_uploaded_bytes_capped(value, max_bytes=MAX_IMAGE_SIZE)
            validate_safe_image_bytes(raw, max_bytes=MAX_IMAGE_SIZE)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc
        return value

    def validate_target_band(self, value):
        from decimal import Decimal

        if value is None:
            return None
        if value < Decimal("1.0") or value > Decimal("9.0"):
            raise serializers.ValidationError("IELTS maqsad bali 1.0 dan 9.0 gacha bo'lishi kerak.")
        return value

    def validate_target_cefr_level(self, value: str) -> str:
        clean = (value or "").strip().upper()
        if clean and clean not in ("A1", "A2", "B1", "B2", "C1", "C2"):
            raise serializers.ValidationError("CEFR darajasi A1–C2 oralig'ida bo'lishi kerak.")
        return clean

    def update(self, instance: Any, validated_data: dict[str, Any]) -> Any:
        """
        User va Profile ni birgalikda yangilash.

        Nested profile maydonlarini ajratib, alohida saqlash.
        Privileged fields (role, is_staff, is_superuser, plan) are strictly read-only.
        """
        from apps.core.validators import sanitize_text_xss

        # Defense-in-depth: strip any privileged keys even if passed to validated_data
        for forbidden_key in ("role", "is_staff", "is_superuser", "is_pro", "plan"):
            validated_data.pop(forbidden_key, None)

        profile_data = validated_data.pop("profile", {})

        # Load fresh Profile BEFORE any instance.save() because save_user_profile
        # post_save signal calls instance.profile.save() and would otherwise clobber
        # concurrent DB changes (e.g. switch-subject) with a stale cached OneToOne.
        profile, _ = Profile.objects.get_or_create(user=instance)
        instance.profile = profile

        # User maydonlarini yangilash (XSS sanitized)
        user_update_fields: list[str] = []
        if "first_name" in validated_data:
            instance.first_name = sanitize_text_xss(validated_data["first_name"])
            user_update_fields.append("first_name")
        if "last_name" in validated_data:
            instance.last_name = sanitize_text_xss(validated_data["last_name"])
            user_update_fields.append("last_name")
        if "language" in validated_data:
            instance.language = validated_data["language"]
            user_update_fields.append("language")
        if user_update_fields:
            instance.save(update_fields=user_update_fields)
        for attr, value in profile_data.items():
            if attr in ("plan", "is_pro", "xp_points", "weekly_xp", "weekly_league"):
                continue
            if attr == "onboarding_completed":
                setattr(profile, attr, bool(value) or profile.onboarding_completed)
            elif isinstance(value, str):
                setattr(profile, attr, sanitize_text_xss(value))
            else:
                setattr(profile, attr, value)
        if "exam_target" in profile_data or "target_grade" in profile_data:
            profile.onboarding_completed = True

        # Keep English track (ielts_academic/ielts_general/cefr_multilevel/general_english)
        # and exam_target (ielts/multilevel) strictly in sync on the English track.
        if "english_track" in profile_data and "exam_target" not in profile_data:
            if profile.active_subject == "english":
                if profile.english_track in (
                    Profile.EnglishTrack.CEFR_MULTILEVEL,
                    Profile.EnglishTrack.GENERAL_ENGLISH,
                ):
                    profile.exam_target = "multilevel"
                elif profile.english_track in (
                    Profile.EnglishTrack.IELTS_ACADEMIC,
                    Profile.EnglishTrack.IELTS_GENERAL,
                ):
                    profile.exam_target = "ielts"
        elif "exam_target" in profile_data and "english_track" not in profile_data:
            if profile.active_subject == "english":
                if profile.exam_target == "multilevel":
                    profile.english_track = Profile.EnglishTrack.CEFR_MULTILEVEL
                elif profile.exam_target == "ielts" and profile.english_track not in (
                    Profile.EnglishTrack.IELTS_ACADEMIC,
                    Profile.EnglishTrack.IELTS_GENERAL,
                ):
                    profile.english_track = Profile.EnglishTrack.IELTS_ACADEMIC

        if any(k in profile_data for k in ("english_track", "target_band", "target_cefr_level", "exam_target")):
            prefs = dict(profile.subject_study_preferences or {})
            if profile.active_subject == "english" or any(
                k in profile_data for k in ("english_track", "target_band", "target_cefr_level")
            ):
                eng = dict(prefs.get("english") or {})
                eng["track"] = profile.english_track
                eng["target_band"] = str(profile.target_band) if profile.target_band is not None else None
                eng["target_cefr_level"] = profile.target_cefr_level
                if profile.active_subject == "english":
                    eng["exam_target"] = profile.exam_target
                prefs["english"] = eng
                profile.subject_study_preferences = prefs
        profile.save()

        return instance


# ---------------------------------------------------------------------------
# Telegram Connection Serializer
# ---------------------------------------------------------------------------


class ConnectTelegramSerializer(serializers.Serializer):
    """No raw Telegram ID is accepted from the web client."""

    chat_id = serializers.IntegerField(
        required=False,
        help_text="Deprecated; start a two-channel challenge instead.",
    )

    def validate_chat_id(self, value: int) -> int:
        """
        Chat ID ni tekshirish:
        - Musbat son bo'lishi kerak.
        - Boshqa foydalanuvchiga tegishli bo'lmasligi kerak.
        """
        raise serializers.ValidationError(
            "Telegram ID ni qo'lda bog'lab bo'lmaydi. "
            "Telegram botdagi tasdiqlangan bog'lash oqimidan foydalaning."
        )


class CustomTokenRefreshSerializer(TokenRefreshSerializer):
    """Reject revoked tokens before issuing or rotating an access token."""

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        refresh = self.token_class(attrs["refresh"])
        user = User.objects.filter(pk=refresh.get("user_id")).first()
        if not user_authentication_rule(user):
            raise InvalidToken("No active account found with the given credentials.")
        verify_session_version(user, refresh)
        return super().validate(attrs)


class OnboardingPlanSerializer(serializers.Serializer):
    """Validate bounded inputs before changing the persisted study plan."""

    active_subject = serializers.ChoiceField(
        choices=("uzbek", "english", "biology", "chemistry", "law"), required=False
    )
    daily_goal_minutes = serializers.IntegerField(min_value=1, max_value=1440, required=False)
    goal_questions = serializers.IntegerField(min_value=1, max_value=1000, required=False)
    daily_goal_questions = serializers.IntegerField(min_value=1, max_value=1000, required=False)

    def validate(self, attrs):
        if (
            "goal_questions" in attrs
            and "daily_goal_questions" in attrs
            and attrs["goal_questions"] != attrs["daily_goal_questions"]
        ):
            raise serializers.ValidationError("Question goals must agree.")
        return attrs

"""
Management command: setup_plans

Creates the default subscription plans:
    Bepul (free)  — 0 so'm
    Starter       — 5 000 so'm/oy
    Pro           — 20 000 so'm/oy
    Premium       — 49 000 so'm/oy  [recommended]

Usage:
    python manage.py setup_plans
"""

from decimal import Decimal

from django.core.management.base import BaseCommand

from apps.payments.models import SubscriptionPlan


class Command(BaseCommand):
    help = "Default obuna rejalarni yaratish (Bepul / Starter / Pro / Premium)"

    def handle(self, *args, **options):
        plans = [
            {
                "name": "Bepul",
                "plan_type": "free",
                "description": "Boshlang'ich reja — faqat bepul/demo testlar va ustoz kirish kodi",
                "price_monthly": Decimal("0"),
                "price_yearly": Decimal("0"),
                "duration_days": 30,
                "quota_period_days": 30,
                "max_tests_per_day": 0,
                "max_essays_per_week": 0,
                "test_limit": 0,
                "text_essay_weekly_limit": 0,
                "image_essay_weekly_limit": 0,
                "text_essay_cooldown_hours": 0,
                "max_ai_grading": False,
                "detailed_analytics": False,
                "pdf_certificate": False,
                "priority_support": False,
                "unlimited_tests": False,
                "unlimited_essays": False,
                "is_unlimited_tests": False,
                "is_unlimited_text_essays": False,
                "is_unlimited_image_essays": False,
                "is_public": False,
                "is_active": True,
                "sort_order": 1,
            },
            {
                "name": "Starter",
                "plan_type": "starter",
                "description": "Boshlovchilar uchun — haftalik esse va mashq testlari",
                "price_monthly": Decimal("7000"),
                "price_yearly": Decimal("70000"),
                "duration_days": 30,
                "quota_period_days": 7,
                "max_tests_per_day": 3,
                "max_essays_per_week": 3,
                "test_limit": 5,
                "text_essay_weekly_limit": 3,
                "image_essay_weekly_limit": 0,
                "text_essay_cooldown_hours": 0,
                "max_ai_grading": True,
                "detailed_analytics": False,
                "pdf_certificate": False,
                "priority_support": False,
                "unlimited_tests": False,
                "unlimited_essays": False,
                "is_unlimited_tests": False,
                "is_unlimited_text_essays": False,
                "is_unlimited_image_essays": False,
                "is_public": True,
                "is_active": True,
                "sort_order": 2,
            },
            {
                "name": "Pro",
                "plan_type": "pro",
                "description": "To'liq testlar, 30 kun ichida 10 ta AI esse tekshiruvi va DeepSeek AI savol tahlili",
                "price_monthly": Decimal("15000"),
                "price_yearly": Decimal("150000"),
                "duration_days": 30,
                "quota_period_days": 30,
                "max_tests_per_day": 0,
                "max_essays_per_week": 10,
                "test_limit": None,
                "text_essay_weekly_limit": 10,
                "image_essay_weekly_limit": 10,
                "text_essay_cooldown_hours": 0,
                "max_ai_grading": True,
                "detailed_analytics": True,
                "pdf_certificate": False,
                "priority_support": False,
                "unlimited_tests": True,
                "unlimited_essays": False,
                "is_unlimited_tests": True,
                "is_unlimited_text_essays": False,
                "is_unlimited_image_essays": False,
                "is_public": True,
                "is_active": True,
                "sort_order": 3,
            },
            {
                "name": "Premium",
                "plan_type": "premium",
                "description": "Barcha testlar, to'liq AI esse baholash va batafsil tahlil, DeepSeek AI savol tushuntirishlari",
                "price_monthly": Decimal("27000"),
                "price_yearly": Decimal("270000"),
                "duration_days": 30,
                "quota_period_days": 30,
                "max_tests_per_day": 0,
                "max_essays_per_week": 0,
                "test_limit": None,
                "text_essay_weekly_limit": None,
                "image_essay_weekly_limit": None,
                "text_essay_cooldown_hours": 0,
                "max_ai_grading": True,
                "detailed_analytics": True,
                "pdf_certificate": False,
                "priority_support": True,
                "unlimited_tests": True,
                "unlimited_essays": True,
                "is_unlimited_tests": True,
                "is_unlimited_text_essays": True,
                "is_unlimited_image_essays": True,
                "is_public": True,
                "is_active": True,
                "sort_order": 4,
            },
        ]

        for plan_data in plans:
            plan, created = SubscriptionPlan.objects.update_or_create(
                plan_type=plan_data["plan_type"],
                defaults=plan_data,
            )
            if created:
                self.stdout.write(self.style.SUCCESS(f"Yaratildi: {plan.name}"))
            else:
                self.stdout.write(self.style.WARNING(f"Yangilandi: {plan.name}"))

        # Retire the old Family plan (no longer part of the tariff lineup)
        SubscriptionPlan.objects.filter(plan_type="family", is_active=True).update(
            is_active=False
        )

        self.stdout.write(self.style.SUCCESS("Barcha rejalar tayyor!"))

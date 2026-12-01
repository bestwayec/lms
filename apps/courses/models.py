"""
Courses app — Category, Course, Module, Lesson.

Hierarchy:
    Category  1 ──► * Course  1 ──► * Module  1 ──► * Lesson

A Course belongs to a teacher (User with role=TEACHER).
Modules and Lessons are ordered via `position` so instructors can drag/reorder.
"""

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _

from apps.core.validators import validate_attachment_upload, validate_image_upload


# ---------------------------------------------------------------------------
# Subject (Multi-Subject Architecture: uzbek / english)
# ---------------------------------------------------------------------------
class Subject(models.Model):
    """
    Platform subject/direction (Ona tili va adabiyot, Ingliz tili: IELTS / Multi-level).
    """

    class SlugChoices(models.TextChoices):
        UZBEK = "uzbek", _("Ona tili va adabiyot")
        ENGLISH = "english", _("Ingliz tili (IELTS & Multi-level)")
        BIOLOGY = "biology", _("Biologiya (Milliy sertifikat & DTM)")
        CHEMISTRY = "chemistry", _("Kimyo (Milliy sertifikat & DTM)")
        LAW = "law", _("Huquqshunoslik (Yurisprudensiya & Konstitutsiya)")

    name = models.CharField(_("fan nomi"), max_length=120)
    slug = models.SlugField(_("slug"), max_length=50, unique=True, db_index=True)
    description = models.TextField(_("tavsif"), blank=True)
    icon = models.CharField(
        _("ikonka / bayroq"), max_length=32, default="🇺🇿", blank=True
    )
    is_active = models.BooleanField(_("faolmi"), default=True)
    position = models.PositiveSmallIntegerField(_("tartib"), default=0)
    created_at = models.DateTimeField(_("yaratilgan"), auto_now_add=True)

    class Meta:
        verbose_name = _("Fan / Yo'nalish")
        verbose_name_plural = _("Fanlar / Yo'nalishlar")
        ordering = ["position", "name"]

    def __str__(self) -> str:
        return f"{self.icon} {self.name}".strip()


# ---------------------------------------------------------------------------
# Category  (self-referential tree, e.g. "Backend → Django → REST API")
# ---------------------------------------------------------------------------
class Category(models.Model):
    """
    Hierarchical course category.

    `parent` allows arbitrary nesting — one level deep is recommended
    for UX, but the model supports deeper trees if needed.
    """

    name = models.CharField(_("nomi"), max_length=150, unique=True)
    slug = models.SlugField(_("slug"), max_length=160, unique=True, blank=True)
    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="children",
        verbose_name=_("ota kategoriya"),
    )
    description = models.TextField(_("tavsif"), blank=True)
    icon = models.CharField(
        _("ikonka (CSS class)"),
        max_length=50,
        blank=True,
        help_text=_("Bootstrap Icons yoki boshqa CSS klass nomi."),
    )

    class Meta:
        verbose_name = _("Kategoriya")
        verbose_name_plural = _("Kategoriyalar")
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs) -> None:
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)


# ---------------------------------------------------------------------------
# Course
# ---------------------------------------------------------------------------
class Course(models.Model):
    """
    The main teachable unit.

    Fields:
        teacher      — FK to User (role=teacher enforced in serializer/view).
        title/slug   — human-readable identifier + URL-safe slug.
        category     — which Category this course belongs to.
        is_published — draft ↔ live toggle.
        price        — 0 = free course.
    """

    class Status(models.TextChoices):
        DRAFT = "draft", _("Qoralama")
        PUBLISHED = "published", _("Nashr etilgan")
        ARCHIVED = "archived", _("Arxivlangan")

    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="courses_taught",
        verbose_name=_("o'qituvchi"),
    )
    subject = models.CharField(
        _("fan / yo'nalish"),
        max_length=20,
        choices=Subject.SlugChoices.choices,
        default=Subject.SlugChoices.UZBEK,
        db_index=True,
    )
    title = models.CharField(_("sarlavha"), max_length=255)
    slug = models.SlugField(_("slug"), max_length=280, unique=True, blank=True)
    description = models.TextField(_("tavsif"))
    category = models.ForeignKey(
        Category,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="courses",
        verbose_name=_("kategoriya"),
    )
    thumbnail = models.ImageField(
        _("kichik rasm"),
        upload_to="courses/thumbnails/%Y/%m/",
        blank=True,
        null=True,
        validators=[validate_image_upload],
    )
    status = models.CharField(
        _("holat"),
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    price = models.DecimalField(
        _("narx"),
        max_digits=10,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )
    max_students = models.PositiveIntegerField(
        _("maksimal o'quvchilar soni"),
        null=True,
        blank=True,
        help_text=_("Cheksiz bo'lsa, bo'sh qoldiring."),
    )

    # -- Enrollment (M2M via intermediary) ------------------------------------
    enrolled_students = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        through="Enrollment",
        related_name="courses_enrolled",
        blank=True,
        verbose_name=_("yozilgan o'quvchilar"),
    )

    created_at = models.DateTimeField(_("yaratilgan"), auto_now_add=True)
    updated_at = models.DateTimeField(_("yangilangan"), auto_now=True)

    class Meta:
        verbose_name = _("Kurs")
        verbose_name_plural = _("Kurslar")
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status"], name="idx_course_status"),
            models.Index(fields=["teacher"], name="idx_course_teacher"),
            models.Index(fields=["subject"], name="idx_course_subject"),
        ]

    def __str__(self) -> str:
        return self.title

    def save(self, *args, **kwargs) -> None:
        if not self.slug:
            self.slug = slugify(self.title)
        super().save(*args, **kwargs)

    @property
    def is_published(self) -> bool:
        return self.status == self.Status.PUBLISHED

    @property
    def total_modules(self) -> int:
        return self.modules.count()


# ---------------------------------------------------------------------------
# Enrollment  (through model for Course ↔ Student M2M)
# ---------------------------------------------------------------------------
class Enrollment(models.Model):
    """
    Through model: records which student enrolled in which course, and when.

    Using an explicit through model (instead of bare M2M) lets us add
    `enrolled_at`, `is_completed`, and later certificate references.
    """

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="enrollments",
        verbose_name=_("o'quvchi"),
    )
    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name="enrollments",
        verbose_name=_("kurs"),
    )
    enrolled_at = models.DateTimeField(_("yozilgan sana"), auto_now_add=True)
    is_completed = models.BooleanField(_("tugatilgan"), default=False)

    class Meta:
        verbose_name = _("Yozilish")
        verbose_name_plural = _("Yozilishlar")
        unique_together = ("student", "course")  # a student can enroll once
        ordering = ["-enrolled_at"]

    def __str__(self) -> str:
        return f"{self.student} → {self.course}"


def generate_invite_token() -> str:
    import secrets

    return secrets.token_urlsafe(16)


# ---------------------------------------------------------------------------
# StudentGroup  (teacher's class groups)
# ---------------------------------------------------------------------------
class StudentGroup(models.Model):
    """
    Guruh — o'qituvchi talabalarni guruhlarga ajratadi.
    Masalan: "9-A sinf", "10-B sinf", "Adabiyot guruhi".
    """

    class Status(models.TextChoices):
        ACTIVE = "active", _("Faol")
        ARCHIVED = "archived", _("Arxivlangan")

    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="managed_groups",
        verbose_name=_("o'qituvchi"),
    )
    status = models.CharField(
        _("holat"),
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    branch = models.ForeignKey(
        "organizations.CenterBranch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="groups",
        verbose_name=_("filial / kursxona"),
    )
    subject = models.CharField(
        _("fan / yo'nalish"),
        max_length=20,
        choices=Subject.SlugChoices.choices,
        default=Subject.SlugChoices.UZBEK,
        db_index=True,
    )
    name = models.CharField(_("guruh nomi"), max_length=150)
    description = models.TextField(_("tavsif"), blank=True)
    students = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        related_name="student_groups",
        blank=True,
        verbose_name=_("talabalar"),
    )
    invite_code = models.CharField(
        _("taklif kodi"),
        max_length=32,
        blank=True,
        null=True,
        unique=True,
        db_index=True,
        help_text=_("O'quvchilar qo'shilishi uchun unikal kod (masalan: GR-101)"),
    )
    invite_token = models.CharField(
        _("taklif tokeni"),
        max_length=64,
        blank=True,
        null=True,
        unique=True,
        db_index=True,
        help_text=_("Guruhga 1-klikda qo'shilish uchun xavfsiz unikal havola tokeni"),
    )
    monthly_fee = models.PositiveIntegerField(
        _("oylik to'lov (so'm)"),
        default=400000,
        help_text=_("O'quvchilar uchun oylik to'lov summasi."),
    )
    max_students = models.PositiveIntegerField(
        _("maksimal talabalar soni"),
        default=50,
        help_text=_("Guruhning maksimal sig'imi (o'quvchilar soni)."),
    )
    telegram_chat_id = models.BigIntegerField(
        _("Telegram guruh chat ID"),
        null=True,
        blank=True,
        db_index=True,
        help_text=_("Ushbu sinfga ulangan Telegram guruhining unikal chat ID si"),
    )
    telegram_chat_title = models.CharField(
        "Telegram guruh nomi",
        max_length=255,
        blank=True,
        default="",
    )
    telegram_checked_at = models.DateTimeField(_("Telegram tekshirilgan vaqt"), null=True, blank=True)
    telegram_check_status = models.CharField(_("Telegram tekshiruv natijasi"), max_length=24, blank=True, default="", db_default="")
    created_at = models.DateTimeField(_("yaratilgan"), auto_now_add=True)
    updated_at = models.DateTimeField(_("yangilangan"), auto_now=True)

    class Meta:
        verbose_name = _("Guruh")
        verbose_name_plural = _("Guruhlar")
        ordering = ["name"]
        unique_together = (
            "teacher",
            "name",
        )  # bir o'qituvchida bir xil nomli guruh bo'lmasin

    def __str__(self) -> str:
        return f"{self.name} ({self.teacher.get_full_name()})"

    def save(self, *args, **kwargs) -> None:
        import secrets
        from django.db import IntegrityError, transaction

        auto_invite_code = not self.invite_code
        prefix_map = {
            "biology": "BIO",
            "chemistry": "KIM",
            "law": "HUQ",
            "english": "ENG",
            "uzbek": "ONA",
        }
        prefix = prefix_map.get(self.subject, "GR")
        if auto_invite_code:
            candidate = f"{prefix}-{secrets.token_hex(2).upper()}"
            for attempt in range(16):
                if not StudentGroup.objects.filter(invite_code=candidate).exists():
                    break
                nbytes = 2 if attempt < 8 else 3
                candidate = f"{prefix}-{secrets.token_hex(nbytes).upper()}"
            self.invite_code = candidate
        if not self.invite_token:
            self.invite_token = generate_invite_token()
        for retry in range(8):
            try:
                with transaction.atomic():
                    super().save(*args, **kwargs)
                return
            except IntegrityError:
                if not auto_invite_code or retry == 7:
                    raise
                if not StudentGroup.objects.filter(invite_code=self.invite_code).exists():
                    raise
                self.invite_code = f"{prefix}-{secrets.token_hex(3).upper()}"

    @property
    def group_code(self) -> str:
        return self.invite_code or ""

    @group_code.setter
    def group_code(self, value: str) -> None:
        self.invite_code = value

    @property
    def student_count(self) -> int:
        return self.students.count()

    @property
    def is_active(self) -> bool:
        return self.status == self.Status.ACTIVE


# ---------------------------------------------------------------------------
# Module  (a logical section inside a course)
# ---------------------------------------------------------------------------
class Module(models.Model):
    """
    Logical grouping inside a course (e.g. "Chapter 1: Basics").

    `position` controls display order; use it for drag-and-drop reordering.
    """

    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name="modules",
        verbose_name=_("kurs"),
    )
    title = models.CharField(_("sarlavha"), max_length=255)
    description = models.TextField(_("tavsif"), blank=True)
    position = models.PositiveIntegerField(_("tartib raqami"), default=0)

    class Meta:
        verbose_name = _("Modul")
        verbose_name_plural = _("Modullar")
        ordering = ["position"]
        unique_together = ("course", "title")

    def __str__(self) -> str:
        return f"{self.course.title} — {self.title}"


# ---------------------------------------------------------------------------
# Lesson  (individual content unit inside a module)
# ---------------------------------------------------------------------------
class Lesson(models.Model):
    """
    Atomic content unit — text, video link, or file.

    `content_type` helps the frontend decide how to render:
        text   → rich HTML content in `content_body`
        video  → embed URL in `content_url`
        file   → uploaded file in `attachment`
    """

    class ContentType(models.TextChoices):
        TEXT = "text", _("Matn")
        VIDEO = "video", _("Video")
        FILE = "file", _("Fayl")

    module = models.ForeignKey(
        Module,
        on_delete=models.CASCADE,
        related_name="lessons",
        verbose_name=_("modul"),
    )
    title = models.CharField(_("sarlavha"), max_length=255)
    content_type = models.CharField(
        _("kontent turi"),
        max_length=10,
        choices=ContentType.choices,
        default=ContentType.TEXT,
    )
    content_body = models.TextField(_("matn kontenti"), blank=True)
    content_url = models.URLField(
        _("video/link URL"),
        blank=True,
        help_text=_("Video embed URL yoki tashqi havola."),
    )
    attachment = models.FileField(
        _("ilova fayl"),
        upload_to="lessons/attachments/%Y/%m/",
        blank=True,
        null=True,
        validators=[validate_attachment_upload],
    )
    position = models.PositiveIntegerField(_("tartib raqami"), default=0)
    is_free = models.BooleanField(
        _("bepul ko'rish mumkinmi"),
        default=False,
        help_text=_("Ro'yxatdan o'tmasdan ko'rishga ruxsat."),
    )

    class Meta:
        verbose_name = _("Dars")
        verbose_name_plural = _("Darslar")
        ordering = ["position"]
        unique_together = ("module", "title")

    def __str__(self) -> str:
        return f"{self.module} — {self.title}"


# ---------------------------------------------------------------------------
# Homework (Uyga vazifa tizimi — Unified Homework Engine)
# ---------------------------------------------------------------------------
class Homework(models.Model):
    """
    Ustoz tomonidan guruhga yoki individual o'quvchiga berilgan uyga vazifa.
    Qamrab oladi: Test, Esse, Lug'at, Dars yoki Maxsus topshiriq.
    """

    class ContentType(models.TextChoices):
        TEST = "test", _("Test")
        ESSAY = "essay", _("Esse")
        VOCABULARY = "vocabulary", _("Lug'at")
        LESSON = "lesson", _("Dars")
        CUSTOM = "custom", _("Maxsus topshiriq")

    class Status(models.TextChoices):
        ACTIVE = "active", _("Faol")
        CANCELLED = "cancelled", _("Bekor qilingan")
        ARCHIVED = "archived", _("Arxivlangan")

    group = models.ForeignKey(
        StudentGroup,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="homeworks",
        verbose_name=_("guruh"),
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="individual_homeworks",
        verbose_name=_("individual o'quvchi"),
    )
    content_type = models.CharField(
        _("topshiriq turi"),
        max_length=20,
        choices=ContentType.choices,
        default=ContentType.TEST,
        db_index=True,
    )
    title = models.CharField(_("vazifa sarlavhasi"), max_length=200)
    description = models.TextField(_("tavsif va ko'rsatmalar"), blank=True)
    test = models.ForeignKey(
        "tests.Test",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="homework_assignments",
        verbose_name=_("biriktirilgan test"),
    )
    essay_topic = models.ForeignKey(
        "essays.EssayTopic",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="homework_assignments",
        verbose_name=_("biriktirilgan esse mavzusi"),
    )
    vocabulary_pack = models.ForeignKey(
        "vocabulary.VocabularyPack",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="homework_assignments",
        verbose_name=_("biriktirilgan lug'at to'plami"),
    )
    lesson = models.ForeignKey(
        "courses.Lesson",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="homework_assignments",
        verbose_name=_("biriktirilgan dars"),
    )
    start_date = models.DateTimeField(_("boshlanish vaqti"), null=True, blank=True)
    due_date = models.DateTimeField(
        _("topshirish muddati (deadline)"),
        db_index=True,
    )
    time_limit = models.PositiveIntegerField(
        _("vaqt chegarasi (daqiqa)"),
        default=0,
        help_text=_("0 = cheksiz"),
    )
    max_attempts = models.PositiveSmallIntegerField(
        _("maksimal urinishlar"),
        default=1,
    )
    status = models.CharField(
        _("holati"),
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_homeworks",
        verbose_name=_("yaratgan ustoz"),
    )
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cancelled_homeworks",
        verbose_name=_("bekor qilgan foydalanuvchi"),
    )
    cancelled_at = models.DateTimeField(_("bekor qilingan vaqt"), null=True, blank=True)
    idempotency_key = models.CharField(
        _("idempotentlik kaliti"),
        max_length=120,
        null=True,
        blank=True,
        unique=True,
        db_index=True,
    )
    created_at = models.DateTimeField(_("yaratilgan"), auto_now_add=True)
    updated_at = models.DateTimeField(_("yangilangan"), auto_now=True)

    class Meta:
        verbose_name = _("Uyga vazifa")
        verbose_name_plural = _("Uyga vazifalar")
        ordering = ["-due_date", "-created_at"]

    @classmethod
    def recipient_q(cls, student) -> models.Q:
        """A personal assignment never grants access to its other group members."""
        active_group = models.Q(group__students=student, group__status=StudentGroup.Status.ACTIVE)
        return (active_group & models.Q(student__isnull=True)) | (
            models.Q(student=student) & (active_group | models.Q(group__isnull=True))
        )

    def __str__(self) -> str:
        target = self.group.name if self.group else (self.student.get_full_name() if self.student else "Homework")
        return f"{target}: {self.title} (Muddat: {self.due_date})"


class HomeworkSubmission(models.Model):
    """
    O'quvchining uyga vazifani bajarganlik holati va natijasi.
    """

    class Status(models.TextChoices):
        NOT_STARTED = "not_started", _("Boshlanmagan")
        IN_PROGRESS = "in_progress", _("Jarayonda")
        SUBMITTED = "submitted", _("Topshirildi")
        AWAITING_REVIEW = "awaiting_review", _("Tekshiruv kutilmoqda")
        GRADED = "graded", _("Baholandi")
        OVERDUE = "overdue", _("Muddati o'tgan")
        CANCELLED = "cancelled", _("Bekor qilingan")
        GRADING_FAILED = "grading_failed", _("Baholashda xatolik (qayta urinish mumkin)")

    homework = models.ForeignKey(
        Homework,
        on_delete=models.CASCADE,
        related_name="submissions",
        verbose_name=_("uyga vazifa"),
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="homework_submissions",
        verbose_name=_("o'quvchi"),
    )
    status = models.CharField(
        _("topshiriq holati"),
        max_length=20,
        choices=Status.choices,
        default=Status.NOT_STARTED,
        db_index=True,
    )
    is_completed = models.BooleanField(_("bajarildimi"), default=False, db_index=True)
    score = models.DecimalField(_("ball"), max_digits=6, decimal_places=2, null=True, blank=True)
    max_score = models.DecimalField(_("maksimal ball"), max_digits=6, decimal_places=2, null=True, blank=True)
    percentage = models.FloatField(_("foiz"), null=True, blank=True)
    score_display = models.CharField(_("natija ko'rinishi"), max_length=50, blank=True)
    test_attempt = models.ForeignKey(
        "tests.TestAttempt",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="homework_submissions",
        verbose_name=_("test urinishi"),
    )
    result = models.ForeignKey(
        "results.Result",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="homework_submissions",
        verbose_name=_("natija qaydi"),
    )
    essay_submission = models.ForeignKey(
        "essays.EssaySubmission",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="homework_submissions",
        verbose_name=_("esse topshirig'i"),
    )
    answers_payload = models.JSONField(_("javoblar / qoralama"), default=dict, blank=True)
    feedback = models.TextField(_("ustoz fikri / taqriz"), blank=True)
    grading_error = models.CharField(
        _("baholash xatosi"),
        max_length=500,
        blank=True,
        default="",
        help_text=_("Rasmiy baholash amalga oshmagan bo'lsa sababi; ball hech qachon to'qib qo'yilmaydi."),
    )
    graded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="graded_homework_submissions",
        verbose_name=_("baholagan ustoz"),
    )
    started_at = models.DateTimeField(_("boshlangan vaqt"), null=True, blank=True)
    completed_at = models.DateTimeField(_("bajarilgan vaqt"), null=True, blank=True)
    attempts_count = models.PositiveSmallIntegerField(_("urinishlar soni"), default=0)
    created_at = models.DateTimeField(_("yaratilgan"), auto_now_add=True)
    updated_at = models.DateTimeField(_("yangilangan"), auto_now=True)

    class Meta:
        verbose_name = _("Vazifa bajarilishi")
        verbose_name_plural = _("Vazifa bajarilishlari")
        unique_together = ("homework", "student")

    def __str__(self) -> str:
        return f"{self.student_id} — {self.homework_id} ({self.status})"


# ---------------------------------------------------------------------------
# GroupEnrollment (Guruh a'zoligi, kurs to'lovlari grafigi & CRM)
# ---------------------------------------------------------------------------
class GroupEnrollment(models.Model):
    """
    Guruh a'zoligi va kurs to'lovlari grafigi (Ustozlar Mini CRM).
    O'quvchining oylik kurs to'lovi, to'lov kuni va ota-onasi bilan bog'lanish.
    """

    class PaymentStatus(models.TextChoices):
        PAID = "paid", _("To'langan")
        DUE_SOON = "due_soon", _("To'lov yaqin")
        OVERDUE = "overdue", _("Muddati o'tgan")
        GRACE_PERIOD = "grace_period", _("Imtiyozli davr")

    group = models.ForeignKey(
        StudentGroup,
        on_delete=models.CASCADE,
        related_name="group_enrollments",
        verbose_name=_("guruh"),
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="student_group_enrollments",
        verbose_name=_("o'quvchi"),
    )
    monthly_fee = models.DecimalField(
        _("oylik to'lov (so'm)"),
        max_digits=12,
        decimal_places=2,
        default=400000.00,
        help_text=_("O'quvchi uchun kelishilgan oylik to'lov summasi."),
    )
    billing_cycle_day = models.PositiveSmallIntegerField(
        _("oylik to'lov kuni"),
        default=10,
        help_text=_("Har oyning to'lov kuni (1–31)."),
    )
    last_payment_date = models.DateField(
        _("oxirgi to'lov sanasi"),
        null=True,
        blank=True,
    )
    next_payment_due = models.DateField(
        _("keyingi to'lov muddati"),
        null=True,
        blank=True,
        db_index=True,
    )
    payment_status = models.CharField(
        _("to'lov holati"),
        max_length=20,
        choices=PaymentStatus.choices,
        default=PaymentStatus.PAID,
        db_index=True,
    )
    parent_telegram_id = models.CharField(
        _("ota-ona Telegram ID"),
        max_length=64,
        blank=True,
        default="",
        help_text=_("Ota-onaning Telegram hisob identifikatori."),
    )
    parent_phone = models.CharField(
        _("ota-ona telefoni"),
        max_length=32,
        blank=True,
        default="",
        help_text=_("Ota-onaning aloqa telefoni."),
    )
    is_active = models.BooleanField(_("faolmi"), default=True)
    joined_at = models.DateTimeField(_("qo'shilgan vaqti"), auto_now_add=True)
    updated_at = models.DateTimeField(_("yangilangan"), auto_now=True)

    class Meta:
        verbose_name = _("Guruh a'zoligi va to'lov grafigi")
        verbose_name_plural = _("Guruh a'zoliklari va to'lov grafiki")
        unique_together = ("group", "student")
        ordering = ["-joined_at"]

    def __str__(self) -> str:
        return f"{self.student.get_full_name()} @ {self.group.name} ({self.payment_status})"

    def record_payment(self, amount=None, payment_date=None, extend_days=30):
        from datetime import timedelta
        from django.utils import timezone

        p_date = payment_date or timezone.localdate()
        self.last_payment_date = p_date
        base_date = max(p_date, self.next_payment_due or p_date)
        self.next_payment_due = base_date + timedelta(days=extend_days)
        self.payment_status = self.PaymentStatus.PAID
        self.save(
            update_fields=[
                "last_payment_date",
                "next_payment_due",
                "payment_status",
                "updated_at",
            ]
        )

    def update_status(self, today=None):
        from django.utils import timezone

        today = today or timezone.localdate()
        if not self.next_payment_due:
            return self.payment_status
        if self.next_payment_due < today:
            self.payment_status = self.PaymentStatus.OVERDUE
        elif (self.next_payment_due - today).days <= 3:
            self.payment_status = self.PaymentStatus.DUE_SOON
        else:
            self.payment_status = self.PaymentStatus.PAID
        self.save(update_fields=["payment_status", "updated_at"])
        return self.payment_status


# ---------------------------------------------------------------------------
# GroupMembershipHistory (Guruh a'zoligi tarixi va audit jurnali)
# ---------------------------------------------------------------------------
class GroupMembershipHistory(models.Model):
    """
    Guruh a'zoligi tarixi va audit jurnali.
    O'quvchining qachon qo'shilgani, qachon chiqarilgani, kim tomonidan
    amalga oshirilgani, sababi va harakat turini saqlaydi.
    """

    class Action(models.TextChoices):
        JOINED = "joined", _("Qo'shildi")
        REMOVED = "removed", _("Chiqarildi")
        REJOINED = "rejoined", _("Qayta qo'shildi")

    group = models.ForeignKey(
        StudentGroup,
        on_delete=models.CASCADE,
        related_name="membership_history",
        verbose_name=_("guruh"),
        db_index=True,
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="group_membership_history",
        verbose_name=_("talaba"),
        db_index=True,
    )
    action = models.CharField(
        _("harakat"),
        max_length=20,
        choices=Action.choices,
        default=Action.JOINED,
        db_index=True,
    )
    joined_at = models.DateTimeField(
        _("qo'shilgan vaqti"),
        default=timezone.now,
        db_index=True,
    )
    removed_at = models.DateTimeField(
        _("chiqarilgan vaqti"),
        null=True,
        blank=True,
        db_index=True,
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="authorized_membership_actions",
        verbose_name=_("tasdiqlagan shaxs"),
    )
    reason = models.CharField(
        _("sabab / manba"),
        max_length=255,
        blank=True,
        default="",
    )
    metadata = models.JSONField(
        _("qo'shimcha audit ma'lumotlari"),
        default=dict,
        blank=True,
    )
    created_at = models.DateTimeField(
        _("yozilgan vaqti"),
        auto_now_add=True,
    )

    class Meta:
        verbose_name = _("Guruh a'zoligi tarixi")
        verbose_name_plural = _("Guruh a'zoliklari tarixi")
        ordering = ["-joined_at", "-id"]
        indexes = [
            models.Index(fields=["group", "student", "-joined_at"]),
            models.Index(fields=["group", "removed_at"]),
        ]

    def __str__(self) -> str:
        status = "Active" if self.removed_at is None else f"Left ({self.removed_at})"
        return f"{self.student} in {self.group} [{self.action}]: {status}"


# ---------------------------------------------------------------------------
# GroupInvitation & GroupJoinRequest (Guruh taklifnomalari va a'zolik so'rovlari)
# ---------------------------------------------------------------------------
class GroupInvitation(models.Model):
    """
    O'qituvchi tomonidan yaratiladigan xavfsiz, muddatli va cheklangan taklifnomalar.
    """
    group = models.ForeignKey(
        StudentGroup,
        on_delete=models.CASCADE,
        related_name="invitations",
        verbose_name=_("guruh"),
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="created_group_invitations",
        verbose_name=_("yaratuvchi"),
    )
    target_student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="targeted_group_invitations",
        verbose_name=_("aniq talaba uchun (ixtiyoriy)"),
        help_text=_("Agar ko'rsatilsa, ushbu taklifnoma faqat shu talaba uchun bir martalik bo'ladi."),
    )
    token = models.CharField(
        _("taklif tokeni"),
        max_length=64,
        unique=True,
        db_index=True,
    )
    code = models.CharField(
        _("taklif kodi"),
        max_length=32,
        blank=True,
        db_index=True,
    )
    expires_at = models.DateTimeField(
        _("amal qilish muddati"),
        null=True,
        blank=True,
        db_index=True,
    )
    max_uses = models.PositiveIntegerField(
        _("maksimal foydalanishlar soni"),
        null=True,
        blank=True,
    )
    uses_count = models.PositiveIntegerField(
        _("foydalanilganlar soni"),
        default=0,
    )
    is_revoked = models.BooleanField(
        _("bekor qilinganmi"),
        default=False,
        db_index=True,
    )
    requires_approval = models.BooleanField(
        _("ustoz tasdig'i talab qilinadimi"),
        default=False,
    )
    created_at = models.DateTimeField(_("yaratilgan"), auto_now_add=True)

    class Meta:
        verbose_name = _("Guruh taklifnomasi")
        verbose_name_plural = _("Guruh taklifnomalari")
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.group.name} taklifnomasi ({self.code or self.token[:8]})"

    @property
    def is_expired(self) -> bool:
        if self.expires_at and timezone.now() > self.expires_at:
            return True
        return False

    @property
    def is_usable(self) -> bool:
        if self.is_revoked:
            return False
        if self.is_expired:
            return False
        if self.group and getattr(self.group, "status", None) == StudentGroup.Status.ARCHIVED:
            return False
        if self.max_uses is not None and self.uses_count >= self.max_uses:
            return False
        return True

    def is_student_authorized(self, user) -> bool:
        """Foydalanuvchi ushbu taklifnomadan foydalanish huquqiga egaligini tekshiradi."""
        if not self.is_usable:
            return False
        if self.target_student_id is not None and self.target_student_id != getattr(user, "id", None):
            return False
        return True


class GroupJoinRequest(models.Model):
    """
    O'quvchining guruhga a'zo bo'lish so'rovi (requires_approval=True bo'lganda).
    """
    class Status(models.TextChoices):
        PENDING = "pending", _("Kutilmoqda")
        APPROVED = "approved", _("Tasdiqlandi")
        REJECTED = "rejected", _("Rad etildi")
        CANCELLED = "cancelled", _("Bekor qilindi")

    group = models.ForeignKey(
        StudentGroup,
        on_delete=models.CASCADE,
        related_name="join_requests",
        verbose_name=_("guruh"),
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="group_join_requests",
        verbose_name=_("o'quvchi"),
    )
    invitation = models.ForeignKey(
        GroupInvitation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="join_requests",
        verbose_name=_("taklifnoma"),
    )
    status = models.CharField(
        _("holat"),
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_group_join_requests",
        verbose_name=_("ko'rib chiqqan ustoz"),
    )
    reviewed_at = models.DateTimeField(
        _("ko'rib chiqilgan vaqt"),
        null=True,
        blank=True,
    )
    rejection_reason = models.CharField(
        _("rad etish sababi"),
        max_length=255,
        blank=True,
        default="",
    )
    created_at = models.DateTimeField(_("yaratilgan"), auto_now_add=True)
    updated_at = models.DateTimeField(_("yangilangan"), auto_now=True)

    class Meta:
        verbose_name = _("Guruhga qo'shilish so'rovi")
        verbose_name_plural = _("Guruhga qo'shilish so'rovlari")
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["group", "student"],
                condition=models.Q(status="pending"),
                name="uniq_pending_join_request_per_group_student",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.student} -> {self.group.name} ({self.status})"



class ClassroomTelegramMember(models.Model):
    """What GRANDEC has observed about a Telegram user in a linked classroom chat.

    Telegram cannot list a group's historical members, so this table only holds
    users the bot has seen through ``chat_member`` updates. ``user`` is filled
    only from a verified Telegram link (``User.telegram_chat_id`` with
    ``telegram_identity_verified_at``), never from a display name or username.
    """

    class Status(models.TextChoices):
        PRESENT = "present", _("Guruhda")
        LEFT = "left", _("Chiqib ketgan")
        REMOVED = "removed", _("Chiqarilgan")

    group = models.ForeignKey(StudentGroup, on_delete=models.CASCADE, related_name="telegram_members")
    telegram_user_id = models.BigIntegerField(_("Telegram foydalanuvchi ID"))
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="classroom_telegram_presence",
    )
    status = models.CharField(_("holat"), max_length=10, choices=Status.choices, default=Status.PRESENT)
    join_request = models.ForeignKey(
        "GroupJoinRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
        help_text=_("Telegram orqali yaratilgan qo'shilish so'rovi"),
    )
    first_seen_at = models.DateTimeField(auto_now_add=True)
    last_event_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Telegram guruh a'zosi")
        verbose_name_plural = _("Telegram guruh a'zolari")
        constraints = [
            models.UniqueConstraint(fields=["group", "telegram_user_id"], name="uniq_classroom_telegram_member"),
        ]

    def __str__(self) -> str:
        return f"{self.group_id}:{self.telegram_user_id}:{self.status}"

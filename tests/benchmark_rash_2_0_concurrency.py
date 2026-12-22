"""Run an isolated PostgreSQL/Redis/Celery assessment workload with synthetic learners."""

import argparse
import json
import math
import resource
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import django


def percentile(samples, fraction):
    if not samples:
        return None
    values = sorted(samples)
    return round(values[math.ceil(fraction * len(values)) - 1], 2)


def summarize(samples):
    return {label: percentile(samples, fraction) for label, fraction in (("p50", .50), ("p95", .95), ("p99", .99))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--sizes", type=int, nargs="+", default=[10, 50, 100, 250, 500])
    args = parser.parse_args()
    django.setup()
    from django.conf import settings
    from django.db import close_old_connections, connection
    from apps.accounts.models import User
    from apps.courses.models import Course
    from apps.results.models import Result
    from apps.tests.models import Choice, ConversionJob, ConversionSource, Question, Test
    from apps.tests.services import SaveAnswerService, StartAttemptService, SubmitAttemptService
    from apps.tests.tasks import process_conversion_source

    db = connection.settings_dict
    if (db["ENGINE"] != "django.db.backends.postgresql" or db["HOST"] not in {"localhost", "127.0.0.1"}
            or not db["NAME"].startswith("lms_pg_rash2_load") or settings.NOTIFICATION_OUTBOX_ENABLED
            or settings.CELERY_TASK_ALWAYS_EAGER):
        parser.error("Use the disposable loopback workload database, a local Celery worker, and disabled delivery.")
    tag = uuid4().hex[:10]
    teacher = User.objects.create_user(email=f"load-{tag}@example.test", role="teacher")
    course = Course.objects.create(title="Synthetic workload", slug=f"load-{tag}", teacher=teacher)
    test = Test.objects.create(
        course=course, title="Synthetic chemistry assessment", subject="chemistry", created_by=teacher,
        status=Test.Status.PUBLISHED, audience_mode=Test.AudienceMode.PUBLIC_FREE, access_type=Test.AccessType.PUBLIC,
    )
    questions = []
    for index in range(1, 6):
        question = Question.objects.create(test=test, text=f"Synthetic question {index}", position=index)
        correct = Choice.objects.create(question=question, text="Correct", is_correct=True, position=1)
        Choice.objects.create(question=question, text="Incorrect", position=2)
        questions.append((question.pk, correct.pk))

    source_bytes = b"1. Which is the sample answer?\nA) First\nB) Second\nANSWER: A"
    job = ConversionJob.objects.create(owner=teacher, request_key=uuid4(), subject="chemistry", mode="quick", total_sources=1)
    ConversionSource.objects.create(
        job=job, position=0, filename="load-fixture.txt", content=source_bytes, size=len(source_bytes),
    )
    progress_started = time.perf_counter()
    process_conversion_source.delay(job.pk)

    def lifecycle(student):
        close_old_connections()
        measurements = {"start": [], "save": [], "submit": []}
        try:
            start = time.perf_counter()
            attempt = StartAttemptService.execute(test.pk, student)
            measurements["start"].append((time.perf_counter() - start) * 1000)
            for question_id, choice_id in questions:
                start = time.perf_counter()
                SaveAnswerService.execute(attempt.pk, question_id, [choice_id], student=student)
                measurements["save"].append((time.perf_counter() - start) * 1000)
            start = time.perf_counter()
            SubmitAttemptService.execute(attempt.pk, student)
            measurements["submit"].append((time.perf_counter() - start) * 1000)
            return measurements, None
        except Exception as exc:
            return measurements, type(exc).__name__
        finally:
            close_old_connections()

    report = []
    for size in args.sizes:
        students = User.objects.bulk_create([
            User(email=f"load-{tag}-{size}-{index}@example.test", role="student") for index in range(size)
        ])
        started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=min(args.workers, size)) as executor:
            outcomes = list(executor.map(lifecycle, students))
        times = {key: [sample for measurements, _ in outcomes for sample in measurements[key]] for key in ("start", "save", "submit")}
        report.append({
            "learners": size, "max_worker_threads": min(args.workers, size),
            "wall_seconds": round(time.perf_counter() - started, 2),
            "successful_operations": sum(len(values) for values in times.values()),
            "errors": [error for _, error in outcomes if error],
            "results": Result.objects.filter(test=test, student__in=students).count(),
            "latency_ms": {key: summarize(values) for key, values in times.items()},
        })
    job.refresh_from_db()
    print(json.dumps({
        "tiers": report, "converter_job_status": job.status,
        "converter_last_update_from_start_s": round(max(0, (job.updated_at - job.created_at).total_seconds()), 2),
        "workload_elapsed_s": round(time.perf_counter() - progress_started, 2),
        "process_peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    }, indent=2))


if __name__ == "__main__":
    main()

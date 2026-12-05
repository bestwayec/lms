"""Exercise the ordinary exam API against a disposable loopback PostgreSQL environment."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import http.client
import json
import resource
from threading import Lock
from time import perf_counter
from uuid import uuid4

import django

from tests.benchmark_rash_2_0_concurrency import summarize


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8854)
    parser.add_argument("--workers", type=int, default=24, choices=range(1, 33), metavar="1–32")
    parser.add_argument("--sizes", type=int, nargs="+", default=[10, 50, 100, 250, 500])
    args = parser.parse_args()
    if not all(1 <= n <= 500 for n in args.sizes):
        parser.error("Each synthetic cohort must contain 1–500 users.")
    django.setup()
    from django.conf import settings
    from django.db import connection

    from apps.accounts.models import User
    from apps.accounts.services.session_tokens import SessionRefreshToken
    from apps.courses.models import Course
    from apps.results.models import Result
    from apps.tests.models import Choice, Question, Test

    database = connection.settings_dict
    if (database["ENGINE"] != "django.db.backends.postgresql" or database["HOST"] != "127.0.0.1"
            or not database["NAME"].startswith("lms_pg_rash3_load") or settings.NOTIFICATION_OUTBOX_ENABLED):
        parser.error("Use the isolated 127.0.0.1 PostgreSQL workload database with delivery disabled.")

    tag = uuid4().hex[:10]
    teacher = User.objects.create_user(email=f"http-load-{tag}@example.test", role="teacher")
    course = Course.objects.create(title="Synthetic HTTP workload", slug=f"http-load-{tag}", teacher=teacher)
    exam = Test.objects.create(
        course=course, title="Synthetic HTTP chemistry assessment", subject="chemistry", created_by=teacher,
        status=Test.Status.PUBLISHED, audience_mode=Test.AudienceMode.PUBLIC_FREE, access_type=Test.AccessType.PUBLIC,
    )
    questions = []
    for number in range(1, 6):
        question = Question.objects.create(test=exam, text=f"Synthetic question {number}", position=number)
        answer = Choice.objects.create(question=question, text="Correct", is_correct=True, position=1)
        Choice.objects.create(question=question, text="Incorrect", position=2)
        questions.append((question.pk, answer.pk))

    stats_lock = Lock()
    active = 0
    peak = 0

    def lifecycle(token):
        timings = {"start": [], "save": [], "submit": []}
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        client = http.client.HTTPConnection("127.0.0.1", args.port, timeout=60)

        def post(step, path, payload, expected):
            nonlocal active, peak
            started = perf_counter()
            with stats_lock:
                active += 1
                peak = max(active, peak)
            try:
                client.request("POST", "/api/tests/" + path, body=json.dumps(payload), headers=headers)
                response = client.getresponse()
                body = response.read()
            finally:
                with stats_lock:
                    active -= 1
            if response.status not in expected:
                raise ValueError(f"{step}:{response.status}")
            timings[step].append((perf_counter() - started) * 1000)
            return json.loads(body)

        try:
            attempt = post("start", f"{exam.pk}/start/", {"mode": "practice"}, {201})
            attempt_id = attempt["id"]
            for question_id, choice_id in questions:
                post("save", f"attempts/{attempt_id}/save-answer/",
                     {"question_id": question_id, "choice_ids": [choice_id]}, {200})
            post("submit", f"attempts/{attempt_id}/submit/", {}, {200})
            return timings, None
        except (ValueError, KeyError) as error:
            return timings, str(error)
        except (OSError, http.client.HTTPException) as error:
            return timings, type(error).__name__
        finally:
            client.close()

    results = []
    for size in args.sizes:
        students = User.objects.bulk_create([
            User(email=f"http-load-{tag}-{size}-{index}@example.test", role="student") for index in range(size)
        ])
        tokens = [str(SessionRefreshToken.for_user(student).access_token) for student in students]
        peak = 0
        started = perf_counter()
        with ThreadPoolExecutor(max_workers=min(size, args.workers)) as pool:
            outcomes = list(pool.map(lifecycle, tokens))
        timings = {step: [duration for entries, _ in outcomes for duration in entries[step]]
                   for step in ("start", "save", "submit")}
        graded = Result.objects.filter(test=exam, student__in=students)
        results.append({
            "learners": size, "peak_inflight_http_requests": peak,
            "wall_seconds": round(perf_counter() - started, 2), "errors": dict(Counter(e for _, e in outcomes if e)),
            "successful_requests": sum(len(values) for values in timings.values()),
            "results": graded.count(), "perfect_results": graded.filter(percentage=100).count(),
            "latency_ms": {step: summarize(values) for step, values in timings.items()},
        })
    usage = resource.getrusage(resource.RUSAGE_SELF)
    print(json.dumps({"tiers": results, "client_peak_rss_kib": usage.ru_maxrss,
                      "client_cpu_seconds": round(usage.ru_utime + usage.ru_stime, 2)}, indent=2))


if __name__ == "__main__":
    main()

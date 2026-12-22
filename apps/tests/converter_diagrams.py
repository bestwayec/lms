"""Locate bounded, directly placed PDF images for teacher review."""

import io
import math
from itertools import islice

from pypdf import PdfReader, Transformation
from pypdf.errors import PyPdfError

MAX_IMAGES = 24
MAX_PIXELS = 4_000_000


def _box(page, matrix):
    left, bottom = map(float, page.cropbox.lower_left)
    width, height = float(page.cropbox.width), float(page.cropbox.height)
    if width <= 0 or height <= 0:
        return None
    points = [matrix.apply_on(point) for point in ((0, 0), (1, 0), (0, 1), (1, 1))]
    xs, ys = zip(*points)
    bounds = ((min(xs) - left) / width, (max(ys) - bottom) / height,
              (max(xs) - left) / width, (min(ys) - bottom) / height)
    x1, y1, x2, y2 = bounds
    if not all(math.isfinite(value) and 0 <= value <= 1 for value in bounds):
        return None
    if min(x2 - x1, y1 - y2) < .05 or (x2 - x1) * (y1 - y2) > .55:
        return None
    return [round(value, 4) for value in (x1, 1 - y1, x2, 1 - y2)]


def _page_images(page):
    if page.rotation:
        return
    resources = page.get("/Resources")
    xobjects = resources.get_object().get("/XObject") if resources else None
    contents = page.get_contents() if xobjects else None
    if contents is None:
        return
    xobjects = xobjects.get_object()
    matrix, stack = Transformation(), []
    for operands, operator in contents.operations:
        if operator == b"q":
            stack.append(matrix)
        elif operator == b"Q":
            matrix = stack.pop() if stack else Transformation()
        elif operator == b"cm" and len(operands) == 6:
            matrix = Transformation(tuple(map(float, operands))).transform(matrix)
        elif operator == b"Do" and operands and operands[0] in xobjects:
            obj = xobjects[operands[0]]
            if obj.get("/Subtype") != "/Image":
                continue
            width, height = obj.get("/Width", 0), obj.get("/Height", 0)
            if not (width >= 32 and height >= 32 and width * height <= MAX_PIXELS):
                continue
            if bounds := _box(page, matrix):
                yield str(operands[0]), bounds


def diagram_candidates(data, blocks):
    questions_by_page = {}
    for block in blocks:
        for question in block["questions"]:
            if page := question.get("source_page"):
                questions_by_page.setdefault(page, []).append(question["number"])
    if not questions_by_page:
        return []
    candidates = []
    try:
        reader = PdfReader(io.BytesIO(data))
        for page, numbers in sorted(questions_by_page.items()):
            images = list(islice(_page_images(reader.pages[page - 1]), MAX_IMAGES + 1))
            for name, bounds in images:
                candidates.append({
                    "id": len(candidates) + 1, "page": page, "bounds": bounds,
                    "suggested_number": numbers[0] if len(numbers) == len(images) == 1 else None,
                    "name": name,
                })
                if len(candidates) >= MAX_IMAGES:
                    return candidates
    except (PyPdfError, ValueError, TypeError, IndexError, KeyError, AttributeError, OverflowError, RecursionError):
        return []
    return candidates


def image_preview(data, candidate):
    reader = PdfReader(io.BytesIO(data))
    image = reader.pages[candidate["page"] - 1].images[candidate["name"]].image
    if image is None or image.width * image.height > MAX_PIXELS:
        raise ValueError("Invalid PDF diagram")
    image.thumbnail((1500, 1500))
    output = io.BytesIO()
    image.convert("RGB").save(output, format="JPEG", quality=88)
    return output.getvalue()

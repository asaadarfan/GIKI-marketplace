"""White-box unit tests, designed from the source code rather than from the requirements.

Technique: basis-path testing (McCabe). For each function under test we measured the
cyclomatic complexity V(G) with `radon cc -s` and wrote at least V(G) test cases, chosen
so that every decision in the function is taken both ways (branch coverage) and every
loop runs zero times and more than once. Each test names the path it drives, e.g.
"P3: raw is not a string".

Functions under test and their complexity:
    backend/utils.py   Validator.string        V(G)=12   12 cases
                       Validator.integer       V(G)=13   13 cases
                       Validator.choice        V(G)=8     8 cases
                       Validator.check         V(G)=3     3 cases
                       parse_client_datetime   V(G)=6     7 cases
                       initials                V(G)=7     7 cases
                       check_not_prohibited    V(G)=4     5 cases
                       like_pattern            V(G)=1     2 cases
                       json_body               V(G)=3     3 cases
                       now_iso/parse_iso/iso_in V(G)=1    1 case
    backend/images.py  _process                V(G)=7     9 cases
                       save_images             V(G)=4     3 cases + 1 shared with _process
                       delete_image_files      V(G)=6     6 cases

Unlike the API tests in the other files, these call the functions directly and look
inside the results (pixel values, files on disk, the errors dictionary).
"""
import os
from datetime import datetime, timezone
from io import BytesIO

import pytest
from PIL import Image
from werkzeug.datastructures import FileStorage

from backend import images
from backend.utils import (ApiError, Validator, check_not_prohibited, initials, iso_in, json_body,
                           like_pattern, now_iso, parse_client_datetime, parse_iso)


# --------------------------------------------------------------- Validator.string  V(G)=12

@pytest.mark.parametrize("data, kwargs, expected, error", [
    # P1: raw is None, required            -> "is required"
    ({}, {}, None, "Title is required."),
    # P2: raw is None, optional            -> "" stored
    ({}, {"required": False}, "", None),
    # P3: raw is not a string              -> "must be text"
    ({"f": 123}, {}, None, "Title must be text."),
    # P4: single-line: runs of whitespace collapse to one space
    ({"f": "  a \t  b  "}, {}, "a b", None),
    # P5: multiline: newlines are kept
    ({"f": "a\n\nb"}, {"multiline": True}, "a\n\nb", None),
    # P6: single-line: control characters are dropped
    ({"f": "a\x00b"}, {}, "ab", None),
    # P7: multiline: tab kept, bell character dropped
    ({"f": "a\tb\x07"}, {"multiline": True}, "a\tb", None),
    # P8: only control characters -> empty after cleaning -> "is required"
    ({"f": "\x01\x02"}, {}, None, "Title is required."),
    # P9: shorter than min_len
    ({"f": "ab"}, {"min_len": 3}, None, "Title must be at least 3 characters."),
    # P10: exactly min_len (boundary, accepted)
    ({"f": "abc"}, {"min_len": 3}, "abc", None),
    # P11: longer than max_len
    ({"f": "abcdef"}, {"max_len": 5}, None, "Title must be at most 5 characters."),
    # P12: exactly max_len (boundary, accepted)
    ({"f": "abcde"}, {"max_len": 5}, "abcde", None),
])
def test_validator_string_paths(data, kwargs, expected, error):
    v = Validator(data)
    assert v.string("f", "Title", **kwargs) == expected
    assert v.errors.get("f") == error
    assert ("f" in v.clean) == (error is None)


# --------------------------------------------------------------- Validator.integer  V(G)=13

@pytest.mark.parametrize("raw, kwargs, expected, error", [
    (None, {}, None, "Price is required."),                       # P1: missing, required
    ("   ", {"required": False}, None, None),                     # P2: blank string, optional
    (True, {}, None, "Price must be a whole number."),            # P3: bool is refused (bool is an int)
    (2.5, {}, None, "Price must be a whole number."),             # P4: float with a fraction
    (3.0, {}, 3, None),                                           # P5: whole float accepted
    ("abc", {}, None, "Price must be a whole number."),           # P6: text that is not a number
    ([1], {}, None, "Price must be a whole number."),             # P7: wrong type (list)
    (" 42 ", {}, 42, None),                                       # P8: numeric text, trimmed
    (0, {"min_value": 1}, None, "Price must be at least 1."),     # P9: below minimum
    (1, {"min_value": 1}, 1, None),                               # P10: at minimum (boundary)
    (10001, {"max_value": 10000}, None, "Price must be at most 10,000."),  # P11: above maximum
    (10000, {"max_value": 10000}, 10000, None),                   # P12: at maximum (boundary)
    (-7, {}, -7, None),                                           # P13: no bounds given
])
def test_validator_integer_paths(raw, kwargs, expected, error):
    v = Validator({} if raw is None else {"n": raw})
    assert v.integer("n", "Price", **kwargs) == expected
    assert v.errors.get("n") == error


# --------------------------------------------------------------- Validator.choice  V(G)=8

@pytest.mark.parametrize("raw, options, kwargs, expected, error", [
    (None, ["a"], {}, None, "Please select a size."),             # P1: missing, required
    ("", ["a"], {"required": False}, "", None),                   # P2: empty, optional
    ("b", ["a", "b"], {}, "b", None),                             # P3: exact match after loop runs twice
    ("3", [1, 2, 3], {}, 3, None),                                # P4: "3" matches int option
    (" 2 ", [1, 2, 3], {}, 2, None),                              # P5: padded text matches int option
    (2, [1, 2, 3], {}, 2, None),                                  # P6: int matches int directly
    ("z", ["a", "b"], {}, None, "Invalid size."),                 # P7: loop ends with no match
    ("x", [1, 2], {}, None, "Invalid size."),                     # P8: int options, non-numeric text
])
def test_validator_choice_paths(raw, options, kwargs, expected, error):
    v = Validator({} if raw is None else {"c": raw})
    assert v.choice("c", "Size", options, **kwargs) == expected
    assert v.errors.get("c") == error


# --------------------------------------------------------------- Validator.check  V(G)=3

def test_check_no_errors_returns_clean_data():                    # P1
    v = Validator({"a": "hello"})
    v.string("a", "A")
    assert v.check() == {"a": "hello"}


def test_check_one_error_uses_that_message():                     # P2
    v = Validator({})
    v.string("a", "A")
    with pytest.raises(ApiError) as e:
        v.check()
    assert (e.value.status, e.value.message, e.value.fields) == (400, "A is required.", {"a": "A is required."})


def test_check_several_errors_use_the_general_message():          # P3
    v = Validator({})
    v.string("a", "A")
    v.string("b", "B")
    with pytest.raises(ApiError) as e:
        v.check()
    assert e.value.message == "Please fix the highlighted fields."
    assert set(e.value.fields) == {"a", "b"}


def test_error_keeps_the_first_message_per_field():
    v = Validator({})
    v.error("a", "first")
    v.error("a", "second")
    assert v.errors == {"a": "first"}


# --------------------------------------------------------------- parse_client_datetime  V(G)=6

UTC_10 = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("value, expected", [
    (123, None),                                    # P1: not a string
    ("   ", None),                                  # P2: blank string
    ("2026-12-18T10:00:00Z", UTC_10),               # P3: trailing Z is rewritten
    ("2026-12-18T15:00:00+05:00", UTC_10),          # P4: offset converted to UTC
    ("not a date", None),                           # P5: ValueError is caught
    ("2026-12-18T10:00:00", None),                  # P6: no time zone -> refused
    ("2026-12-18T10:00:00.987Z", UTC_10),           # P7: microseconds dropped
])
def test_parse_client_datetime_paths(value, expected):
    assert parse_client_datetime(value) == expected


# --------------------------------------------------------------- time helpers  V(G)=1 each

def test_time_helpers_round_trip():
    stamp = now_iso()
    assert stamp.endswith("Z") and parse_iso(stamp).tzinfo is not None
    assert (parse_iso(iso_in(days=30)) - parse_iso(stamp)).days in (29, 30)


# --------------------------------------------------------------- json_body  V(G)=3

@pytest.mark.parametrize("body, expected", [
    (b"", {}),                         # P1: no JSON -> empty dict
    (b'{"a": 1}', {"a": 1}),           # P2: JSON object passes through
])
def test_json_body_paths(app, body, expected):
    with app.test_request_context(data=body, content_type="application/json"):
        assert json_body() == expected


def test_json_body_rejects_a_list(app):    # P3: valid JSON but not an object
    with app.test_request_context(data=b"[1, 2]", content_type="application/json"), pytest.raises(ApiError) as e:
        json_body()
    assert e.value.message == "Request body must be a JSON object."


# --------------------------------------------------------------- initials  V(G)=7

@pytest.mark.parametrize("name, expected", [
    ("Asaad Arfan", "AA"),       # two words
    ("", "?"),                   # empty -> fallback
    (None, "?"),                 # None -> `name or ""` branch
    ("  asaad  ", "A"),          # surrounding spaces, lower case
    ("123 Bob", "B"),            # word starting with a digit is skipped
    ("a b c", "AB"),             # more than two words -> first two letters
    ("!!! ???", "?"),            # no letters at all -> fallback
])
def test_initials_paths(name, expected):
    assert initials(name) == expected


# --------------------------------------------------------------- check_not_prohibited  V(G)=4

@pytest.mark.parametrize("title, flagged", [
    (None, False),                        # P1: no title -> early return
    ("Desk lamp", False),                 # P2: loop runs over every term, none match
    ("Selling vodka bottle", True),       # P3: match -> error and early return
    ("VODKA", True),                      # P4: case-insensitive
    ("Weedwacker for the lawn", False),   # P5: word boundary: "weed" inside a word is fine
])
def test_check_not_prohibited_paths(title, flagged):
    v = Validator({})
    if title is not None:
        v.clean["title"] = title
    check_not_prohibited(v, "title")
    assert ("title" in v.errors) == flagged


# --------------------------------------------------------------- like_pattern  V(G)=1

def test_like_pattern_escapes_wildcards():
    assert like_pattern("50%_off\\") == "%50\\%\\_off\\\\%"


def test_like_pattern_plain_text():
    assert like_pattern("lamp") == "%lamp%"


# --------------------------------------------------------------- images._process  V(G)=7

def image_file(data, name="photo.png"):
    return FileStorage(stream=BytesIO(data), filename=name)


def encode(img, fmt):
    buf = BytesIO()
    img.save(buf, fmt)
    return buf.getvalue()


def process(app, data):
    with app.app_context():
        return images._process(image_file(data))


def fields_of(excinfo):
    return excinfo.value.fields["images"]


def test_process_too_large(app):                                   # P1: size check fails
    app.config["MAX_IMAGE_BYTES"] = 100
    with pytest.raises(ApiError) as e:
        process(app, b"x" * 101)
    assert fields_of(e) == "Photo too large."


def test_process_empty_file(app):                                  # P2: no bytes
    with pytest.raises(ApiError) as e:
        process(app, b"")
    assert fields_of(e) == "Empty photo."


def test_process_real_gif_is_refused(app):                         # P3: decodes, but format not allowed
    with pytest.raises(ApiError) as e:
        process(app, encode(Image.new("RGB", (8, 8)), "GIF"))
    assert fields_of(e) == "Only JPEG or PNG photos are accepted."


def test_process_garbage_bytes(app):                               # P4: UnidentifiedImageError caught
    with pytest.raises(ApiError) as e:
        process(app, b"MZ\x90\x00 this is an exe renamed to .png")
    assert fields_of(e) == "Invalid image."


def test_process_truncated_png(app):                               # P5: verify() fails (OSError/SyntaxError)
    data = encode(Image.new("RGB", (32, 32), (1, 2, 3)), "PNG")
    with pytest.raises(ApiError) as e:
        process(app, data[: len(data) // 2])
    assert fields_of(e) == "Invalid image."


def test_process_transparent_png_gets_white_background(app):       # P6: RGBA branch
    img = Image.new("RGBA", (10, 10), (255, 0, 0, 0))   # fully transparent red
    out = process(app, encode(img, "PNG"))
    assert out.mode == "RGB" and out.getpixel((5, 5)) == (255, 255, 255)


def test_process_palette_png_is_converted(app):                    # P7: "P" mode goes through RGBA branch
    out = process(app, encode(Image.new("P", (10, 10)), "PNG"))
    assert out.mode == "RGB"


def test_process_jpeg_keeps_colour(app):                           # P8: RGB branch (else)
    out = process(app, encode(Image.new("RGB", (10, 10), (0, 0, 255)), "JPEG"))
    assert out.mode == "RGB"
    r, g, b = out.getpixel((5, 5))
    assert b > 200 and r < 40 and g < 40


def test_process_large_photo_is_shrunk(app):                       # P9: thumbnail bounds the size
    out = process(app, encode(Image.new("RGB", (3000, 1500)), "JPEG"))
    assert max(out.size) == app.config["IMAGE_MAX_SIDE"] and out.size[0] == 2 * out.size[1]


# --------------------------------------------------------------- images.save_images  V(G)=4

def uploads(app):
    d = app.config["UPLOAD_DIR"]
    return sorted(os.listdir(d)) if os.path.isdir(d) else []


def test_save_images_writes_one_file_per_photo(app):               # loop runs twice, no exception
    data = encode(Image.new("RGB", (8, 8)), "PNG")
    with app.app_context():
        urls = images.save_images([image_file(data), image_file(data)])
    assert len(urls) == 2 and all(u.startswith("/uploads/") and u.endswith(".jpg") for u in urls)
    assert uploads(app) == sorted(u.rsplit("/", 1)[1] for u in urls)


def test_save_images_nothing_written_when_one_photo_is_bad(app):   # list comprehension raises first
    good = encode(Image.new("RGB", (8, 8)), "PNG")
    with app.app_context(), pytest.raises(ApiError):
        images.save_images([image_file(good), image_file(b"not an image")])
    assert uploads(app) == []


def test_save_images_rolls_back_when_disk_write_fails(app, monkeypatch):   # except branch
    data = encode(Image.new("RGB", (8, 8)), "PNG")
    real_save = Image.Image.save
    calls = []

    def failing_save(self, fp, *args, **kwargs):   # the 2nd write to disk fails
        calls.append(fp)
        if len(calls) == 2:
            raise OSError("disk full")
        return real_save(self, fp, *args, **kwargs)

    monkeypatch.setattr(Image.Image, "save", failing_save)
    with app.app_context(), pytest.raises(OSError):
        images.save_images([image_file(data), image_file(data)])
    assert len(calls) == 2 and uploads(app) == []   # the first file was written, then deleted


# --------------------------------------------------------------- images.delete_image_files  V(G)=6

def make_upload(app, name):
    os.makedirs(app.config["UPLOAD_DIR"], exist_ok=True)
    path = os.path.join(app.config["UPLOAD_DIR"], name)
    with open(path, "wb") as f:
        f.write(b"x")
    return path


def test_delete_skips_empty_and_stock_urls(app):                   # `not url` and prefix branches
    path = make_upload(app, "keep.jpg")
    with app.app_context():
        images.delete_image_files([None, "", "/static/img/keep.jpg"])
    assert os.path.exists(path)


def test_delete_removes_an_upload(app):                            # happy path
    path = make_upload(app, "a.jpg")
    with app.app_context():
        images.delete_image_files(["/uploads/a.jpg"])
    assert not os.path.exists(path)


def test_delete_missing_file_is_ignored(app):                      # isfile() is False
    with app.app_context():
        images.delete_image_files(["/uploads/never-existed.jpg"])


def test_delete_cannot_escape_the_upload_folder(app, tmp_path):    # basename() strips "../"
    outside = tmp_path / "outside.jpg"
    outside.write_bytes(b"x")
    with app.app_context():
        images.delete_image_files(["/uploads/../outside.jpg"])
    assert outside.exists()


def test_delete_error_is_logged_not_raised(app, monkeypatch, caplog):   # except OSError branch
    make_upload(app, "locked.jpg")

    def refuse(path):
        raise PermissionError("in use")

    monkeypatch.setattr(images.os, "remove", refuse)
    with app.app_context():
        images.delete_image_files(["/uploads/locked.jpg"])
    assert "Could not delete upload" in caplog.text


def test_delete_handles_several_urls(app):                          # loop runs more than once
    paths = [make_upload(app, f"{i}.jpg") for i in range(3)]
    with app.app_context():
        images.delete_image_files([f"/uploads/{i}.jpg" for i in range(3)])
    assert not any(os.path.exists(p) for p in paths)

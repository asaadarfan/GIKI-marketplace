# White-box testing report: GIKI Marketplace backend

**Date:** 18 December 2026. **Code under test:** the Flask backend (`backend/`, 2,351 statements, 680 branches).
**Tools:** pytest 8, coverage.py 7.18 through pytest-cov 7.1 (line and branch coverage), radon 6 (cyclomatic complexity).

## 1. Summary

| Measure | Result |
|---|---|
| Automated tests | **191 passed, 0 failed** |
| Statement coverage | **95.2%** (2,238 of 2,351 statements run) |
| Branch coverage | **87.9%** (598 of 680 branch outcomes taken) |
| Combined coverage (coverage.py "Total") | **93.6%** |
| Modules with 100% statement and branch coverage | `utils.py`, `images.py`, `audit.py`, `moderation.py`, `queries.py` |
| Coverage gate in the CI pipeline | Fails the build below **90%** |

![Coverage summary](coverage-summary.png)

*Figure 1: coverage.py report for the whole test suite (`htmlcov/index.html`).*

## 2. Approach

White-box tests are designed from the source code, not only from the requirements. We used four techniques:

1. **Basis-path testing (McCabe).** For each selected function we measured its cyclomatic complexity V(G) with radon. We then wrote at least V(G) test cases so that every decision is taken both ways. The cases are in [`tests/test_whitebox.py`](../../tests/test_whitebox.py), and each one is labelled with the path it drives (P1, P2, …).
2. **Statement and branch coverage measurement** of the whole suite with coverage.py in branch mode. It shows which lines and which decision outcomes no test runs.
3. **Fault injection.** A test replaces an internal function so that it fails at a chosen moment, then checks that the code recovers correctly.
4. **Internal-state checks.** Tests read the database tables and files on disk directly to confirm what the code stored, rather than trusting the API's reply.

## 3. Basis-path testing

| Function | File | V(G) | Test cases | Branch coverage |
|---|---|---|---|---|
| `Validator.integer` | `backend/utils.py` | 13 | 13 | 100% |
| `Validator.string` | `backend/utils.py` | 12 | 12 | 100% |
| `Validator.choice` | `backend/utils.py` | 8 | 8 | 100% |
| `initials` | `backend/utils.py` | 7 | 7 | 100% |
| `parse_client_datetime` | `backend/utils.py` | 6 | 7 | 100% |
| `check_not_prohibited` | `backend/utils.py` | 4 | 5 | 100% |
| `Validator.check` | `backend/utils.py` | 3 | 3 | 100% |
| `json_body` | `backend/utils.py` | 3 | 3 | 100% |
| `like_pattern` | `backend/utils.py` | 1 | 2 | 100% |
| `_process` (photo validation, FR-10) | `backend/images.py` | 7 | 9 | 100% |
| `delete_image_files` | `backend/images.py` | 6 | 6 | 100% |
| `save_images` | `backend/images.py` | 4 | 4 | 100% |

On their own, these 80 white-box cases give `utils.py` and `images.py` **100% statement and branch coverage** (203 statements, 70 branches).

### Worked example: `Validator.integer`, V(G) = 13

The function checks a number typed into a form (for example a listing's price). Its decisions are: missing or blank; required; boolean; float; float with a fraction; conversion error; below the minimum; above the maximum. The 13 basis paths and their test inputs:

| Path | Input | Expected result |
|---|---|---|
| P1 | missing, required | "Price is required." |
| P2 | `"   "`, optional | no value, no error |
| P3 | `True` | "must be a whole number" (a bool is technically an int, so this branch matters) |
| P4 | `2.5` | "must be a whole number" |
| P5 | `3.0` | `3` |
| P6 | `"abc"` | "must be a whole number" |
| P7 | `[1]` | "must be a whole number" |
| P8 | `" 42 "` | `42` |
| P9 | `0`, minimum 1 | "must be at least 1" |
| P10 | `1`, minimum 1 | `1` (boundary) |
| P11 | `10001`, maximum 10,000 | "must be at most 10,000" |
| P12 | `10000`, maximum 10,000 | `10000` (boundary) |
| P13 | `-7`, no limits | `-7` |

![Validator source with coverage markers](utils-validator-integer-covered.png)

*Figure 2: `utils.py` in the coverage report. The green bar on the left marks lines that ran. The header shows 139 statements, 0 missing and 0 partial branches.*

![Photo validation source with coverage markers](images-process-covered.png)

*Figure 3: `images.py` `_process`, the photo check behind FR-10, fully covered. The tests feed it an oversized file, an empty file, a real GIF, a renamed executable, a truncated PNG, a transparent PNG, a palette PNG, a JPEG and a 3000×1500 photo.*

## 4. Other white-box tests in the suite

| Technique | What it checks | Where |
|---|---|---|
| Fault injection | Image saving fails on the 2nd photo, and the 1st photo already written is deleted again | `test_whitebox.py::test_save_images_rolls_back_when_disk_write_fails` |
| Fault injection | A database upgrade fails half way, and the database is left exactly as it was | `test_mail_and_migration.py` (replaces `db._rebuild`) |
| Fault injection | Deleting a file raises a permission error, which is logged rather than crashing | `test_whitebox.py::test_delete_error_is_logged_not_raised` |
| Internal state | The audit log never contains a password or code, and refuses UPDATE and DELETE | `test_srs_accounts.py` |
| Internal state | Each database upgrade step (version 0→3 and 2→3) gives the right schema version, foreign keys and data | `test_mail_and_migration.py`, `test_srs_functional.py` |
| Direct calls to internal functions | Email sending, retry timing, expiry reminders, clean-up of old records | `mailer.deliver`, `jobs.send_expiry_reminders`, `jobs.housekeeping` in `test_mail_and_migration.py` and `test_srs_accounts.py` |
| Security path | A file path containing `../` cannot delete a file outside the upload folder | `test_whitebox.py::test_delete_cannot_escape_the_upload_folder` |

## 5. Code not covered, and why

The full list of missed lines is in the HTML report. The main gaps:

- **`jobs.py` lines 52-67 and 71 (61.7%)** are the endless loop that runs the scheduled jobs in a background thread every few minutes. Tests call each job function directly instead (section 4), because starting the thread would make the tests slow and timing-dependent.
- **Defensive branches in the route files** (about 90-99% each) handle rare failures, such as a record deleted between two requests or an email server refusing a connection. Most of these need two clients acting at the same moment to reach.
- **`config.py` line 15 and `__init__.py`** contain settings read from environment variables on the production server only.

## 6. Continuous checking

Every push to `main` and every pull request runs the suite in GitHub Actions with coverage:

```
python -m pytest -q --cov --cov-report=term --cov-fail-under=90
```

The build fails, and nothing is deployed, if total coverage drops below 90%. Each run's log on GitHub contains the coverage table.

## 7. How to reproduce

From the project folder (Windows):

```
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest --cov --cov-report=term --cov-report=html
start htmlcov\index.html
```

Only the white-box file, with coverage of the two modules it targets:

```
.venv\Scripts\python -m pytest tests\test_whitebox.py --cov=backend.utils --cov=backend.images --cov-report=term-missing
```

Cyclomatic complexity (radon is not a project dependency):

```
.venv\Scripts\python -m pip install radon
.venv\Scripts\python -m radon cc -s backend\utils.py backend\images.py
```

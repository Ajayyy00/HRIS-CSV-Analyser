# Diversio HRIS CSV Analyzer

## What it does

A small Django application that accepts an HRIS CSV upload and analyzes it in memory. It reports source-row validation errors, accepted employees, roots, direct-report counts, and employees who are members of reporting cycles. No data is persisted.

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Run the application

```powershell
python manage.py runserver
```

Open `http://127.0.0.1:8000/` in a browser.

## Run tests

```powershell
python manage.py test
```

## Architecture

- `importer/views.py` receives the upload, calls the analysis service, and renders one Django template.
- `importer/services.py` contains CSV parsing, validation, hierarchy analysis, direct-report counting, and cycle detection without Django request/response dependencies.
- `importer/templates/importer/upload.html` is the single plain-HTML user interface.

## Important assumptions

- The CSV must be UTF-8 encoded (with or without a BOM).
- Headers must contain exactly the required HRIS fields, in any order.
- Employee IDs are case-sensitive; email fields are normalized to lowercase.
- Analysis is performed only for the uploaded file during the request.

## Known limitations

- There is no database persistence, authentication, or historical import tracking.
- The interface is intended for a simple assessment workflow, not production operations.
- Very large files are analyzed in memory.

## Approximate implementation time

`[Add your implementation time here, excluding the recording.]`

## AI tools used

- Tools used: `[Add the AI tools you personally used.]`
- Prompts or usage summary: `[Add the prompts or a concise description of how you used them.]`

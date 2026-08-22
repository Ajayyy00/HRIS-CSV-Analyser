from django.shortcuts import render

from .services import UploadError, analyze_csv


def upload_and_analyze(request):
    """Receive one CSV upload and render its analysis."""
    context = {"result": None, "error": None}

    if request.method == "POST":
        uploaded_file = request.FILES.get("csv_file")
        if uploaded_file is None:
            context["error"] = "Please choose a CSV file."
        elif uploaded_file.size == 0:
            context["error"] = "The uploaded file is empty."
        else:
            try:
                file_contents = uploaded_file.read()
            except OSError:
                context["error"] = "The uploaded file could not be read."
            else:
                try:
                    context["result"] = analyze_csv(file_contents)
                except UploadError as error:
                    context["error"] = str(error)

    return render(request, "importer/upload.html", context)

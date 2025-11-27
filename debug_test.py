import traceback
try:
    from extractor import process_pdf_file
    print("Import successful")
except Exception:
    with open("error.log", "w") as f:
        traceback.print_exc(file=f)
    print("Import failed, check error.log")

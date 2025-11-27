from extractor import process_pdf_file
from pathlib import Path
import time

def test_processing():
    pdf_path = Path("fehler1.pdf")
    if not pdf_path.exists():
        print("PDF not found")
        return

    start_time = time.time()
    print("Starting processing...")
    try:
        run_dir = process_pdf_file(str(pdf_path))
        end_time = time.time()
        print(f"Processing completed in {end_time - start_time:.2f} seconds")
        if run_dir:
            print(f"Output directory: {run_dir}")
        else:
            print("Processing failed (returned None)")
    except Exception as e:
        print(f"Processing failed with exception: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    test_processing()

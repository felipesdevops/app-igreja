import importlib.metadata
import sys
from pathlib import Path


def patch_streamlit_metadata():
    original_version = importlib.metadata.version

    def safe_version(distribution_name):
        if distribution_name != "streamlit":
            return original_version(distribution_name)
        try:
            return original_version(distribution_name)
        except importlib.metadata.PackageNotFoundError:
            return "0.0"

    importlib.metadata.version = safe_version


def main():
    patch_streamlit_metadata()
    from streamlit.web.cli import main as streamlit_main

    base_dir = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    app_path = base_dir / "app.py"
    sys.argv = [
        "streamlit",
        "run",
        str(app_path),
        "--global.developmentMode=false",
        "--browser.gatherUsageStats=false",
        "--server.headless=true",
    ]
    raise SystemExit(streamlit_main())


if __name__ == "__main__":
    main()

"""Build dist/sketch-approval-centre.zip for publishing.

Packs only the files listed here, so team.json, logo.png and data/ can never be included.
"""
import pathlib
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent
NAME = "sketch-approval-centre"
FILES = [".gitignore", "LICENSE", "README.md", "START-MAC.command", "START-WINDOWS.cmd", "agent.py",
         "index.html", "launch.py", "make_release.py", "network.py", "office.js", "pdf.py", "sheet.py", "studio.py", "style.css", "team.example.json",
         "team.py", "vision.py", "tests/test_office.py"]

if __name__ == "__main__":
    dest = ROOT / "dist" / (NAME + ".zip")
    dest.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as bundle:
        for name in FILES:
            bundle.write(ROOT / name, f"{NAME}/{name}")
    print(dest)

"""Puts the web version together: the page as index.html, with the files from `web` beside it.

Usage: python make_site.py [folder]     (the folder is `site` unless you name another)
"""
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def make(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(HERE / "sales-tracker.html", folder / "index.html")
    for file in (HERE / "web").iterdir():
        shutil.copyfile(file, folder / file.name)
    return folder


if __name__ == "__main__":
    print("Ready to upload:", make(sys.argv[1] if len(sys.argv) > 1 else HERE / "site"))

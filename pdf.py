"""Turn PDF pages into PNG pictures on this computer, so a vision model can look at them.

macOS uses Apple's built-in PDFKit. Elsewhere it uses pdftoppm (Poppler) if installed.
"""
import pathlib
import shutil
import subprocess
import sys
import tempfile

MAX_PAGES = 4
SIZE = 1400
PDFKIT = """
ObjC.import('PDFKit'); ObjC.import('AppKit');
function run(argv) {
  const doc = $.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(argv[0]));
  if (doc.isNil()) return 'unreadable';
  if (doc.isLocked) return 'locked';
  const count = Number(doc.pageCount), size = Number(argv[3]);
  for (let i = 0; i < Math.min(count, Number(argv[2])); i++) {
    const picture = doc.pageAtIndex(i).thumbnailOfSizeForBox($.NSMakeSize(size, size), 0);
    const bitmap = $.NSBitmapImageRep.imageRepWithData(picture.TIFFRepresentation);
    const png = bitmap.representationUsingTypeProperties(4, $.NSDictionary.dictionary);
    if (!png.writeToFileAtomically(argv[1] + '/page-' + (i + 1) + '.png', true)) return 'unreadable';
  }
  return String(count);
}
"""


def command(args):
    try:
        return subprocess.run(args, capture_output=True, encoding="utf-8", errors="replace", timeout=90)
    except subprocess.TimeoutExpired:
        raise ValueError("The PDF took too long to open. Upload the sketch as PNG or JPEG instead.")


def pages(data):
    """Return ([png bytes for up to MAX_PAGES pages], True when the PDF has more pages)."""
    with tempfile.TemporaryDirectory() as folder:
        source = pathlib.Path(folder, "sketch.pdf")
        source.write_bytes(data)
        if sys.platform == "darwin":
            result = command(["/usr/bin/osascript", "-l", "JavaScript", "-e", PDFKIT, str(source), folder, str(MAX_PAGES), str(SIZE)])
            answer = result.stdout.strip()
            if answer == "locked":
                raise ValueError("This PDF has a password. Upload an unlocked copy.")
            more = answer.isdigit() and int(answer) > MAX_PAGES
        elif shutil.which("pdftoppm"):
            # One page beyond the limit shows whether anything was left out.
            command(["pdftoppm", "-png", "-scale-to", str(SIZE), "-l", str(MAX_PAGES + 1), str(source), str(pathlib.Path(folder, "page"))])
            more = len(list(pathlib.Path(folder).glob("page-*.png"))) > MAX_PAGES
        else:
            raise ValueError("To review PDFs on this computer install Poppler (pdftoppm), or upload the sketch as PNG or JPEG.")
        images = [p.read_bytes() for p in sorted(pathlib.Path(folder).glob("page-*.png"))[:MAX_PAGES]]
    if not images:
        raise ValueError("The PDF could not be opened. Upload the sketch as PNG or JPEG instead.")
    return images, more

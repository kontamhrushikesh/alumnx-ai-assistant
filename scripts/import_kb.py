"""Import a verified Alumnx knowledge document. Run from the project root."""

import argparse
from pathlib import Path
import ssl
import sys
from tempfile import NamedTemporaryFile
from urllib.request import Request, urlopen

from dotenv import load_dotenv
import truststore

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.knowledge import KB_DOCUMENT, MAX_BYTES, kb_path, parse_document


def read_source(path=None):
    if path is not None:
        with Path(path).open("rb") as source:
            raw = source.read(MAX_BYTES + 1)
    else:
        request = Request(KB_DOCUMENT + "/export?format=txt", headers={"Accept": "text/plain"})
        with urlopen(request, timeout=20, context=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)) as response:
            if response.headers.get_content_type() != "text/plain":
                raise ValueError("The public Google Docs export did not return plain text.")
            raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("The document exceeds the 2 MB limit.")
    return raw.decode("utf-8-sig").strip()


def import_document(path=None):
    text = read_source(path)
    passages = parse_document(text)
    if not passages:
        raise ValueError("No usable passages found. Use a UTF-8 plain text export.")
    dest = kb_path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    # A failed refresh should leave the current knowledge base usable.
    with NamedTemporaryFile(dir=dest.parent, delete=False) as output:
        temp = Path(output.name)
        output.write(text.encode("utf-8"))
    try:
        temp.replace(dest)
    finally:
        temp.unlink(missing_ok=True)
    return len(passages)


if __name__ == "__main__":
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    parser = argparse.ArgumentParser(description="Refresh the Alumnx knowledge base from Google Docs or a trusted copy.")
    parser.add_argument("source", type=Path, nargs="?", help="Optional UTF-8 .txt export of the official document")
    args = parser.parse_args()
    try:
        count = import_document(args.source)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Import failed. {error}\nTry supplying a local plain text export from Google Docs.\n")
    print(f"Imported {count} passages into {kb_path()}")

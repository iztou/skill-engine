"""Explicit, pinned model download. No network access from the runtime."""
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from skill_engine.semantic import FILES, REVISION, verify


def main():
    base = "https://huggingface.co/Xenova/paraphrase-multilingual-MiniLM-L12-v2"
    dest = Path(__file__).resolve().parent / ".models/mini"
    dest.mkdir(parents=True, exist_ok=True)
    for name, checksum in FILES.items():
        target = dest / name
        if target.is_file():
            verify(target, checksum)
            continue
        rel = "onnx/" + name if name.endswith(".onnx") else name
        with TemporaryDirectory(dir=dest) as temp:
            path = Path(temp) / name
            with urlopen(f"{base}/resolve/{REVISION}/{rel}", timeout=120) as response:
                with path.open("wb") as out:
                    shutil.copyfileobj(response, out)
            verify(path, checksum)
            path.replace(target)
    print("Verified local model:", dest)


if __name__ == "__main__":
    main()

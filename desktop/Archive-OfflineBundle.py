"""Create a ZIP64 offline bundle and hash files as they are written."""

import hashlib
import json
from pathlib import Path
import sys
from zipfile import ZIP_STORED, ZipFile, ZipInfo


def archive_bundle(bundle: Path, archive: Path) -> None:
    manifest_file = bundle / "SHA256.json"
    paths = sorted(path for path in bundle.rglob("*") if path.is_file() and path != manifest_file)
    manifest = []
    with ZipFile(archive, "x", compression=ZIP_STORED, allowZip64=True) as release:
        for path in paths:
            relative = path.relative_to(bundle)
            digest = hashlib.sha256()
            destination = (Path(bundle.name) / relative).as_posix()
            info = ZipInfo.from_file(path, destination)
            info.compress_type = ZIP_STORED
            with path.open("rb") as source, release.open(info, "w", force_zip64=True) as sink:
                for block in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(block)
                    sink.write(block)
            manifest.append({"path": relative.as_posix(), "sha256": digest.hexdigest().upper()})
        payload = json.dumps(manifest, indent=2, ensure_ascii=True) + "\n"
        manifest_file.write_text(payload, encoding="ascii")
        release.writestr(f"{bundle.name}/SHA256.json", payload)
    with archive.open("rb") as output:
        print(f"{hashlib.file_digest(output, 'sha256').hexdigest().upper()}  {archive.name}")


if __name__ == "__main__":
    archive_bundle(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())

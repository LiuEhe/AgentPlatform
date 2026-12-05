"""Install pinned bank forms. Run from backend: python -m scripts.fetch_due_diligence_templates"""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

BACKEND = Path(__file__).resolve().parents[1]
MANIFEST = BACKEND / "app/infrastructure/documents/due_diligence_template_manifest.json"


def install(destination: Path):
    manifest = json.loads(MANIFEST.read_bytes())
    root_url = (
        f"https://raw.githubusercontent.com/{manifest['repository']}/{manifest['commit']}"
        f"/{manifest['source_directory']}"
    )
    for name, digest in manifest["files"].items():
        target = destination / name
        if target.exists():
            if sha256(target.read_bytes()).hexdigest() != digest:
                raise ValueError(f"本地文件哈希与固定版本不符：{name}")
            continue
        with urlopen(f"{root_url}/{name}", timeout=30) as response:
            body = response.read(1024 * 1024)
        if sha256(body).hexdigest() != digest:
            raise ValueError(f"下载文件哈希与固定版本不符：{name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=target.parent, delete=False) as temporary:
            staged = Path(temporary.name)
            try:
                temporary.write(body)
                temporary.close()
                staged.replace(target)
            finally:
                staged.unlink(missing_ok=True)
    print(f"已核验 {len(manifest['files'])} 项银行模板资产，版本 {manifest['version']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="按固定提交和 SHA-256 安装授信尽调银行模板")
    parser.add_argument("--directory", type=Path, default=BACKEND / "data/due-diligence/templates")
    install(parser.parse_args().directory)

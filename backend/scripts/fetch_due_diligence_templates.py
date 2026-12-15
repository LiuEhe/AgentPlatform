"""Install pinned bank forms. Run from backend: python -m scripts.fetch_due_diligence_templates"""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

BACKEND = Path(__file__).resolve().parents[1]
MANIFEST = BACKEND / "app/infrastructure/documents/due_diligence_template_manifest.json"


def install(destination: Path, *, source: Path | None = None):
    manifest = json.loads(MANIFEST.read_bytes())
    root_url = (
        f"https://raw.githubusercontent.com/{manifest['repository']}/{manifest['commit']}"
        f"/{manifest['source_directory']}"
    )
    def load(name):
        if source is not None:
            body = (source / name).read_bytes()
        else:
            with urlopen(f"{root_url}/{name}", timeout=30) as response:
                body = response.read(1024 * 1024)
        if sha256(body).hexdigest() != manifest["files"][name]:
            raise ValueError(f"源文件哈希与固定版本不符：{name}")
        return body

    def save(name, digest, get_body):
        target = destination / name
        if target.exists():
            if sha256(target.read_bytes()).hexdigest() != digest:
                raise ValueError(f"本地文件哈希与固定版本不符：{name}")
            return
        body = get_body()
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
    # Normalize upstream asset identifiers once, before installation.
    codes = manifest["source_codes"]

    def contract_bytes():
        contract = json.loads(load("template_contract.json"))
        contract["templates"] = {key: contract["templates"][src] for key, src in codes.items()}
        return json.dumps(
            contract, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()

    for code, original in codes.items():
        for pattern in ("{}.json", "templates/{}.docx"):
            name = pattern.format(original)
            save(pattern.format(code), manifest["files"][name], lambda name=name: load(name))
    save("template_contract.json", manifest["installed_contract_sha256"], contract_bytes)
    print(f"已核验 {len(manifest['files'])} 项银行模板资产，版本 {manifest['version']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="按固定提交和 SHA-256 安装授信尽调银行模板")
    parser.add_argument("--directory", type=Path, default=BACKEND / "data/due-diligence/bank-forms")
    parser.add_argument("--source", type=Path, help="从已下载的固定版本原始资产安装")
    args = parser.parse_args()
    install(args.directory, source=args.source)

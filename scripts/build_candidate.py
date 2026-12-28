"""Build the local macOS arm64 offline kit. No downloads, uploads or implicit data inclusion."""
import argparse
import hashlib
from io import BytesIO
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
STEM = f"AffiliateRadar-{VERSION}-macos-arm64-py311"
YAML_NAME = "pyyaml-6.0.5-cp311-cp311-macosx_11_0_arm64.whl"
YAML_HASH = "20923b6b33608f3d296a1ad81f123046fd7a75bdc0fd2e6f5e91919e501dff54"
MODULES = "__init__ __main__ browse checks cli current directory_http events export files klibon klibon_sync model monitoring openaffiliate openaffiliate_api query reports signals sources store sync sync_state tables".split()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def project_wheel():
    with TemporaryDirectory() as tmp:
        subprocess.run([sys.executable, "-m", "pip", "--disable-pip-version-check", "wheel",
                        "--no-cache-dir", "--no-index", "--no-build-isolation", "--no-deps",
                        "--wheel-dir", tmp, "."], cwd=ROOT, check=True,
                       env=dict(os.environ, SOURCE_DATE_EPOCH="1797724800"))
        wheel, = Path(tmp).glob("*.whl")
        body = wheel.read_bytes()
    prefix = f"affiliate_radar-{VERSION}.dist-info/"
    metadata = {prefix + name for name in ("METADATA", "WHEEL", "entry_points.txt", "RECORD",
                                            "top_level.txt", "licenses/LICENSE")}
    modules = {f"affiliate_radar/{name}.py" for name in MODULES}
    with ZipFile(BytesIO(body)) as package:
        if set(package.namelist()) != modules | metadata or len(package.namelist()) != len(modules | metadata):
            raise ValueError("unexpected wheel contents")
        for module in modules:
            if package.read(module) != (ROOT / "src" / module).read_bytes():
                raise ValueError("outdated wheel")
        if package.read(prefix + "licenses/LICENSE") != (ROOT / "LICENSE").read_bytes():
            raise ValueError("MIT license mismatch")
    return wheel.name, body


def build(wheel_dir, folder):
    yaml = (wheel_dir / YAML_NAME).read_bytes()
    if digest(yaml) != YAML_HASH:
        raise ValueError("wrong PyYAML wheel")
    name, body = project_wheel()
    core = f"affiliate-radar=={VERSION} --hash=sha256:{digest(body)}\n"
    full = core.replace("affiliate-radar==", "affiliate-radar[openaffiliate]==")
    full += f"PyYAML==6.0.5 --hash=sha256:{YAML_HASH}\n"
    files = {
        "README.md": (ROOT / "docs/quickstart.md").read_bytes(),
        "notices.md": (ROOT / "docs/notices.md").read_bytes(),
        "LICENSE": (ROOT / "LICENSE").read_bytes(),
        "licenses/LibYAML.txt": (ROOT / "docs/licenses/LibYAML.txt").read_bytes(),
        "wheels/" + name: body, "wheels/" + YAML_NAME: yaml,
        "core.txt": core.encode(), "requirements.txt": full.encode(),
    }
    with ZipFile(BytesIO(yaml)) as dep:
        files["licenses/PyYAML.txt"] = dep.read("pyyaml-6.0.5.dist-info/licenses/LICENSE")
    for sample in ("demo.csv", "demo.json", "contract.csv", "contract.json",
                   "period-1.json", "period-2.json", "period-3.json", "watch.json", "check-cron.sh",
                   "sync-daily.sh", "affiliate-radar-sync.cron", "com.affiliateradar.daily-sync.plist"):
        files["examples/" + sample] = (ROOT / "examples" / sample).read_bytes()
    files["SHA256SUMS"] = "".join(f"{digest(files[k])}  {k}\n" for k in sorted(files)).encode()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / (STEM + ".zip")
    buf = BytesIO()
    with ZipFile(buf, "w") as bundle:
        for path, data in sorted(files.items()):
            info = ZipInfo(STEM + "/" + path, (2026, 12, 21, 0, 0, 0))
            info.external_attr = (0o100755 if path.endswith(".sh") else 0o100644) << 16
            bundle.writestr(info, data, compress_type=ZIP_DEFLATED)
    with target.open("xb") as output:
        output.write(buf.getvalue())
    print(digest(buf.getvalue()), target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel_dir", type=Path, help="directory with the official PyYAML wheel")
    parser.add_argument("output", type=Path, help="destination folder (never overwrites)")
    args = parser.parse_args()
    build(args.wheel_dir, args.output)

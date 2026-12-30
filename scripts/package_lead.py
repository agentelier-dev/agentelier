"""Build the standalone Lead ZIP with OpenAI's required artwork references."""

import argparse
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

LEAD = Path(__file__).resolve().parents[1] / "plugins" / "agentelier-lead"


def package(target: Path):
    # Claude scans the entire source folder, including other clients' manifests.
    manifest = json.loads((LEAD / "plugin.json").read_bytes())
    interface = manifest["extensions"]["com.openai"]["interface"]
    interface["composerIcon"] = interface["logo"] = "./assets/mark.png"
    with ZipFile(target, "x", compression=ZIP_DEFLATED) as archive:
        archive.writestr(
            "plugin.json", json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
        )
        archive.write(LEAD / ".claude-plugin/icon.png", "assets/mark.png")
        for path in ("LICENSE", "README.md", "skills/lead/SKILL.md"):
            archive.write(LEAD / path, path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path, help="Path to a new ZIP file.")
    package(parser.parse_args().target)

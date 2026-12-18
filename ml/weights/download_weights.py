"""
Download the RDD2022 YOLOv8n road-damage checkpoint and verify its integrity.

Source:  Hugging Face model repository ``dronefreak/rdd2022-yolov8n`` (file ``best.pt``).
Licence: AGPL-3.0 (Ultralytics) / RDD2022 academic benchmark - check before commercial use.

The checkpoint is a third-party, pre-trained model. A downloaded file is only kept if its
SHA-256 matches the value this project was developed and verified against. A mismatch
(repository changed, corrupted or tampered download) is refused. To deliberately use a
different checkpoint, either place the file at ``ml/weights/rdd2022_yolov8n.pt`` yourself or set
``PAVENTRA_WEIGHTS_SHA256`` to the new expected digest (or pass ``--allow-unverified``).

Usage:  python ml/weights/download_weights.py [--allow-unverified]
"""
import argparse
import hashlib
import os
import shutil
import sys
from pathlib import Path
from typing import Optional

REPO_ID = "dronefreak/rdd2022-yolov8n"
FILENAME = "best.pt"
TARGET_NAME = "rdd2022_yolov8n.pt"
# SHA-256 of the checkpoint the project's code, tests and BDA outputs were verified against.
EXPECTED_SHA256 = "d1c3536d8e4a873b7ff251d1cb81c0047100f06c86f92e08596de2d618618a3e"
MIN_PLAUSIBLE_BYTES = 1_000_000


def sha256_of(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def expected_digest() -> str:
    return (os.environ.get("PAVENTRA_WEIGHTS_SHA256") or EXPECTED_SHA256).strip().lower()


def download_rdd_weights(allow_unverified: bool = False, target_dir: Optional[Path] = None) -> Optional[str]:
    """Return the path of a usable checkpoint, or ``None`` (never raises)."""
    target_dir = Path(target_dir) if target_dir else Path(__file__).resolve().parent
    target_file = target_dir / TARGET_NAME

    if target_file.exists() and target_file.stat().st_size > MIN_PLAUSIBLE_BYTES:
        digest = sha256_of(target_file)
        want = expected_digest()
        if digest == want:
            print(f"Weights already present and verified at: {target_file} (sha256 {digest})")
            return str(target_file)
        if allow_unverified:
            print(f"WARNING: unverified checkpoint accepted at {target_file} (sha256 {digest}).", file=sys.stderr)
            return str(target_file)
        # A .pt file is a pickle: loading an unexpected one can run code. Never use it silently, and never
        # delete or overwrite it either; the operator decides.
        print(
            f"Refusing the existing weights at {target_file}: SHA-256 mismatch.\n"
            f"  expected {want}\n  got      {digest}\n"
            "Replace the file, or set PAVENTRA_WEIGHTS_SHA256 (or use --allow-unverified) if this checkpoint is intended.",
            file=sys.stderr,
        )
        return None

    try:
        from huggingface_hub import hf_hub_download

        print(f"Downloading RDD2022 YOLOv8n weights from Hugging Face ({REPO_ID})...")
        cached_path = hf_hub_download(repo_id=REPO_ID, filename=FILENAME)
        digest = sha256_of(cached_path)
        want = expected_digest()
        if digest != want and not allow_unverified:
            print(
                "Refusing the downloaded weights: SHA-256 mismatch.\n"
                f"  expected {want}\n  got      {digest}\n"
                "Set PAVENTRA_WEIGHTS_SHA256 (or use --allow-unverified) only if you intend to use a different checkpoint.",
                file=sys.stderr,
            )
            return None
        if digest != want:
            print(f"WARNING: unverified checkpoint accepted (sha256 {digest}).", file=sys.stderr)
        shutil.copyfile(cached_path, str(target_file))
        print(f"Saved verified weights to: {target_file} (sha256 {digest})")
        return str(target_file)
    except Exception as exc:
        print(f"Failed to download weights: {exc}", file=sys.stderr)
        return None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1] if __doc__ else "")
    parser.add_argument("--allow-unverified", action="store_true", help="accept a checkpoint whose SHA-256 differs")
    args = parser.parse_args()
    sys.exit(0 if download_rdd_weights(allow_unverified=args.allow_unverified) else 1)

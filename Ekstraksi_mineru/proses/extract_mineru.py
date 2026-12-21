#!/usr/bin/env python3
# ==============================================================================
# Script Python: Ekstraksi Batch Dokumen Regulasi Menggunakan MinerU v4
# File         : extract_mineru.py
# Version      : 0.1.0
# Author       : Chandra Supriatna
# Description  : Memproses seluruh berkas PDF di Dokumen_regulasi/ pada GPU HPC BRIN
#                dan menyimpan hasil terstruktur per nama PDF di Ekstraksi_mineru/hasil/<nama_pdf>/:
#                  - output.md          : Naskah teks lengkap format Markdown
#                  - content_list.json  : Layout bounding box & blok AST MinerU
#                  - origin.pdf         : Salinan berkas PDF sumber
# Changelog    :
#   - v0.1.0 (21-12-2026): Inisialisasi skrip ekstraksi batch MinerU v4 mode CUDA.
# ==============================================================================

from __future__ import annotations

import os
import sys

# Auto re-exec ke Python environment conda `minirag` jika dipanggil Python sistem lama (< 3.8)
_CONDA_PY = os.path.expanduser("~/miniconda3/envs/minirag/bin/python")
if sys.version_info < (3, 8) and os.path.exists(_CONDA_PY) and sys.executable != _CONDA_PY:
    os.execv(_CONDA_PY, [_CONDA_PY] + sys.argv)

import argparse
import json
import shutil
import subprocess
import time
from pathlib import Path
from typing import Dict, List, Optional


def find_mineru_binary() -> str:
    """Mendeteksi executable mineru-kit / magic-pdf / mineru di environment aktif."""
    venv_bin = Path(sys.executable).parent
    candidates = [
        venv_bin / "mineru-kit",
        venv_bin / "magic-pdf",
        venv_bin / "mineru",
        shutil.which("mineru-kit"),
        shutil.which("magic-pdf"),
        shutil.which("mineru"),
    ]

    for cand in candidates:
        if cand and Path(cand).exists() and os.access(str(cand), os.X_OK):
            return str(cand)

    raise RuntimeError(
        "Executable MinerU (mineru-kit / magic-pdf / mineru) tidak ditemukan!\n"
        "Pastikan environment conda 'minirag' aktif atau jalankan:\n"
        "  pip install 'mineru[core]>=4.0.0' pymupdf"
    )


def _normalize_outputs(pdf_path: Path, doc_out_dir: Path) -> Dict[str, Optional[str]]:
    """Menyalin output utama MinerU ke root folder `hasil/<nama_pdf>/`."""
    target_md = doc_out_dir / "output.md"
    target_cl = doc_out_dir / "content_list.json"
    target_pdf = doc_out_dir / "origin.pdf"

    md_files = sorted(
        [f for f in doc_out_dir.rglob("*.md") if f.name != "README.md"],
        key=lambda p: p.stat().st_size,
        reverse=True,
    )
    cl_files = sorted(
        [
            f
            for f in doc_out_dir.rglob("*.json")
            if "content_list" in f.name or "middle" in f.name
        ],
        key=lambda p: (0 if "content_list" in p.name else 1, -p.stat().st_size),
    )

    if md_files and not target_md.exists():
        shutil.copy2(md_files[0], target_md)

    if cl_files and not target_cl.exists():
        shutil.copy2(cl_files[0], target_cl)

    if pdf_path.exists() and not target_pdf.exists():
        shutil.copy2(pdf_path, target_pdf)

    return {
        "output_md": str(target_md) if target_md.exists() else None,
        "content_list_json": str(target_cl) if target_cl.exists() else None,
        "origin_pdf": str(target_pdf) if target_pdf.exists() else None,
    }


def extract_single_pdf(
    pdf_path: Path,
    hasil_root: Path,
    bin_path: str,
    skip_if_exists: bool = False,
) -> Dict[str, object]:
    """Menjalankan ekstraksi MinerU untuk satu PDF dan menyimpannya di `hasil_root/<stem>/`."""
    doc_name = pdf_path.stem
    doc_out_dir = hasil_root / doc_name
    doc_out_dir.mkdir(parents=True, exist_ok=True)

    target_md = doc_out_dir / "output.md"
    target_cl = doc_out_dir / "content_list.json"

    if skip_if_exists and target_md.exists() and target_cl.exists():
        print(f"[SKIP] {doc_name}: output.md & content_list.json sudah tersedia.")
        return {
            "dokumen": doc_name,
            "pdf_sumber": str(pdf_path),
            "folder_hasil": str(doc_out_dir),
            "status": "skipped",
            "durasi_detik": 0.0,
            **_normalize_outputs(pdf_path, doc_out_dir),
        }

    print("\n" + "=" * 70)
    print(f"[PROSES] {pdf_path.name}")
    print(f"  Input  : {pdf_path}")
    print(f"  Output : {doc_out_dir}")
    print("  Device : CUDA (GPU HPC BRIN)")
    print("=" * 70)

    sub_env = os.environ.copy()
    sub_env["CUDA_VISIBLE_DEVICES"] = os.getenv("CUDA_VISIBLE_DEVICES", "0")
    sub_env["MINERU_DEVICE_MODE"] = "cuda"

    t_start = time.time()

    # 1. Ekstraksi middle_json (layout & bounding box)
    if not target_cl.exists():
        print("  [1/2] Ekstraksi middle_json (AST & bounding box)...")
        cmd_json = [
            bin_path,
            "parse",
            str(pdf_path),
            "-o",
            str(doc_out_dir),
            "-f",
            "middle_json",
            "--pages",
            "all",
            "--tier",
            "standard",
        ]
        res_json = subprocess.run(cmd_json, env=sub_env)
        if res_json.returncode != 0 and shutil.which("magic-pdf"):
            print("  [INFO] Fallback ke magic-pdf...")
            subprocess.run(
                ["magic-pdf", "-p", str(pdf_path), "-o", str(doc_out_dir), "-m", "auto"],
                env=sub_env,
                check=False,
            )

    # 2. Ekstraksi markdown
    if not target_md.exists():
        print("  [2/2] Ekstraksi naskah Markdown...")
        cmd_md = [
            bin_path,
            "parse",
            str(pdf_path),
            "-o",
            str(doc_out_dir),
            "-f",
            "markdown",
            "--pages",
            "all",
            "--tier",
            "standard",
        ]
        res_md = subprocess.run(cmd_md, env=sub_env)
        if res_md.returncode != 0 and shutil.which("magic-pdf"):
            print("  [INFO] Fallback ke magic-pdf...")
            subprocess.run(
                ["magic-pdf", "-p", str(pdf_path), "-o", str(doc_out_dir), "-m", "auto"],
                env=sub_env,
                check=False,
            )

    durasi = round(time.time() - t_start, 2)
    outputs = _normalize_outputs(pdf_path, doc_out_dir)

    ok = bool(outputs["output_md"] and outputs["content_list_json"])
    status = "success" if ok else "partial_or_failed"

    print(f"  [SELESAI] Status={status} ({durasi}s)")
    print(f"    - output.md         : {'ADA' if outputs['output_md'] else 'TIDAK ADA'}")
    print(f"    - content_list.json : {'ADA' if outputs['content_list_json'] else 'TIDAK ADA'}")
    print(f"    - origin.pdf        : {'ADA' if outputs['origin_pdf'] else 'TIDAK ADA'}")

    return {
        "dokumen": doc_name,
        "pdf_sumber": str(pdf_path),
        "folder_hasil": str(doc_out_dir),
        "status": status,
        "durasi_detik": durasi,
        **outputs,
    }


def main() -> None:
    ekstraksi_dir = Path(__file__).resolve().parent.parent
    repo_root = ekstraksi_dir.parent

    default_input_dir = repo_root / "Dokumen_regulasi"
    default_hasil_dir = ekstraksi_dir / "hasil"

    parser = argparse.ArgumentParser(
        description="Ekstraksi Batch Dokumen Regulasi dengan MinerU v4"
    )
    parser.add_argument(
        "--pdf",
        type=str,
        default=None,
        help="Path satu berkas PDF spesifik (opsional). Jika kosong, proses semua PDF di --input-dir.",
    )
    parser.add_argument(
        "--input-dir",
        type=str,
        default=str(default_input_dir),
        help="Direktori sumber berkas PDF (default: Dokumen_regulasi/)",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default=str(default_hasil_dir),
        help="Direktori root penyimpanan hasil (default: Ekstraksi_mineru/hasil/)",
    )
    parser.add_argument(
        "--skip-if-exists",
        action="store_true",
        help="(Default aktif) Lewati dokumen jika output.md dan content_list.json sudah ada",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Paksa jalankan ulang ekstraksi meskipun hasil sudah ada",
    )
    args = parser.parse_args()

    hasil_root = Path(args.output_dir).resolve()
    hasil_root.mkdir(parents=True, exist_ok=True)

    if args.pdf:
        pdf_path = Path(args.pdf)
        if not pdf_path.is_absolute():
            pdf_path = (Path.cwd() / pdf_path).resolve()
        if not pdf_path.exists():
            raise FileNotFoundError(f"Berkas PDF tidak ditemukan: {pdf_path}")
        pdf_files: List[Path] = [pdf_path]
    else:
        input_dir = Path(args.input_dir).resolve()
        if not input_dir.exists():
            raise FileNotFoundError(f"Direktori input tidak ditemukan: {input_dir}")
        pdf_files = sorted(input_dir.glob("*.pdf"))
        if not pdf_files:
            raise FileNotFoundError(f"Tidak ada berkas .pdf di: {input_dir}")

    bin_path = find_mineru_binary()

    print("=" * 70)
    print("BATCH EKSTRAKSI MINERU V4 - DOKUMEN REGULASI")
    print(f"Biner MinerU : {bin_path}")
    print(f"Jumlah PDF   : {len(pdf_files)}")
    print(f"Target Hasil : {hasil_root}")
    print("=" * 70)

    skip_existing = not args.force
    ringkasan: List[Dict[str, object]] = []
    for pdf_path in pdf_files:
        res = extract_single_pdf(
            pdf_path=pdf_path,
            hasil_root=hasil_root,
            bin_path=bin_path,
            skip_if_exists=skip_existing,
        )
        ringkasan.append(res)

    summary_path = hasil_root / "ringkasan_ekstraksi.json"
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(ringkasan, f, ensure_ascii=False, indent=2)

    print("\n" + "=" * 70)
    print(f"RINGKASAN EKSTRAKSI DISIMPAN KE: {summary_path}")
    for item in ringkasan:
        print(f"  - {item['dokumen']}: {item['status']} ({item['durasi_detik']}s)")
    print("=" * 70)


if __name__ == "__main__":
    main()

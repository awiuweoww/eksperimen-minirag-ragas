#!/usr/bin/env python3
# ==============================================================================
# Script Python: Batch Chunking Universal Regulasi (520 Token, 100 Overlap)
# File         : run_chunking.py
# Version      : 0.1.0
# Author       : Chandra Supriatna
# Description  : Memproses seluruh content_list.json di Ekstraksi_mineru/hasil/
#                menggunakan UniversalLegalChunker v2.4.1 (target 500, max 520,
#                overlap 100 token cl100k_base) dan menyimpan hasil per dokumen
#                ke Chunking_universal/hasil/<Nama_Dokumen>/.
# Changelog    :
#   - v0.1.0 (22-12-2026): Inisialisasi skrip batch Universal Legal Chunker.
# ==============================================================================

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Dict, List

from universal_legal_chunker import UniversalLegalChunker


def _pretty_doc_title(folder_name: str) -> str:
    """Mengubah nama folder (snake_case) menjadi judul dokumen yang bersih."""
    return folder_name.replace("_", " ").strip()


def process_document(
    doc_dir: Path,
    hasil_root: Path,
    chunker: UniversalLegalChunker,
) -> Dict[str, object]:
    """Menjalankan UniversalLegalChunker pada satu folder hasil ekstraksi MinerU."""
    doc_name = doc_dir.name
    content_list_path = doc_dir / "content_list.json"
    out_dir = hasil_root / doc_name
    out_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    chunks = chunker.chunk_auto(
        str(content_list_path),
        doc_name_override=_pretty_doc_title(doc_name),
    )
    durasi = round(time.time() - t0, 3)

    report = chunker.last_verification_report or {}

    chunks_path = out_dir / "chunks.json"
    report_path = out_dir / "verification_report.json"

    with open(chunks_path, "w", encoding="utf-8") as f:
        json.dump(chunks, f, ensure_ascii=False, indent=2)
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    max_tok = max((c.get("tokens", 0) for c in chunks), default=0)
    avg_tok = round(sum(c.get("tokens", 0) for c in chunks) / len(chunks), 1) if chunks else 0.0
    passed = bool(report.get("passed", True))

    print(
        f"[OK] {doc_name}: {len(chunks)} chunks | "
        f"avg={avg_tok} tok | max={max_tok} tok | "
        f"verify={'PASS' if passed else 'FAIL'} ({durasi}s)"
    )

    return {
        "dokumen": doc_name,
        "sumber_content_list": str(content_list_path),
        "folder_hasil": str(out_dir),
        "jumlah_chunk": len(chunks),
        "rata_rata_token": avg_tok,
        "maks_token": max_tok,
        "verify_passed": passed,
        "durasi_detik": durasi,
    }


def main() -> None:
    chunking_dir = Path(__file__).resolve().parent.parent
    repo_root = chunking_dir.parent

    default_input = repo_root / "Ekstraksi_mineru" / "hasil"
    default_output = chunking_dir / "hasil"

    parser = argparse.ArgumentParser(
        description="Batch Chunking Universal Regulasi (520 token, 100 overlap)"
    )
    parser.add_argument(
        "--doc",
        type=str,
        default=None,
        help="Nama folder dokumen spesifik (opsional). Jika kosong, proses semua folder di --input-dir.",
    )
    parser.add_argument(
        "--input-dir",
        type=str,
        default=str(default_input),
        help="Direktori hasil MinerU (default: Ekstraksi_mineru/hasil/)",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default=str(default_output),
        help="Direktori output chunking (default: Chunking_universal/hasil/)",
    )
    parser.add_argument("--target-tokens", type=int, default=500)
    parser.add_argument("--max-tokens", type=int, default=520)
    parser.add_argument("--overlap-tokens", type=int, default=100)
    args = parser.parse_args()

    input_root = Path(args.input_dir).resolve()
    hasil_root = Path(args.output_dir).resolve()
    hasil_root.mkdir(parents=True, exist_ok=True)

    if args.doc:
        doc_dirs = [input_root / args.doc]
    else:
        doc_dirs = sorted(
            p for p in input_root.iterdir() if p.is_dir() and (p / "content_list.json").exists()
        )

    if not doc_dirs:
        raise FileNotFoundError(f"Tidak ada folder dengan content_list.json di: {input_root}")

    chunker = UniversalLegalChunker(
        target_tokens=args.target_tokens,
        max_tokens=args.max_tokens,
        overlap_tokens=args.overlap_tokens,
        auto_verify=True,
    )

    print("=" * 72)
    print("BATCH UNIVERSAL LEGAL CHUNKER (v2.4.1)")
    print(f"Input  : {input_root}")
    print(f"Output : {hasil_root}")
    print(f"Config : target={args.target_tokens}, max={args.max_tokens}, overlap={args.overlap_tokens} (cl100k_base)")
    print("=" * 72)

    ringkasan: List[Dict[str, object]] = []
    for doc_dir in doc_dirs:
        if not (doc_dir / "content_list.json").exists():
            raise FileNotFoundError(f"content_list.json tidak ditemukan di: {doc_dir}")
        ringkasan.append(process_document(doc_dir, hasil_root, chunker))

    summary_path = hasil_root / "ringkasan_chunking.json"
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(ringkasan, f, ensure_ascii=False, indent=2)

    total_chunks = sum(int(item["jumlah_chunk"]) for item in ringkasan)
    print("=" * 72)
    print(f"SELESAI: {len(ringkasan)} dokumen, total {total_chunks} chunks.")
    print(f"Ringkasan: {summary_path}")
    print("=" * 72)


if __name__ == "__main__":
    main()

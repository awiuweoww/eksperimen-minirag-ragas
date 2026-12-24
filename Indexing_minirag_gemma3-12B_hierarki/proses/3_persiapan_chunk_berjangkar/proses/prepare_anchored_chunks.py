#!/usr/bin/env python3
# ==============================================================================
# Script Python: Tahap 3 - Persiapan Chunk Berjangkar Lapisan 1
# File         : prepare_anchored_chunks.py
# Version      : 0.1.0
# Author       : Chandra Supriatna
# Description  : Menyuntikkan kepala jangkar VersiPasal dari Lapisan 1 ke seluruh
#                645 chunks di Chunking_universal/hasil/*/chunks.json (mengikuti
#                GraphHierarchyService.prepare_anchored_chunks di chatbot-regulasi-id).
# Changelog    :
#   - v0.1.0 (24-12-2026): Inisialisasi injeksi jangkar L1 untuk 6 regulasi.
# ==============================================================================

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

PROSES_ROOT = Path(__file__).resolve().parent.parent.parent
SHARED_DIR = PROSES_ROOT / "shared"
sys.path.insert(0, str(SHARED_DIR))

from lapisan1_builder import JangkarHelper


def prepare_for_doc(
    doc_folder: str,
    sumber_id: str,
    chunks_raw: List[Dict[str, Any]],
    l1_data: Dict[str, Any],
    out_dir: Path,
) -> Dict[str, Any]:
    actual_induk = JangkarHelper.resolve_induk_for_sumber(l1_data, sumber_id) or sumber_id
    jangkar = JangkarHelper(l1_data, induk=actual_induk)
    label_sumber = jangkar.label(sumber_id)

    anchored_chunks: List[Dict[str, Any]] = []
    substantive_count = 0

    for idx, chunk in enumerate(chunks_raw, 1):
        chunk_content = chunk.get("content") or chunk.get("text") or ""
        header_line = chunk.get("header") or chunk_content.partition("\n")[0]
        rest_content = chunk_content.partition("\n")[2] or chunk_content

        segs = JangkarHelper.segments(header_line)
        is_substantive = segs is not None

        raw_cid = chunk.get("chunk_id") or f"c_{idx:04d}"
        global_cid = f"{doc_folder}__{raw_cid}"

        anchored_chunk = dict(
            chunk,
            chunk_id=global_cid,
            raw_chunk_id=raw_cid,
            doc_folder=doc_folder,
            content=chunk_content,
            versi_id=[],
            peraturan_id=sumber_id,
            induk_id=actual_induk,
            pasal_pengubah=None,
            lapisan2=is_substantive,
        )

        if is_substantive and segs:
            pairs = [jangkar.anchors_for(s, sumber_id, False) for s in segs]
            labels: List[str] = []
            ids: List[str] = []
            for s, p in zip(segs, pairs):
                for i, (lab, vid) in enumerate(p):
                    if lab in labels:
                        continue
                    labels.append(lab + (" (lanjutan)" if s.get("lanjutan") and i == 0 else ""))
                    ids.append(vid)

            if labels:
                kepala_header = f"{label_sumber} | jangkar: {'; '.join(labels)}"
                anchored_chunk["content"] = f"{kepala_header}\n{rest_content}"
                anchored_chunk["kepala_jangkar"] = kepala_header
                anchored_chunk["versi_id"] = ids
                substantive_count += 1
            else:
                anchored_chunk["lapisan2"] = False
        else:
            anchored_chunk["lapisan2"] = False

        anchored_chunks.append(anchored_chunk)

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "chunks_berjangkar.json"
    out_path.write_text(json.dumps(anchored_chunks, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "dokumen": doc_folder,
        "peraturan_id": sumber_id,
        "induk_id": actual_induk,
        "total_chunks": len(anchored_chunks),
        "substantive_chunks_l2": substantive_count,
        "non_norma_skipped": len(anchored_chunks) - substantive_count,
        "file_path": str(out_path),
    }


def main() -> None:
    stage_dir = Path(__file__).resolve().parent.parent
    hierarki_root = PROSES_ROOT.parent
    repo_root = hierarki_root.parent

    meta_path = PROSES_ROOT / "1_metadata_regulasi" / "hasil" / "metadata_regulasi.json"
    l1_path = PROSES_ROOT / "2_graf_lapisan1_regulasi" / "hasil" / "lapisan1.json"
    chunking_dir = repo_root / "Chunking_universal" / "hasil"
    hasil_root = stage_dir / "hasil"
    hasil_root.mkdir(parents=True, exist_ok=True)

    meta_data = json.loads(meta_path.read_text(encoding="utf-8"))
    l1_data = json.loads(l1_path.read_text(encoding="utf-8"))

    print("=" * 82)
    print("TAHAP 3: PERSIAPAN CHUNK BERJANGKAR LAPISAN 1 (6 REGULASI)")
    print("=" * 82)

    ringkasan: List[Dict[str, Any]] = []
    for p in meta_data.get("peraturan", []):
        doc_folder = p["doc_folder"]
        sumber_id = p["id"]
        chunks_file = chunking_dir / doc_folder / "chunks.json"
        if not chunks_file.exists():
            raise FileNotFoundError(f"chunks.json tidak ditemukan: {chunks_file}")
        chunks_raw = json.loads(chunks_file.read_text(encoding="utf-8"))
        res = prepare_for_doc(
            doc_folder=doc_folder,
            sumber_id=sumber_id,
            chunks_raw=chunks_raw,
            l1_data=l1_data,
            out_dir=hasil_root / doc_folder,
        )
        ringkasan.append(res)
        print(
            f"  [OK] {doc_folder:<42} | Total: {res['total_chunks']:>3} | "
            f"Berjangkar L2: {res['substantive_chunks_l2']:>3} | Skip: {res['non_norma_skipped']:>2} | Induk: {res['induk_id']}"
        )

    summary_path = hasil_root / "ringkasan_jangkar.json"
    summary_path.write_text(json.dumps(ringkasan, ensure_ascii=False, indent=2), encoding="utf-8")

    tot_all = sum(r["total_chunks"] for r in ringkasan)
    tot_l2 = sum(r["substantive_chunks_l2"] for r in ringkasan)
    print("=" * 82)
    print(f"SELESAI: {tot_all} total chunks | {tot_l2} chunks berjangkar siap ekstraksi Lapisan 2.")
    print("=" * 82)


if __name__ == "__main__":
    main()

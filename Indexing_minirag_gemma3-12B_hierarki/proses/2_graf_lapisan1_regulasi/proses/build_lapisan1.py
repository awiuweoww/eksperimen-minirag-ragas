#!/usr/bin/env python3
# ==============================================================================
# Script Python: Tahap 2 - Pembangunan Graf Relasi Lapisan 1 (Deterministik)
# File         : build_lapisan1.py
# Version      : 0.1.0
# Author       : Chandra Supriatna
# Description  : Menjalankan Lapisan1Builder (chatbot-regulasi-id v0.3.2) pada
#                6 dokumen regulasi (Ekstraksi_mineru/hasil/*/output.md) untuk
#                membangun lapisan1.json, lapisan1.graphml, dan jangkar.json.
# Changelog    :
#   - v0.1.0 (24-12-2026): Inisialisasi pembangunan Graf Lapisan 1 multi-induk.
# ==============================================================================

from __future__ import annotations

import json
import sys
from pathlib import Path

PROSES_ROOT = Path(__file__).resolve().parent.parent.parent
SHARED_DIR = PROSES_ROOT / "shared"
sys.path.insert(0, str(SHARED_DIR))

from lapisan1_builder import Lapisan1Builder
from schema_manager import RegulatorySchemaManager


def main() -> None:
    stage_dir = Path(__file__).resolve().parent.parent
    hierarki_root = PROSES_ROOT.parent
    repo_root = hierarki_root.parent

    meta_path = PROSES_ROOT / "1_metadata_regulasi" / "hasil" / "metadata_regulasi.json"
    mineru_hasil_dir = repo_root / "Ekstraksi_mineru" / "hasil"
    out_dir = stage_dir / "hasil"
    out_dir.mkdir(parents=True, exist_ok=True)

    if not meta_path.exists():
        raise FileNotFoundError(
            f"Metadata belum ada: {meta_path}. Jalankan Tahap 1 (build_metadata_regulasi.py) dulu."
        )

    meta_data = json.loads(meta_path.read_text(encoding="utf-8"))
    schema = RegulatorySchemaManager(SHARED_DIR / "skema_relasi_regulasi.yaml")
    # induk=None mengaktifkan mode multi-induk (v0.3.0) agar klaster UU Perikanan, KUHP, UU Darurat, dan Permen KP tidak saling menimpa
    builder = Lapisan1Builder(meta=meta_data, induk=None, schema_mgr=schema)

    print("=" * 76)
    print("TAHAP 2: PEMBANGUNAN GRAF LAPISAN 1 (DETERMINISTIK — CHATBOT-REGULASI-ID)")
    print("=" * 76)

    peraturan_list = meta_data.get("peraturan", [])

    # 1. Parse seluruh regulasi induk & pelaksana terlebih dahulu (membangun Work & VersiPasal awal)
    for p in peraturan_list:
        if p.get("jenis_perubahan") in ("induk", "pelaksana"):
            doc_folder = p["doc_folder"]
            md_path = mineru_hasil_dir / doc_folder / "output.md"
            if not md_path.exists():
                raise FileNotFoundError(f"output.md tidak ditemukan: {md_path}")
            stats = builder.parse_base_regulation(p["id"], md_path)
            print(f"  [BASE]   {p['id']:<20} ({doc_folder}) -> {stats}")

    # 2. Parse regulasi perubahan (amandemen, mis. UU 45/2009 mengubah UU 31/2004)
    for p in peraturan_list:
        if p.get("jenis_perubahan") == "perubahan":
            doc_folder = p["doc_folder"]
            md_path = mineru_hasil_dir / doc_folder / "output.md"
            if not md_path.exists():
                raise FileNotFoundError(f"output.md tidak ditemukan: {md_path}")
            stats = builder.parse_amending(p["id"], md_path)
            print(f"  [AMEND]  {p['id']:<20} ({doc_folder}) -> {stats}")

    # 3. Derivasi silsilah versi (menggantikan_versi / digantikan_oleh_versi) & relasi invers
    builder.derive_versions()
    builder.add_inverses()

    n_nodes, n_edges = builder.export(out_dir)

    print("=" * 76)
    print(f"[SUKSES] Graf Lapisan 1 selesai: {n_nodes} Nodes | {n_edges} Edges")
    print(f"  - {out_dir / 'lapisan1.json'}")
    print(f"  - {out_dir / 'lapisan1.graphml'}")
    print(f"  - {out_dir / 'jangkar.json'}")
    print("=" * 76)


if __name__ == "__main__":
    main()

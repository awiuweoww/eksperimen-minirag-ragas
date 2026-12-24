#!/usr/bin/env python3
# ==============================================================================
# Script Python: Tahap 1 - Pembangunan Metadata Regulasi (6 Dokumen Resmi)
# File         : build_metadata_regulasi.py
# Version      : 0.2.0
# Author       : Chandra Supriatna
# Description  : Menghasilkan metadata_regulasi.json berformat SSOT skema BPK
#                (chatbot-regulasi-id v1.2) untuk 6 peraturan eksperimen dengan
#                URL resmi (BPK, JDIH KKP, JDIHN BPHN) serta relasi silsilah:
#                  - UU 45/2009 mengubah UU 31/2004
#                  - UU 1/2023 mencabut sebagian (Pasal 1 & 2) UU Darurat 12/1951
#                  - Permen KP 5/2005 & 56/2016 melaksanakan UU Perikanan
# Changelog    :
#   - v0.1.0 (24-12-2026): Inisialisasi metadata 6 regulasi eksperimen.
#   - v0.2.0 (24-12-2026): Perbarui URL resmi BPK/JDIH KKP/JDIHN BPHN, judul
#                          Permen KP 5/2005, tanggal UU Darurat 12/1951, dan
#                          relasi dicabut_sebagian_dengan (UU 1/2023 -> UU Darurat 12/1951).
# ==============================================================================

from __future__ import annotations

import json
from datetime import date
from pathlib import Path


def build_metadata() -> dict:
    return {
        "diambil_pada": str(date.today()),
        "ruang_lingkup": {
            "induk": "uu/2004/31",
            "peraturan": [
                "uu/2004/31",
                "uu/2009/45",
                "uu/2023/1",
                "uu-drt/1951/12",
                "permen-kp/2005/5",
                "permen-kp/2016/56",
            ],
        },
        "folder_to_eli": {
            "UU_Nomor_31_Tahun_2004": "uu/2004/31",
            "UU_Nomor_45_Tahun_2009": "uu/2009/45",
            "UU_Nomor_1_Tahun_2023": "uu/2023/1",
            "UU_Darurat_12_Tahun_1951": "uu-drt/1951/12",
            "PERMEN_KELAUTAN_PERIKANAN_5_Tahun_2005": "permen-kp/2005/5",
            "PERMEN_KELAUTAN_PERIKANAN_56_Tahun_2016": "permen-kp/2016/56",
        },
        "peraturan": [
            {
                "id": "uu/2004/31",
                "label": "UU Nomor 31 Tahun 2004",
                "bpk_id": 40763,
                "url_sumber": "https://peraturan.bpk.go.id/Details/40763/uu-no-31-tahun-2004",
                "judul": "Undang-Undang Republik Indonesia Nomor 31 Tahun 2004 tentang Perikanan",
                "nomor": "31",
                "bentuk": "Undang-undang (UU)",
                "bentuk_singkat": "UU",
                "tahun": 2004,
                "tanggal_penetapan": "2004-10-06",
                "tanggal_pengundangan": "2004-10-06",
                "tanggal_berlaku": "2004-10-06",
                "sumber": "LN. 2004/No. 118, TLN No. 4433",
                "status": "Berlaku",
                "alias": ["UU No. 31 Tahun 2004", "UU 31/2004", "UU Perikanan 2004"],
                "induk_alias": "UU Perikanan",
                "jenis_perubahan": "induk",
                "doc_folder": "UU_Nomor_31_Tahun_2004",
                "relasi": {
                    "diubah_dengan": ["uu/2009/45"],
                },
            },
            {
                "id": "uu/2009/45",
                "label": "UU Nomor 45 Tahun 2009",
                "bpk_id": 38790,
                "url_sumber": "https://peraturan.bpk.go.id/Details/38790/uu-no-45-tahun-2009",
                "judul": "Undang-Undang Republik Indonesia Nomor 45 Tahun 2009 tentang Perubahan atas Undang-Undang Nomor 31 Tahun 2004 tentang Perikanan",
                "nomor": "45",
                "bentuk": "Undang-undang (UU)",
                "bentuk_singkat": "UU",
                "tahun": 2009,
                "tanggal_penetapan": "2009-10-29",
                "tanggal_pengundangan": "2009-10-29",
                "tanggal_berlaku": "2009-10-29",
                "sumber": "LN. 2009/No. 154, TLN No. 5073",
                "status": "Berlaku",
                "alias": ["UU No. 45 Tahun 2009", "UU 45/2009", "UU Perubahan Perikanan"],
                "jenis_perubahan": "perubahan",
                "doc_folder": "UU_Nomor_45_Tahun_2009",
                "relasi": {
                    "mengubah": ["uu/2004/31"],
                },
            },
            {
                "id": "uu/2023/1",
                "label": "UU Nomor 1 Tahun 2023",
                "bpk_id": 234935,
                "url_sumber": "https://peraturan.bpk.go.id/Details/234935/uu-no-1-tahun-2023",
                "judul": "Undang-Undang Republik Indonesia Nomor 1 Tahun 2023 tentang Kitab Undang-Undang Hukum Pidana",
                "nomor": "1",
                "bentuk": "Undang-undang (UU)",
                "bentuk_singkat": "UU",
                "tahun": 2023,
                "tanggal_penetapan": "2023-01-02",
                "tanggal_pengundangan": "2023-01-02",
                "tanggal_berlaku": "2026-01-02",
                "sumber": "LN. 2023/No. 1, TLN No. 6842",
                "status": "Berlaku",
                "alias": ["UU No. 1 Tahun 2023", "UU 1/2023", "KUHP", "KUHP Nasional"],
                "induk_alias": "UU Nomor 1 Tahun 2023",
                "jenis_perubahan": "induk",
                "doc_folder": "UU_Nomor_1_Tahun_2023",
                "relasi": {
                    "mencabut_sebagian": [
                        {
                            "id": "uu-drt/1951/12",
                            "pasal": ["1", "2"],
                            "catatan": "Pada saat UU Nomor 1 Tahun 2023 mulai berlaku, Pasal 1 dan Pasal 2 UU Darurat Nomor 12 Tahun 1951 (LN Tahun 1951 Nomor 78) dicabut dan dinyatakan tidak berlaku.",
                        }
                    ],
                },
            },
            {
                "id": "uu-drt/1951/12",
                "label": "UU Darurat Nomor 12 Tahun 1951",
                "url_sumber": "https://dev-jdihn.bphn.go.id/doc/1325988",
                "judul": "Undang-Undang Darurat Republik Indonesia Nomor 12 Tahun 1951 tentang Mengubah \"Ordonnantie Tijdelijke Bijzondere Strafbepalingen\" (Stbl. 1948 No. 17) dan Undang-Undang RI Dahulu Nr 8 Tahun 1948",
                "nomor": "12",
                "bentuk": "Undang-Undang Darurat",
                "bentuk_singkat": "UU Darurat",
                "tahun": 1951,
                "tanggal_penetapan": "1951-09-01",
                "tanggal_pengundangan": "1951-09-04",
                "tanggal_berlaku": "1951-09-04",
                "sumber": "LN. 1951/No. 78",
                "status": "Berlaku",
                "alias": ["UU Darurat No. 12 Tahun 1951", "UU Darurat 12/1951", "UU Drt 12/1951"],
                "induk_alias": "UU Darurat Nomor 12 Tahun 1951",
                "jenis_perubahan": "induk",
                "doc_folder": "UU_Darurat_12_Tahun_1951",
                "relasi": {
                    "dicabut_sebagian_dengan": [
                        {
                            "id": "uu/2023/1",
                            "pasal": ["1", "2"],
                            "catatan": "Pasal 1 dan Pasal 2 dicabut dan dinyatakan tidak berlaku pada saat UU Nomor 1 Tahun 2023 tentang KUHP mulai berlaku.",
                        }
                    ],
                },
            },
            {
                "id": "permen-kp/2005/5",
                "label": "Permen KP Nomor 5 Tahun 2005",
                "url_sumber": "https://jdih.kkp.go.id/Homedev/DetailPeraturan/203",
                "judul": "Peraturan Menteri Kelautan dan Perikanan Nomor PER.05/MEN/2005 tentang Tindakan Karantina Ikan untuk Pengeluaran Media Pembawa Hama dan Penyakit Ikan Karantina",
                "nomor": "5",
                "bentuk": "Peraturan Menteri",
                "bentuk_singkat": "Permen",
                "tahun": 2005,
                "tanggal_penetapan": "2005-01-01",
                "tanggal_pengundangan": "2005-01-01",
                "tanggal_berlaku": "2005-01-01",
                "status": "Tidak Berlaku",
                "alias": ["Permen KP No. 5 Tahun 2005", "PER.05/MEN/2005", "Permen KP 5/2005", "Permen KP 05/2005"],
                "induk_alias": "Permen KP Nomor 5 Tahun 2005",
                "jenis_perubahan": "pelaksana",
                "doc_folder": "PERMEN_KELAUTAN_PERIKANAN_5_Tahun_2005",
                "relasi": {
                    "melaksanakan": ["uu/2004/31"],
                },
            },
            {
                "id": "permen-kp/2016/56",
                "label": "Permen KP Nomor 56 Tahun 2016",
                "bpk_id": 158644,
                "url_sumber": "https://peraturan.bpk.go.id/Details/158644/permen-kkp-no-56permen-kp2016-tahun-2016",
                "judul": "Peraturan Menteri Kelautan dan Perikanan Nomor 56/PERMEN-KP/2016 tentang Larangan Penangkapan dan/atau Pengeluaran Lobster, Kepiting, dan Rajungan dari Wilayah Negara Republik Indonesia",
                "nomor": "56",
                "bentuk": "Peraturan Menteri",
                "bentuk_singkat": "Permen",
                "tahun": 2016,
                "tanggal_penetapan": "2016-12-23",
                "tanggal_pengundangan": "2016-12-27",
                "tanggal_berlaku": "2016-12-27",
                "sumber": "BN. 2016/No. 1999",
                "status": "Tidak Berlaku",
                "alias": ["Permen KP No. 56 Tahun 2016", "Permen KKP 56/2016", "Permen KP 56/2016"],
                "induk_alias": "Permen KP Nomor 56 Tahun 2016",
                "jenis_perubahan": "pelaksana",
                "doc_folder": "PERMEN_KELAUTAN_PERIKANAN_56_Tahun_2016",
                "relasi": {
                    "melaksanakan": ["uu/2004/31", "uu/2009/45"],
                },
            },
        ],
    }


def main() -> None:
    stage_dir = Path(__file__).resolve().parent.parent
    out_path = stage_dir / "hasil" / "metadata_regulasi.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    data = build_metadata()
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] Metadata 6 regulasi tersimpan di: {out_path} ({len(data['peraturan'])} peraturan)")


if __name__ == "__main__":
    main()

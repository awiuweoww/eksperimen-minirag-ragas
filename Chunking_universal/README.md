# Chunking Universal

Folder ini berisi skrip dan hasil chunking dokumen regulasi dari `../Ekstraksi_mineru/hasil/*/content_list.json` menggunakan **UniversalLegalChunker v2.4.1** dengan standar:
- `target_tokens = 500`
- `max_tokens = 520` *(hard ceiling `cl100k_base`)*
- `overlap_tokens = 100`
- `auto_verify = True` *(7-point Automated Assertion Guard)*

## Struktur Folder

```text
Chunking_universal/
├── proses/
│   ├── universal_legal_chunker.py   # Engine UniversalLegalChunker v2.4.1
│   └── run_chunking.py              # Skrip batch chunking per dokumen
└── hasil/
    ├── ringkasan_chunking.json      # Rekap jumlah chunk & verifikasi semua dokumen
    └── <Nama_Dokumen>/              # Satu folder per dokumen regulasi
        ├── chunks.json              # Chunk terstruktur (metadata, hierarki, bbox, token)
        └── verification_report.json # Laporan 7-point Automated Assertion Guard
```

## Cara Menjalankan

```bash
cd Chunking_universal/proses
python3 run_chunking.py
```

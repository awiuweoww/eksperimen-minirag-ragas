# Indexing MiniRAG Hierarki 2-Lapis (Gemma 4:12B + BGE-M3)

Pipeline indexing **2-Lapis Hierarki** yang diadaptasi dari versi terbaru **`chatbot-regulasi-id` (v1.6.2 / `lapisan1_builder.py` v0.3.2 / `schema_manager.py` v1.2.1 / `prompts_layer2.py` v5.1.0-skema)** dengan struktur folder bertahap ala `7_indexing_regulasi_2lapis`.

## Struktur Tahapan

```text
Indexing_minirag_gemma4-12B_hierarki/
├── proses/
│   ├── shared/                           # Modul inti chatbot-regulasi-id (standalone)
│   ├── 1_metadata_regulasi/              # [CPU - SUDAH SELESAI] Metadata BPK & relasi 6 regulasi
│   │   ├── proses/build_metadata_regulasi.py
│   │   └── hasil/metadata_regulasi.json
│   ├── 2_graf_lapisan1_regulasi/         # [CPU - SUDAH SELESAI] Graf Lapisan 1 (3.780 nodes, 8.467 edges)
│   │   ├── proses/build_lapisan1.py
│   │   └── hasil/{lapisan1.json, lapisan1.graphml, jangkar.json}
│   ├── 3_persiapan_chunk_berjangkar/     # [CPU - SUDAH SELESAI] Injeksi jangkar L1 (594/645 chunks)
│   │   ├── proses/prepare_anchored_chunks.py
│   │   └── hasil/{ringkasan_jangkar.json, <Nama_Dokumen>/chunks_berjangkar.json}
│   ├── 4_indexing_lapisan2_minirag/      # [GPU A100] Ekstraksi norma Lapisan 2 (Gemma 4:12B)
│   │   ├── proses/index_layer2_gemma4.py
│   │   └── hasil/<Nama_Dokumen>/
│   └── 5_penautan_graf_gabungan/         # [GPU A100] Penautan L1 + L2 & Embedding BGE-M3
│       ├── proses/merge_and_embed_2lapis.py
│       └── hasil/laporan_gabungan.json
└── hasil/                                # Output final terpadu siap Inferensi & Evaluasi RAGAS
    ├── gabungan.graphml
    ├── graf_terpadu.json
    ├── kv_store_text_chunks.json
    ├── vdb_entities.json
    ├── vdb_chunks.json
    └── indexing_summary.json
```

## Cara Menjalankan Tahap 4 & 5 di HPC BRIN (Node A100, Job `35453`)

Tahap 1–3 sudah dijalankan dan terverifikasi. Setelah Gemma 3 flat selesai, jalankan Tahap 4 lalu Tahap 5 langsung di dalam job `35453`:

```bash
cd ~/eksperimen-minirag-ragas

nohup srun --jobid=35453 --overlap bash -c \
  "source ~/miniconda3/etc/profile.d/conda.sh && conda activate minirag && \
   python -u Indexing_minirag_gemma4-12B_hierarki/proses/4_indexing_lapisan2_minirag/proses/index_layer2_gemma4.py --ollama-host http://127.0.0.1:11437 --concurrency 8 && \
   python -u Indexing_minirag_gemma4-12B_hierarki/proses/5_penautan_graf_gabungan/proses/merge_and_embed_2lapis.py --ollama-host http://127.0.0.1:11437" \
  > Indexing_minirag_gemma4-12B_hierarki/hasil/indexing_hierarki_gemma4.log 2>&1 &

tail -f Indexing_minirag_gemma4-12B_hierarki/hasil/indexing_hierarki_gemma4.log
```

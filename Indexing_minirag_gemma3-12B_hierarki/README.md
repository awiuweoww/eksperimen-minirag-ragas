# Indexing MiniRAG Hierarki 2-Lapis (Gemma 3:12B + BGE-M3)

Pipeline indexing **2-Lapis Hierarki** varian **Gemma 3:12B** yang 100% *apple-to-apple* dengan `Indexing_minirag_gemma4-12B_hierarki` (berbasis `chatbot-regulasi-id` v1.6.2, metadata resmi 6 regulasi, Graf Lapisan 1 identik `3.780 Nodes | 8.469 Edges`, dan 594 chunk berjangkar).

## Struktur Tahapan

```text
Indexing_minirag_gemma3-12B_hierarki/
├── proses/
│   ├── shared/                           # Modul inti chatbot-regulasi-id (standalone)
│   ├── 1_metadata_regulasi/              # [CPU - SUDAH SELESAI] Metadata resmi 6 regulasi
│   ├── 2_graf_lapisan1_regulasi/         # [CPU - SUDAH SELESAI] Graf Lapisan 1 (3.780 nodes, 8.469 edges)
│   ├── 3_persiapan_chunk_berjangkar/     # [CPU - SUDAH SELESAI] Injeksi jangkar L1 (594/645 chunks)
│   ├── 4_indexing_lapisan2_minirag/      # [GPU A100] Ekstraksi norma Lapisan 2 (gemma3:12b)
│   │   ├── proses/index_layer2_gemma3.py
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

```bash
cd ~/eksperimen-minirag-ragas

nohup srun --jobid=35453 --overlap bash -c \
  "source ~/miniconda3/etc/profile.d/conda.sh && conda activate minirag && \
   python -u Indexing_minirag_gemma3-12B_hierarki/proses/4_indexing_lapisan2_minirag/proses/index_layer2_gemma3.py --ollama-host http://127.0.0.1:11437 --concurrency 8 && \
   python -u Indexing_minirag_gemma3-12B_hierarki/proses/5_penautan_graf_gabungan/proses/merge_and_embed_2lapis.py --ollama-host http://127.0.0.1:11437" \
  > Indexing_minirag_gemma3-12B_hierarki/hasil/indexing_hierarki_gemma3.log 2>&1 &

tail -f Indexing_minirag_gemma3-12B_hierarki/hasil/indexing_hierarki_gemma3.log
```

# Ekstraksi MinerU

Folder ini berisi skrip dan hasil ekstraksi dokumen PDF dari `../Dokumen_regulasi/` menggunakan **MinerU v4** di GPU HPC BRIN (SLURM).

## Struktur Folder

```text
Ekstraksi_mineru/
├── proses/
│   ├── extract_mineru.py          # Skrip batch ekstraksi & normalisasi output (GPU CUDA)
│   └── run_mineru_extract.sbatch  # Job SLURM HPC (BRIN MAHAMERU-AI)
└── hasil/
    ├── ringkasan_ekstraksi.json   # Rekap status & durasi semua PDF
    └── <Nama_PDF_Sumber>/         # Satu folder per file PDF di Dokumen_regulasi/
        ├── output.md              # Naskah teks lengkap format Markdown
        ├── content_list.json      # AST & bounding box layout MinerU
        └── origin.pdf             # Salinan PDF sumber
```

## Cara Menjalankan (HPC BRIN via SLURM)

Masuk ke folder `proses/` lalu submit job:
```bash
cd Ekstraksi_mineru/proses
sbatch run_mineru_extract.sbatch
```

*(Folder `logs/` sudah tersedia otomatis, dan dokumen yang sudah lengkap di `hasil/` seperti `UU_Nomor_31_Tahun_2004` dan `UU_Nomor_45_Tahun_2009` akan otomatis dilewati oleh `--skip-if-exists`.)*

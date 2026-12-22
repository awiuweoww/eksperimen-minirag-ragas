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

### Opsi A: Menggunakan Standby GPU A100 (`a100-long`) — Disarankan
1. Submit job standby A100 dari root repo:
   ```bash
   sbatch run_cluster_a100.sbatch
   ```
2. Pantau status hingga `ST = R`:
   ```bash
   squeue -u $USER
   ```
3. Jalankan ekstraksi MinerU di dalam job yang sedang standby (ganti `<JOBID>`):
   ```bash
   srun --jobid=<JOBID> --overlap bash -c "source ~/miniconda3/etc/profile.d/conda.sh && conda activate minirag && python Ekstraksi_mineru/proses/extract_mineru.py"
   ```

### Opsi B: Job SLURM Sekali Jalan (`a100-short`)
```bash
cd Ekstraksi_mineru/proses
sbatch run_mineru_extract.sbatch
```

*(Folder `logs/` sudah tersedia otomatis, dan dokumen yang sudah lengkap di `hasil/` seperti `UU_Nomor_31_Tahun_2004` dan `UU_Nomor_45_Tahun_2009` akan otomatis dilewati.)*

#!/usr/bin/env python3
# ==============================================================================
# Script Python: Pengelola Skema Relasi Regulasi & Parser Legislatif Dinamis
# File         : schema_manager.py
# Version      : 1.2.1
# Author       : Chandra Supriatna
# Description  : Adaptasi standalone dari chatbot-regulasi-id (v1.2.1).
#                Membaca skema_relasi_regulasi.yaml (SSOT), parsing amandemen
#                Lampiran II UU 12/2011, dan ekstraksi sanksi hukum Indonesia.
# ==============================================================================

import collections
import datetime
import logging
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set, Tuple

import yaml

logger = logging.getLogger(__name__)

ROMAN_NUMERALS: Set[str] = {"I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"}

# Pola baku perundang-undangan Indonesia (Lampiran II UU 12/2011) dengan toleransi variasi OCR
ANGKA_PREFIX_PATTERN = re.compile(r"^(?:[\(\[\{]?(\d+)[\)\]\}]?\.?|[a-z]\.|\-\s+|\•\s+)\s*")
HEADING_PATTERN = re.compile(r"^(?:Pasal|Pasa[l1I])\s+(\d+[A-Z]?|[IVX]+)\.?\s*$", re.IGNORECASE)
UBAH_PATTERN = re.compile(
    r"(?:Beberapa\s+)?ketentuan\s+(?:dalam\s+|pada\s+)?(?:ayat\s+\((\w+)\)\s+)?(?:Pasal|Pasa[l1I])\s+(\d+[A-Z]?)((?:\s*(?:,|dan)?\s*angka\s+\d+)*)"
    r"(?:\s+ayat\s+\(\w+\))?\s+.*?(?:di[\s\-]*ubah|d[i1]ubah|ditambah|dihapus\s+sehingga)",
    re.IGNORECASE,
)
SISIP_PATTERN = re.compile(
    r"(?:Di\s*antara|Diantara)\s+.*?disisipkan\s+.*?(?:yakni|yaitu)\s+(.+?)(?:,?\s+yang\s+berbunyi|\s+sehingga|:|$)",
    re.IGNORECASE,
)
HAPUS_PATTERN = re.compile(
    r"^(?:Ketentuan\s+)?(?:Pasal|Pasa[l1I])\s+(\d+[A-Z]?)\s+(?:di[\s\-]*hapus|d[i1]hapus)\.?$",
    re.IGNORECASE,
)
AYAT_PATTERN = re.compile(r"^\((\d+[a-z]?)\)\s+")
STOP_PATTERN = re.compile(r"^(?:Pasal|Pasa[l1I])\s+II\b", re.IGNORECASE)
REF_OTHER_PATTERN = re.compile(
    r"sebagaimana\s+dimaksud\s+dalam\s+(?:Pasal|Pasa[l1I])\s+(\d+[A-Z]?)(?:\s+ayat\s+\((\d+[a-z]?)\))?(?:\s+huruf\s+([a-z]))?",
    re.IGNORECASE,
)
REF_SAME_PATTERN = re.compile(r"sebagaimana\s+dimaksud\s+pada\s+ayat\s+\((\d+[a-z]?)\)", re.IGNORECASE)

# Pola sanksi hukum pidana dan administratif Indonesia toleran terhadap variasi teks OCR
CURRENCY_SANCTION_PATTERN = re.compile(
    r"(?:denda\s+paling\s+banyak|denda\s+sebesar|pidana\s+denda\s+paling\s+banyak|denda\s+paling\s+sedikit)\s+"
    r"((?:Rp\.?\s*[\d\.,]+|[\d\.,]+\s*(?:miliar|milyar|juta|triliun)\s*rupiah)(?:\s*\([^)]+?[^)]*?\))?)",
    re.IGNORECASE,
)
PRISON_SANCTION_PATTERN = re.compile(
    r"penjara\s+paling\s+lama\s+(\d+)\s*(?:\([^)]+?\))?\s*(tahun|bulan|hari)",
    re.IGNORECASE,
)
CONFINEMENT_SANCTION_PATTERN = re.compile(
    r"kurungan\s+paling\s+lama\s+(\d+)\s*(?:\([^)]+?\))?\s*(tahun|bulan|hari)",
    re.IGNORECASE,
)


def normalize_text_spacing(text: Any) -> str:
    """Normalisasi spasi putih ganda dan strip tanda petik."""
    return re.sub(r"\s+", " ", str(text).strip().strip('"').lower())


def date_day_before(iso_date: str) -> str:
    """Mengembalikan tanggal 1 hari sebelum tanggal ISO yyyy-mm-dd yang diberikan."""
    try:
        return (datetime.date.fromisoformat(iso_date) - datetime.timedelta(days=1)).isoformat()
    except (ValueError, TypeError):
        return ""


class RegulatorySchemaManager:
    """Pengelola Skema Relasi Regulasi berbasis berkas SSOT skema_relasi_regulasi.yaml."""

    _instance: Optional["RegulatorySchemaManager"] = None

    def __init__(self, schema_path: Optional[Path] = None) -> None:
        if schema_path is None:
            schema_path = Path(__file__).parent / "skema_relasi_regulasi.yaml"
        self.schema_path = schema_path
        self._schema_data: Dict[str, Any] = {}
        self._inverses: Dict[str, str] = {}
        self._load_schema()

    @classmethod
    def get_instance(cls, schema_path: Optional[Path] = None) -> "RegulatorySchemaManager":
        """Mendapatkan singleton instance dari RegulatorySchemaManager."""
        if cls._instance is None:
            cls._instance = cls(schema_path)
        return cls._instance

    def _load_schema(self) -> None:
        """Memuat berkas YAML dan menginisialisasi indeks relasi."""
        if not self.schema_path.exists():
            logger.warning("[SCHEMA_MANAGER] Berkas skema %s tidak ditemukan.", self.schema_path)
            return

        with open(self.schema_path, "r", encoding="utf-8") as f:
            self._schema_data = yaml.safe_load(f) or {}

        relations = self._schema_data.get("relations", {})
        for rel_name, rel_def in relations.items():
            if isinstance(rel_def, dict) and "invers" in rel_def:
                inv = rel_def["invers"]
                self._inverses[rel_name] = inv
                self._inverses[inv] = rel_name

    @property
    def raw_schema(self) -> Dict[str, Any]:
        """Akses data mentah YAML skema."""
        return self._schema_data

    @property
    def inverses(self) -> Dict[str, str]:
        """Peta nama relasi ke relasi inversnya."""
        return self._inverses

    def format_eli_id(self, bentuk_singkat: str, tahun: Any, nomor: Any) -> str:
        """Memformat ID ELI peraturan sesuai id_rules (e.g. uu/2004/31)."""
        b = str(bentuk_singkat).strip().lower().replace(" ", "").replace(".", "")
        return f"{b}/{tahun}/{nomor}"

    def format_pasal_id(
        self,
        induk_id: str,
        nomor: str,
        ayat: Optional[str] = None,
        huruf: Optional[str] = None,
        angka: Optional[str] = None,
    ) -> str:
        """Memformat ID Pasal Work lintas versi."""
        res = f"{induk_id}/pasal/{nomor}"
        if ayat:
            res += f"/ayat/{ayat}"
        if huruf:
            res += f"/huruf/{huruf}"
        if angka:
            res += f"/angka/{angka}"
        return res

    def format_versi_pasal_id(self, pasal_id: str, sumber_id: str) -> str:
        """Memformat ID VersiPasal (Expression) sesuai kaidah pasal_id@sumber_id."""
        return f"{pasal_id}@{sumber_id}"

    def format_peristiwa_id(self, pengubah_id: str, pasal_pengubah: str, angka: str) -> str:
        """Memformat ID PeristiwaPerubahan."""
        slug = str(pasal_pengubah).strip().lower().replace(" ", "/")
        return f"{pengubah_id}/{slug}/angka/{angka}"

    def format_chunk_id(self, sumber_id: str, chunk_index: int) -> str:
        """Memformat ID Chunk."""
        return f"{sumber_id}/chunk/{chunk_index:04d}"

    def get_layer2_entity_types(self) -> Dict[str, str]:
        """Mengambil tipe entitas Lapisan 2 dari definisi layer2.entity_types di YAML."""
        return self._schema_data.get("layer2", {}).get("entity_types", {})

    def get_layer2_norm_relations(self) -> Dict[str, Any]:
        """Mengambil relasi norma Lapisan 2 dari definisi layer2.relasi_norma di YAML."""
        return self._schema_data.get("layer2", {}).get("relasi_norma", {})


class GenericLegislativeParser:
    """Parser naskah amandemen perundang-undangan dinamis berbasis Lampiran II UU 12/2011."""

    def __init__(self, schema_mgr: Optional[RegulatorySchemaManager] = None) -> None:
        self.schema = schema_mgr or RegulatorySchemaManager.get_instance()

    def clean_paragraphs(self, file_path: Path | str) -> List[str]:
        """Membersihkan baris naskah markdown menjadi paragraf bersih."""
        path = Path(file_path)
        if not path.exists():
            return []
        text = path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
        lines = [line.strip() for line in text.split("\n")]
        # Hapus catchword, pemisah tabel, penanda halaman/watermark OCR, dan markup markdown
        paras: List[str] = []
        for raw_line in lines:
            if not raw_line:
                continue
            line = re.sub(r"^#+\s*", "", raw_line)
            line = re.sub(r"\s+", " ", line.replace("**", "").replace("__", "")).strip()
            if not line:
                continue
            # Filter baris titik-titik catchword (misal '... . . .')
            if re.match(r"^[^\n]{0,60}?\s\.\s\.\s\.\s*$", line):
                continue
            # Filter baris pemisah tabel Markdown (|---|---|)
            if re.match(r"^\|[\s\-\:\#\|]+\|$", line):
                continue
            # Filter penanda halaman OCR & watermark SK Setneg
            if re.match(r"^[\-\=\_]{3,}\s*(?:Page|Halaman|\d+)?\s*[\-\=\_]{3,}$", line, re.IGNORECASE):
                continue
            if re.match(r"^SK\s+No\s+[A-Z0-9\s]+$", line, re.IGNORECASE):
                continue
            # Filter baris gambar markdown/base64 OCR (mis. tanda tangan/stempel yang ikut ter-embed)
            if re.match(r"^!\[[^\]]*\]\([^)]*\)$", line):
                continue
            paras.append(line)
        return paras

    def detect_omnibus_target_slice(
        self,
        paras: List[str],
        induk_nomor: str,
        induk_tahun: str,
        induk_title: str = "",
    ) -> Tuple[Optional[int], Optional[int], str]:
        """Mendeteksi batas awal dan akhir klaster perubahan omnibus secara agnostik regulasi.
        
        Mencari pasal/paragraf pengubah omnibus yang menyasar nomor dan tahun UU induk target,
        serta menentukan titik potong sebelum klaster undang-undang berikutnya dimulai.
        """
        slice_start: Optional[int] = None
        slice_end: Optional[int] = None
        pasal_pengubah = "Pasal I"

        # Regex identifikasi awal klaster amandemen terhadap UU target
        # Contoh: "Pasal 27 Beberapa ketentuan dalam Undang-Undang Nomor 31 Tahun 2004..."
        target_pattern = re.compile(
            rf"(?:Pasal|Bagian|Paragraf)\s+(\d+|[IVX]+)[^\n]*?(?:Undang-Undang|Peraturan)[^\n]*?"
            rf"Nomor\s+{re.escape(str(induk_nomor))}\s+Tahun\s+{re.escape(str(induk_tahun))}",
            re.IGNORECASE,
        )

        # Regex deteksi pergantian ke undang-undang berikutnya di omnibus
        next_cluster_pattern = re.compile(
            r"(?:Pasal|Bagian|Paragraf)\s+(\d+|[IVX]+)[^\n]*?(?:Beberapa\s+ketentuan\s+dalam\s+)?"
            r"(?:Undang-Undang|Peraturan\s+Pemerintah)[^\n]*?Nomor\s+\d+\s+Tahun\s+\d+",
            re.IGNORECASE,
        )

        pasal_header_pattern = re.compile(r"^(?:Pasal|Bagian|Paragraf)\s+(\d+|[IVX]+)\b", re.IGNORECASE)

        for idx, p in enumerate(paras):
            if slice_start is None:
                if target_pattern.search(p):
                    slice_start = idx
                    m_head = pasal_header_pattern.search(p)
                    if m_head:
                        pasal_pengubah = f"Pasal {m_head.group(1)}"
            else:
                # Cari batas akhir klaster (muncul klaster pengubah UU berikutnya atau BAB baru)
                if next_cluster_pattern.search(p) or (
                    idx > slice_start + 5 and re.match(r"^BAB\s+[IVX]+", p, re.IGNORECASE)
                ):
                    slice_end = idx
                    break

        return slice_start, slice_end, pasal_pengubah

    def parse_amendment_paragraphs(
        self,
        paras: List[str],
        sumber_id: str,
        pasal_pengubah: str = "Pasal I",
    ) -> List[Dict[str, Any]]:
        """Mengekstrak peristiwa perubahan (ubah, sisip, hapus) dan naskah rumusannya."""
        events: List[Dict[str, Any]] = []
        i = 0
        last_angka = 0

        while i < len(paras):
            p = paras[i]
            if STOP_PATTERN.match(p):
                break

            body = ANGKA_PREFIX_PATTERN.sub("", p).strip()
            angka_m = ANGKA_PREFIX_PATTERN.match(p)
            angka = angka_m.group(1) if (angka_m and angka_m.group(1)) else str(last_angka + 1)

            kind: Optional[str] = None
            targets: List[str] = []
            angka_def: List[str] = []

            m_h = HAPUS_PATTERN.match(body)
            # Toleran terhadap awalan ketentuan / beberapa ketentuan / spasi OCR
            m_u = UBAH_PATTERN.search(body) if re.search(r"\bketentuan\b", body[:45], re.IGNORECASE) else None
            m_s = SISIP_PATTERN.search(body) if re.search(r"(?i)\bdi\s*antara\b", body[:35]) else None

            if m_h:
                kind, targets = "hapus", [m_h.group(1).upper()]
            elif m_u:
                kind, targets = "ubah", [m_u.group(2).upper()]
                angka_def = re.findall(r"angka\s+(\d+)", m_u.group(3) or "", re.IGNORECASE)
            elif m_s:
                kind, targets = "sisip", [t.upper() for t in re.findall(r"(?:Pasal|Pasa[l1I])\s+(\d+[A-Z]?)", m_s.group(1), re.IGNORECASE)]

            if not kind:
                i += 1
                continue

            last_angka = int(angka) if angka.isdigit() else last_angka + 1
            eid = self.schema.format_peristiwa_id(sumber_id, pasal_pengubah, str(angka))

            event_data = {
                "id": eid,
                "angka": str(angka),
                "jenis": kind,
                "kalimat": p,
                "pasal_pengubah": pasal_pengubah,
                "sasaran": targets,
                "angka_def": angka_def,
                "rumusan_pasal": collections.OrderedDict(),
            }

            if kind == "hapus":
                events.append(event_data)
                i += 1
                continue

            i += 1
            pending = list(targets)
            current_target: Optional[str] = None
            buf: collections.OrderedDict = collections.OrderedDict()

            while i < len(paras):
                q = paras[i]
                qb = ANGKA_PREFIX_PATTERN.sub("", q)

                # Cek batas butir amandemen berikutnya
                if (
                    STOP_PATTERN.match(q)
                    or HAPUS_PATTERN.match(qb)
                    or re.match(
                        r"(?i)(ketentuan\s+(ayat\s+\(\w+\)\s+)?pasal\s+\d+\w*\b.*(diubah|ditambah|dihapus)|di\s*antara\s+(pasal|bagian|paragraf)\b.*disisipkan)",
                        qb,
                    )
                ):
                    break

                h = HEADING_PATTERN.match(q)
                if h and h.group(1) not in ROMAN_NUMERALS:
                    current_target = h.group(1).upper()
                    pending = [t for t in pending if t != current_target]
                elif current_target is None and pending:
                    current_target = pending.pop(0)

                if current_target:
                    buf.setdefault(current_target, []).append(q)

                i += 1

            event_data["rumusan_pasal"] = buf
            events.append(event_data)

        return events


class GenericLegalSanctionExtractor:
    """Ekstraktor sanksi hukum pidana dan administratif Indonesia secara agnostik."""

    @staticmethod
    def extract_sanctions(text: str) -> Dict[str, Any]:
        """Mengekstrak nominal denda, pidana penjara/kurungan, dan sifat sanksi dari teks pasal."""
        res: Dict[str, Any] = {
            "denda": None,
            "penjara": None,
            "kurungan": None,
            "sifat": "DENDA_SAJA",
            "is_pidana": False,
        }

        if not text:
            return res

        m_denda = CURRENCY_SANCTION_PATTERN.search(text)
        if m_denda:
            res["denda"] = m_denda.group(1).strip()
            res["is_pidana"] = True

        m_penjara = PRISON_SANCTION_PATTERN.search(text)
        if m_penjara:
            res["penjara"] = f"{m_penjara.group(1)} {m_penjara.group(2)}"
            res["is_pidana"] = True

        m_kurungan = CONFINEMENT_SANCTION_PATTERN.search(text)
        if m_kurungan:
            res["kurungan"] = f"{m_kurungan.group(1)} {m_kurungan.group(2)}"
            res["is_pidana"] = True

        # Tentukan sifat sanksi
        has_badan = bool(res["penjara"] or res["kurungan"])
        has_denda = bool(res["denda"])

        if has_badan and has_denda:
            if re.search(r"\bdan/atau\b", text, re.IGNORECASE):
                res["sifat"] = "KUMULATIF_ALTERNATIF"
            elif re.search(r"\batau\b\s+(?:denda|pidana\s+denda)", text, re.IGNORECASE):
                res["sifat"] = "ALTERNATIF"
            else:
                res["sifat"] = "KUMULATIF"
        elif has_badan:
            res["sifat"] = "BADAN_SAJA"
        elif has_denda:
            res["sifat"] = "DENDA_SAJA"

        return res

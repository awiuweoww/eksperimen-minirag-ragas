#!/usr/bin/env python3
# ==============================================================================
# Script Python: Universal Legal Chunker v2.4.1 (520 Token, 100 Overlap)
# File         : universal_legal_chunker.py
# Version      : 2.4.1
# Author       : Chandra Supriatna
# Description  : Universal Legal Chunker v2.4.1 untuk Seluruh Naskah Regulasi
#                Perundang-undangan Indonesia. Menerapkan Strict JSON AST MinerU
#                (content_list.json), batas kuota token 512 (hard ceiling 520
#                cl100k_base), overlap 100 token, 100% verbatim coverage,
#                Zero-Tolerance 7-point Automated Assertion Guard, serta
#                preservasi koordinat visual bounding box multi-halaman.
# Changelog    :
#   - 2.4.0 (16-11-2026): Penegakan batas token multi-tingkat (Tier 1 & Tier 2).
#   - 2.4.1 (17-11-2026): Penyesuaian default overlap_tokens menjadi 100 token.
# ==============================================================================

import os
import sys
import re
import json
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple

import tiktoken

class ChunkAssertionError(Exception):
    """Exception yang dinaikkan ketika Automated Assertion Guard menemukan anomali atau cacat chunking."""
    pass

class UniversalLegalChunker:
    def __init__(
        self,
        target_tokens: int = 500,
        max_tokens: int = 520,
        overlap_tokens: int = 100,
        include_clause_detail: bool = False,
        auto_verify: bool = True
    ):
        self.target_tokens = target_tokens
        self.max_tokens = max_tokens
        self.overlap_tokens = overlap_tokens
        self.include_clause_detail = include_clause_detail
        self.auto_verify = auto_verify
        self.enc = tiktoken.get_encoding("cl100k_base")
        self.last_verification_report = None

    @staticmethod
    def normalize_unicode_and_spaces(text: str) -> str:
        """Menghilangkan karakter unicode tak terlihat (NBSP, ZWSP, soft hyphen) & smart quotes."""
        text = text.replace("\xa0", " ").replace("\u200b", "").replace("\xad", "")
        text = text.replace("\u2018", "'").replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
        text = text.replace("\u2013", "-").replace("\u2014", "-")
        return text

    def clean_text(self, text: str) -> str:
        """
        Membersihkan artefak OCR (blob base64, nomor halaman fisik, running footer putusan,
        dan running header Lembaran Negara yang berdiri sendiri).
        PENTING: Tidak memotong atau menghapus rujukan perundang-undangan substantif di dalam teks!
        """
        text = re.sub(r"\r\n", "\n", text)
        text = re.sub(r"!\[.*?\]\(data:image/[^)]+\)", "", text)
        text = re.sub(r"!\[.*?\]\([^)]+\)", "", text)
        text = re.sub(r"data:image/[a-zA-Z]+;base64,[A-Za-z0-9+/=]+", "", text)
        text = re.sub(r"(?m)^\s*-\s*\d+\s*-\s*$", "", text)
        text = re.sub(r"(?m)^\s*Halaman\s+\d+\s+dari\s+\d+\s+Putusan\s+Nomor[^\n]*\s*$", "", text, flags=re.IGNORECASE)
        text = re.sub(
            r"(?m)^\s*(?:\*\*)?(?:LEMBARAN\s+NEGARA|TAMBAHAN\s+LEMBARAN\s+NEGARA)\s+(?:REPUBLIK\s+INDONESIA\s+)?(?:TAHUN\s+\d+\s+)?(?:NOMOR|NO\.?)\s*\d+(?:\*\*)?\s*$",
            "",
            text,
            flags=re.IGNORECASE
        )
        text = re.sub(r"(?m)^\s*(?:www\.djpp\.[^\n]+|https?://[^\n]+)\s*$", "", text, flags=re.IGNORECASE)
        text = re.sub(r"(?m)^\s*(?:\*\*)?[A-Za-z0-9\s.,:()\-]{1,50}\s*(?:\.\s*\.\s*\.|\.\.\.|…)(?:\*\*)?\s*$", "", text)
        text = self.normalize_unicode_and_spaces(text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()

    def extract_document_metadata(self, text: str, fallback_title: str = None) -> dict:
        """Mengekstrak identitas kanonik dokumen hukum dari teks pembuka secara adaptif."""
        raw_head = text[:2500]
        cleaned_head = re.sub(r"[#*_]+", " ", raw_head)
        cleaned_head = re.sub(r"\s+", " ", cleaned_head).strip()

        konsiderans_idx = cleaned_head.lower().find("menimbang")
        head_for_title = cleaned_head[:konsiderans_idx] if konsiderans_idx != -1 else cleaned_head[:1000]

        m_tentang = re.search(r"(?i)\bTENTANG\s+(.+?)(?=\s+(?:DENGAN\s+RAHMAT|PRESIDEN|MENIMBANG|\n|$))", cleaned_head)
        subject_title = m_tentang.group(1).strip().title() if m_tentang else ""

        reg_pattern = (
            r"(?i)(UNDANG-UNDANG\s+DARURAT|UNDANG-UNDANG|PERATURAN\s+PEMERINTAH\s+PENGGANTI\s+UNDANG-UNDANG|"
            r"PERATURAN\s+PEMERINTAH|PERATURAN\s+PRESIDEN|PERATURAN\s+MENTERI[^\n*#]+?|PERATURAN\s+DAERAH[^\n*#]+?)\s+"
            r"(?:REPUBLIK\s+INDONESIA\s+)?"
            r"(?:NOMOR|NO\.?)\s*([0-9A-Za-z/.-]+)\s+TAHUN\s+(\d{4})"
        )
        m = re.search(reg_pattern, head_for_title)
        if not m:
            m = re.search(reg_pattern, cleaned_head)

        if m:
            jenis_raw = m.group(1).strip()
            nomor = m.group(2).strip()
            tahun = m.group(3).strip()
            
            jenis_lower = jenis_raw.lower()
            if "darurat" in jenis_lower:
                prefix = "UU Darurat"
            elif "pengganti" in jenis_lower or "perpu" in jenis_lower:
                prefix = "Perpu"
            elif "undang-undang" in jenis_lower:
                prefix = "UU"
            elif "pemerintah" in jenis_lower:
                prefix = "PP"
            elif "presiden" in jenis_lower:
                prefix = "Perpres"
            elif "menteri" in jenis_lower:
                prefix = "Permen"
            elif "daerah" in jenis_lower:
                prefix = "Perda"
            else:
                prefix = jenis_raw.title()
                
            canonical_title = f"{prefix} Nomor {nomor} Tahun {tahun}"
            return {
                "doc_type": prefix,
                "number": nomor,
                "year": tahun,
                "doc_subject": subject_title,
                "canonical_title": canonical_title
            }

        if fallback_title:
            return {
                "doc_type": "Dokumen Regulasi",
                "number": "",
                "year": "",
                "doc_subject": subject_title,
                "canonical_title": fallback_title
            }
            
        return {
            "doc_type": "Dokumen Regulasi",
            "number": "",
            "year": "",
            "doc_subject": subject_title,
            "canonical_title": "Regulasi Republik Indonesia"
        }

    def is_cross_reference(self, text: str, match_start: int) -> bool:
        """Memeriksa apakah penyebutan 'Pasal X' adalah rujukan silang norma, bukan deklarasi pasal."""
        prefix = text[max(0, match_start - 65):match_start].lower()
        cross_ref_triggers = [
            "sebagaimana dimaksud dalam",
            "sebagaimana dimaksud pada",
            "berdasarkan ketentuan",
            "berdasarkan",
            "sesuai dengan ketentuan",
            "sesuai dengan",
            "pada",
            "dalam",
            "dan",
            "serta",
            "atau",
            "jo.",
            "juncto",
            "melanggar",
            "pelanggaran terhadap"
        ]
        return any(trig in prefix for trig in cross_ref_triggers)

    def is_bare_heading(self, text: str) -> bool:
        """Mengecek apakah baris murni berupa heading/pengantar tanpa klausul isi substantif."""
        t = text.strip()
        lines = [l.strip() for l in t.split("\n") if l.strip()]
        if not lines:
            return False

        def _is_single_heading(line: str) -> bool:
            if re.match(r"^(?:##\s*|#\s*|\*\*)?\s*(?:BAB\s+[IVXLCDM]+|Pasal\s+\d+[a-zA-Z]?|PASAL\s+[IVXLCDM]+|Bagian\s+|Paragraf\s+|Angka\s+\d+|Ayat\s+\(\d+[a-z]?\))(?:[\s.*…\-]*)?$", line, re.I):
                if not re.search(r"(?i)\bpasal\s+demi\s+pasal\b", line):
                    return True
            if re.match(r"^(?:\*\*)?\d+\.\s*Ketentuan\s+Pasal\s+\d+[a-zA-Z]?\s+diubah[^\n]*:?(?:\*\*)?$", line, re.I):
                return True
            if re.match(r"^(?:\*\*)?Di antara\s+Pasal\s+\d+[^\n]+?disisipkan[^\n]*:?(?:\*\*)?$", line, re.I):
                return True
            if re.match(r"^(?:\*\*)?\d+\.\s*Ketentuan\s+Pasal\s+\d+[a-zA-Z]?\s+dihapus[^\n]*:?(?:\*\*)?$", line, re.I):
                return True
            return False

        return all(_is_single_heading(l) for l in lines)

    def detect_clause_marker(self, p: str) -> Tuple[Optional[str], Any]:
        """Mendeteksi apakah paragraf merupakan unit klausul bernomor (Ayat, Angka Definisi, atau Huruf)."""
        t = p.strip()
        m_ayat = re.match(r"^(?:\*\*)?\((\d+)\)", t)
        if m_ayat:
            return "Ayat", int(m_ayat.group(1))
            
        m_angka = re.match(r"^(?:\*\*)?(\d+)\.\s+", t)
        if m_angka:
            return "Angka", int(m_angka.group(1))
            
        m_huruf = re.match(r"^(?:\*\*)?([a-z])\.\s+", t)
        if m_huruf:
            return "Huruf", m_huruf.group(1)
            
        return None, None

    _CROSS_REF_AFTER_PASAL_RE = re.compile(
        r"^(?:"
        r"tersebut|ini|itu|di\s+atas|di\s+bawah|yang|sebagaimana|dimaksud|"
        r"berlaku|menyatakan|mengatur|menyebutkan|menentukan|menetapkan|"
        r"mewajibkan|melarang|memberikan|telah|sudah|masih|tetap|dihapus|"
        r"diubah|diganti|disisipkan|ditambah|tidak|hanya|juga|dan|atau|serta|"
        r"sampai|hingga|jo\.?|juncto"
        r")\b",
        re.I,
    )

    @classmethod
    def _extract_pasal_declaration(cls, text: str, in_penjelasan: bool = False) -> Optional[str]:
        """
        Mengekstrak nama Pasal ('Pasal 116', 'Pasal 66A', 'Pasal II') apabila paragraf
        membuka deklarasi pasal baru (termasuk blok heading + isi yang menyatu dari MinerU),
        sambil menolak kalimat rujukan silang seperti 'Pasal 116 tersebut ...'.
        """
        if not text:
            return None
        stripped = text.strip()

        m_arab = re.match(
            r"^\s*(?:(?:#{1,6}|\*{1,2}|_{1,2})\s*)*(?:Angka\s+\d+\s+)?(?:Pasal|PASAL)\s+(\d+)\s*([a-zA-Z])?\b",
            stripped,
            re.I,
        )
        if m_arab:
            p_num = m_arab.group(1)
            p_sfx = (m_arab.group(2) or "").upper()
            rest = stripped[m_arab.end():]
            rest_line1 = rest.split("\n", 1)[0]
            after_punct = re.sub(r"^(?:\*\*|\*|__|[.,:;\-—…,])+\s*", "", rest_line1).strip()

            if after_punct:
                if cls._CROSS_REF_AFTER_PASAL_RE.match(after_punct):
                    return None
                m_ayat_prose = re.match(
                    r"^ayat\s*\(\d+[a-z]?\)\s+(?!cukup\s+jelas\b|yang\s+dimaksud\b)(.+)$",
                    after_punct,
                    re.I,
                )
                if m_ayat_prose and not in_penjelasan:
                    return None
                if not in_penjelasan and not after_punct.startswith("("):
                    first_ch = after_punct[0]
                    if first_ch.islower() and not re.match(r"^(?:cukup\s+jelas|ayat|huruf|angka)\b", after_punct, re.I):
                        return None

            return f"Pasal {p_num}{p_sfx}"

        m_rom = re.match(
            r"^\s*(?:(?:#{1,6}|\*{1,2}|_{1,2})\s*)*(?:Angka\s+\d+\s+)?(?:PASAL|Pasal)\s+(I{1,3}|IV|V|VI{0,3}|IX|X|XI{0,3}|XII)\b(?!\s*demi)(?:[\s.*…\-:]*)?(?:\n|$)",
            stripped,
        )
        if m_rom:
            return f"Pasal {m_rom.group(1).upper()}"

        return None

    @staticmethod
    def _detect_penjelasan_boundary(text: str) -> Optional[str]:
        """Mendeteksi batas masuk bagian Penjelasan secara tangguh (heading markdown, spasi OCR, & Pasal demi Pasal)."""
        strip_md = re.sub(r"^\s*(?:#{1,6}\s*|\*{1,2}|_{1,2})+", "", text).strip()
        strip_md = re.sub(r"(?:\*{1,2}|_{1,2})+\s*$", "", strip_md).strip()
        p_lower = strip_md.lower()
        compact_alpha = re.sub(r"[^a-z]", "", p_lower)

        if re.match(r"^(?:(?:II|2)\.?\s*)?PASAL\s+DEMI\s+PASAL\b", strip_md, re.I):
            return "Penjelasan Pasal demi Pasal"

        if (
            re.match(r"^(?:PENJELASAN\s+ATAS|PENJELASAN\s+UMUM|PENJELASAN\b)", strip_md, re.I)
            or compact_alpha == "penjelasan"
            or "penjelasan atas undang-undang" in p_lower
            or "penjelasan atas peraturan" in p_lower
            or re.match(r"^(?:(?:I|1)\.?\s*)?PENJELASAN\s+UMUM\b", strip_md, re.I)
        ):
            return "Penjelasan Umum"

        return None

    def _split_merged_pasal_blocks(self, text: str) -> List[str]:
        """
        Memisahkan blok teks tunggal dari MinerU yang menggabungkan beberapa deklarasi Pasal
        sekaligus (misalnya kolom 'Pasal 269\\nCukup jelas.\\nPasal 270\\nCukup jelas.' atau
        inline 'Pasal 66A Cukup jelas. Pasal 66B Cukup jelas.') tanpa memotong rujukan silang.
        """
        if not text or not text.strip():
            return []

        # 1. Konversi pola inline setelah 'Cukup jelas.' yang langsung disambung 'Pasal N' menjadi baris baru
        normalized = re.sub(
            r"(?i)(cukup\s+jelas\.)\s+(?=(?:(?:#{1,6}|\*{1,2})\s*)*(?:Pasal|PASAL)\s+\d+[a-zA-Z]?\b)",
            r"\1\n",
            text.strip(),
        )
        inline_split = [normalized]

        segments: List[str] = []
        for chunk_str in inline_split:
            lines = chunk_str.split("\n")
            if len(lines) <= 1:
                if chunk_str.strip():
                    segments.append(chunk_str.strip())
                continue

            curr_lines: List[str] = [lines[0]]
            for ln in lines[1:]:
                ln_strip = ln.strip()
                if not ln_strip:
                    curr_lines.append(ln)
                    continue

                is_new_section = bool(self._detect_penjelasan_boundary(ln_strip))
                is_new_pasal = bool(self._extract_pasal_declaration(ln_strip, in_penjelasan=True))

                if is_new_section or is_new_pasal:
                    prev_joined = "\n".join(curr_lines).rstrip()
                    # Jangan pecah apabila baris sebelumnya hanya bare heading ('Angka 14', 'BAB I')
                    # atau menggantung pada kata rujukan silang ('sebagaimana dimaksud dalam\nPasal 116')
                    if (
                        prev_joined
                        and not self.is_bare_heading(prev_joined)
                        and not self.is_cross_reference(prev_joined + " ", len(prev_joined) + 1)
                    ):
                        segments.append(prev_joined.strip())
                        curr_lines = [ln]
                        continue

                curr_lines.append(ln)

            tail = "\n".join(curr_lines).strip()
            if tail:
                segments.append(tail)

        return [s for s in segments if s]

    def detect_hierarchy(self, p: str, p_idx: int, all_paragraphs: list, current_state: dict) -> dict:
        """Melacak hierarki hukum (Bagian Dokumen, BAB, Bagian, dan Pasal Aktif) secara deterministik."""
        new_state = dict(current_state)
        p_lower = p.lower()

        # 1. Deteksi Bagian Penjelasan (termasuk heading markdown/OCR & PASAL DEMI PASAL langsung)
        penj_boundary = self._detect_penjelasan_boundary(p)
        if penj_boundary and not new_state.get("is_penjelasan", False):
            new_state["is_penjelasan"] = True
            new_state["section"] = "Penjelasan"
            new_state["pasal"] = penj_boundary
            new_state["bab"] = None
            new_state["bagian"] = None
            return new_state

        if new_state.get("is_penjelasan", False):
            if re.search(r"(?i)\bpasal\s+demi\s+pasal\b", p):
                new_state["pasal"] = "Penjelasan Pasal demi Pasal"
                return new_state

            pasal_decl = self._extract_pasal_declaration(p, in_penjelasan=True)
            if pasal_decl and not self.is_cross_reference(p, 0):
                new_state["pasal"] = f"Penjelasan {pasal_decl}"
                return new_state

            if re.match(r"^(?:##\s*|#\s*|\*\*\s*)?Angka\s+\d+\s*$", p.strip(), re.I):
                if p_idx + 1 < len(all_paragraphs):
                    next_pasal = self._extract_pasal_declaration(all_paragraphs[p_idx + 1], in_penjelasan=True)
                    if next_pasal:
                        new_state["pasal"] = f"Penjelasan {next_pasal}"
                        return new_state
            return new_state

        # 2. Deteksi Pembukaan & Konsiderans
        if new_state.get("section") == "Pembukaan":
            if any(k in p_lower for k in [
                "menimbang :", "menimbang:", "menimbang",
                "mengingat :", "mengingat:", "mengingat",
                "memutuskan :", "memutuskan:", "menetapkan :"
            ]):
                new_state["section"] = "Pembukaan & Konsiderans"
                new_state["pasal"] = "Pembukaan & Konsiderans"
                return new_state

        # 3. Deteksi BAB
        m_bab = re.search(r"(?m)^\s*(?:##|#|\*\*)\s*(BAB\s+[IVXLCDM]+)(?:\*\*)?\s*$", p, re.IGNORECASE)
        if m_bab:
            bab_num = m_bab.group(1).upper()
            bab_title = ""
            if p_idx + 1 < len(all_paragraphs):
                p_next = all_paragraphs[p_idx + 1]
                if not re.search(r"pasal|bagian|paragraf|\.\s*\.\s*\.", p_next, re.I):
                    clean_title = re.sub(r"[#*_]+", " ", p_next).strip().title()
                    bab_title = f" {clean_title}"
            new_state["bab"] = f"{bab_num}{bab_title}".strip()
            new_state["section"] = "Batang Tubuh"
            if new_state.get("pasal") == "Pembukaan & Konsiderans":
                new_state["pasal"] = "Umum"
            return new_state
        else:
            m_bab_single = re.search(r"(?m)^\s*(?:##|#|\*\*)\s*(BAB\s+[IVXLCDM]+[^\n*#]*)", p, re.IGNORECASE)
            if m_bab_single:
                raw_bab = re.sub(r"[\*_#]", "", m_bab_single.group(1)).strip()
                new_state["bab"] = raw_bab
                new_state["section"] = "Batang Tubuh"
                if new_state.get("pasal") == "Pembukaan & Konsiderans":
                    new_state["pasal"] = "Umum"
                return new_state
            elif re.search(r"(?m)^\s*(?:\*\*)?BAB\s+([IVXLCDM]+)(?:[\s.*…\-]*)?(?:\*\*)?\s*$", p, re.I):
                m_cb = re.search(r"(?m)^\s*(?:\*\*)?BAB\s+([IVXLCDM]+)", p, re.I)
                new_state["bab"] = f"BAB {m_cb.group(1).upper()}"
                new_state["section"] = "Batang Tubuh"
                if new_state.get("pasal") == "Pembukaan & Konsiderans":
                    new_state["pasal"] = "Umum"
                return new_state

        # 4. Deteksi BAGIAN
        m_bagian = re.search(r"(?m)^\s*(?:##|#|\*\*)\s*(Bagian\s+(?:Ke[a-z]+|[0-9]+)[^\n*#]*)", p, re.IGNORECASE)
        if m_bagian:
            raw_bag = re.sub(r"[\*_#]", "", m_bagian.group(1)).strip()
            new_state["bagian"] = raw_bag

        # 5. Deteksi PASAL DEKLARASI
        m_ubah = re.search(r"(?:(?:\*\*)?\d+\.\s*)?Ketentuan\s+(?:Pasal|PASAL)\s+(\d+)\s*([a-zA-Z])?\s+diubah", p, re.I)
        if m_ubah:
            p_num = m_ubah.group(1)
            p_sfx = (m_ubah.group(2) or "").upper()
            new_state["pasal"] = f"Pasal {p_num}{p_sfx}"
            new_state["section"] = "Batang Tubuh"
            return new_state
            
        m_sisip = re.search(r"disisipkan[^\n.]+?yakni\s+(?:Pasal|PASAL)\s+(\d+)\s*([a-zA-Z])?", p, re.I)
        if m_sisip:
            p_num = m_sisip.group(1)
            p_sfx = (m_sisip.group(2) or "").upper()
            new_state["pasal"] = f"Pasal {p_num}{p_sfx}"
            new_state["section"] = "Batang Tubuh"
            return new_state

        m_hapus = re.search(r"(?:(?:\*\*)?\d+\.\s*)?Ketentuan\s+(?:Pasal|PASAL)\s+(\d+)\s*([a-zA-Z])?\s+dihapus", p, re.I)
        if m_hapus:
            p_num = m_hapus.group(1)
            p_sfx = (m_hapus.group(2) or "").upper()
            new_state["pasal"] = f"Pasal {p_num}{p_sfx}"
            new_state["section"] = "Batang Tubuh"
            return new_state

        pasal_decl = self._extract_pasal_declaration(p, in_penjelasan=False)
        if pasal_decl:
            new_state["pasal"] = pasal_decl
            new_state["section"] = "Batang Tubuh"
            return new_state

        return new_state

    def get_chunk_starting_state(self, paras_list: list) -> Tuple[str, Optional[str], str]:
        """Mengambil pasal, BAB, dan rincian klausul awal dari paragraf substantif pertama."""
        substantive_paras = []
        for item in paras_list:
            p_text = item[0]
            p_state = item[1]
            if not re.search(r"\.\s*\.\s*\.(?:\*\*)?\s*$", p_text):
                substantive_paras.append((p_text, p_state))
                
        if not substantive_paras:
            substantive_paras = paras_list
            
        start_pasal = substantive_paras[0][1].get("pasal", "Umum")
        start_bab = substantive_paras[0][1].get("bab")
        clause_range = ""
        
        same_pasal_paras = [p[0] for p in substantive_paras if p[1].get("pasal") == start_pasal]
        
        ayat_nums = []
        for p in same_pasal_paras:
            c_type, val = self.detect_clause_marker(p)
            if c_type == "Ayat":
                ayat_nums.append(val)
        if ayat_nums:
            if ayat_nums[0] == ayat_nums[-1]:
                clause_range = f"(Ayat {ayat_nums[0]})"
            else:
                clause_range = f"(Ayat {ayat_nums[0]} s.d. {ayat_nums[-1]})"
        else:
            if "pasal 1" in start_pasal.lower():
                angka_nums = []
                for p in same_pasal_paras:
                    c_type, val = self.detect_clause_marker(p)
                    if c_type == "Angka":
                        angka_nums.append(val)
                if angka_nums:
                    if angka_nums[0] == angka_nums[-1]:
                        clause_range = f"(Definisi Angka {angka_nums[0]})"
                    else:
                        clause_range = f"(Definisi Angka {angka_nums[0]} s.d. {angka_nums[-1]})"
            else:
                huruf_vals = []
                for p in same_pasal_paras:
                    c_type, val = self.detect_clause_marker(p)
                    if c_type == "Huruf":
                        huruf_vals.append(val)
                if huruf_vals:
                    if huruf_vals[0] == huruf_vals[-1]:
                        clause_range = f"(Huruf {huruf_vals[0]})"
                    else:
                        clause_range = f"(Huruf {huruf_vals[0]} s.d. {huruf_vals[-1]})"
                        
        return start_pasal, start_bab, clause_range

    def build_chunk_header(self, canonical_title: str, curr_paras_state: list) -> Tuple[str, str, str]:
        """Membangun header regulasi kanonik berdasarkan paragraf pembuka di awal chunk."""
        if not curr_paras_state:
            return f"{canonical_title}\n\n", "Umum", ""
            
        start_pasal, start_bab, clause_range = self.get_chunk_starting_state(curr_paras_state)

        if "pembukaan" in start_pasal.lower():
            header = f"{canonical_title} | Pembukaan & Konsiderans\n\n"
            return header, "Pembukaan & Konsiderans", ""
            
        if "penjelasan" in start_pasal.lower():
            header = f"{canonical_title} | {start_pasal}\n\n"
            return header, start_pasal, ""

        pasal_display = f"{start_pasal} {clause_range}".strip() if (self.include_clause_detail and clause_range) else start_pasal

        if start_bab:
            header = f"{canonical_title} | {start_bab} | {pasal_display}\n\n"
            return header, start_pasal, clause_range

        header = f"{canonical_title} | {pasal_display}\n\n"
        return header, start_pasal, clause_range

    @staticmethod
    def _collect_covered_pasals(curr_paras: list, fallback: str) -> list[str]:
        distinct = []
        for cp in curr_paras:
            p_pas = cp[1].get("pasal")
            if p_pas and p_pas not in distinct and p_pas not in ["Umum", "Pembukaan & Konsiderans"]:
                distinct.append(p_pas)
        return distinct if distinct else [fallback]

    @staticmethod
    def _html_table_to_markdown(html_str: str) -> str:
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", html_str, re.I | re.S)
        if not rows:
            return re.sub(r"<[^>]+>", " ", html_str).strip()
        md_rows = []
        for row in rows:
            cells = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.I | re.S)
            clean_cells = [re.sub(r"<[^>]+>", " ", c).strip() for c in cells]
            if clean_cells:
                md_rows.append("| " + " | ".join(clean_cells) + " |")
        if len(md_rows) >= 1:
            col_count = len(re.findall(r"<t[dh][^>]*>", rows[0], re.I))
            if col_count > 0:
                divider = "| " + " | ".join(["---"] * col_count) + " |"
                md_rows.insert(1, divider)
        return "\n".join(md_rows)

    @staticmethod
    def _extract_text_from_node(c) -> str:
        if c is None:
            return ""
        if isinstance(c, str):
            return c
        if isinstance(c, list):
            return "".join(UniversalLegalChunker._extract_text_from_node(x) for x in c)
        if isinstance(c, dict):
            return UniversalLegalChunker._extract_text_from_node(c.get("content", c.get("text", "")))
        return ""

    def parse_content_list(self, json_source: Any) -> List[Dict[str, Any]]:
        """
        Mengekstrak blok teks semantik beserta metadata halaman dan bounding box
        dari MinerU content_list.json AST.
        """
        if isinstance(json_source, (str, Path)):
            if os.path.exists(str(json_source)):
                with open(json_source, "r", encoding="utf-8") as f:
                    data = json.load(f)
            else:
                data = json.loads(str(json_source))
        else:
            data = json_source

        raw_blocks = []
        if isinstance(data, dict):
            if "pages" in data:
                for page in data["pages"]:
                    p_idx = page.get("page_idx", 0)
                    for b in page.get("blocks", []):
                        b_copy = dict(b)
                        b_copy["page_idx"] = p_idx
                        raw_blocks.append(b_copy)
            elif "blocks" in data:
                raw_blocks = data["blocks"]
        elif isinstance(data, list):
            raw_blocks = data

        cleaned_blocks = []
        for i, b in enumerate(raw_blocks):
            b_type = b.get("type", "")
            page_idx = b.get("page_idx", 0)
            raw_box = b.get("bbox")
            box_dict = None
            if raw_box and isinstance(raw_box, (list, tuple)) and len(raw_box) == 4:
                try:
                    box_dict = {
                        "l": float(raw_box[0]),
                        "t": float(raw_box[1]),
                        "r": float(raw_box[2]),
                        "b": float(raw_box[3]),
                    }
                except (ValueError, TypeError):
                    box_dict = None

            if b_type == "table":
                html_table = b.get("html", "")
                txt = self._html_table_to_markdown(html_table) if html_table else self._extract_text_from_node(b).strip()
                if txt:
                    cleaned_blocks.append({
                        "text": self.normalize_unicode_and_spaces(txt),
                        "page": page_idx + 1,
                        "box": box_dict
                    })
                continue

            if b_type in ["page_number", "footer", "aside_text", "image"]:
                continue

            txt = self._extract_text_from_node(b).strip()
            if not txt:
                continue

            if re.match(r"^(?:www\.djpp\.[^\n]+|https?://[^\n]+)$", txt, re.I):
                continue
            if re.match(r"^(?:PRESIDEN(?:\s+REPUBLIK\s+INDONESIA)?|\d+|[a-zA-Z])$", txt):
                continue
            if re.match(r"^(?:LEMBARAN\s+NEGARA|TAMBAHAN\s+LEMBARAN\s+NEGARA)[^\n]*$", txt, re.I):
                continue
            if re.search(r"(?:\.\s*\.\s*\.|\.\.\.|…)$", txt):
                continue

            if b_type == "header":
                is_structural_header = bool(
                    re.match(r"^(?:BAB\s+[IVXLCDM]+|Pasal\s+\d+|Bagian\s+|Paragraf\s+)", txt, re.I)
                    or self._detect_penjelasan_boundary(txt)
                )
                if is_structural_header:
                    next_txt = ""
                    if i + 1 < len(raw_blocks):
                        next_txt = self._extract_text_from_node(raw_blocks[i+1]).strip()
                    if next_txt == txt:
                        continue
                    cleaned_blocks.append({
                        "text": txt,
                        "page": page_idx + 1,
                        "box": box_dict
                    })
                continue

            cleaned_blocks.append({
                "text": txt,
                "page": page_idx + 1,
                "box": box_dict
            })

        return cleaned_blocks

    def _split_text_to_safe_units(self, text: str, max_unit_tokens: int = 360) -> List[str]:
        """
        Memecah teks panjang secara bertingkat (kalimat -> klausa -> kata)
        sehingga setiap unit teks dijamin <= max_unit_tokens, dengan mempertahankan
        integritas verbatim 100%.
        """
        t_tok = len(self.enc.encode(text))
        if t_tok <= max_unit_tokens:
            return [text]

        # Tingkat 1: Pecah berdasarkan akhir kalimat (. atau ;)
        sentences = re.split(r"(?<=[.;])\s+", text)
        step1_units = []
        for s in sentences:
            if not s.strip():
                continue
            if len(self.enc.encode(s)) <= max_unit_tokens:
                step1_units.append(s)
            else:
                # Tingkat 2: Pecah berdasarkan klausa (koma, titik dua, baris baru)
                clauses = re.split(r"(?<=[,:\n])\s+", s)
                curr_clause = []
                curr_len = 0
                for cl in clauses:
                    if not cl.strip():
                        continue
                    cl_tok = len(self.enc.encode(cl))
                    if cl_tok > max_unit_tokens:
                        # Flush klausa berjalan bila ada
                        if curr_clause:
                            step1_units.append(" ".join(curr_clause))
                            curr_clause = []
                            curr_len = 0
                        # Tingkat 3: Pecah berbasis kata (word-level chunking)
                        words = cl.split()
                        w_group = []
                        w_len = 0
                        for w in words:
                            wt = len(self.enc.encode(w + " "))
                            if w_len + wt > max_unit_tokens and w_group:
                                step1_units.append(" ".join(w_group))
                                w_group = [w]
                                w_len = wt
                            else:
                                w_group.append(w)
                                w_len += wt
                        if w_group:
                            step1_units.append(" ".join(w_group))
                    elif curr_len + cl_tok > max_unit_tokens and curr_clause:
                        step1_units.append(" ".join(curr_clause))
                        curr_clause = [cl]
                        curr_len = cl_tok
                    else:
                        curr_clause.append(cl)
                        curr_len += cl_tok
                if curr_clause:
                    step1_units.append(" ".join(curr_clause))

        return [u for u in step1_units if u.strip()]

    def _subdivide_oversized_chunk(self, chunk: Dict[str, Any], canonical_title: str) -> List[Dict[str, Any]]:
        """
        Memecah chunk yang melebihi self.max_tokens (520) secara deterministik
        tanpa kehilangan kata (100% verbatim), dengan mewariskan header yuridis.
        """
        content = chunk.get("content", "")
        header_match = re.match(r"^(.*?)(?:\n\n|\r\n\r\n)(.*)$", content, re.DOTALL)
        if header_match:
            header_str = header_match.group(1).strip() + "\n\n"
            body_str = header_match.group(2).strip()
        else:
            header_str = f"{canonical_title} | {chunk.get('pasal_ref', 'Norma')}\n\n"
            body_str = content.strip()

        header_tokens = len(self.enc.encode(header_str))
        safe_body_budget = max(180, self.max_tokens - header_tokens - 20)

        units = self._split_text_to_safe_units(body_str, max_unit_tokens=min(320, safe_body_budget))
        sub_chunks = []
        curr_units = []
        curr_tok = 0

        for u in units:
            u_tok = len(self.enc.encode(u))
            if curr_tok + u_tok > safe_body_budget and curr_units:
                sub_body = "\n\n".join(curr_units)
                full_c = header_str + sub_body
                sub_chunks.append({
                    **chunk,
                    "tokens": len(self.enc.encode(full_c)),
                    "content": full_c
                })
                curr_units = [u]
                curr_tok = u_tok
            else:
                curr_units.append(u)
                curr_tok += u_tok

        if curr_units:
            sub_body = "\n\n".join(curr_units)
            full_c = header_str + sub_body
            sub_chunks.append({
                **chunk,
                "tokens": len(self.enc.encode(full_c)),
                "content": full_c
            })

        return sub_chunks if sub_chunks else [chunk]

    def chunk_document(
        self,
        text_or_blocks: Any,
        doc_name_override: str = None,
        chunk_mode: str = "ast_json"
    ) -> List[Dict[str, Any]]:
        """Memproses dokumen utuh menjadi potongan semantik standar MiniRAG 512."""
        has_metadata = False
        if isinstance(text_or_blocks, list):
            if text_or_blocks and isinstance(text_or_blocks[0], dict):
                has_metadata = True
                block_meta_list = text_or_blocks
                paragraphs = [b["text"].strip() for b in text_or_blocks if b.get("text", "").strip()]
            else:
                block_meta_list = [{"text": p.strip(), "page": 1, "box": None} for p in text_or_blocks if p.strip()]
                paragraphs = [b["text"] for b in block_meta_list]
            sample_text = "\n\n".join(paragraphs[:15])
            metadata = self.extract_document_metadata(sample_text, fallback_title=doc_name_override)
        else:
            cleaned_text = self.clean_text(str(text_or_blocks))
            metadata = self.extract_document_metadata(cleaned_text, fallback_title=doc_name_override)
            paragraphs = [p.strip() for p in cleaned_text.split("\n\n") if p.strip()]
            block_meta_list = [{"text": p, "page": 1, "box": None} for p in paragraphs]

        canonical_title = metadata["canonical_title"]

        para_states = []
        current_state = {
            "section": "Pembukaan",
            "bab": None,
            "bagian": None,
            "pasal": "Pembukaan & Konsiderans",
            "is_penjelasan": False
        }

        for idx, item in enumerate(block_meta_list):
            p = item["text"]
            sub_segments = self._split_merged_pasal_blocks(p)
            if len(sub_segments) > 1:
                first_seg_state = self.detect_hierarchy(sub_segments[0], idx, paragraphs, current_state)
                para_states.append((p, dict(first_seg_state), item.get("page", 1), item.get("box")))
                end_state = dict(first_seg_state)
                for seg in sub_segments[1:]:
                    end_state = self.detect_hierarchy(seg, idx, paragraphs, end_state)
                current_state = end_state
            else:
                current_state = self.detect_hierarchy(p, idx, paragraphs, current_state)
                para_states.append((p, dict(current_state), item.get("page", 1), item.get("box")))

        chunks = []
        curr_items = []
        curr_tokens = 0
        effective_body_budget = min(420, self.target_tokens - 55)

        def _compute_chunk_boxes(items_list: list) -> Tuple[int, Optional[Dict[str, float]], List[Dict[str, Any]]]:
            if not items_list:
                return 1, None, []
            pages = [it[2] for it in items_list if it[2] is not None]
            min_page = min(pages) if pages else 1
            
            page_to_boxes: Dict[int, List[Dict[str, float]]] = {}
            for it in items_list:
                pg = it[2] or 1
                bx = it[3]
                if bx:
                    page_to_boxes.setdefault(pg, []).append(bx)
                    
            union_boxes = []
            for pg in sorted(page_to_boxes.keys()):
                bxs = page_to_boxes[pg]
                if bxs:
                    union_boxes.append({
                        "page": pg,
                        "l": min(b["l"] for b in bxs),
                        "t": min(b["t"] for b in bxs),
                        "r": max(b["r"] for b in bxs),
                        "b": max(b["b"] for b in bxs),
                    })
            primary_box = union_boxes[0] if union_boxes else None
            return min_page, primary_box, union_boxes

        for p, state, page, box in para_states:
            p_tokens = len(self.enc.encode(p))

            if p_tokens > 380:
                merged_sub_blocks = self._split_merged_pasal_blocks(p)
                if len(merged_sub_blocks) > 1:
                    units = []
                    for msb in merged_sub_blocks:
                        units.extend(self._split_text_to_safe_units(msb, max_unit_tokens=350))
                else:
                    units = self._split_text_to_safe_units(p, max_unit_tokens=350)
                unit_state = dict(state)
                for s_idx, s in enumerate(units):
                    unit_state = self.detect_hierarchy(s, s_idx, units, unit_state)
                    s_tok = len(self.enc.encode(s))
                    if curr_tokens + s_tok > effective_body_budget and curr_items:
                        held_headings = []
                        while len(curr_items) > 1 and self.is_bare_heading(curr_items[-1][0]):
                            popped = curr_items.pop()
                            curr_tokens -= len(self.enc.encode(popped[0]))
                            held_headings.insert(0, popped)

                        header, pasal_ref, clause_range = self.build_chunk_header(canonical_title, curr_items)
                        raw_chunk = "\n\n".join([ci[0] for ci in curr_items])
                        full_content = header + raw_chunk
                        ch_page, ch_box, ch_boxes = _compute_chunk_boxes(curr_items)

                        chunks.append({
                            "chunk_id": f"chunk-{len(chunks)+1:04d}",
                            "doc_title": canonical_title,
                            "doc_subject": metadata.get("doc_subject", ""),
                            "section": curr_items[0][1].get("section", "Batang Tubuh"),
                            "bab": curr_items[0][1].get("bab"),
                            "pasal_ref": pasal_ref,
                            "covered_pasals": self._collect_covered_pasals(curr_items, pasal_ref),
                            "clause_range": clause_range,
                            "tokens": len(self.enc.encode(full_content)),
                            "content": full_content,
                            "chunk_mode": chunk_mode,
                            "page": ch_page,
                            "box": ch_box,
                            "boxes": ch_boxes
                        })

                        if held_headings:
                            curr_items = list(held_headings)
                            curr_tokens = sum(len(self.enc.encode(ci[0])) for ci in curr_items)
                        else:
                            overlap_paras = []
                            overlap_toks = 0
                            for op in reversed(curr_items):
                                ot = len(self.enc.encode(op[0]))
                                if overlap_toks + ot <= self.overlap_tokens:
                                    overlap_paras.insert(0, op)
                                    overlap_toks += ot
                                else:
                                    break
                            curr_items = list(overlap_paras)
                            curr_tokens = overlap_toks

                    curr_items.append((s, dict(unit_state), page, box))
                    curr_tokens += s_tok
            else:
                if curr_tokens + p_tokens > effective_body_budget and curr_items:
                    held_headings = []
                    while len(curr_items) > 1 and self.is_bare_heading(curr_items[-1][0]):
                        popped = curr_items.pop()
                        curr_tokens -= len(self.enc.encode(popped[0]))
                        held_headings.insert(0, popped)

                    header, pasal_ref, clause_range = self.build_chunk_header(canonical_title, curr_items)
                    raw_chunk = "\n\n".join([ci[0] for ci in curr_items])
                    full_content = header + raw_chunk
                    ch_page, ch_box, ch_boxes = _compute_chunk_boxes(curr_items)

                    chunks.append({
                        "chunk_id": f"chunk-{len(chunks)+1:04d}",
                        "doc_title": canonical_title,
                        "doc_subject": metadata.get("doc_subject", ""),
                        "section": curr_items[0][1].get("section", "Batang Tubuh"),
                        "bab": curr_items[0][1].get("bab"),
                        "pasal_ref": pasal_ref,
                        "covered_pasals": self._collect_covered_pasals(curr_items, pasal_ref),
                        "clause_range": clause_range,
                        "tokens": len(self.enc.encode(full_content)),
                        "content": full_content,
                        "chunk_mode": chunk_mode,
                        "page": ch_page,
                        "box": ch_box,
                        "boxes": ch_boxes
                    })

                    if held_headings:
                        curr_items = list(held_headings)
                        curr_tokens = sum(len(self.enc.encode(ci[0])) for ci in curr_items)
                    else:
                        overlap_paras = []
                        overlap_toks = 0
                        for op in reversed(curr_items):
                            ot = len(self.enc.encode(op[0]))
                            if overlap_toks + ot <= self.overlap_tokens:
                                overlap_paras.insert(0, op)
                                overlap_toks += ot
                            else:
                                break
                        curr_items = list(overlap_paras)
                        curr_tokens = overlap_toks

                curr_items.append((p, state, page, box))
                curr_tokens += p_tokens

        if curr_items:
            header, pasal_ref, clause_range = self.build_chunk_header(canonical_title, curr_items)
            raw_chunk = "\n\n".join([ci[0] for ci in curr_items])
            full_content = header + raw_chunk
            ch_page, ch_box, ch_boxes = _compute_chunk_boxes(curr_items)

            chunks.append({
                "chunk_id": f"chunk-{len(chunks)+1:04d}",
                "doc_title": canonical_title,
                "doc_subject": metadata.get("doc_subject", ""),
                "section": curr_items[0][1].get("section", "Batang Tubuh"),
                "bab": curr_items[0][1].get("bab"),
                "pasal_ref": pasal_ref,
                "covered_pasals": self._collect_covered_pasals(curr_items, pasal_ref),
                "clause_range": clause_range,
                "tokens": len(self.enc.encode(full_content)),
                "content": full_content,
                "chunk_mode": chunk_mode,
                "page": ch_page,
                "box": ch_box,
                "boxes": ch_boxes
            })

        # LANGKAH 1.5: STRICT TOKEN CEILING ENFORCEMENT (< 520 TOKENS)
        guaranteed_chunks = []
        for c in chunks:
            if c["tokens"] <= self.max_tokens:
                guaranteed_chunks.append(c)
            else:
                sub_chunks = self._subdivide_oversized_chunk(c, canonical_title)
                guaranteed_chunks.extend(sub_chunks)
        chunks = guaranteed_chunks

        # Normalisasi penomoran urut chunk ID
        for idx, c in enumerate(chunks, 1):
            c["chunk_id"] = f"chunk-{idx:04d}"

        # LANGKAH 2: AUTOMATED ASSERTION GUARD (ZERO-TOLERANCE TWO-STEP VERIFICATION)
        if self.auto_verify:
            self.last_verification_report = self.verify_chunks(paragraphs, chunks, raise_on_failure=True)
            for c in chunks:
                c["verified"] = True

        return chunks

    def verify_chunks(self, input_paragraphs: list[str], chunks: list[dict], raise_on_failure: bool = True) -> dict:
        """
        Automated Assertion Guard (Zero-Tolerance Two-Step Verification):
        1. Verbatim Coverage Rate == 100.0% (Zero Text Loss)
        2. Max Token Budget <= self.max_tokens (Strict Ceiling 520)
        3. Dangling Headings == 0 (Zero Bare Heading Leaks)
        4. Misalignment == 0 (Starting Anchor Invariance)
        5. Base64 & Media Bombs == 0 (Clean Text Context)
        6. Catchword Elipsis Leak == 0 (Clean Boundary)
        7. Continuity Check (Subordinate Clauses Ayat > 1 & Huruf > a berkesinambungan)
        """
        report = {
            "total_chunks": len(chunks),
            "passed": True,
            "verbatim_coverage": 100.0,
            "missing_paragraphs_count": 0,
            "over_budget_count": 0,
            "max_token_observed": max(c["tokens"] for c in chunks) if chunks else 0,
            "dangling_headings_count": 0,
            "misalignment_count": 0,
            "base64_blob_count": 0,
            "catchword_leak_count": 0,
            "continuity_breaks_count": 0,
            "failures": []
        }

        if not chunks:
            report["passed"] = False
            report["failures"].append("Daftar chunks kosong!")
            if raise_on_failure:
                raise ChunkAssertionError("Automated Assertion Guard Gagal: Output chunks kosong!")
            return report

        # 1. Verbatim Coverage Check
        norm_full_output = " ".join(" ".join(c["content"] for c in chunks).split())
        missing_paragraphs = []
        for p in input_paragraphs:
            norm_p = " ".join(p.split())
            if len(norm_p) > 25:
                snippet = norm_p[:50]
                if snippet not in norm_full_output:
                    missing_paragraphs.append(snippet)
        
        if input_paragraphs:
            coverage = ((len(input_paragraphs) - len(missing_paragraphs)) / len(input_paragraphs)) * 100.0
            report["verbatim_coverage"] = round(coverage, 2)
            report["missing_paragraphs_count"] = len(missing_paragraphs)
            if missing_paragraphs:
                report["passed"] = False
                report["failures"].append(f"Verbatim Coverage < 100% ({coverage:.2f}%): {len(missing_paragraphs)} paragraf hilang")

        # 2. Token Ceiling Check (<= max_tokens)
        over_budget = [c["chunk_id"] for c in chunks if c["tokens"] > self.max_tokens]
        report["over_budget_count"] = len(over_budget)
        if over_budget:
            report["passed"] = False
            report["failures"].append(f"{len(over_budget)} chunk melanggar batas {self.max_tokens} tokens: {over_budget}")

        # 3. Dangling Heading Check
        dangling = []
        for c in chunks:
            lines = [l.strip() for l in c["content"].split("\n") if l.strip()]
            if len(lines) > 1 and self.is_bare_heading(lines[-1]):
                dangling.append((c["chunk_id"], lines[-1]))
        report["dangling_headings_count"] = len(dangling)
        if dangling:
            report["passed"] = False
            report["failures"].append(f"{len(dangling)} chunk memiliki judul menggantung di akhir: {dangling}")

        # 4. Starting Anchor Alignment Check
        misaligned = []
        for c in chunks:
            header = c["content"].split("\n\n")[0]
            body_paras = c["content"].split("\n\n")[1:]
            substantive = [p for p in body_paras if not re.search(r"\.\s*\.\s*\.(?:\*\*)?\s*$", p)]
            if substantive:
                first_body = substantive[0].strip()
                in_penj = "penjelasan" in c.get("section", "").lower() or "penjelasan" in header.lower()
                expected_pasal = self._extract_pasal_declaration(first_body, in_penjelasan=in_penj)
                if expected_pasal and not re.search(rf"\b{re.escape(expected_pasal)}\b", header):
                    misaligned.append((c["chunk_id"], f"Header='{header}' vs Teks='{expected_pasal}'"))
        report["misalignment_count"] = len(misaligned)
        if misaligned:
            report["passed"] = False
            report["failures"].append(f"{len(misaligned)} chunk mengalami misalignment nama pasal: {misaligned}")

        # 5. Base64 & Media Artifacts Check
        b64_chunks = [c["chunk_id"] for c in chunks if "base64," in c["content"] or "![" in c["content"]]
        report["base64_blob_count"] = len(b64_chunks)
        if b64_chunks:
            report["passed"] = False
            report["failures"].append(f"{len(b64_chunks)} chunk terinfeksi base64/image artifact: {b64_chunks}")

        # 6. Catchword Elipsis Leak Check
        catchword_chunks = [c["chunk_id"] for c in chunks if re.search(r"(?m)^\s*(?:\*\*)?[A-Za-z0-9\s.,:()\-]{1,50}\s*(?:\.\s*\.\s*\.|\.\.\.|…)(?:\*\*)?\s*$", c["content"])]
        report["catchword_leak_count"] = len(catchword_chunks)
        if catchword_chunks:
            report["passed"] = False
            report["failures"].append(f"{len(catchword_chunks)} chunk memuat kebocoran kata sambung cetak: {catchword_chunks}")

        # 7. Subordinate Clause Continuity Check
        continuity_breaks = []
        for i in range(1, len(chunks)):
            curr_c = chunks[i]
            prev_c = chunks[i-1]
            body = curr_c["content"].split("\n\n")[1:]
            if body:
                first_body = body[0].strip()
                m_ayat = re.match(r"^(?:\*\*)?\((\d+)\)", first_body)
                m_huruf = re.match(r"^(?:\*\*)?([b-z])\.\s+", first_body)
                if (m_ayat and int(m_ayat.group(1)) > 1) or m_huruf:
                    pasal_clean = curr_c["pasal_ref"].replace("Penjelasan ", "").strip()
                    if (curr_c["pasal_ref"] not in prev_c["content"]) and (pasal_clean not in prev_c["content"]):
                        continuity_breaks.append((curr_c["chunk_id"], curr_c["pasal_ref"], prev_c["chunk_id"]))
        
        report["continuity_breaks_count"] = len(continuity_breaks)
        if continuity_breaks:
            report["passed"] = False
            report["failures"].append(f"{len(continuity_breaks)} chunk subordinate clause terputus kontinuitas dari chunk sebelumnya: {continuity_breaks}")

        if not report["passed"] and raise_on_failure:
            raise ChunkAssertionError("Automated Assertion Guard GAGAL:\n" + "\n".join(report["failures"]))

        return report

    def chunk_from_content_list(self, json_source: Any, doc_name_override: str = None) -> List[Dict[str, Any]]:
        """Engine Kanonik: JSON AST Layout-Aware Mode (MinerU content_list.json)."""
        blocks = self.parse_content_list(json_source)
        return self.chunk_document(blocks, doc_name_override=doc_name_override, chunk_mode="ast_json")

    def chunk_auto(self, path_or_dir: str, doc_name_override: str = None) -> List[Dict[str, Any]]:
        """Strict JSON AST Only Mode."""
        if os.path.isdir(path_or_dir):
            json_file = os.path.join(path_or_dir, "content_list.json")
            if os.path.exists(json_file):
                return self.chunk_from_content_list(json_file, doc_name_override=doc_name_override)
            for fname in os.listdir(path_or_dir):
                if fname.endswith("content_list.json"):
                    return self.chunk_from_content_list(os.path.join(path_or_dir, fname), doc_name_override=doc_name_override)
            raise FileNotFoundError(
                f"[STRICT PIPELINE POLICY] File 'content_list.json' tidak ditemukan di folder '{path_or_dir}'.\n"
                f"Sistem dilarang menggunakan markdown regex demi menjamin integritas 100%."
            )
        else:
            if path_or_dir.endswith(".json"):
                return self.chunk_from_content_list(path_or_dir, doc_name_override=doc_name_override)
            raise ValueError(f"Path harus merujuk ke content_list.json atau foldernya: {path_or_dir}")

    @staticmethod
    def to_legal_chunks(chunks_dict_list: List[Dict[str, Any]], doc_id: str, doc_title: str, doc_type: str = "regulasi"):
        """Mengonversi hasil chunking dictionary menjadi list objek LegalChunk kompatibel sistem.
        
        Memastikan chunk_id bersifat unik global (prefixed dengan doc_id) agar tidak saling menimpa di ChromaDB.
        """
        from app.services.minirag.shared.hierarchical_chunker import LegalChunk
        legal_chunks = []
        for c in chunks_dict_list:
            raw_cid = c.get("chunk_id", "")
            cid = raw_cid if raw_cid.startswith(f"{doc_id}_") else f"{doc_id}_{raw_cid}"
            lc = LegalChunk(
                chunk_id=cid,
                doc_id=doc_id,
                doc_title=doc_title,
                pasal=c.get("pasal_ref", "Pasal"),
                bab=c.get("bab") or c.get("section") or "Batang Tubuh",
                text=c["content"],
                page=c.get("page", 1),
                box=c.get("box"),
                boxes=c.get("boxes", []),
                doc_type=doc_type
            )
            legal_chunks.append(lc)
        return legal_chunks


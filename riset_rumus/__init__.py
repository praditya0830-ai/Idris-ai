"""Riset rumus 45 file (15 Des 2026) — BELUM direview, jangan dipakai hakim.

PR per domain berurutan (mat dulu); domain lain menyusul setelah review
Tim solver. Setiap entri ENTRIES membawa status_raw persis dari file riset
dan confident=True hanya bila status persis 'yakin'. Entri confident=False
mengembalikan not_checked "rumus belum terverifikasi" dan tidak terdaftar
di solver mana pun. Paket ini tidak terhubung ke solver/judge lama.
"""
from . import mat  # noqa: F401

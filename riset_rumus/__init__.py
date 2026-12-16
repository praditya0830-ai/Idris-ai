"""Riset rumus 45 file (15 Des 2026) — BELUM direview, jangan dipakai hakim.

Satu PR per domain (mat, mech, math, phys, aero, auto; civil/ship/elec
jangka panjang). Setiap entri ENTRIES membawa status_raw persis dari file
riset dan confident=True hanya bila status persis 'yakin'. Entri
confident=False mengembalikan not_checked "rumus belum terverifikasi" dan
tidak terdaftar di solver mana pun. Paket ini tidak terhubung ke
solver/judge lama.
"""

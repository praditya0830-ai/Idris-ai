"""Modul rumus domain MECH dari riset jangka panjang IDRIS.

Sumber: file riset riset-muse-MECH-*.md
(MECH-1 gear, MECH-2 bearing, MECH-3 baut VDI 2230, MECH-4 poros
DIN 743, MECH-5 spline/pasak/suaian/press fit, MECH-6 fatik,
MECH-7 las, MECH-8 pegas/O-ring).

ENTRIES: satu entri per baris tabel ringkasan tiap file riset, dengan
status_raw persis dari tabel; confident True hanya bila status persis
'yakin'. Rumus eksplisit yang yakin diimplementasikan sebagai fungsi
deterministik murni (hanya math); entri 'tidak yakin' / 'tidak
tersedia terbuka' (tabel standar berbayar) impl-nya None dengan
reason — angka tidak dikarang. Faktor Z/Y/K, tabel material, dan
sejenisnya yang tidak tersedia terbuka menjadi input wajib
pemanggil, bukan nilai bawaan tersembunyi. Relevansi standar disebut
sebagaimana riset; modul ini tidak mengklaim kepatuhan regulasi.

evaluate(entry_name, **kwargs): dict status 'not_checked' untuk
impl None, atau status 'ok' dengan result untuk yang terimplementasi.
"""

import math


ENTRIES = (
{'code': 'MECH-1',
  'name': 'Ft=2000T1/d1; geometri dasar',
  'source': 'ISO 6336-1/-2/-3:2019 via ringkasan terbuka',
  'range': 'spur/helical involute',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'd=m·z (spur); d=mn·z/cosβ (helical); a=(d1+d2)/2; u=z2/z1; Ft=2000·T1/d1; '
                  'Fr=Ft·tanαt; Fa=Ft·tanβ. Simbol: d diameter pitch [mm], m/mn modul (normal) '
                  '[mm], z jumlah gigi [-], a jarak pusat [mm], u rasio [-], Ft/Fr/Fa gaya '
                  'tangensial/radial/aksial [N], T1 torsi pinion [N·m], αt sudut tekan transversal '
                  '[°], β sudut helix [°].',
  'impl': 'gear_geometry_and_forces',
  'reason': None},
 {'code': 'MECH-1',
  'name': 'σH kontak/pitting ISO 6336-2',
  'source': 'ISO 6336-2:2019 Metode B via ringkasan',
  'range': 'cylindrical spur/helical',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'σH=ZH·ZE·Zε·Zβ·√[Ft/(d1·b)·(u+1)/u]·√(KA·Kv·KHβ·KHα). ZH faktor zona [-], ZE '
                  'faktor elastisitas [√MPa], Zε faktor rasio kontak [-], Zβ faktor helix [-], b '
                  'lebar muka [mm], K faktor beban [-] (butir 6). Untuk spur Zβ=1; Zε=√[(4−εα)/3] '
                  'menurut ringkasan.',
  'impl': 'iso6336_contact_stress',
  'reason': None},
 {'code': 'MECH-1',
  'name': 'σHP, SH',
  'source': 'ISO 6336-2/-5 via ringkasan',
  'range': 'material gear baja dsb.',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'σHP=σHlim·ZNT·ZL·Zv·ZR·ZW·ZX/SHmin; SH=(σHP·SHmin)/σH. σHlim batas fatik kontak '
                  'material [MPa], ZNT umur, ZL pelumas, Zv kecepatan, ZR kekasaran, ZW pengerasan '
                  'pasangan, ZX ukuran, semua [-].',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: SHmin bukan satu angka universal'},
 {'code': 'MECH-1',
  'name': 'σF akar gigi ISO 6336-3',
  'source': 'ISO 6336-3:2019 Metode B via ringkasan',
  'range': 'cylindrical spur/helical',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'σF=Ft/(b·mn)·YF·YS·Yβ·Yε·KA·Kv·KFβ·KFα (varian ringkasan; Axomek menulis σF0 '
                  'dengan YB,YDT lalu K — perbedaan edisi/metode, tidak yakin menyatukannya). YF '
                  'faktor bentuk, YS koreksi tegangan fillet, Yβ helix, Yε rasio kontak, YB rim, '
                  'semua [-]; σF [MPa].',
  'impl': 'iso6336_root_stress',
  'reason': None},
 {'code': 'MECH-1',
  'name': 'σFP, SF, YST=2',
  'source': 'ISO 6336-3/-5 via ringkasan',
  'range': 'idem',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'σFP=σFlim·YST·YNT·YδrelT·YRrelT·YX/SFmin; YST=2 menurut Vijay; σFlim [MPa], '
                  'faktor lain [-].',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: SFmin tergantung aplikasi'},
 {'code': 'MECH-1',
  'name': 'Faktor beban KA,Kv,KHβ/KFβ,KHα/KFα',
  'source': 'ISO 6336-1:2019 via ringkasan',
  'range': 'idem',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'KH=KA·Kv·KHβ·KHα untuk kontak (di dalam akar), KF=KA·Kv·KFβ·KFα untuk bending '
                  '(linear). KA aplikasi, Kv dinamik internal, Kβ distribusi lebar muka, Kα '
                  'distribusi transversal antar pasangan gigi, semua [-].',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: rumus Kv/Kβ Metode B/C rinci berbayar'},
 {'code': 'MECH-1',
  'name': 'σHlim/σFlim material',
  'source': 'ISO 6336-5:2016 MQ via Axomek',
  'range': 'baja tertentu disebut',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'bukan rumus; input σHlim/σFlim [MPa] ke butir 3/5, bergantung material, heat '
                  'treatment, kualitas ML/MQ/ME, kekerasan, kedalaman case.',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: hanya nilai yang disebut sumber terbuka'},
 {'code': 'MECH-1',
  'name': 'AGMA σt bending',
  'source': 'ANSI/AGMA 2001-D04 via ringkasan',
  'range': 'involute spur/helical',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'σt=Wt·Ko·Kv·Ks·Km·KB/(b·mt·J). Wt beban tangensial [N], Ko overload, Kv '
                  'dinamik, Ks ukuran, Km distribusi beban, KB rim thickness, J geometri bending, '
                  'semua [-] kecuali b,mt [mm]; σt [MPa]. Bentuk imperial asli memakai Pd [1/in], '
                  'F [in].',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: J dari AGMA 908 tidak tersedia terbuka'},
 {'code': 'MECH-1',
  'name': 'AGMA σc pitting',
  'source': 'ANSI/AGMA 2001-D04 via ringkasan',
  'range': 'involute spur/helical',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'σc=Cp·√[Wt·Ko·Kv·Ks·Km·Cf/(dp·b·I)]; I=(cosφt·sinφt/2)·mG/(mG+1) eksternal '
                  '(mN=1 spur). Cp koefisien elastis [√MPa], Cf kondisi permukaan [-], dp diameter '
                  'pitch pinion [mm], I geometri pitting [-], mG rasio [-], φt sudut tekan '
                  'transversal.',
  'impl': 'agma_pitting_stress',
  'reason': None},
 {'code': 'MECH-1',
  'name': 'Scuffing flash SB',
  'source': 'ISO/TS 6336-20:2022 via ringkasan',
  'range': 'cylindrical, vt≤50 m/s untuk μ tertentu',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'θB=θM+θfl; θBmax=θM+θfl,max; SB=(θS−θoil)/(θBmax−θoil). θB suhu kontak, θM '
                  'bulk, θfl flash, θS suhu scuffing sistem oli-baja, θoil suhu oli, semua [°C]; '
                  'SB [-]. Bentuk tertutup θfl Annex A (A.5) melibatkan μm,XM,XJ,XG,XΓ,wBt,vt,a '
                  'menurut Axomek — definisi rinci tidak tersedia terbuka.',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: θS/FZG rinci berbayar'},
 {'code': 'MECH-1',
  'name': 'Scuffing integral SintS',
  'source': 'ISO/TS 6336-21:2022; ISO/TR 13989-2:2000 via ringkasan',
  'range': 'cylindrical',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'θint=θM+θfla,int, θfla,int=θflaE·Xε (bentuk ringkasan); '
                  'SintS=(θS−θoil)/(θint−θoil) — bentuk rasio ini tidak yakin persis, verifikasi '
                  'standar. Simbol suhu [°C], Xε faktor rasio kontak [-].',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: ambang dari literatur sekunder'},
 {'code': 'MECH-1',
  'name': 'Micropitting Sλ',
  'source': 'ISO/TR 15144-1:2010 / ISO/TS 6336-22 via review',
  'range': 'cylindrical baja, EHL parsial',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'λ=h0/Rq, Rq=√(Rq1²+Rq2²); Sλ=λmin/λGFP (λp). h0 tebal film EHL [µm], Rq '
                  'kekasaran RMS [µm], λ,Sλ [-]. Film dari persamaan Dowson-Higginson '
                  'termodifikasi menurut review — koefisien rinci tidak tersedia terbuka.',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: λGFP dari uji FVA, tidak tersedia terbuka'},
 {'code': 'MECH-1',
  'name': 'Bevel σH ISO 10300',
  'source': 'ISO 10300-2:2014 Metode B1 via ringkasan',
  'range': 'bevel lurus/spiral, bukan hypoid penuh',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'σH=ZH·ZE·ZK·√[Ft·KA·Kv·Km·(uv+1)/(beff·dv1·uv)] (MechanixCalc, faktor beban '
                  'AGMA 2003) atau bentuk ZHY dengan ZM-B,ZH,ZE,ZLS,Zβ,ZK dan dm1,dv1,lbm. Ft gaya '
                  'tangensial mean [N], dv diameter virtual [mm], uv rasio virtual [-], beff lebar '
                  'efektif [mm], ZK faktor bevel [-].',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: faktor ZK=0,85 disebut satu sumber'},
 {'code': 'MECH-1',
  'name': 'Bevel σF ISO 10300',
  'source': 'ISO 10300-3 / 6336-3 virtual gear via ringkasan',
  'range': 'idem',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'σF=Fvmt/(bv·mmn)·YFa·YSa·Yε·YBS/YK·YLS·KA·Kv·KFβ·KFα (varian ZHY). Fvmt gaya '
                  'tangensial virtual mean [N], bv lebar virtual [mm], mmn modul normal mean [mm], '
                  'Y faktor [-].',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: YFa/YSa tabel tidak tersedia terbuka'},
 {'code': 'MECH-2',
  'name': 'L10=(C/P)^p',
  'source': 'ISO 281:2007 via Axomek/SKF',
  'range': 'rolling bearing, fatik bawah permukaan',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'L10=(C/P)^p [juta revolusi]; p=3 bola, p=10/3 rol. C rating dinamik dasar [kN], '
                  'P beban ekuivalen dinamik [kN].',
  'impl': 'bearing_L10',
  'reason': None},
 {'code': 'MECH-2',
  'name': 'L10h=10⁶L10/(60n)',
  'source': 'ISO 281 via Axomek',
  'range': 'n konstan',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'L10h=10⁶·L10/(60·n) [h], n [r/min], L10 [juta rev].',
  'impl': 'bearing_L10h',
  'reason': None},
 {'code': 'MECH-2',
  'name': 'P=X·Fr+Y·Fa',
  'source': 'ISO 281/katalog via ringkasan',
  'range': 'radial bearing',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'P=X·Fr+Y·Fa [kN]; Fr radial, Fa aksial [kN]; X,Y,e faktor katalog [-], cabang '
                  'bergantung Fa/Fr vs e dan clearance/tipe.',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: X,Y,e per tipe katalog'},
 {'code': 'MECH-2',
  'name': 'C dari geometri internal',
  'source': 'ISO 281 Pers.(1)/(13) via Axomek',
  'range': 'baja, groove standar',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'Cr=bm·fc·(i·cosα)^0,7·Z^(2/3)·Dw^1,8 (Dw≤25,4 mm); radial rol '
                  'Cr=bm·fc·(i·Lwe·cosα)^(7/9)·Z^(3/4)·Dwe^(29/27). i baris, Z elemen/baris, α '
                  'sudut kontak, Dw/Dwe diameter elemen [mm], Lwe panjang efektif rol [mm], bm/fc '
                  '[-], Cr [N] bila Dw mm (konvensi standar — tidak yakin satuan fc).',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: fc tabel tidak tersedia terbuka'},
 {'code': 'MECH-2',
  'name': 'Lnm=a1·aISO·L10',
  'source': 'ISO 281:2007 Pers.(23) via Axomek',
  'range': 'reliabilitas/pelumas/kontaminasi',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Lnm=a1·aISO·L10; Lnmh=10⁶Lnm/(60n). a1 reliabilitas, aISO '
                  'pelumasan/kontaminasi/batas fatik, [-].',
  'impl': 'bearing_modified_life',
  'reason': None},
 {'code': 'MECH-2',
  'name': 'a1 reliabilitas',
  'source': 'ISO 281 Tabel 12 / ISO/TR 1281-2 via Axomek',
  'range': 'S=90–99,95%',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'a1=0,95·[ln(100/S)/ln(100/90)]^(2/3)+0,05, S reliabilitas [%].',
  'impl': 'bearing_a1',
  'reason': None},
 {'code': 'MECH-2',
  'name': 'κ=ν/ν1; ν1(n,Dpw)',
  'source': 'ISO 281 Pers.(27) via ringkasan',
  'range': 'oli/grease base oil',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'κ=ν/ν1; ν1=45.000·n^−0,83·Dpw^−0,5 (n<1.000 rpm), ν1=4.500·n^−0,5·Dpw^−0,5 '
                  '(n≥1.000). ν viskositas operasi [mm²/s], ν1 referensi [mm²/s], n [rpm], Dpw '
                  'diameter pitch [mm] (sumber lain dm=(d+D)/2 — beda definisi, tidak yakin '
                  'disamakan).',
  'impl': 'kappa_viscosity',
  'reason': None},
 {'code': 'MECH-2',
  'name': 'aISO=f(eC·Cu/P,κ)',
  'source': 'ISO 281 §9.3 via Axomek',
  'range': 'baja',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'aISO=f(eC·Cu/P,κ); Cu beban batas fatik [kN] saat kontak terberat ~1.500 MPa; '
                  'eC faktor kontaminasi 0–1 [-]. Untuk radial bola Annex B: Cu=0,2288·Z·Qu·i·cosα '
                  'menurut Axomek, Qu beban elemen pada 1.500 MPa.',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: kurva/Pers.31–42 tidak tersedia terbuka'},
 {'code': 'MECH-2',
  'name': 'eC kontaminasi, Cu',
  'source': 'ISO 281 Tabel13/Annex A,B via Axomek',
  'range': 'menurut metode pelumasan',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'aISO=f(eC·Cu/P,κ); Cu beban batas fatik [kN] saat kontak terberat ~1.500 MPa; '
                  'eC faktor kontaminasi 0–1 [-]. Untuk radial bola Annex B: Cu=0,2288·Z·Qu·i·cosα '
                  'menurut Axomek, Qu beban elemen pada 1.500 MPa.',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: nilai rinci tidak tersedia terbuka'},
 {'code': 'MECH-2',
  'name': 'C0 definisi 0,0001Dw; tegangan 4200/4600/4000 MPa',
  'source': 'ISO 76:2006 via SKF/Axomek',
  'range': 'statik/putaran sangat lambat',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'C0 beban yang menimbulkan deformasi permanen total ~0,0001·Dw pada kontak '
                  'terberat; tegangan kontak pusat: 4.600 MPa self-aligning bola, 4.200 MPa bola '
                  'lain, 4.000 MPa rol. Radial bola C0r=f0·i·Z·Dw²·cosα; radial rol '
                  'C0r=44·(1−Dwe·cosα/Dpw)·i·Z·Lwe·Dwe·cosα (satuan mm→N, konvensi standar).',
  'impl': 'bearing_static_C0_definition',
  'reason': None},
 {'code': 'MECH-2',
  'name': 'P0=X0Fr+Y0Fa; s0=C0/P0',
  'source': 'ISO 76 Pers.(2)(3)(14) via Axomek/SKF',
  'range': 'statik',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'P0=X0·Fr+Y0·Fa, tidak kurang Fr (radial); deep groove P0=max(Fr,0,6Fr+0,5Fa); '
                  's0=C0/P0. Semua gaya kN, s0 [-].',
  'impl': 'bearing_static_equivalent',
  'reason': None},
 {'code': 'MECH-2',
  'name': 's0 minimum panduan',
  'source': 'ISO 76 klausul 9 / SKF via ringkasan',
  'range': 'menurut tuntutan kehalusan/kejut',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': None,
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: sumber beda apakah ISO memberi minimum'},
 {'code': 'MECH-2',
  'name': 'Umur sistem L=(ΣLj^-e)^(-1/e)',
  'source': 'via Axomek',
  'range': 'seri bearing harus selamat',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'L=(Σ Lj^−e)^(−1/e), e=10/9 semua bola, 9/8 selain itu; Lj umur tiap posisi pada '
                  'reliabilitas sama [h].',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: e=10/9 bola, 9/8 lain'},
 {'code': 'MECH-3',
  'name': 'αA=FMmax/FMmin',
  'source': 'VDI 2230-1 R1 via Axomek/FVA',
  'range': 'metode pengencangan',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'αA=FMmax/FMmin [-]; FMmax/min prategang rakit maksimum/minimum [N].',
  'impl': 'tightening_factor',
  'reason': None},
 {'code': 'MECH-3',
  'name': 'FKerf=max(FKQ,FKP+FKA)',
  'source': 'VDI 2230-1 R2',
  'range': 'sambungan prategang',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'FKerf=max(FKQ, FKP+FKA); FKQ=FQ/(qF·μT)+MY/(qM·ra·μT) bentuk Axomek (kurung '
                  'sumber ambigu — tidak yakin suku torsi). FKQ jepit untuk geser friksi, FKP '
                  'sealing, FKA anti-buka, FQ gaya transversal, MY momen torsi interface, μT '
                  'friksi interface, q jumlah interface/faktor, ra radius friksi.',
  'impl': 'required_clamp_force',
  'reason': None},
 {'code': 'MECH-3',
  'name': 'δS,δP resiliensi',
  'source': 'VDI 2230-1 §5.1 via Axomek',
  'range': 'baut baja 8.8–12.9, suhu ruang',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'δS=Σ li/(ES·Ai) [mm/N]; δP dari kerucut deformasi (diameter bearing dW, luar '
                  'DA, tebal jepit lK, modulus tiap plat). Panjang substitusi kepala hex 0,5d, '
                  'socket 0,4d, mur 0,4d, ulir tapped 0,33d menurut Axomek.',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: kerucut deformasi rinci berbayar'},
 {'code': 'MECH-3',
  'name': 'Φn=nδP/(δS+δP); FSA,FPA',
  'source': 'VDI 2230-1 R3',
  'range': 'konsentrik',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Φ=δP/(δS+δP); Φn=n·δP/(δS+δP); FSA=Φn·FA; FPA=(1−Φn)·FA; '
                  'FKR=FM−(1−Φn)FA−FZ−ΔFth (bentuk gabungan). n faktor introduksi beban 0<n≤1, FA '
                  'beban aksial kerja [N].',
  'impl': 'bolt_load_factor',
  'reason': None},
 {'code': 'MECH-3',
  'name': 'Embedding FZ=fZ/(δS+δP)',
  'source': 'VDI 2230-1 R4 Tabel5 via sumber terbuka',
  'range': 'baja tanpa coating disebut',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'FZ=fZ/(δS+δP); fZ total embedding [mm]. fZ=ulir+kepala+mur+Σinterface.',
  'impl': 'embedding_loss',
  'reason': None},
 {'code': 'MECH-3',
  'name': 'FMmin,FMmax',
  'source': 'VDI 2230-1 R5/R6',
  'range': 'konsentrik/eksentrik',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'FMmin=FKerf+(1−Φn)·FAmax+FZ+ΔF′Vth; FMmax=αA·FMmin [N]. ΔF′Vth positif = '
                  'kehilangan termal menurut Axomek.',
  'impl': 'assembly_preload',
  'reason': None},
 {'code': 'MECH-3',
  'name': 'FMzul ν=0,9Rp0,2',
  'source': 'VDI 2230-1 R7 via Axomek',
  'range': 'pengencangan torsi',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'FMzul=A0·ν·Rp0,2min/√{1+3·[(3/2)·(d2/d0)·(P/(πd2)+1,155μGmin)]²}. A0 penampang '
                  'terlemah [mm²], d0 diameternya [mm], d2 pitch diameter, P pitch [mm], μG friksi '
                  'ulir [-], ν utilisasi (0,9 default Axomek), Rp0,2 [MPa].',
  'impl': 'permissible_preload_FMzul',
  'reason': None},
 {'code': 'MECH-3',
  'name': 'MA torsi pengencangan',
  'source': 'VDI 2230-1 R13',
  'range': 'friksi μG,μK diketahui',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'MA=FMzul·(0,16P+0,58d2μGmin+DKm/2·μKmin) [N·mm bila FM N, panjang mm]; '
                  'DKm=(dW+DKi)/2 mean bearing diameter, μK friksi bawah kepala/mur.',
  'impl': 'tightening_torque_MA',
  'reason': None},
 {'code': 'MECH-3',
  'name': 'Tegangan kerja σred,B, SF',
  'source': 'VDI 2230-1 R8',
  'range': 'kτ=0,5',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'FSmax=FMzul+ΦnFAmax−ΔF′Vth; σred,B=√[σz,max²+3(kττmax)²], kτ=0,5; '
                  'σa=Φn(FAmax−FAmin)/(2AS); σASV=0,85(150/d+45) MPa untuk ulir rolled sebelum '
                  'heat treatment, 2×10⁶ siklus (d mm).',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: contoh sumber saja'},
 {'code': 'MECH-3',
  'name': 'Amplitudo fatik σa, SD≥1,2',
  'source': 'VDI 2230-1 R9 via Axomek',
  'range': '2×10⁶ siklus',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'FSmax=FMzul+ΦnFAmax−ΔF′Vth; σred,B=√[σz,max²+3(kττmax)²], kτ=0,5; '
                  'σa=Φn(FAmax−FAmin)/(2AS); σASV=0,85(150/d+45) MPa untuk ulir rolled sebelum '
                  'heat treatment, 2×10⁶ siklus (d mm).',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: σASG rinci tidak tersedia terbuka'},
 {'code': 'MECH-3',
  'name': 'Tekanan permukaan p≤pG',
  'source': 'VDI 2230-1 R10',
  'range': 'material disebut',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'pMmax=FMzul/Apmin≤pG; pBmax=(FVmax+FSAmax−ΔFth)/Apmin≤pG [MPa]. Ap area bearing '
                  '[mm²], pG tekanan batas material plat.',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: pG Tabel A9 tidak tersedia terbuka'},
 {'code': 'MECH-3',
  'name': 'Slip SG, FKRmin; celah/buka sambungan',
  'source': 'VDI 2230-1 R12, §5.3 via Axomek',
  'range': 'interface ≤G',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'FKRmin=FMzul/αA−(1−Φn)FAmax−FZ−ΔF′Vth; SG=FKRmin/FKQ. Eksentrik: '
                  'FK=FV−(1−Φen*)FA dibandingkan FKab buka tepi; batas ukuran interface G=dW+hmin '
                  'through-bolt, 1,5–2dW tapped menurut Axomek.',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: eksentrik rinci berbayar'},
 {'code': 'MECH-3',
  'name': 'Termal ΔF′Vth',
  'source': 'VDI 2230-1 R4/2 via Axomek',
  'range': 'ΔT, α beda',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'ΔF′Vth=lK(αSΔTS−αPΔTP)/[δS·ES,RT/ES,T+δP·EP,RT/EP,T] bentuk Axomek (kurung '
                  'penyebut ditafsir — tidak yakin). lK grip [mm], α ekspansi [1/K], ΔT [K], E '
                  'modulus suhu ruang/operasi.',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: contoh numerik tak ada'},
 {'code': 'MECH-3',
  'name': 'Multi-baut/flensa Part 2 FA,max',
  'source': 'VDI 2230-2:2014?/draft 2011 via Hexagon',
  'range': 'flensa lingkaran kaku',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'baut terberat dari momen: FA(M)max=Mz·xmax/Σxi² (Pers.34 menurut Hexagon); '
                  'aproksimasi Pers.43: FA,max=FB/ns+4Mz/(ns·dt). Mz momen [N·m], xi jarak baut ke '
                  'sumbu [m], ns jumlah baut, dt diameter lingkaran baut [m], FB gaya aksial total '
                  '[N].',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: edisi/tahun tidak yakin'},
 {'code': 'MECH-3',
  'name': 'Model FEM Part 2 kelas I/II…',
  'source': 'VDI 2230-2 via ringkasan',
  'range': 'sambungan kompleks',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'kelas model: I komponen terjepit kontinu tanpa baut (ambil resultan), II baut '
                  'beam/spring terhubung area kepala/mur, kelas lanjut kontak/solid ulir — rincian '
                  'tidak tersedia terbuka. Φn dari FEM=(FS−FM)/FA menurut ringkasan Creo.',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: rincian kelas tidak tersedia terbuka'},
 {'code': 'MECH-4',
  'name': '4.1 Tegangan nominal DIN 743 (σzd, σb, τt; Wb, Wt)',
  'source': 'DIN 743-1:2012-12 Tabel 1 via NormCalc/Axomek',
  'range': 'Poros/aksel baja, penampang lingkaran pejal/berongga',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'σzd = Fzd/A; σb = Mb/Wb; τt = Mt/Wt. Untuk penampang berongga (d luar, di '
                  'dalam): Wb = π(d⁴−di⁴)/(32d), Wt = π(d⁴−di⁴)/(16d), A = π(d²−di²)/4. Pejal: '
                  'di=0 sehingga Wb=πd³/32, Wt=πd³/16. Tiap tegangan dipecah amplitudo (indeks a) '
                  'dan rata-rata (indeks m). Simbol: F gaya aksial [N], M momen [N·m atau N·mm], '
                  'd/di [mm], A [mm²], W [mm³], σ/τ [MPa = N/mm²]. Jika M dalam N·m dan W dalam '
                  'mm³: σ[MPa] = 1000·M/W.',
  'impl': 'din743_nominal_stress',
  'reason': None},
 {'code': 'MECH-4',
  'name': '4.2 Faktor takik fatik β = α/n; β terukur (alur pasak, press fit)',
  'source': 'DIN 743-2:2012-12 kl. 4.2–4.3 via Axomek/Maschinenbaurechner',
  'range': 'Bahu, alur melingkar, lubang melintang, alur pasak, suaian tekan',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'βσ = ασ/nσ, βτ = ατ/nτ. α = faktor konsentrasi tegangan elastis '
                  '(σmax,elastis/σnominal, hanya geometri); n = angka penopang (support number) '
                  'dari gradien tegangan relatif G′ di akar takik [1/mm]; β = rasio batas fatik '
                  'spesimen halus terhadap komponen bertakik (keduanya tegangan nominal), tak '
                  'berdimensi, β ≤ α umumnya. Untuk alur pasak dan suaian tekan, DIN 743-2 memakai '
                  'β terukur yang hanya fungsi kekuatan tarik komponen σB(d) [MPa], diskalakan '
                  'dari diameter acuan ke d dengan faktor K3; ringkasan terbuka memberi pendekatan '
                  'βσ ≈ 3,0·(σB(d)/1000)^0,38 (alur pasak) dan βσ ≈ 2,7·(σB(d)/1000)^0,43 (suaian '
                  'tekan). Dua alur pasak: β dikali 1,15. Penampang polos: β=1.',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: Koefisien α (pers. 9/Tabel 3) dan n(G′) lengkap tidak tersedia terbuka'},
 {'code': 'MECH-4',
  'name': '4.3 Faktor K1, K2, KF, KV dan faktor pengaruh total Kσ/Kτ',
  'source': 'DIN 743-1 pers. 8–9; DIN 743-2 kl. 6–8 via NormCalc/Axomek/MechanixCalc',
  'range': 'Baja poros; K1 menurut kelas material',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'Kσ = (βσ/K2(d) + 1/KFσ − 1)/KV; Kτ analog dengan βτ, KFτ. K1(deff) = faktor '
                  'ukuran teknologis (kekuatan turun karena penampang besar mengeras kurang dalam; '
                  'deff = diameter saat perlakuan panas, biasanya diameter terbesar); K2(d) = '
                  'faktor ukuran geometris (=1 tarik, <1 lentur/puntir, turun dengan d); KF = '
                  'faktor kekasaran permukaan dari Rz [µm] (bukan Ra!) dan σB; KV ≥1 = faktor '
                  'penguatan permukaan (rolling, shot peening, nitridasi, case hardening). Semua '
                  'tak berdimensi. Contoh rumus terbuka sebagian: untuk satu kelas baja contoh '
                  'MechanixCalc: K1(σB)=1−0,26·lg(deff/16), K1(σS)=1−0,34·lg(deff/16); '
                  'K2=1−0,2·lg(d/7,5)/lg(20); KFσ=1−0,22·lg(Rz)·(lg(σB(d)/20)−1), lg = log10, '
                  'd/deff [mm], σB [MPa]. Koefisien ini bergantung kelas material — **tidak '
                  'yakin** untuk dipakai umum tanpa tabel standar.',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: Rumus contoh K1/K2/KF terbuka sebagian; tabel KV lengkap tidak tersedia '
            'terbuka'},
 {'code': 'MECH-4',
  'name': '4.4 Kekuatan fatik komponen σWK, sensitivitas tegangan rata-rata ψ, amplitudo izin σADK '
          'kasus 1/2',
  'source': 'DIN 743-1 pers. 5–7, 10–24 via NormCalc/Axomek',
  'range': 'Amplitudo konstan/ekivalen kerusakan',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Kekuatan fatik spesimen halus dari kekuatan tarik di diameter acuan dB '
                  '(biasanya 16 mm): σzdW≈0,4σB, σbW≈0,5σB, τtW≈0,3σB [MPa]. Kekuatan komponen '
                  'pada tegangan rata-rata nol: σWK = σW(dB)·K1(deff)/K (per jenis tegangan). '
                  'Sensitivitas tegangan rata-rata: ψσK = σWK/(2·K1·σB(dB) − σWK). Tegangan '
                  'rata-rata ekivalen (distorsi): σmv = √((σzdm+σbm)² + 3τtm²), τmv = σmv/√3. '
                  'Amplitudo izin: kasus 1 (tegangan rata-rata konstan): σADK = σWK − ψ·σmv; kasus '
                  '2 (rasio rata-rata/amplitudo konstan, pilihan standar bila ragu): σADK = σWK/(1 '
                  '+ ψ·σmv/σa). Keduanya dibatasi cabang luluh komponen.',
  'impl': 'din743_component_fatigue',
  'reason': None},
 {'code': 'MECH-4',
  'name': '4.5 Keamanan fatik SD ≥ Smin',
  'source': 'DIN 743-1 pers. 2, kl. 4.1 via NormCalc/Axomek',
  'range': 'Setiap penampang kritis',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'SD = 1/√[ (σzda/σzdADK + σba/σbADK)² + (τta/τtADK)² ] ≥ Smin. Semua σ/τ [MPa], '
                  'SD tak berdimensi. Suku normal dijumlah linier dulu, lalu kuadratik dengan '
                  'geser.',
  'impl': 'din743_fatigue_safety',
  'reason': None},
 {'code': 'MECH-4',
  'name': '4.6 Keamanan statis SF (deformasi permanen)',
  'source': 'DIN 743-1 pers. 25, 31–32, Tabel 2–3 via NormCalc',
  'range': 'Beban maksimum',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'SF = 1/√[ (σzd,max/σzdFK + σb,max/σbFK)² + (τt,max/τtFK)² ] ≥ Smin. Batas luluh '
                  'komponen: σFK = K1(deff)·K2F·γF·σS(dB); τtFK = K1(deff)·K2F·σS(dB)/√3. K2F = '
                  'penopang plastis statis (1,2 lentur/puntir poros pejal; berongga lebih kecil: '
                  'lentur 1,1, puntir 1,0 menurut NormCalc; tarik 1); γF = kenaikan batas luluh di '
                  'takik melingkar (1,00 untuk ασ≤1,5 sampai 1,15 untuk ασ>3; puntir selalu 1). '
                  'σmax dari beban maksimum (termasuk faktor beban puncak/start-up bila ada).',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: γF dan K2F sebagian terbuka; contoh SF tidak dapat dihitung ulang penuh dari '
            'kutipan terbuka'},
 {'code': 'MECH-4',
  'name': '4.7 Defleksi poros tumpuan sederhana, beban titik tak di tengah',
  'source': 'Shigley bab 7 (koefisien pengaruh) via EngineeringBible',
  'range': 'Balok elastis linier, tumpuan sederhana',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'beban W [N] di jarak a dari tumpuan kiri, b=L−a, span L [m]: defleksi di x≤a: '
                  'δ(x)=W·b·x·(L²−b²−x²)/(6EIL); di x>a: δ(x)=W·a·(L−x)·(2Lx−x²−a²)/(6EIL). Di '
                  'titik beban: δa=W·a²b²/(3EIL). E modulus Young [Pa], I=π(d⁴−di⁴)/64 [m⁴], δ '
                  '[m]. Superposisi untuk banyak beban: yj=Σ Wi·δ(xj,ai) dengan δ di sini '
                  'koefisien pengaruh per satuan beban.',
  'impl': 'shaft_deflection_point_load',
  'reason': None},
 {'code': 'MECH-4',
  'name': '4.8 Defleksi & kemiringan kasus baku (tengah, UDL, kantilever)',
  'source': 'Tabel defleksi baku via ExamHike',
  'range': 'Balok prismatik elastis',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'tumpuan sederhana beban tengah W: δmax=WL³/(48EI), kemiringan ujung '
                  'θ=WL²/(16EI). Tumpuan sederhana UDL w [N/m]: δmax=5wL⁴/(384EI), '
                  'θujung=wL³/(24EI). Kantilever beban ujung W: δ=WL³/(3EI), θ=WL²/(2EI). '
                  'Kantilever UDL: δ=wL⁴/(8EI), θ=wL³/(6EI). θ [rad].',
  'impl': 'shaft_deflection_standard_cases',
  'reason': None},
 {'code': 'MECH-4',
  'name': '4.9 Puntiran φ = TL/(GJ), τ = Tr/J',
  'source': 'Mekanika material baku via WaterResourcesHub',
  'range': 'Poros lingkaran elastis',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'τ(r)=T·r/J, τmax=T·c/J=16T/(πd³) pejal; sudut puntir φ=TL/(GJ), per satuan '
                  'panjang φ/L=T/(GJ). J=π(d⁴−di⁴)/32 [m⁴], G modulus geser [Pa], T [N·m], L [m], '
                  'φ [rad] (×180/π untuk derajat), c=d/2.',
  'impl': 'shaft_torsion',
  'reason': None},
 {'code': 'MECH-4',
  'name': '4.10 Putaran kritis massa tunggal & poros seragam',
  'source': 'Shigley pers. 7-22 via EngineeringBible',
  'range': 'Tumpuan sederhana, massa titik',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'satu massa m [kg] di tengah span tumpuan sederhana: δst=W L³/(48EI), W=mg; '
                  'ωc=√(g/δst)=√(48EI/(mL³))=√(k/m) [rad/s]; nc=60ωc/(2π) [rpm]; bentuk praktis '
                  'nc≈946/√δst[mm] rpm. Poros seragam saja (tanpa massa tambahan): '
                  'ωs=(π/L)²·√(EI/(ρA)), ρ densitas [kg/m³], A [m²]. Bentuk umum koefisien ujung: '
                  'f=((βL)²/2π)√(EI/(ρAL⁴)) dengan βL menurut tumpuan.',
  'impl': 'critical_speed_single_mass',
  'reason': None},
 {'code': 'MECH-4',
  'name': '4.11 Metode Rayleigh',
  'source': 'Shigley pers. 7-23, Contoh 7-5 via EngineeringBible',
  'range': 'Beberapa massa titik',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'ωR=√(g·ΣWi·yi / ΣWi·yi²), yi defleksi statis di massa i akibat semua berat [m], '
                  'Wi=mi·g [N]. nc=60ωR/(2π).',
  'impl': 'rayleigh_critical_speed',
  'reason': None},
 {'code': 'MECH-4',
  'name': '4.12 Aturan Dunkerley',
  'source': 'Shigley pers. 7-32 via EngineeringBible',
  'range': 'Kombinasi massa + massa poros',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '1/ω²=Σ mi·δii (δii defleksi di i akibat beban satuan di i [m/N]) untuk '
                  'massa-massa saja; gabungan dengan massa poros: 1/ω²=1/ωR²+1/ωs², atau '
                  '1/ω²=1/ωs²+Σ1/ωi² dengan ωi kritis tiap massa sendiri.',
  'impl': 'dunkerley_critical_speed',
  'reason': None},
 {'code': 'MECH-5',
  'name': '5.1 Geometri spline involute ISO 4156 (D, Db, mayor/minor, s)',
  'source': 'ISO 4156-1 via RoyMech/Volteq/XemStudio',
  'range': 'Modul metrik, side fit, α=30°/37,5°/45°',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'modul m [mm], jumlah gigi z, sudut tekan α. Diameter pitch/referensi D=m·z; '
                  'diameter basis Db=D·cosα=m·z·cosα; pitch sirkular p=π·m; tebal gigi dasar '
                  's=p/2=π·m/2 dan lebar ruang dasar E=p/2 di lingkaran pitch; pitch basis '
                  'pb=π·m·cosα. Diameter mayor eksternal: 30°: m(z+1); 37,5° fillet root: '
                  'm(z+0,9); 45°: m(z+0,8). Diameter minor eksternal: 30° flat root m(z−1,5), '
                  'fillet root m(z−1,8); 37,5° m(z−1,4); 45° m(z−1,2). Diameter mayor internal '
                  'minimum: 30° flat m(z+1,5), fillet m(z+1,8); 37,5° m(z+1,4); 45° m(z+1,2). '
                  'Radius bentuk cF=0,1m (disebut satu sumber). Semua [mm]. Nilai dasar ini pada '
                  'deviasi efektif esv=0; diameter mayor/minor standar memuat suku esv/tanαD dan '
                  'kelonggaran machining (T+λ)/tanαD.',
  'impl': 'spline_geometry',
  'reason': None},
 {'code': 'MECH-5',
  'name': '5.2 Ukuran over pins spline',
  'source': 'ISO 4156-1/ANSI B92.2M via Volteq',
  'range': 'Spline eksternal, pin ukur',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'pin ukur diameter DR [mm] duduk di ruang gigi; sudut tekan di titik kontak φ '
                  'dari inv φ = s/D + inv α + DR/Db − π/z, dengan inv α=tanα−α (α radian). Ukuran '
                  'over dua pin eksternal z genap: MRe=Db/cosφ + DR; z ganjil: suku pertama dikali '
                  'cos(90°/z). Simbol seperti 5.1.',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: Diameter pin tabel ISO 4156-2 tidak tersedia terbuka'},
 {'code': 'MECH-5',
  'name': '5.3 Tekanan flank, geser gigi, geser inti spline',
  'source': 'Metode SAE/ANSI B92.1 (Dudley) via Volteq; Axomek',
  'range': 'Spline tetap, torsi statis/ekivalen',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'metode SAE/ANSI B92.1 (Dudley) yang dipakai kalkulator terbuka untuk spline ISO '
                  '4156: geser gigi τ=2·T·Ks/(L·z·t·D); tekanan flank σc=2·T·Ks/(L·z·h·D), h '
                  'tinggi engagement ≈0,9m flat root atau 1,0m fillet root; geser inti di minor '
                  'τinti=16·T·Ks/(π·Die³). T torsi [N·mm bila L,D,t,h mm → MPa], L panjang '
                  'engagement [mm], t tebal gigi di pitch [mm], Ks faktor servis gabungan '
                  '(aplikasi, distribusi beban, umur). Bentuk lain terbuka (Axomek): tekanan pada '
                  'overlap flank dengan 75% gigi memikul, tinggi overlap ISO 4156 0,785m–0,98m '
                  'pada 30° untuk z 6–50 (dari ISO 4156-1 Tabel 1 menurut Axomek), geser gigi '
                  'terhadap Re/3. Kedua bentuk tidak identik definisi faktornya — jangan campur Ks '
                  'dengan faktor 0,75.',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: Bukan rumus ISO 4156 sendiri; tekanan izin sangat bergantung kondisi'},
 {'code': 'MECH-5',
  'name': '5.4 Ukuran pasak DIN 6885 & panjang efektif',
  'source': 'DIN 6885-1 via Baouch/MechanixCalc',
  'range': 'Pasak paralel bentuk A/B/C',
  'status_raw': 'tidak tersedia terbuka',
  'confident': False,
  'formula_text': 'untuk diameter poros d dipilih penampang pasak b×h [mm] dan kedalaman alur '
                  'poros t1, hub t2 dari tabel DIN 6885-1 menurut rentang d. Panjang efektif '
                  '(bearing) lp: bentuk A (ujung bulat) lp=l−b; bentuk C (satu ujung bulat) '
                  'lp=l−b/2; bentuk B (ujung kotak) lp=l. l panjang pasak [mm]. Kedalaman efektif '
                  'hub untuk tekanan ≈h−t1 (sebelum koreksi chamfer/kelengkungan DIN 6892 metode '
                  'B).',
  'impl': None,
  'reason': "status 'tidak tersedia terbuka': tabel/data berbayar atau terkunci, tidak "
            'diisi/dikarang; catatan riset: Tabel b×h/t1/t2 lengkap berbayar; hanya baris contoh '
            'terbuka'},
 {'code': 'MECH-5',
  'name': '5.5 Pasak: gaya, geser, remuk (crushing), panjang minimum',
  'source': 'Shigley §7-7 / DIN 6892 metode B via Baouch/Axomek',
  'range': 'Hub tetap, torsi satu arah/ekivalen',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'gaya di permukaan poros F=2T/d [N; T N·mm, d mm]. Geser pasak τ=F/(b·lp). '
                  'Tekanan remuk hub pm=F/((h−t1)·lp); poros pa=F/(t1·lp). Panjang efektif minimum '
                  'lp ≥ F·S/min(0,577·Re,pasak·b; Re,hub·(h−t1); Re,poros·t1), S faktor keamanan, '
                  'Re batas luluh [MPa]. Bentuk DIN 6892 metode B: p=2·T·KA·Kλ/(d·h′·ltr·i·φ) '
                  'dengan KA faktor aplikasi, Kλ faktor distribusi beban sepanjang hub, h′ '
                  'kedalaman bearing terkoreksi chamfer/kelengkungan, i jumlah pasak, φ faktor '
                  'pembagian dua pasak — rincian Kλ/h′ dari grafik/tabel standar.',
  'impl': 'parallel_key_check',
  'reason': None},
 {'code': 'MECH-5',
  'name': '5.6 ISO 286: satuan toleransi i dan grade IT',
  'source': 'ISO 286-1:2010 via Calibr/MechaHandbook',
  'range': 'Ukuran nominal ≤500 mm (rumus i)',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'satuan toleransi i=0,45·∛D+0,001·D [µm], D rata-rata geometris rentang ukuran '
                  '[mm], untuk ukuran ≤500 mm. Grade: IT5=7i, IT6=10i, IT7=16i, IT8=25i, IT9=40i, '
                  'IT10=64i, IT11=100i, IT12=160i, IT13=250i (dibulatkan ke nilai standar); dari '
                  'IT6 tiap grade ≈1,6× sebelumnya, lima grade =10×. IT adalah lebar zona '
                  'toleransi total [µm], bukan ±.',
  'impl': 'iso286_tolerance_unit',
  'reason': None},
 {'code': 'MECH-5',
  'name': '5.7 ISO 286: deviasi fundamental, batas, kelonggaran/interferensi suaian',
  'source': 'ISO 286-1/-2:2010 via Calibr/Skill-Lync',
  'range': 'Sistem lubang/poros basis, 20 °C',
  'status_raw': 'tidak tersedia terbuka',
  'confident': False,
  'formula_text': 'huruf = posisi zona (deviasi fundamental, deviasi terdekat garis nol), angka = '
                  'lebar IT. Huruf besar lubang (ES/EI deviasi atas/bawah), huruf kecil poros '
                  '(es/ei). Batas: lubang A–H diberi EI, ES=EI+IT; poros a–h diberi es, ei=es−IT; '
                  'dari J/j ke atas sebaliknya (dengan aturan koreksi Δ untuk lubang K,M,N ≤IT8 '
                  'dan P–ZC ≤IT7 di atas 3 mm menurut ringkasan). H: EI=0; h: es=0; JS/js: ±IT/2. '
                  'Suaian: kelonggaran min = lubang min − poros max; kelonggaran max = lubang max '
                  '− poros min; negatif = interferensi. Jenis: kelonggaran (clearance), transisi, '
                  'interferensi. Sistem lubang basis (H) lazim.',
  'impl': None,
  'reason': "status 'tidak tersedia terbuka': tabel/data berbayar atau terkunci, tidak "
            'diisi/dikarang; catatan riset: Rumus/tabel deviasi per huruf lengkap berbayar; contoh '
            'H7/g6 terbuka'},
 {'code': 'MECH-5',
  'name': '5.8 Press fit: tekanan kontak Lamé',
  'source': 'Shigley §3-16 / DIN 7190-1 elastis via TorqueMath',
  'range': 'Silinder dinding tebal elastis, panjang sama',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'p=δ/(d·[(1/Eh)·((Do²+d²)/(Do²−d²)+νh)+(1/Es)·((d²+di²)/(d²−di²)−νs)]). δ '
                  'interferensi diametral efektif [mm], d diameter suaian [mm], Do diameter luar '
                  'hub, di diameter dalam poros berongga (0 pejal → suku poros (1−νs)/Es), Eh/Es '
                  'modulus [MPa], ν Poisson, p [MPa]. Sama material, poros pejal: '
                  'p=E·δ·(Do²−d²)/(2·d·Do²).',
  'impl': 'press_fit_pressure',
  'reason': None},
 {'code': 'MECH-5',
  'name': '5.9 Press fit: tegangan hub & poros',
  'source': 'Lamé via TorqueMath/CalcFormula',
  'range': 'Elastis',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'hub di bore: σt=p·(Do²+d²)/(Do²−d²) (tarik), σr=−p, '
                  'σv=√(σt²−σtσr+σr²)=√(σt²+σt·p+p²) (von Mises, σz≈0 ujung bebas). Poros pejal: '
                  'σt=σr=−p → σv=p. Poros berongga di bore: σt=−2p·d²/(d²−di²).',
  'impl': 'press_fit_stresses',
  'reason': None},
 {'code': 'MECH-5',
  'name': '5.10 Press fit: torsi slip, gaya aksial/press',
  'source': 'Friksi Coulomb via TorqueMath/RapidDatum',
  'range': 'μ diketahui',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'gaya friksi aksial F=μ·p·π·d·L [N]; torsi slip T=F·d/2=μ·p·π·d²·L/2 [N·mm]. L '
                  'panjang kontak [mm], μ koefisien friksi. Gaya press perakitan memakai bentuk '
                  'sama dengan μ press (bisa beda dari μ slip).',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: μ sangat tersebar; rentang terbuka lebar'},
 {'code': 'MECH-5',
  'name': '5.11 Shrink fit ΔT, penghalusan kekasaran, efek suhu',
  'source': 'DIN 7190 via TorqueMath',
  'range': 'Pemanasan hub',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'pemanasan hub ΔT=(δmax+kelonggaran rakit)/(αh·d) [K], α koefisien muai [1/K]; '
                  'satu kalkulator memakai kelonggaran 0,001·d (0,1%). Penghalusan kekasaran saat '
                  'press: δeff=δukur−0,8·(Rz,poros+Rz,bore) [µm bila Rz µm] menurut ringkasan DIN '
                  '7190. Perubahan interferensi suhu operasi: Δδ=d·(αs−αh)·(T−T0) (tanda menurut '
                  'definisi; hub memuai lebih → δ turun).',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: Koefisien 0,8 penghalusan dari ringkasan sekunder'},
 {'code': 'MECH-6',
  'name': '6.1 Basquin σa=σf′(2N)^b dan invers umur',
  'source': 'Basquin 1910 via NRTech/OmniKalc',
  'range': 'HCF, R=−1, amplitudo konstan',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'σa=σf′·(2Nf)^b; invers Nf=½·(σa/σf′)^(1/b). σa amplitudo tegangan [MPa], Nf '
                  'siklus ke gagal, 2Nf reversals, σf′ koefisien kekuatan fatik [MPa] (intersep di '
                  '1 reversal, dekat kekuatan fraktur sejati), b eksponen kekuatan fatik tak '
                  'berdimensi, negatif, lazim −0,05…−0,20 logam (−0,05…−0,12 disebut untuk baja di '
                  'beberapa sumber).',
  'impl': 'basquin',
  'reason': None},
 {'code': 'MECH-6',
  'name': '6.2 Batas fatik taksiran & faktor koreksi Se',
  'source': 'Shigley via MechDatum/catatan terbuka',
  'range': 'Baja terutama',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'Se=ka·kb·kc·kd·ke·kf·Se′ (bentuk Shigley/Marin: permukaan, ukuran, beban, suhu, '
                  'keandalan, lain-lain), Se′ batas fatik spesimen uji putar-lentur. Taksiran '
                  'terbuka baja: Se′≈0,5·Sut. Aluminium umumnya tanpa batas fatik sejati — pakai '
                  'kekuatan pada N tertentu.',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: Tabel faktor Marin lengkap tidak tersedia terbuka di sumber dibuka'},
 {'code': 'MECH-6',
  'name': '6.3 Goodman termodifikasi',
  'source': 'Goodman via TutorialsCenter/FFPACK',
  'range': 'Tegangan rata-rata tarik, ductile',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'σa/Se + σm/Sut = 1/n; amplitudo ekivalen bolak-balik penuh σar=σa/(1−σm/Sut). '
                  'σm tegangan rata-rata [MPa] (tarik positif), Se batas fatik terkoreksi atau '
                  'kekuatan fatik pada N target, Sut kekuatan tarik, n faktor keamanan (beban naik '
                  'proporsional σa dan σm). Untuk lentur+puntir: bentuk von Mises '
                  'σ′a=√((Kfσa,b)²+3(Kfsτa,t)²), σ′m analog, lalu Goodman — perlakuan Kf pada σm '
                  'bervariasi antar sumber, catat pilihan.',
  'impl': 'goodman',
  'reason': None},
 {'code': 'MECH-6',
  'name': '6.4 Gerber (+Soderberg, Langer)',
  'source': 'Gerber via TutorialsCenter/MechDatum',
  'range': 'Ductile',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Gerber: σa/Se+(σm/Sut)²=1 pada batas; dengan n proporsional: '
                  'n·σa/Se+(n·σm/Sut)²=1 (selesaikan kuadratik); σar Gerber=σa/(1−(σm/Sut)²). '
                  'Soderberg: σa/Se+σm/Sy=1/n. Langer (luluh): σa+σm=Sy/n.',
  'impl': 'gerber',
  'reason': None},
 {'code': 'MECH-6',
  'name': '6.5 Kt→Kf Peterson q=1/(1+ap/r)',
  'source': 'Peterson 1959 via ScienceDirect Topics',
  'range': 'Takik permukaan, baja',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'Kf=1+q(Kt−1), q=(Kf−1)/(Kt−1), 0≤q≤1. Kt faktor konsentrasi elastis (geometri), '
                  'Kf faktor takik fatik (rasio batas fatik halus/bertakik nominal). Peterson: '
                  'q=1/(1+ap/r), r radius akar takik [mm], ap konstanta material Peterson [mm]. '
                  'Pendekatan terbuka untuk baja kekuatan relatif tinggi (Su>560 MPa): '
                  'ap[mm]=0,0254·(2079/Su[MPa])^1,8 aksial/lentur; ap=0,01524·(2079/Su)^1,8 '
                  'puntir.',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: ap(Su) hanya pendekatan Su>560 MPa menurut sumber'},
 {'code': 'MECH-6',
  'name': '6.6 Neuber q=1/(1+√a/√r) sebagai pembanding',
  'source': 'Neuber/Shigley Fig. 6-20 via CalcEngines/NRTech',
  'range': 'Baja, lentur/aksial & puntir',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'q=1/(1+√a/√r), Kf=1+q(Kt−1). √a konstanta Neuber [√mm atau √in menurut fit], '
                  'fit Shigley Fig. 6-20: a=0,246−3,08×10⁻³Sut+1,51×10⁻⁵Sut²−2,67×10⁻⁸Sut³ (Sut '
                  'kpsi, a √in, lentur/aksial) menurut NRTech; rentang Sut 30–220 kpsi.',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: Jangan campur konstanta Peterson dan Neuber'},
 {'code': 'MECH-6',
  'name': '6.7 Miner linier D=Σni/Ni',
  'source': 'Palmgren 1924/Miner 1945 via NRTech',
  'range': 'Spektrum blok, S-N sama R',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'D=Σ ni/Ni; di=ni/Ni fraksi umur level i. ni siklus terpakai, Ni siklus ke gagal '
                  'level itu dari kurva S-N (sudah dikoreksi tegangan rata-rata/notch per level). '
                  'Gagal diprediksi D=1; pengulangan spektrum ke gagal =1/D per blok; sisa umur '
                  'fraksi 1−D.',
  'impl': 'miner_damage',
  'reason': None},
 {'code': 'MECH-6',
  'name': '6.8 Varian Miner: original/elementary/Haibach',
  'source': 'Via Maschinenbaurechner',
  'range': 'Amplitudo di bawah lutut S-N',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'kurva umur terbatas N(σa)=ND·(σD/σa)^k, σD kekuatan di lutut [MPa], ND siklus '
                  'lutut, k kemiringan (log-log). Original Miner: σa<σD → Ni=∞ (tanpa kerusakan). '
                  'Elementary Miner: garis diteruskan kemiringan k sama ke bawah lutut. Modified '
                  'Miner (Haibach): kemiringan lebih landai di bawah lutut (rincian eksponen tidak '
                  'dibuka di kutipan). Urutan D_elementary≥D_Haibach≥D_original.',
  'impl': 'miner_variant_damage',
  'reason': None},
 {'code': 'MECH-6',
  'name': '6.9 FKM: kekuatan material komponen Rm, Rp, σW,zd',
  'source': 'FKM ed. 7 (2020) via Axomek',
  'range': 'Baja/besi cor/aluminium, tegangan nominal',
  'status_raw': 'tidak tersedia terbuka',
  'confident': False,
  'formula_text': 'Rm=Kd,m·KA·Rm,N; Rp=Kd,p·KA·Rp,N. Rm,N/Rp,N kekuatan tarik/luluh nominal '
                  'material [MPa], Kd faktor ukuran teknologis (FKM pers. 1.2.8, konstanta deff,N '
                  'dan ad dari tabel material §5.1), KA faktor anisotropi. Kekuatan fatik '
                  'material: σW,zd=fW,σ·Rm; τW,s=fW,τ·σW,zd (Tabel 2.2.1). Contoh terbuka: '
                  'fW,σ=0,45 baja quenched-and-tempered menurut Axomek.',
  'impl': None,
  'reason': "status 'tidak tersedia terbuka': tabel/data berbayar atau terkunci, tidak "
            'diisi/dikarang; catatan riset: Konstanta tabel material 5.1/2.2.1 berbayar, kecuali '
            'fW,σ contoh'},
 {'code': 'MECH-6',
  'name': '6.10 FKM: faktor desain KWK dan SWK',
  'source': 'FKM pers. 2.3.2, Tabel 2.3.6/2.3.8 via Axomek',
  'range': 'Tegangan nominal',
  'status_raw': 'tidak tersedia terbuka',
  'confident': False,
  'formula_text': 'Kf=Kt/(n(r)·n(d)) (pers. 2.3.2): Kt faktor konsentrasi, n(r) support number '
                  'gradien takik, n(d) support number gradien nominal 2/d lentur/puntir. Faktor '
                  'desain KWK=(Kf+1/KR−1)/KV dalam transkripsi Axomek (KR faktor kekasaran Tabel '
                  '2.3.6, KV faktor perlakuan permukaan Tabel 2.3.8 batas bawah; bentuk persis '
                  'kurung **tidak yakin** dari transkripsi sekunder). Kekuatan fatik komponen '
                  'SWK=σW,zd/KWK (geser τW,s/KWK).',
  'impl': None,
  'reason': "status 'tidak tersedia terbuka': tabel/data berbayar atau terkunci, tidak "
            'diisi/dikarang; catatan riset: KR/KV/support number lengkap berbayar'},
 {'code': 'MECH-6',
  'name': '6.11 FKM: faktor tegangan rata-rata KAK, amplitudo variabel KBK, SBK',
  'source': 'FKM §2.4.2, pers. 2.4.41 via Axomek',
  'range': 'Kasus F1/F2, umur terbatas/spektrum',
  'status_raw': 'tidak tersedia terbuka',
  'confident': False,
  'formula_text': 'sensitivitas tegangan rata-rata Mσ=aM·10⁻³·Rm+bM (aM,bM per material); faktor '
                  'tegangan rata-rata KAK dari Mσ dan rasio tegangan, kasus F2 rasio tegangan '
                  'konstan (default) atau F1 tegangan rata-rata konstan (§2.4.2). Faktor amplitudo '
                  'variabel KBK: =1 umur tak hingga; =(10⁶/N)^(1/k) amplitudo konstan di bawah '
                  'lutut (k=5 normal, 8 geser baja menurut Axomek); atau akumulasi kerusakan '
                  'spektrum Miner consistent (pilihan pedoman) / elementary dengan jumlah Miner '
                  'efektif Dm pers. 2.4.41 (0,3–1 baja). Kekuatan fatik SBK=KBK·KAK·SWK, dibatasi '
                  'maksimum 0,75·Rp·npl·KAK (npl faktor penopang plastis).',
  'impl': None,
  'reason': "status 'tidak tersedia terbuka': tabel/data berbayar atau terkunci, tidak "
            'diisi/dikarang; catatan riset: aM/bM dan Dm efektif lengkap berbayar'},
 {'code': 'MECH-6',
  'name': '6.12 FKM: utilisasi aBK/aSK dan faktor keamanan jD/jges',
  'source': 'FKM Tabel 2.5.1 via Axomek',
  'range': 'Penilaian statis + fatik',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'utilisasi siklik aBK=σa·jD/SBK per jenis tegangan, digabung (baja: '
                  '√((aBK,zd+aBK,b)²+aBK,t²) menurut transkripsi Axomek); jD=jF·jG/KT,D (jF '
                  'konsekuensi kegagalan/inspeksi Tabel 2.5.1: 1,2–1,5; jG faktor cor; KT,D faktor '
                  'suhu). Statis: SSK=Rp·npl, jges=jG·max(jm·Rp/Rm, jp) (probabilitas beban '
                  'puncak). Lulus bila aBK≤1 dan aSK≤1; keamanan dilaporkan jD/aBK dan jges/aSK.',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: Rentang jF terbuka; tabel penuh berbayar'},
 {'code': 'MECH-7',
  'name': 'Throat & panjang efektif fillet',
  'source': 'EN 1993-1-8 §4.5.2 via sumber terbuka',
  'range': 'Fillet kaki sama, baja struktur',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`a = z/√2 ≈ 0,707z`; `Aw = a·Leff`. a=throat efektif (mm), z=kaki/leg (mm), '
                  'Aw=luas throat (mm²), Leff=panjang efektif (mm). Gaya per satuan panjang '
                  'q=F/Leff (N/mm).',
  'impl': 'fillet_weld_throat',
  'reason': None},
 {'code': 'MECH-7',
  'name': 'Metode directional EN',
  'source': 'EN 1993-1-8 §4.5.3.2',
  'range': 'ULS statik, beban terfaktor',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`√(σ⊥²+3(τ⊥²+τ∥²)) ≤ fu/(βw·γM2)` dan `σ⊥ ≤ 0,9fu/γM2`. σ⊥ tegangan normal '
                  'bidang throat (MPa=N/mm²), τ⊥ geser tegak lurus sumbu las pada bidang throat, '
                  'τ∥ geser sejajar sumbu, fu kuat tarik ultimit logam induk terlemah (MPa), βw '
                  'faktor korelasi (–), γM2 faktor parsial (–). Untuk beban transversal per las F '
                  '(N) panjang L: σ⊥=τ⊥=F/(√2·a·L). Beban longitudinal: τ∥=F/(a·L).',
  'impl': 'en_directional_weld',
  'reason': None},
 {'code': 'MECH-7',
  'name': 'Metode simplified EN',
  'source': 'EN 1993-1-8 §4.5.3.3',
  'range': 'ULS statik',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`Fw,Ed ≤ Fw,Rd = fvw,d·a`; `fvw,d = fu/(√3·βw·γM2)`. Fw,Ed resultan gaya desain '
                  'per satuan panjang (N/mm), Fw,Rd tahanan per satuan panjang (N/mm), fvw,d kuat '
                  'geser desain throat (MPa), a throat (mm).',
  'impl': 'en_simplified_weld',
  'reason': None},
 {'code': 'MECH-7',
  'name': 'Butt full-penetration = logam induk',
  'source': 'EN 1993-1-8 §4.7.1 via sumber terbuka',
  'range': 'Matching consumable, kualitas disyaratkan',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'bila full penetration, consumable matching/overmatching, dan kualitas '
                  'disyaratkan terpenuhi, tahanan diambil sama logam induk: cek penampang induk '
                  '`σ=F/A`, `σ=M/W` (MPa; F N, A mm², M N·mm, W mm³), tanpa cek throat terpisah.',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: Syarat kualitas/inspeksi rinci tidak tersedia terbuka'},
 {'code': 'MECH-7',
  'name': 'AWS D1.1 ASD 0,30FEXX / LRFD 0,60FEXX',
  'source': 'AWS D1.1/AISC 360 via sumber terbuka',
  'range': 'Fillet baja, beban servis (ASD) / terfaktor (LRFD)',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'ASD `fv,allow=0,30·FEXX` pada throat, beban servis; nominal `Fnw=0,60·FEXX`, '
                  'LRFD φ=0,75 ⇒ desain 0,45FEXX pada throat, beban terfaktor. Kapasitas per '
                  'panjang ASD `q=0,707·z·0,30FEXX`. FEXX kuat tarik klasifikasi elektroda (MPa), '
                  'z leg (mm), q N/mm. Faktor arah AISC `Fnw=0,60FEXX(1+0,50 sin^1,5θ)`, θ sudut '
                  'beban terhadap sumbu las — relevan AISC 360, jangan campur tanpa cek edisi: '
                  'tidak yakin untuk klausul AWS persisnya.',
  'impl': 'aws_fillet_capacity',
  'reason': None},
 {'code': 'MECH-7',
  'name': 'S-N FAT IIW m=3',
  'source': 'IIW Recommendations via sumber terbuka',
  'range': 'Detail las, tegangan nominal/hot-spot sesuai kelas',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`ΔσR = FAT·(2×10⁶/N)^(1/m)` ⇔ `N=2×10⁶·(FAT/Δσ)^m`, m=3 untuk detail las '
                  '(tegangan normal). Δσ rentang tegangan (MPa), FAT rentang karakteristik pada '
                  '2×10⁶ siklus (MPa), N siklus. Di atas knee: m berubah 5 (IIW knee 10⁷ menurut '
                  'beberapa sumber; EN 1993-1-9 knee 5×10⁶ — jangan dicampur; nilai knee IIW: '
                  'tidak yakin antar-edisi/sumber, tandai). Hot-spot: FAT 90 load-carrying fillet, '
                  'FAT 100 butt/non-load-carrying menurut MSTECH; effective notch FAT 225 tegangan '
                  'prinsipal maks.',
  'impl': 'iiw_fat_life',
  'reason': None},
 {'code': 'MECH-7',
  'name': 'Palmgren–Miner D=Σn/N',
  'source': 'IIW via paper terbuka',
  'range': 'Amplitudo variabel',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`D=Σ ni/Ni(Δσi)`. ni siklus terhitung (rainflow) pada rentang i, Ni umur S-N '
                  'kelas yang sama pada rentang itu, D kerusakan (–).',
  'impl': 'weld_miner_damage',
  'reason': None},
 {'code': 'MECH-7',
  'name': 'Reduksi las panjang βLw, tabel FAT per detail, minimum AWS per tebal',
  'source': 'Standar asli',
  'range': '—',
  'status_raw': 'tidak tersedia terbuka',
  'confident': False,
  'formula_text': None,
  'impl': None,
  'reason': "status 'tidak tersedia terbuka': tabel/data berbayar atau terkunci, tidak "
            'diisi/dikarang; catatan riset: Jangan diisi dari ingatan'},
 {'code': 'MECH-8',
  'name': 'Rate pegas tekan/tarik R=Gd⁴/(8D³n)',
  'source': 'EN 13906-1/-2 via sumber terbuka',
  'range': 'Kawat bulat, heliks silindris',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`R=k=G·d⁴/(8·D³·n)`; `F=R·s` (tekan), s=F/R. R N/mm, G modulus geser MPa=N/mm², '
                  'd diameter kawat mm, D diameter coil rata-rata=OD−d mm, n coil aktif –, F N, s '
                  'defleksi mm. Indeks `w=C=D/d`.',
  'impl': 'spring_rate',
  'reason': None},
 {'code': 'MECH-8',
  'name': 'Tegangan geser terkoreksi Wahl/Bergsträsser + batas statik',
  'source': 'EN 13906/Shigley via terbuka',
  'range': 'Indeks 4–12',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'tak terkoreksi `τ=8FD/(πd³)`; terkoreksi `τk=kf·τ`. Bergsträsser (EN/Shigley) '
                  '`kf=(w+0,5)/(w−0,75)=(4C+2)/(4C−3)`; Wahl `KW=(4C−1)/(4C−4)+0,615/C`. τ,τk MPa, '
                  'F N, D/d mm.',
  'impl': 'spring_shear_stress',
  'reason': None},
 {'code': 'MECH-8',
  'name': 'Panjang solid & clash allowance',
  'source': 'Shigley ch.10 via terbuka',
  'range': 'Ujung plain/squared/ground',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'tergantung ujung: plain Nt=Na, Ls=d(Nt+1); plain-ground Nt=Na+1, Ls=d·Nt; '
                  'squared Nt=Na+2, Ls=d(Nt+1); squared-ground Nt=Na+2, Ls=d·Nt '
                  '(EngineeringBible/Shigley Tabel 10-1 ringkasan). `Fs=R(L0−Ls)`, clash allowance '
                  'lazim ≥15% defleksi kerja maks (sumber terbuka Shigley practice).',
  'impl': 'spring_solid_length',
  'reason': None},
 {'code': 'MECH-8',
  'name': 'Buckling pegas tekan',
  'source': 'Shigley pers.10-12/10-13 via terbuka',
  'range': 'Tanpa guide, ujung tertentu',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'absolut stabil bila `L0 < (πD/α)·√[2(E−G)/(2G+E)] ≈ 2,63D/α` (baja Shigley; '
                  'sumber lain 2,58 tergantung E/G — tidak yakin angka tunggal). α: 0,5 kedua '
                  'ujung rata/fixed, 0,707 rata–pivot, 1,0 pivot–pivot, 2,0 fixed–free. λ=αL0/D. '
                  'Di atas batas, defleksi kritis ycr menurut Shigley pers.10-12 (bentuk terbuka '
                  'di MechanixCalc).',
  'impl': 'spring_buckling_limit',
  'reason': None},
 {'code': 'MECH-8',
  'name': 'Surge/frekuensi alami',
  'source': 'Shigley via terbuka',
  'range': 'Kedua ujung di pelat',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'kedua ujung di pelat `fn=(d/(2πD²n))·√(G/(2ρ))` (SI: d,D m; G Pa; ρ kg/m³; fn '
                  'Hz), setara `fn=½√(R/m_aktif)`, m=ρ(πd²/4)(πDn).',
  'impl': 'spring_surge_frequency',
  'reason': None},
 {'code': 'MECH-8',
  'name': 'Pegas tarik: initial tension & hook',
  'source': 'EN 13906-2/Shigley via terbuka',
  'range': 'Close-wound, loop/hook',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`F=F0+R·s` (s=0 sampai F>F0); R seperti §1, Na≈Nb+G/E (Shigley, hook ikut) atau '
                  'n body (EN ringkasan). Tegangan body §2. Hook bending titik A: '
                  '`σA=F[KA·16D/(πd³)+4/(πd²)]`, KA=(4C1²−C1−1)/(4C1(C1−1)), C1=2r1/d. Hook '
                  "torsion B: `τB=KB'·8FD/(πd³)`, KB'=(4C2−1)/(4C2−4), C2=2r2/d. Tegangan initial "
                  'pilihan Shigley (psi): τi=33.500/e^(0,105C) ±1.000(4−(C−3)/6,5); Fi=τiπd³/(8D).',
  'impl': 'extension_spring',
  'reason': None},
 {'code': 'MECH-8',
  'name': 'Pegas torsi Rα=Ed⁴/(3667Dn), σq',
  'source': 'EN 13906-3 via terbuka',
  'range': 'Kawat bulat, lengan',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`Rα=Ed⁴/(3667·D·n)` N·mm/derajat (3667=64·180/π); `M=Rα·α`; bending kawat '
                  '`σ=32M/(πd³)`, terkoreksi `σq=q·σ`, q=(w+0,07)/(w−0,75) (EN ringkasan) atau '
                  'Ki=(4C²−C−1)/(4C(C−1)) (Shigley). E MPa, d/D mm, M N·mm, α derajat. Shigley '
                  'rate/turn d⁴E/(10,8DNa) (10,8 termasuk gesekan arbor; teori 10,2).',
  'impl': 'torsion_spring_rate',
  'reason': None},
 {'code': 'MECH-8',
  'name': 'O-ring squeeze/fill/stretch',
  'source': 'ISO 3601/Parker ORD 5700 via terbuka',
  'range': 'Elastomer ~70 Shore A awal',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': "squeeze `q=(d2'−h)/d2'`; fill `f=(πd2'²/4)/(h·b)`; stretch piston "
                  "`s=d_groove/d1−1`; penipisan pendekatan `d2'≈d2(1−s/2)` (s>0). d1 ID ring mm, "
                  'd2 penampang (W/CS) mm, h kedalaman gland mm, b lebar gland mm, semua %. Target '
                  'ringkasan Parker/Marco: squeeze face 20–30%, radial statik 15–25% (sumber lain '
                  '18–25% — tidak yakin rentang tunggal), reciprocating 10–20%; fill ~75% target, '
                  '60–85%, worst-case ≤90%; stretch 0–5% (idealnya 1–5% piston; rod ~0).',
  'impl': 'oring_squeeze_fill',
  'reason': None},
 {'code': 'MECH-8',
  'name': 'Ekstrusi & back-up ring',
  'source': 'Parker via terbuka',
  'range': 'Tekanan/celah/kekerasan',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'tekanan mendorong elastomer ke celah diametral; batas celah turun saat tekanan '
                  'naik, naik saat kekerasan naik. Back-up ring di sisi tekanan rendah (satu arah: '
                  '1; dua arah: 2), gland diperlebar. Pertimbangkan back-up di atas ~103,5 bar '
                  'menurut Parker ringkasan BDRWorks; sumber lain menyebut >10 MPa — ambang '
                  'tunggal: tidak yakin, tergantung celah/kekerasan.',
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: Kurva persis tidak tersedia terbuka'},
 {'code': 'MECH-8',
  'name': 'Tabel groove ISO 3601-2, Rm kawat EN 10270 per d',
  'source': 'Standar asli',
  'range': '—',
  'status_raw': 'tidak tersedia terbuka',
  'confident': False,
  'formula_text': None,
  'impl': None,
  'reason': "status 'tidak tersedia terbuka': tabel/data berbayar atau terkunci, tidak "
            'diisi/dikarang; catatan riset: Jangan diisi'},
)


# --- MECH-1: gear ---

def gear_geometry_and_forces(T1_Nm, d1_mm=None, m_mm=None, z1=None, z2=None,
                             beta_deg=0.0, alpha_t_deg=None):
    """Geometri dasar dan gaya tangensial gear (MECH-1 §1).

    d=m*z (spur) atau mn*z/cos(beta) (helical, m_mm=mn), a=(d1+d2)/2,
    u=z2/z1, Ft=2000*T1/d1 [N; T1 N*m, d1 mm], Fr=Ft*tan(alpha_t),
    Fa=Ft*tan(beta). Komponen yang inputnya tidak ada tidak dihitung.
    """
    out = {}
    cos_beta = math.cos(math.radians(beta_deg))
    if d1_mm is None and m_mm is not None and z1 is not None:
        d1_mm = m_mm * z1 / cos_beta
    if d1_mm is None or d1_mm <= 0:
        raise ValueError("berikan d1_mm, atau m_mm dan z1")
    out["d1_mm"] = d1_mm
    if m_mm is not None and z2 is not None:
        d2 = m_mm * z2 / cos_beta
        out["d2_mm"] = d2
        out["center_distance_mm"] = (d1_mm + d2) / 2.0
    if z1 is not None and z2 is not None:
        out["ratio_u"] = z2 / z1
    ft = 2000.0 * T1_Nm / d1_mm
    out["Ft_N"] = ft
    if alpha_t_deg is not None:
        out["Fr_N"] = ft * math.tan(math.radians(alpha_t_deg))
    out["Fa_N"] = ft * math.tan(math.radians(beta_deg))
    return out


def iso6336_contact_stress(Ft_N, d1_mm, b_mm, u, KA, Kv, KHbeta, KHalpha,
                           ZH, ZE, Zeps, Zbeta):
    """Tegangan kontak/pitting ISO 6336-2 Metode B (MECH-1 §2) [MPa].

    sigmaH=ZH*ZE*Zeps*Zbeta*sqrt(Ft/(d1*b)*(u+1)/u)
           *sqrt(KA*Kv*KHbeta*KHalpha).
    Semua faktor Z/K adalah input: faktor rinci sebagian tidak
    tersedia terbuka menurut riset, jadi tidak ada nilai bawaan.
    """
    if min(Ft_N, d1_mm, b_mm, u) <= 0:
        raise ValueError("Ft, d1, b, u harus positif")
    return (ZH * ZE * Zeps * Zbeta
            * math.sqrt(Ft_N / (d1_mm * b_mm) * (u + 1.0) / u)
            * math.sqrt(KA * Kv * KHbeta * KHalpha))


def iso6336_root_stress(Ft_N, b_mm, mn_mm, YF, YS, Ybeta, Yeps,
                        KA, Kv, KFbeta, KFalpha):
    """Tegangan akar gigi ISO 6336-3 Metode B (MECH-1 §4) [MPa].

    sigmaF=Ft/(b*mn)*YF*YS*Ybeta*Yeps*KA*Kv*KFbeta*KFalpha.
    YF/YS tabel rinci tidak tersedia terbuka: wajib input pemanggil.
    """
    if min(Ft_N, b_mm, mn_mm) <= 0:
        raise ValueError("Ft, b, mn harus positif")
    return (Ft_N / (b_mm * mn_mm) * YF * YS * Ybeta * Yeps
            * KA * Kv * KFbeta * KFalpha)


def agma_geometry_factor_I(phi_t_deg, mG):
    """Faktor geometri pitting AGMA I, eksternal, spur mN=1 (MECH-1 §9).

    I=(cos(phi_t)*sin(phi_t)/2)*mG/(mG+1).
    """
    phi = math.radians(phi_t_deg)
    return (math.cos(phi) * math.sin(phi) / 2.0) * mG / (mG + 1.0)


def agma_pitting_stress(Wt_N, Ko, Kv, Ks, Km, Cf, dp_mm, b_mm, I, Cp):
    """Tegangan pitting AGMA 2001 (MECH-1 §9) [MPa].

    sigma_c=Cp*sqrt(Wt*Ko*Kv*Ks*Km*Cf/(dp*b*I)).
    Cp dan faktor lain input (Cp baja-baja disebut sumber riset,
    tetapi tidak ditanam sebagai bawaan di sini).
    """
    if min(Wt_N, dp_mm, b_mm, I) <= 0:
        raise ValueError("Wt, dp, b, I harus positif")
    return Cp * math.sqrt(Wt_N * Ko * Kv * Ks * Km * Cf
                          / (dp_mm * b_mm * I))


# --- MECH-2: bearing ---

def bearing_L10(C, P, bearing="ball"):
    """Umur rating dasar L10=(C/P)^p [juta revolusi] (MECH-2 §1).

    p=3 bola, p=10/3 rol. C dan P satuan gaya sama (mis. kN).
    """
    if C <= 0 or P <= 0:
        raise ValueError("C dan P harus positif")
    exponents = {"ball": 3.0, "roller": 10.0 / 3.0}
    if bearing not in exponents:
        raise ValueError(f"bearing tidak dikenal: {bearing!r}")
    return (C / P) ** exponents[bearing]


def bearing_L10h(L10_million_rev, n_rpm):
    """Umur jam L10h=1e6*L10/(60*n) (MECH-2 §2)."""
    if n_rpm <= 0:
        raise ValueError("n harus positif")
    return 1.0e6 * L10_million_rev / (60.0 * n_rpm)


def bearing_modified_life(L10, a1, aISO):
    """Umur modifikasi Lnm=a1*aISO*L10 (MECH-2 §5).

    aISO dibatasi maksimum 50 sesuai catatan riset; nilai yang
    dipakai dilaporkan agar pembatasan tidak tersembunyi.
    """
    a_iso_used = min(aISO, 50.0)
    return {"Lnm": a1 * a_iso_used * L10, "aISO_used": a_iso_used}


def bearing_a1(S_percent):
    """Faktor reliabilitas a1 (MECH-2 §6), S reliabilitas [%] 90-99,95.

    a1=0,95*[ln(100/S)/ln(100/90)]^(2/3)+0,05.
    """
    if not (90.0 <= S_percent < 100.0):
        raise ValueError("S harus 90<=S<100 persen")
    return (0.95 * (math.log(100.0 / S_percent)
                    / math.log(100.0 / 90.0)) ** (2.0 / 3.0) + 0.05)


def kappa_viscosity(nu_mm2_s, n_rpm, Dpw_mm):
    """Rasio viskositas kappa=nu/nu1 (MECH-2 §7).

    nu1=45000*n^-0,83*Dpw^-0,5 (n<1000), 4500*n^-0,5*Dpw^-0,5 (n>=1000).
    kappa>4 diambil 4 (kappa_capped); kappa mentah tetap dilaporkan.
    """
    if min(nu_mm2_s, n_rpm, Dpw_mm) <= 0:
        raise ValueError("nu, n, Dpw harus positif")
    if n_rpm < 1000.0:
        nu1 = 45000.0 * n_rpm ** -0.83 * Dpw_mm ** -0.5
    else:
        nu1 = 4500.0 * n_rpm ** -0.5 * Dpw_mm ** -0.5
    kappa = nu_mm2_s / nu1
    return {"nu1": nu1, "kappa": kappa, "kappa_capped": min(kappa, 4.0)}


def bearing_static_C0_definition(Dw_mm, kind="ball"):
    """Definisi rating statik C0 ISO 76 (MECH-2 §9).

    C0 menimbulkan deformasi permanen total ~0,0001*Dw pada kontak
    terberat; tegangan kontak pusat terkait: bola lain 4200 MPa,
    self-aligning bola 4600 MPa, rol 4000 MPa (nilai disebut riset).
    Ini definisi, bukan rumus C0 dari geometri (faktor f0 tabel).
    """
    stresses = {"ball": 4200.0, "self_aligning_ball": 4600.0,
                "roller": 4000.0}
    if kind not in stresses:
        raise ValueError(f"kind tidak dikenal: {kind!r}")
    if Dw_mm <= 0:
        raise ValueError("Dw harus positif")
    return {"permanent_deformation_mm": 0.0001 * Dw_mm,
            "contact_stress_MPa": stresses[kind]}


def bearing_static_equivalent(Fr, Fa, X0=None, Y0=None, C0=None,
                              deep_groove=False):
    """Beban statik ekuivalen P0 dan s0=C0/P0 (MECH-2 §10).

    Umum: P0=X0*Fr+Y0*Fa, tidak kurang dari Fr (radial).
    Deep groove: P0=max(Fr, 0,6*Fr+0,5*Fa). X0/Y0 per tipe: input.
    """
    if deep_groove:
        p0 = max(Fr, 0.6 * Fr + 0.5 * Fa)
    else:
        if X0 is None or Y0 is None:
            raise ValueError("berikan X0 dan Y0, atau deep_groove=True")
        p0 = max(Fr, X0 * Fr + Y0 * Fa)
    out = {"P0": p0}
    if C0 is not None:
        out["s0"] = C0 / p0
    return out


# --- MECH-3: baut VDI 2230 ---

def tightening_factor(FMmax, FMmin):
    """Faktor pengencangan alpha_A=FMmax/FMmin (MECH-3 §1)."""
    if FMmin <= 0:
        raise ValueError("FMmin harus positif")
    return FMmax / FMmin


def required_clamp_force(FKQ, FKP, FKA):
    """Gaya jepit perlu FKerf=max(FKQ, FKP+FKA) (MECH-3 §2).

    FKQ/FKP/FKA input: rincian eksentrik FKQ tidak tersedia terbuka
    dan kurung rumus sumber ambigu menurut riset.
    """
    return max(FKQ, FKP + FKA)


def bolt_load_factor(deltaS, deltaP, n, FA=None):
    """Faktor beban baut Phi dan pembagian beban kerja (MECH-3 §4).

    Phi=deltaP/(deltaS+deltaP), Phi_n=n*Phi, FSA=Phi_n*FA,
    FPA=(1-Phi_n)*FA. delta resiliensi [mm/N] adalah input
    (perhitungan kerucut deformasi deltaP tidak yakin/berbayar).
    n faktor introduksi beban (riset: 0,5 bila tidak tahu).
    """
    if deltaS <= 0 or deltaP <= 0 or not (0.0 < n <= 1.0):
        raise ValueError("deltaS,deltaP>0 dan 0<n<=1")
    phi = deltaP / (deltaS + deltaP)
    phi_n = n * phi
    out = {"Phi": phi, "Phi_n": phi_n}
    if FA is not None:
        out["FSA"] = phi_n * FA
        out["FPA"] = (1.0 - phi_n) * FA
    return out


def embedding_loss(fZ_mm, deltaS, deltaP):
    """Kehilangan prategang embedding FZ=fZ/(deltaS+deltaP) (MECH-3 §5).

    fZ total embedding [mm] input (per permukaan menurut tabel riset).
    """
    if deltaS + deltaP <= 0:
        raise ValueError("resiliensi total harus positif")
    return fZ_mm / (deltaS + deltaP)


def assembly_preload(FKerf, Phi_n, FAmax, FZ, delta_Fth, alpha_A):
    """Prategang rakit FMmin/FMmax (MECH-3 §6).

    FMmin=FKerf+(1-Phi_n)*FAmax+FZ+delta_Fth; FMmax=alpha_A*FMmin.
    delta_Fth positif berarti kehilangan termal (konvensi riset).
    """
    fm_min = FKerf + (1.0 - Phi_n) * FAmax + FZ + delta_Fth
    return {"FMmin": fm_min, "FMmax": alpha_A * fm_min}


def permissible_preload_FMzul(A0_mm2, Rp02_MPa, d2_mm, d0_mm, P_mm, muG,
                              nu=0.9):
    """Prategang izin FMzul, utilisasi nu*Rp0,2 gabungan (MECH-3 §7) [N].

    FMzul=A0*nu*Rp0,2/sqrt(1+3*[(3/2)*(d2/d0)*(P/(pi*d2)+1,155*muG)]^2).
    nu=0,9 adalah bawaan yang disebut riset; muG friksi ulir minimum.
    """
    if min(A0_mm2, Rp02_MPa, d2_mm, d0_mm, P_mm) <= 0 or muG < 0:
        raise ValueError("input geometri/kekuatan harus positif, muG>=0")
    term = 1.5 * (d2_mm / d0_mm) * (P_mm / (math.pi * d2_mm)
                                    + 1.155 * muG)
    return A0_mm2 * nu * Rp02_MPa / math.sqrt(1.0 + 3.0 * term ** 2)


def tightening_torque_MA(FM_N, P_mm, d2_mm, muG, DKm_mm, muK):
    """Torsi pengencangan MA (MECH-3 §8).

    MA=FM*(0,16*P+0,58*d2*muG+DKm/2*muK) [N*mm]; juga dalam N*m.
    """
    ma_nmm = FM_N * (0.16 * P_mm + 0.58 * d2_mm * muG
                     + DKm_mm / 2.0 * muK)
    return {"MA_Nmm": ma_nmm, "MA_Nm": ma_nmm / 1000.0}


# --- MECH-4: poros DIN 743 ---

def din743_nominal_stress(d_mm, di_mm=0.0, Fzd_N=None, Mb_Nmm=None,
                          Mt_Nmm=None):
    """Tegangan nominal DIN 743 penampang lingkaran (MECH-4 §4.1).

    Wb=pi*(d^4-di^4)/(32d), Wt=pi*(d^4-di^4)/(16d), A=pi*(d^2-di^2)/4.
    sigma_zd=Fzd/A, sigma_b=Mb/Wb, tau_t=Mt/Wt [MPa bila N dan mm].
    """
    if not (d_mm > di_mm >= 0):
        raise ValueError("perlu d>di>=0")
    area = math.pi * (d_mm ** 2 - di_mm ** 2) / 4.0
    wb = math.pi * (d_mm ** 4 - di_mm ** 4) / (32.0 * d_mm)
    wt = math.pi * (d_mm ** 4 - di_mm ** 4) / (16.0 * d_mm)
    out = {"A_mm2": area, "Wb_mm3": wb, "Wt_mm3": wt}
    if Fzd_N is not None:
        out["sigma_zd_MPa"] = Fzd_N / area
    if Mb_Nmm is not None:
        out["sigma_b_MPa"] = Mb_Nmm / wb
    if Mt_Nmm is not None:
        out["tau_t_MPa"] = Mt_Nmm / wt
    return out


def din743_component_fatigue(sigmaB_MPa, K1, K_factor, sigma_mv_MPa,
                             sigma_a_MPa=None, kind="bending"):
    """Kekuatan fatik komponen dan amplitudo izin DIN 743 (MECH-4 §4.4).

    sigmaW: tarik 0,4*sigmaB, lentur 0,5*sigmaB, puntir 0,3*sigmaB.
    sigmaWK=sigmaW*K1/K, psi=sigmaWK/(2*K1*sigmaB-sigmaWK).
    Kasus 1 (rata-rata konstan): sigmaADK=sigmaWK-psi*sigma_mv.
    Kasus 2 (rasio konstan): sigmaWK/(1+psi*sigma_mv/sigma_a).
    Cabang batas luluh komponen TIDAK diterapkan (hanya disebut,
    tidak dirinci terbuka menurut riset) — cek terpisah wajib.
    K_factor (K_sigma/K_tau) input: faktor K1/K2/KF/KV tidak yakin.
    """
    ratios = {"axial": 0.4, "bending": 0.5, "torsion": 0.3}
    if kind not in ratios:
        raise ValueError(f"kind tidak dikenal: {kind!r}")
    if sigmaB_MPa <= 0 or K_factor <= 0:
        raise ValueError("sigmaB dan K_factor harus positif")
    sigma_w = ratios[kind] * sigmaB_MPa
    sigma_wk = sigma_w * K1 / K_factor
    psi = sigma_wk / (2.0 * K1 * sigmaB_MPa - sigma_wk)
    out = {"sigmaW_MPa": sigma_w, "sigmaWK_MPa": sigma_wk, "psi": psi,
           "sigmaADK_case1_MPa": sigma_wk - psi * sigma_mv_MPa}
    if sigma_a_MPa is not None:
        if sigma_a_MPa <= 0:
            raise ValueError("sigma_a harus positif")
        out["sigmaADK_case2_MPa"] = sigma_wk / (
            1.0 + psi * sigma_mv_MPa / sigma_a_MPa)
    return out


def din743_fatigue_safety(sigma_zd_a=0.0, sigma_zd_ADK=None,
                          sigma_b_a=0.0, sigma_b_ADK=None,
                          tau_t_a=0.0, tau_t_ADK=None):
    """Keamanan fatik SD DIN 743 (MECH-4 §4.5).

    SD=1/sqrt((sigma_zd_a/sigma_zd_ADK+sigma_b_a/sigma_b_ADK)^2
              +(tau_t_a/tau_t_ADK)^2). Smin metode = 1,2 (cek pemanggil).
    Amplitudo nol tidak memerlukan ADK pasangannya.
    """
    def ratio(amp, adk):
        if amp == 0.0:
            return 0.0
        if adk is None or adk <= 0:
            raise ValueError("ADK positif wajib untuk amplitudo bukan nol")
        return amp / adk
    normal = ratio(sigma_zd_a, sigma_zd_ADK) + ratio(sigma_b_a, sigma_b_ADK)
    shear = ratio(tau_t_a, tau_t_ADK)
    denom = math.hypot(normal, shear)
    if denom == 0:
        raise ValueError("semua amplitudo nol: SD tak hingga")
    return 1.0 / denom


def shaft_deflection_point_load(W_N, L_m, a_m, x_m, E_Pa, I_m4):
    """Defleksi poros tumpuan sederhana, beban titik (MECH-4 §4.7) [m].

    Beban W di jarak a dari kiri, b=L-a. Di titik beban
    delta_a=W*a^2*b^2/(3*E*I*L). Tanda: besar defleksi searah beban.
    """
    if not (0.0 < a_m < L_m) or not (0.0 <= x_m <= L_m):
        raise ValueError("perlu 0<a<L dan 0<=x<=L")
    if E_Pa <= 0 or I_m4 <= 0:
        raise ValueError("E dan I harus positif")
    b_m = L_m - a_m
    if x_m <= a_m:
        delta = (W_N * b_m * x_m * (L_m ** 2 - b_m ** 2 - x_m ** 2)
                 / (6.0 * E_Pa * I_m4 * L_m))
    else:
        delta = (W_N * a_m * (L_m - x_m)
                 * (2.0 * L_m * x_m - x_m ** 2 - a_m ** 2)
                 / (6.0 * E_Pa * I_m4 * L_m))
    return {"delta_at_x_m": delta,
            "delta_at_load_m": W_N * a_m ** 2 * b_m ** 2
            / (3.0 * E_Pa * I_m4 * L_m)}


def shaft_deflection_standard_cases(case, load, L_m, E_Pa, I_m4):
    """Defleksi/kemiringan kasus baku balok prismatik (MECH-4 §4.8).

    case: 'simply_supported_center' (load=W N), 'simply_supported_udl'
    (load=w N/m), 'cantilever_end' (W), 'cantilever_udl' (w).
    Mengembalikan delta_max [m] dan theta [rad] (ujung/beban).
    """
    if L_m <= 0 or E_Pa <= 0 or I_m4 <= 0:
        raise ValueError("L, E, I harus positif")
    ei = E_Pa * I_m4
    if case == "simply_supported_center":
        return {"delta_max_m": load * L_m ** 3 / (48.0 * ei),
                "theta_end_rad": load * L_m ** 2 / (16.0 * ei)}
    if case == "simply_supported_udl":
        return {"delta_max_m": 5.0 * load * L_m ** 4 / (384.0 * ei),
                "theta_end_rad": load * L_m ** 3 / (24.0 * ei)}
    if case == "cantilever_end":
        return {"delta_max_m": load * L_m ** 3 / (3.0 * ei),
                "theta_end_rad": load * L_m ** 2 / (2.0 * ei)}
    if case == "cantilever_udl":
        return {"delta_max_m": load * L_m ** 4 / (8.0 * ei),
                "theta_end_rad": load * L_m ** 3 / (6.0 * ei)}
    raise ValueError(f"case tidak dikenal: {case!r}")


def shaft_torsion(T_Nm, L_m, G_Pa, d_m, di_m=0.0):
    """Puntiran poros lingkaran (MECH-4 §4.9).

    J=pi*(d^4-di^4)/32, tau_max=T*(d/2)/J, phi=T*L/(G*J) [rad].
    """
    if not (d_m > di_m >= 0) or G_Pa <= 0:
        raise ValueError("perlu d>di>=0 dan G>0")
    j = math.pi * (d_m ** 4 - di_m ** 4) / 32.0
    phi = T_Nm * L_m / (G_Pa * j)
    return {"J_m4": j, "tau_max_Pa": T_Nm * (d_m / 2.0) / j,
            "phi_rad": phi, "phi_deg": math.degrees(phi)}


def critical_speed_single_mass(m_kg, L_m, E_Pa, I_m4, rho=None, A_m2=None):
    """Putaran kritis massa tunggal di tengah span (MECH-4 §4.10).

    omega_c=sqrt(48*E*I/(m*L^3)), n_c=60*omega_c/(2pi) [rpm].
    Bila rho dan A diberikan: poros seragam saja
    omega_s=(pi/L)^2*sqrt(E*I/(rho*A)).
    """
    if min(m_kg, L_m, E_Pa, I_m4) <= 0:
        raise ValueError("m, L, E, I harus positif")
    omega = math.sqrt(48.0 * E_Pa * I_m4 / (m_kg * L_m ** 3))
    out = {"omega_c": omega, "n_c_rpm": 60.0 * omega / (2.0 * math.pi)}
    if rho is not None and A_m2 is not None:
        omega_s = (math.pi / L_m) ** 2 * math.sqrt(E_Pa * I_m4
                                                   / (rho * A_m2))
        out["omega_shaft_uniform"] = omega_s
        out["n_shaft_uniform_rpm"] = 60.0 * omega_s / (2.0 * math.pi)
    return out


def rayleigh_critical_speed(weights_N, deflections_m, g=9.81):
    """Metode Rayleigh beberapa massa (MECH-4 §4.11).

    omega_R=sqrt(g*sum(Wi*yi)/sum(Wi*yi^2)); yi defleksi statis di
    massa i akibat semua berat. Sedikit overestimate menurut riset.
    """
    if len(weights_N) != len(deflections_m) or not weights_N:
        raise ValueError("weights dan deflections sama panjang, tidak kosong")
    num = sum(w * y for w, y in zip(weights_N, deflections_m))
    den = sum(w * y ** 2 for w, y in zip(weights_N, deflections_m))
    if den <= 0:
        raise ValueError("defleksi tidak boleh semuanya nol")
    omega = math.sqrt(g * num / den)
    return {"omega_R": omega, "n_c_rpm": 60.0 * omega / (2.0 * math.pi)}


def dunkerley_critical_speed(omega_components):
    """Aturan Dunkerley (MECH-4 §4.12): 1/omega^2=sum(1/omega_i^2).

    omega_components kritis tiap massa/poros sendiri-sendiri [rad/s].
    Underestimate menurut riset.
    """
    if not omega_components or any(w <= 0 for w in omega_components):
        raise ValueError("omega_components positif, tidak kosong")
    omega = 1.0 / math.sqrt(sum(1.0 / w ** 2 for w in omega_components))
    return {"omega": omega, "n_c_rpm": 60.0 * omega / (2.0 * math.pi)}


# --- MECH-5: spline, pasak, suaian, press fit ---

def spline_geometry(m_mm, z, alpha_deg):
    """Geometri dasar spline involute ISO 4156, esv=0 (MECH-5 §5.1) [mm].

    D=m*z, Db=D*cos(alpha), p=pi*m, s=E=p/2, pb=pi*m*cos(alpha).
    Diameter mayor/minor dasar per alpha 30/37,5/45 derajat seperti
    dicatat riset; toleransi lengkap tidak tersedia terbuka dan
    tidak termasuk di sini.
    """
    if m_mm <= 0 or z <= 0:
        raise ValueError("m dan z harus positif")
    alpha = math.radians(alpha_deg)
    d_pitch = m_mm * z
    out = {"D_mm": d_pitch, "Db_mm": d_pitch * math.cos(alpha),
           "circular_pitch_mm": math.pi * m_mm,
           "tooth_thickness_s_mm": math.pi * m_mm / 2.0,
           "space_width_E_mm": math.pi * m_mm / 2.0,
           "base_pitch_mm": math.pi * m_mm * math.cos(alpha)}
    if alpha_deg == 30.0:
        out.update({
            "major_external_mm": m_mm * (z + 1.0),
            "minor_external_flat_mm": m_mm * (z - 1.5),
            "minor_external_fillet_mm": m_mm * (z - 1.8),
            "major_internal_min_flat_mm": m_mm * (z + 1.5),
            "major_internal_min_fillet_mm": m_mm * (z + 1.8)})
    elif alpha_deg == 37.5:
        out.update({
            "major_external_fillet_mm": m_mm * (z + 0.9),
            "minor_external_mm": m_mm * (z - 1.4),
            "major_internal_min_mm": m_mm * (z + 1.4)})
    elif alpha_deg == 45.0:
        out.update({
            "major_external_mm": m_mm * (z + 0.8),
            "minor_external_mm": m_mm * (z - 1.2),
            "major_internal_min_mm": m_mm * (z + 1.2)})
    else:
        raise ValueError("alpha harus 30, 37,5, atau 45 derajat")
    return out


def parallel_key_check(T_Nmm, d_mm, b_mm, lp_mm, h_mm, t1_mm,
                       Re_key_MPa=None, Re_hub_MPa=None,
                       Re_shaft_MPa=None, S=1.0):
    """Pasak paralel: gaya, geser, remuk, panjang minimum (MECH-5 §5.5).

    F=2T/d, tau=F/(b*lp), p_hub=F/((h-t1)*lp), p_shaft=F/(t1*lp).
    Bila ketiga Re diberikan: lp_min=F*S/min(0,577*Re_key*b;
    Re_hub*(h-t1); Re_shaft*t1). Ukuran b/h/t1 input (tabel DIN 6885
    tidak tersedia terbuka).
    """
    if min(d_mm, b_mm, lp_mm, t1_mm) <= 0 or h_mm <= t1_mm:
        raise ValueError("dimensi positif dan h>t1")
    force = 2.0 * T_Nmm / d_mm
    out = {"F_N": force, "tau_MPa": force / (b_mm * lp_mm),
           "p_hub_MPa": force / ((h_mm - t1_mm) * lp_mm),
           "p_shaft_MPa": force / (t1_mm * lp_mm)}
    if None not in (Re_key_MPa, Re_hub_MPa, Re_shaft_MPa):
        capacity = min(0.577 * Re_key_MPa * b_mm,
                       Re_hub_MPa * (h_mm - t1_mm),
                       Re_shaft_MPa * t1_mm)
        out["lp_min_mm"] = force * S / capacity
    return out


def iso286_tolerance_unit(D_mm, grade=None):
    """Satuan toleransi ISO 286 i=0,45*D^(1/3)+0,001*D [um] (MECH-5 §5.6).

    D rata-rata geometris rentang ukuran [mm], rumus untuk <=500 mm.
    Grade IT5-IT13 dengan pengali riset (7,10,16,25,40,64,100,160,250);
    hasil TIDAK dibulatkan ke nilai standar (pembulatan tabel standar).
    """
    if not (0 < D_mm <= 500.0):
        raise ValueError("rumus i untuk 0<D<=500 mm")
    i_um = 0.45 * D_mm ** (1.0 / 3.0) + 0.001 * D_mm
    out = {"i_um": i_um}
    if grade is not None:
        multipliers = {5: 7, 6: 10, 7: 16, 8: 25, 9: 40, 10: 64,
                       11: 100, 12: 160, 13: 250}
        if grade not in multipliers:
            raise ValueError("grade IT yang didukung: 5-13")
        out["IT_um_unrounded"] = multipliers[grade] * i_um
    return out


def press_fit_pressure(delta_mm, d_mm, Do_mm, Eh_MPa, Es_MPa,
                       nu_h, nu_s, di_mm=0.0):
    """Tekanan kontak press fit Lamé (MECH-5 §5.8) [MPa].

    p=delta/(d*[(1/Eh)*((Do^2+d^2)/(Do^2-d^2)+nu_h)
                +(1/Es)*((d^2+di^2)/(d^2-di^2)-nu_s)]).
    delta interferensi diametral efektif; di=0 poros pejal.
    """
    if delta_mm < 0 or not (Do_mm > d_mm > di_mm >= 0):
        raise ValueError("perlu delta>=0 dan Do>d>di>=0")
    if Eh_MPa <= 0 or Es_MPa <= 0:
        raise ValueError("modulus harus positif")
    hub = (1.0 / Eh_MPa) * ((Do_mm ** 2 + d_mm ** 2)
                            / (Do_mm ** 2 - d_mm ** 2) + nu_h)
    if di_mm == 0.0:
        shaft = (1.0 - nu_s) / Es_MPa
    else:
        shaft = (1.0 / Es_MPa) * ((d_mm ** 2 + di_mm ** 2)
                                  / (d_mm ** 2 - di_mm ** 2) - nu_s)
    return delta_mm / (d_mm * (hub + shaft))


def press_fit_stresses(p_MPa, d_mm, Do_mm, di_mm=0.0):
    """Tegangan hub dan poros press fit (MECH-5 §5.9) [MPa].

    Hub di bore: sigma_t=p*(Do^2+d^2)/(Do^2-d^2), sigma_r=-p,
    sigma_v=sqrt(sigma_t^2+sigma_t*p+p^2) (ujung bebas, sigma_z~0).
    Poros pejal: sigma_v=p. Poros berongga di bore:
    sigma_t=-2*p*d^2/(d^2-di^2).
    """
    if not (Do_mm > d_mm > di_mm >= 0):
        raise ValueError("perlu Do>d>di>=0")
    sigma_t = p_MPa * (Do_mm ** 2 + d_mm ** 2) / (Do_mm ** 2 - d_mm ** 2)
    out = {"hub_sigma_t_MPa": sigma_t, "hub_sigma_r_MPa": -p_MPa,
           "hub_sigma_v_MPa": math.sqrt(sigma_t ** 2
                                        + sigma_t * p_MPa + p_MPa ** 2)}
    if di_mm == 0.0:
        out["shaft_sigma_v_MPa"] = abs(p_MPa)
    else:
        out["shaft_bore_sigma_t_MPa"] = (-2.0 * p_MPa * d_mm ** 2
                                         / (d_mm ** 2 - di_mm ** 2))
    return out


# --- MECH-6: fatik umum ---

def basquin(sigma_f_prime_MPa, b, Nf=None, sigma_a_MPa=None):
    """Persamaan Basquin sigma_a=sigma_f'*(2Nf)^b (MECH-6 §6.1).

    Berikan Nf untuk sigma_a, atau sigma_a_MPa untuk Nf invers
    Nf=0,5*(sigma_a/sigma_f')^(1/b). sigma_f' dan b dari fit material.
    """
    if sigma_f_prime_MPa <= 0 or b == 0:
        raise ValueError("sigma_f'>0 dan b!=0")
    if Nf is not None:
        if Nf <= 0:
            raise ValueError("Nf harus positif")
        return {"sigma_a_MPa": sigma_f_prime_MPa * (2.0 * Nf) ** b}
    if sigma_a_MPa is not None:
        if sigma_a_MPa <= 0:
            raise ValueError("sigma_a harus positif")
        return {"Nf": 0.5 * (sigma_a_MPa / sigma_f_prime_MPa) ** (1.0 / b)}
    raise ValueError("berikan Nf atau sigma_a_MPa")


def goodman(sigma_a, sigma_m, Se, Sut):
    """Goodman termodifikasi (MECH-6 §6.3).

    n dari sigma_a/Se+sigma_m/Sut=1/n (beban naik proporsional);
    amplitudo ekivalen sigma_ar=sigma_a/(1-sigma_m/Sut).
    Cek luluh terpisah wajib (tidak termasuk di sini).
    """
    if Se <= 0 or Sut <= 0:
        raise ValueError("Se dan Sut harus positif")
    denom = sigma_a / Se + sigma_m / Sut
    if denom <= 0 or sigma_m >= Sut:
        raise ValueError("di luar domain Goodman (sigma_m<Sut, jumlah>0)")
    return {"n": 1.0 / denom,
            "sigma_ar": sigma_a / (1.0 - sigma_m / Sut)}


def gerber(sigma_a, sigma_m, Se, Sut):
    """Gerber (MECH-6 §6.4): sigma_a/Se+(sigma_m/Sut)^2=1 pada batas.

    n proporsional menyelesaikan n*sigma_a/Se+(n*sigma_m/Sut)^2=1
    (kuadratik, akar positif); sigma_ar=sigma_a/(1-(sigma_m/Sut)^2).
    """
    if Se <= 0 or Sut <= 0 or abs(sigma_m) >= Sut:
        raise ValueError("Se,Sut>0 dan |sigma_m|<Sut")
    a_coef = (sigma_m / Sut) ** 2
    b_coef = sigma_a / Se
    if a_coef == 0:
        n = 1.0 / b_coef if b_coef > 0 else None
    else:
        n = (-b_coef + math.sqrt(b_coef ** 2 + 4.0 * a_coef)) / (2.0 * a_coef)
    return {"n": n, "sigma_ar": sigma_a / (1.0 - a_coef)}


def miner_damage(cycles, lives):
    """Aturan Miner D=sum(ni/Ni) (MECH-6 §6.7).

    cycles dan lives urutan sejajar per level; gagal diprediksi D=1
    (sebaran uji 0,3-3 menurut riset, bukan jaminan).
    """
    if len(cycles) != len(lives) or not cycles:
        raise ValueError("cycles dan lives sama panjang, tidak kosong")
    if any(n < 0 for n in cycles) or any(N <= 0 for N in lives):
        raise ValueError("ni>=0 dan Ni>0")
    return sum(n / N for n, N in zip(cycles, lives))


def miner_variant_damage(blocks, sigma_D, N_D, k, variant,
                         k_haibach=None):
    """Varian Miner di bawah lutut S-N (MECH-6 §6.8).

    blocks: urutan (ni, sigma_a_i). Di atas lutut
    Ni=N_D*(sigma_D/sigma_a)^k untuk semua varian.
    Di bawah lutut: 'original' Ni tak hingga (tanpa kerusakan),
    'elementary' kemiringan k diteruskan, 'haibach' kemiringan
    k_haibach WAJIB input pemanggil (eksponen rincian tidak dibuka
    di kutipan riset, jadi tidak dikarang di sini).
    """
    if sigma_D <= 0 or N_D <= 0 or k <= 0:
        raise ValueError("sigma_D, N_D, k harus positif")
    if variant not in ("original", "elementary", "haibach"):
        raise ValueError(f"variant tidak dikenal: {variant!r}")
    if variant == "haibach" and (k_haibach is None or k_haibach <= 0):
        raise ValueError("varian haibach perlu k_haibach dari pemanggil")
    damage = 0.0
    for ni, sigma_a in blocks:
        if ni < 0 or sigma_a <= 0:
            raise ValueError("ni>=0 dan sigma_a>0 per blok")
        if sigma_a >= sigma_D:
            life = N_D * (sigma_D / sigma_a) ** k
        elif variant == "original":
            continue
        elif variant == "elementary":
            life = N_D * (sigma_D / sigma_a) ** k
        else:
            life = N_D * (sigma_D / sigma_a) ** k_haibach
        damage += ni / life
    return damage


# --- MECH-7: las ---

def fillet_weld_throat(z_mm, L_eff_mm=None, F_N=None):
    """Throat efektif fillet kaki sama a=z/sqrt(2) (MECH-7 §1).

    Aw=a*L_eff, q=F/L_eff bila diberikan. Batas a>=3 mm dan
    L_eff>=max(30,6a) menurut riset adalah cek pemanggil.
    """
    if z_mm <= 0:
        raise ValueError("z harus positif")
    a = z_mm / math.sqrt(2.0)
    out = {"a_mm": a}
    if L_eff_mm is not None:
        out["Aw_mm2"] = a * L_eff_mm
        if F_N is not None:
            out["q_N_per_mm"] = F_N / L_eff_mm
    return out


def en_directional_weld(sigma_perp, tau_perp, tau_par, fu, beta_w, gamma_M2):
    """Metode directional EN 1993-1-8 (MECH-7 §2) [MPa].

    Cek 1: sqrt(sigma_perp^2+3*(tau_perp^2+tau_par^2))<=fu/(beta_w*gamma_M2)
    Cek 2: sigma_perp<=0,9*fu/gamma_M2. beta_w/gamma_M2 input tabel.
    """
    if beta_w <= 0 or gamma_M2 <= 0:
        raise ValueError("beta_w dan gamma_M2 harus positif")
    lhs = math.sqrt(sigma_perp ** 2
                    + 3.0 * (tau_perp ** 2 + tau_par ** 2))
    limit1 = fu / (beta_w * gamma_M2)
    limit2 = 0.9 * fu / gamma_M2
    return {"lhs_MPa": lhs, "limit1_MPa": limit1,
            "sigma_perp_MPa": sigma_perp, "limit2_MPa": limit2,
            "utilization": max(lhs / limit1, sigma_perp / limit2)}


def en_simplified_weld(fu, beta_w, gamma_M2, a_mm):
    """Metode simplified EN 1993-1-8 (MECH-7 §3).

    f_vw_d=fu/(sqrt(3)*beta_w*gamma_M2) [MPa];
    Fw_Rd=f_vw_d*a [N/mm]. beta_w/gamma_M2 input tabel.
    """
    if beta_w <= 0 or gamma_M2 <= 0 or a_mm <= 0:
        raise ValueError("beta_w, gamma_M2, a harus positif")
    f_vw_d = fu / (math.sqrt(3.0) * beta_w * gamma_M2)
    return {"f_vw_d_MPa": f_vw_d, "Fw_Rd_N_per_mm": f_vw_d * a_mm}


def aws_fillet_capacity(FEXX_MPa, z_mm):
    """Kapasitas fillet AWS D1.1/AISC (MECH-7 §5).

    ASD tegangan izin throat 0,30*FEXX (beban servis);
    nominal 0,60*FEXX, LRFD phi=0,75 -> desain 0,45*FEXX
    (beban terfaktor). q_ASD=a*0,30*FEXX per mm, a=z/sqrt(2).
    """
    if FEXX_MPa <= 0 or z_mm <= 0:
        raise ValueError("FEXX dan z harus positif")
    a = z_mm / math.sqrt(2.0)
    return {"ASD_allowable_MPa": 0.30 * FEXX_MPa,
            "LRFD_design_MPa": 0.45 * FEXX_MPa,
            "q_ASD_N_per_mm": a * 0.30 * FEXX_MPa}


def iiw_fat_life(FAT_MPa, delta_sigma_MPa, m=3.0):
    """Kurva S-N FAT IIW m=3 (MECH-7 §6): N=2e6*(FAT/delta_sigma)^m.

    FAT kelas detail adalah input (tabel detail lengkap tidak
    tersedia terbuka). Perubahan kemiringan di knee tidak
    diterapkan (nilai knee tidak yakin antar-sumber menurut riset).
    """
    if FAT_MPa <= 0 or delta_sigma_MPa <= 0 or m <= 0:
        raise ValueError("FAT, delta_sigma, m harus positif")
    return 2.0e6 * (FAT_MPa / delta_sigma_MPa) ** m


def weld_miner_damage(cycles, lives):
    """Palmgren-Miner amplitudo variabel las D=sum(ni/Ni) (MECH-7 §7).

    Ni umur S-N kelas FAT yang sama pada rentang tiap blok.
    D izin (0,5 umum; 0,2 mean berfluktuasi menurut riset) cek pemanggil.
    """
    if len(cycles) != len(lives) or not cycles:
        raise ValueError("cycles dan lives sama panjang, tidak kosong")
    if any(n < 0 for n in cycles) or any(N <= 0 for N in lives):
        raise ValueError("ni>=0 dan Ni>0")
    return sum(n / N for n, N in zip(cycles, lives))


# --- MECH-8: pegas dan O-ring ---

def spring_rate(G_MPa, d_mm, D_mm, n_active):
    """Rate pegas tekan/tarik R=G*d^4/(8*D^3*n) [N/mm] (MECH-8 §1).

    D diameter coil rata-rata; indeks C=D/d ikut dilaporkan.
    """
    if min(G_MPa, d_mm, D_mm, n_active) <= 0:
        raise ValueError("G, d, D, n harus positif")
    return {"R_N_per_mm": G_MPa * d_mm ** 4 / (8.0 * D_mm ** 3 * n_active),
            "index_C": D_mm / d_mm}


def spring_shear_stress(F_N, D_mm, d_mm):
    """Tegangan geser kawat terkoreksi Wahl/Bergsträsser (MECH-8 §2).

    tau=8*F*D/(pi*d^3); kf Bergsträsser=(C+0,5)/(C-0,75);
    KW Wahl=(4C-1)/(4C-4)+0,615/C; C=D/d. Batas statik material
    tidak termasuk (jangan campur batas EN vs Shigley menurut riset).
    """
    if d_mm <= 0 or D_mm <= d_mm:
        raise ValueError("perlu D>d>0")
    c_index = D_mm / d_mm
    tau = 8.0 * F_N * D_mm / (math.pi * d_mm ** 3)
    kf = (c_index + 0.5) / (c_index - 0.75)
    kw = (4.0 * c_index - 1.0) / (4.0 * c_index - 4.0) + 0.615 / c_index
    return {"C": c_index, "tau_MPa": tau,
            "tau_bergstrasser_MPa": kf * tau, "kf": kf,
            "tau_wahl_MPa": kw * tau, "KW": kw}


def spring_solid_length(d_mm, Na, end_type):
    """Panjang solid pegas tekan menurut ujung (MECH-8 §3) [mm].

    plain: Nt=Na, Ls=d*(Nt+1); plain_ground: Nt=Na+1, Ls=d*Nt;
    squared: Nt=Na+2, Ls=d*(Nt+1); squared_ground: Nt=Na+2, Ls=d*Nt.
    """
    table = {"plain": (Na, d_mm * (Na + 1.0)),
             "plain_ground": (Na + 1.0, d_mm * (Na + 1.0)),
             "squared": (Na + 2.0, d_mm * (Na + 3.0)),
             "squared_ground": (Na + 2.0, d_mm * (Na + 2.0))}
    if end_type not in table:
        raise ValueError(f"end_type tidak dikenal: {end_type!r}")
    if d_mm <= 0 or Na <= 0:
        raise ValueError("d dan Na harus positif")
    nt, ls = table[end_type]
    return {"Nt": nt, "Ls_mm": ls}


def spring_buckling_limit(D_mm, alpha, E_MPa, G_MPa, L0_mm=None):
    """Batas stabil absolut buckling pegas tekan (MECH-8 §4).

    Stabil absolut bila L0 < (pi*D/alpha)*sqrt(2(E-G)/(2G+E)).
    Bentuk eksak dipakai, bukan konstanta 2,63/2,58 yang tidak
    yakin angka tunggalnya menurut riset. alpha ujung input
    (0,5 fixed-fixed; 0,707 fixed-pivot; 1 pivot-pivot; 2 fixed-free).
    """
    if min(D_mm, alpha, E_MPa, G_MPa) <= 0 or E_MPa <= G_MPa:
        raise ValueError("D,alpha,E,G positif dan E>G")
    limit = (math.pi * D_mm / alpha) * math.sqrt(
        2.0 * (E_MPa - G_MPa) / (2.0 * G_MPa + E_MPa))
    out = {"L0_abs_stable_limit_mm": limit}
    if L0_mm is not None:
        out["lambda_alpha_L0_D"] = alpha * L0_mm / D_mm
        out["absolutely_stable"] = L0_mm < limit
    return out


def spring_surge_frequency(d_m, D_m, n_active, G_Pa, rho_kg_m3):
    """Frekuensi alami/surge pegas, kedua ujung di pelat (MECH-8 §5) [Hz].

    fn=(d/(2*pi*D^2*n))*sqrt(G/(2*rho)), SI.
    Jaga f_op<=fn/15-20 menurut riset (cek pemanggil).
    """
    if min(d_m, D_m, n_active, G_Pa, rho_kg_m3) <= 0:
        raise ValueError("semua input harus positif")
    return (d_m / (2.0 * math.pi * D_m ** 2 * n_active)) * math.sqrt(
        G_Pa / (2.0 * rho_kg_m3))


def extension_spring(F0_N, R_N_per_mm, s_mm, D_mm=None, d_mm=None,
                     r1_mm=None, r2_mm=None):
    """Pegas tarik: gaya dan tegangan hook (MECH-8 §6).

    F=F0+R*s (F0 initial tension input; taksiran empiris psi Shigley
    tidak diterapkan). Bila D,d,r1 diberikan: hook bending titik A
    sigma_A=F*[KA*16D/(pi d^3)+4/(pi d^2)], KA=(4C1^2-C1-1)/(4C1(C1-1)),
    C1=2r1/d. Bila r2 juga: hook torsion B tau_B=KB'*8FD/(pi d^3),
    KB'=(4C2-1)/(4C2-4), C2=2r2/d.
    """
    force = F0_N + R_N_per_mm * s_mm
    out = {"F_N": force}
    if None not in (D_mm, d_mm, r1_mm):
        c1 = 2.0 * r1_mm / d_mm
        if c1 <= 1.0:
            raise ValueError("C1=2r1/d harus >1")
        ka = (4.0 * c1 ** 2 - c1 - 1.0) / (4.0 * c1 * (c1 - 1.0))
        out["KA"] = ka
        out["sigma_A_MPa"] = force * (ka * 16.0 * D_mm
                                      / (math.pi * d_mm ** 3)
                                      + 4.0 / (math.pi * d_mm ** 2))
        if r2_mm is not None:
            c2 = 2.0 * r2_mm / d_mm
            if c2 <= 1.0:
                raise ValueError("C2=2r2/d harus >1")
            kb = (4.0 * c2 - 1.0) / (4.0 * c2 - 4.0)
            out["KB_prime"] = kb
            out["tau_B_MPa"] = kb * 8.0 * force * D_mm / (
                math.pi * d_mm ** 3)
    return out


def torsion_spring_rate(E_MPa, d_mm, D_mm, n_active, angle_deg=None,
                        M_Nmm=None):
    """Rate pegas torsi heliks EN 13906-3 (MECH-8 §7).

    R_alpha=E*d^4/(3667*D*n) [N*mm/derajat]; M=R_alpha*angle.
    Bending kawat sigma=32M/(pi d^3), terkoreksi sigma_q=q*sigma,
    q=(w+0,07)/(w-0,75), w=D/d (bentuk EN ringkasan riset).
    Berikan angle_deg atau M_Nmm untuk tegangan.
    """
    if min(E_MPa, d_mm, D_mm, n_active) <= 0 or D_mm <= d_mm:
        raise ValueError("E,d,D,n positif dan D>d")
    rate = E_MPa * d_mm ** 4 / (3667.0 * D_mm * n_active)
    out = {"R_alpha_Nmm_per_deg": rate, "index_w": D_mm / d_mm}
    if M_Nmm is None and angle_deg is not None:
        M_Nmm = rate * angle_deg
    if M_Nmm is not None:
        w = D_mm / d_mm
        q = (w + 0.07) / (w - 0.75)
        sigma = 32.0 * M_Nmm / (math.pi * d_mm ** 3)
        out.update({"M_Nmm": M_Nmm, "sigma_MPa": sigma, "q": q,
                    "sigma_q_MPa": q * sigma})
    return out


def oring_squeeze_fill(d2_mm, h_mm, b_mm=None, d1_mm=None,
                       d_groove_mm=None):
    """O-ring squeeze, gland fill, stretch (MECH-8 §8) [fraksi, bukan %].

    squeeze=(d2'-h)/d2', fill=(pi*d2'^2/4)/(h*b),
    stretch=d_groove/d1-1, penipisan d2'~d2*(1-stretch/2) bila
    stretch>0 (d2'=d2 bila stretch tidak diberikan/tidak positif).
    Target rentang aplikasi dan toleransi worst-case: cek pemanggil
    (tabel groove ISO 3601-2 tidak tersedia terbuka).
    """
    if d2_mm <= 0 or h_mm <= 0:
        raise ValueError("d2 dan h harus positif")
    stretch = None
    d2_eff = d2_mm
    if d1_mm is not None and d_groove_mm is not None:
        if d1_mm <= 0:
            raise ValueError("d1 harus positif")
        stretch = d_groove_mm / d1_mm - 1.0
        if stretch > 0:
            d2_eff = d2_mm * (1.0 - stretch / 2.0)
    out = {"d2_eff_mm": d2_eff, "squeeze": (d2_eff - h_mm) / d2_eff}
    if stretch is not None:
        out["stretch"] = stretch
    if b_mm is not None:
        if b_mm <= 0:
            raise ValueError("b harus positif")
        out["fill"] = (math.pi * d2_eff ** 2 / 4.0) / (h_mm * b_mm)
    return out



def _not_checked_reason(entry):
    """Reason not_checked; entri belum yakin selalu diawali frasa perintah."""
    reason = entry["reason"] or "rumus belum terverifikasi"
    if not entry["confident"] and "rumus belum terverifikasi" not in reason:
        reason = "rumus belum terverifikasi — " + reason
    return reason

def evaluate(entry_name, **kwargs):
    """Evaluasi satu entri ENTRIES berdasarkan nama persisnya.

    Entri tanpa implementasi (impl None) mengembalikan
    {"status": "not_checked", ...} beserta reason — tidak ada angka
    yang dikarang. Entri terimplementasi memanggil fungsinya dengan
    kwargs dan mengembalikan {"status": "ok", "result": ...}.
    Nama tidak dikenal menaikkan KeyError.
    """
    for entry in ENTRIES:
        if entry["name"] == entry_name:
            break
    else:
        raise KeyError(f"entri tidak dikenal: {entry_name!r}")
    if entry["impl"] is None or not entry["confident"]:
        return {"status": "not_checked", "entry": entry["name"],
                "code": entry["code"], "status_raw": entry["status_raw"],
                "reason": _not_checked_reason(entry)}
    result = globals()[entry["impl"]](**kwargs)
    return {"status": "ok", "entry": entry["name"], "code": entry["code"],
            "impl": entry["impl"], "result": result}

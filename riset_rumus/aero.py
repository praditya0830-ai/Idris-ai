"""Implementasi mandiri riset rumus AERO-1..AERO-6 (IDRIS).

Sumber: file riset riset-muse-AERO-*.md
Setiap baris tabel ringkasan = satu entri di ENTRIES.
Hanya rumus eksplisit sederhana berstatus persis 'yakin' yang diimplementasikan
(fungsi murni, math saja, SI kecuali dinyatakan lain). Aturan kualitatif/
regulasi, tabel berbayar, dan entri tidak yakin/tidak tersedia terbuka:
impl=None + reason; evaluate() mengembalikan status 'not_checked'.
Tidak ada angka tabel yang dikarang: faktor/allowable/material selalu input.
"""
import math

__all__ = ["ENTRIES", "evaluate"]


def _pos(name, x):
    if x is None or x <= 0:
        raise ValueError(f"{name} harus > 0")
    return x


def _nonneg(name, x):
    if x is None or x < 0:
        raise ValueError(f"{name} harus >= 0")
    return x


# --- AERO-1: gearbox rotorcraft ---
def shaft_power_torque(torque=None, omega=None, rpm=None, t_in=None,
                       ratio=None, eta=None, p_oei_total=None):
    """P=T*omega; omega=2*pi*n/60; T_out=eta*i*T_in; T_bersama=P_OEI/omega.

    torque [N*m], omega [rad/s], rpm [rpm], ratio i=n_in/n_out [-],
    eta [-], p_oei_total [W]. Mengembalikan dict nilai yang dapat dihitung.
    """
    out = {}
    if omega is None and rpm is not None:
        omega = 2.0 * math.pi * rpm / 60.0
    if omega is not None:
        out["omega_rad_s"] = omega
    if torque is not None and omega is not None:
        out["power_w"] = torque * omega
    if t_in is not None and ratio is not None and eta is not None:
        _pos("ratio", ratio); _pos("eta", eta)
        out["t_out_nm"] = eta * ratio * t_in
    if p_oei_total is not None and omega is not None:
        _pos("omega", omega)
        out["t_shared_nm"] = p_oei_total / omega
    if not out:
        raise ValueError("beri (torque,omega/rpm), (t_in,ratio,eta), atau (p_oei_total,omega/rpm)")
    return out


def freewheel_torque(omega_in, omega_out, t_in):
    """Freewheel ideal: omega_in>=omega_out -> torsi diteruskan; selain itu 0."""
    return float(t_in) if omega_in >= omega_out else 0.0


# --- AERO-2: beban / V-n ---
def load_factor(lift=None, weight=None, bank_angle_rad=None, velocity=None,
                radius=None, g=9.81):
    """n=L/W; belok datar n=1/cos(phi); pull-up n=1+V^2/(g*R)."""
    out = {}
    if lift is not None and weight is not None:
        _pos("weight", weight); out["n_lift_weight"] = lift / weight
    if bank_angle_rad is not None:
        c = math.cos(bank_angle_rad)
        if c <= 0:
            raise ValueError("cos(bank_angle_rad) harus > 0")
        out["n_banked_turn"] = 1.0 / c
    if velocity is not None and radius is not None:
        _pos("radius", radius); _pos("g", g)
        out["n_pull_up"] = 1.0 + velocity ** 2 / (g * radius)
    if not out:
        raise ValueError("beri (lift,weight), bank_angle_rad, atau (velocity,radius)")
    return out


def stall_boundary(velocity=None, v_stall=None, n_limit=None, rho=None,
                   wing_loading=None, cl_max=None):
    """n_stall=(V/V_S)^2; V_A=V_S*sqrt(n_1); V_S=sqrt(2(W/S)/(rho*C_Lmax))."""
    out = {}
    if v_stall is None and rho is not None and wing_loading is not None and cl_max is not None:
        _pos("rho", rho); _pos("wing_loading", wing_loading); _pos("cl_max", cl_max)
        v_stall = math.sqrt(2.0 * wing_loading / (rho * cl_max))
    if v_stall is not None:
        _pos("v_stall", v_stall); out["v_stall_ms"] = v_stall
    if velocity is not None and v_stall is not None:
        out["n_stall"] = (velocity / v_stall) ** 2
    if n_limit is not None and v_stall is not None:
        _nonneg("n_limit", n_limit)
        out["v_manoeuvre_ms"] = v_stall * math.sqrt(n_limit)
    if not out:
        raise ValueError("beri v_stall atau (rho,wing_loading,cl_max)")
    return out


def limit_load_factor_25_337(weight_lb):
    """n=2.1+24000/(W+10000), dijepit 2.5..3.8; W dalam lb (bukan kg)."""
    _pos("weight_lb", weight_lb)
    n = 2.1 + 24000.0 / (weight_lb + 10000.0)
    return {"n_positive_limit": min(3.8, max(2.5, n)), "n_negative_limit": -1.0}


def gust_load_factor(u_e, v_e, lift_slope_a, wing_loading, rho0=1.225,
                     mu=None, rho=None, chord_mean=None, g=9.81):
    """Delta_n=K_g*rho0*U_e*V_e*a/(2(W/S)); K_g=0.88*mu/(5.3+mu);
    mu=2(W/S)/(rho*c_mean*a*g) bila mu tidak diberikan langsung."""
    _pos("wing_loading", wing_loading); _pos("lift_slope_a", lift_slope_a)
    if mu is None:
        if rho is None or chord_mean is None:
            raise ValueError("beri mu, atau rho dan chord_mean untuk menghitung mu")
        _pos("rho", rho); _pos("chord_mean", chord_mean); _pos("g", g)
        mu = 2.0 * wing_loading / (rho * chord_mean * lift_slope_a * g)
    _nonneg("mu", mu)
    k_g = 0.88 * mu / (5.3 + mu)
    delta_n = k_g * rho0 * u_e * v_e * lift_slope_a / (2.0 * wing_loading)
    return {"mu": mu, "k_g": k_g, "delta_n": delta_n,
            "n_gust_plus": 1.0 + delta_n, "n_gust_minus": 1.0 - delta_n}


def ultimate_load(limit_load, factor=1.5):
    """P_ult=1.5*P_limit (kecuali ditentukan lain; jangan terapkan dua kali)."""
    _pos("factor", factor)
    return factor * limit_load


def fitting_design_load(limit_load, k_fit=1.15):
    """P=1.5*K_fit*P_limit, K_fit>=1.15 bila tak terbukti uji representatif."""
    if k_fit < 1.15:
        raise ValueError("k_fit harus >= 1.15")
    return 1.5 * k_fit * limit_load


def casting_design_load(limit_load, k_cast):
    """P=1.5*K_cast*P_limit. K_cast dipilih dari inspeksi/kritikalitas
    (mis. 1.0/1.25/1.5/2.0) oleh engineer; fungsi ini tidak memilihkannya."""
    _pos("k_cast", k_cast)
    return 1.5 * k_cast * limit_load


# --- AERO-3: struktur tipis ---
def plate_buckling_stress(youngs_modulus, thickness, width, nu=0.3, k=4.0):
    """sigma_cr=k*pi^2*E/(12(1-nu^2))*(t/b)^2. Satuan konsisten (mis. MPa, mm)."""
    _pos("youngs_modulus", youngs_modulus); _pos("thickness", thickness)
    _pos("width", width); _pos("k", k)
    if not -1.0 < nu < 0.5:
        raise ValueError("nu di luar rentang fisik")
    return k * math.pi ** 2 * youngs_modulus / (12.0 * (1.0 - nu ** 2)) * (thickness / width) ** 2


def plate_shear_buckling_stress(youngs_modulus, thickness, width, length=None,
                                nu=0.3, k_s=None):
    """tau_cr=k_s*pi^2*E/(12(1-nu^2))*(t/b)^2; tumpuan sederhana a>=b:
    k_s=5.34+4(b/a)^2 bila k_s tidak diberikan."""
    _pos("width", width)
    if k_s is None:
        if length is None:
            raise ValueError("beri length (a) atau k_s")
        _pos("length", length)
        if length < width:
            raise ValueError("rumus k_s ini untuk a >= b (b sisi pendek)")
        k_s = 5.34 + 4.0 * (width / length) ** 2
    tau = plate_buckling_stress(youngs_modulus, thickness, width, nu=nu, k=k_s)
    return {"k_s": k_s, "tau_cr": tau}


def postbuckling_correction(beta=None, sigma_elastic=None, sigma_yield=None,
                            sigma_cr=None):
    """Faulkner b_eff/b=2/beta-1/beta^2 (beta>=1; =1 bila beta<1);
    von Karman b_eff/b=sqrt(sigma_cr/sigma_y);
    Johnson-Ostenfeld: sigma_cr=sigma_y(1-sigma_y/(4 sigma_E)) bila
    sigma_E>sigma_y/2, selain itu sigma_E."""
    out = {}
    if beta is not None:
        _pos("beta", beta)
        out["b_eff_ratio_faulkner"] = 1.0 if beta < 1.0 else 2.0 / beta - 1.0 / beta ** 2
    if sigma_cr is not None and sigma_yield is not None:
        _pos("sigma_yield", sigma_yield); _nonneg("sigma_cr", sigma_cr)
        out["b_eff_ratio_von_karman"] = math.sqrt(sigma_cr / sigma_yield)
    if sigma_elastic is not None and sigma_yield is not None:
        _pos("sigma_elastic", sigma_elastic); _pos("sigma_yield", sigma_yield)
        out["sigma_cr_johnson_ostenfeld"] = (
            sigma_yield * (1.0 - sigma_yield / (4.0 * sigma_elastic))
            if sigma_elastic > sigma_yield / 2.0 else sigma_elastic)
    if not out:
        raise ValueError("beri beta, (sigma_cr,sigma_yield), atau (sigma_elastic,sigma_yield)")
    return out


def shell_axial_buckling(youngs_modulus, thickness, radius, nu=0.3):
    """sigma_cl=E*t/(r*sqrt(3(1-nu^2))); phi=(1/16)sqrt(r/t);
    gamma_axial=1-0.901(1-exp(-phi)); gamma_bending=1-0.731(1-exp(-phi));
    sigma_cr=gamma_axial*sigma_cl; P_cr=sigma_cr*2*pi*r*t."""
    _pos("youngs_modulus", youngs_modulus); _pos("thickness", thickness); _pos("radius", radius)
    sigma_cl = youngs_modulus * thickness / (radius * math.sqrt(3.0 * (1.0 - nu ** 2)))
    phi = math.sqrt(radius / thickness) / 16.0
    gamma_a = 1.0 - 0.901 * (1.0 - math.exp(-phi))
    gamma_b = 1.0 - 0.731 * (1.0 - math.exp(-phi))
    sigma_cr = gamma_a * sigma_cl
    return {"sigma_cl": sigma_cl, "phi": phi, "gamma_axial": gamma_a,
            "gamma_bending": gamma_b, "sigma_cr": sigma_cr,
            "p_cr": sigma_cr * 2.0 * math.pi * radius * thickness}


def shell_combined(r_axial=None, r_bending=None, r_pressure=None, factor_of_safety=1.0,
                   moment=None, radius=None, thickness=None, p_cl=None):
    """Interaksi screening R_a+R_b+R_p<=1 (dengan FS: FS*sum<=1);
    sigma_b=M/(pi r^2 t); p_allow=0.56*p_cl (korelasi SP-8007 sumber)."""
    out = {}
    ratios = [r for r in (r_axial, r_bending, r_pressure) if r is not None]
    if ratios:
        s = sum(ratios)
        out["interaction_sum"] = s
        out["interaction_with_fs"] = factor_of_safety * s
        out["passes_screening"] = factor_of_safety * s <= 1.0
    if moment is not None and radius is not None and thickness is not None:
        _pos("radius", radius); _pos("thickness", thickness)
        out["sigma_bending"] = moment / (math.pi * radius ** 2 * thickness)
    if p_cl is not None:
        out["p_allow"] = 0.56 * p_cl
    if not out:
        raise ValueError("beri rasio R, (moment,radius,thickness), atau p_cl")
    return out


def rivet_joint_strength(n_rivets, shear_planes, diameter, thickness, pitch,
                         tau_allow, sigma_bearing_allow, sigma_tensile_allow):
    """P_s=n_s*n*(pi d^2/4)*tau; P_b=n*d*t*sigma_b; P_t=(p-d)*t*sigma_t;
    P_joint=min(...); efisiensi=P_joint/(p*t*sigma_t). Allowable = input."""
    for name, x in [("n_rivets", n_rivets), ("shear_planes", shear_planes),
                    ("diameter", diameter), ("thickness", thickness), ("pitch", pitch)]:
        _pos(name, x)
    if pitch <= diameter:
        raise ValueError("pitch harus > diameter")
    p_s = shear_planes * n_rivets * math.pi * diameter ** 2 / 4.0 * tau_allow
    p_b = n_rivets * diameter * thickness * sigma_bearing_allow
    p_t = (pitch - diameter) * thickness * sigma_tensile_allow
    p_joint = min(p_s, p_b, p_t)
    return {"p_shear": p_s, "p_bearing": p_b, "p_tearing": p_t,
            "p_joint": p_joint,
            "efficiency": p_joint / (pitch * thickness * sigma_tensile_allow)}


# --- AERO-4: damage tolerance ---
def stress_intensity_factor(y_factor, sigma, crack_length):
    """K_I=Y*sigma*sqrt(pi*a). Satuan konsisten (MPa, m -> MPa*sqrt(m))."""
    _pos("crack_length", crack_length)
    return y_factor * sigma * math.sqrt(math.pi * crack_length)


def paris_crack_growth_rate(c_paris, delta_k, m_exp):
    """da/dN=C*(DeltaK)^m. C,m empiris input per material/R/lingkungan."""
    _pos("c_paris", c_paris); _nonneg("delta_k", delta_k)
    return c_paris * delta_k ** m_exp


def crack_growth_life(c_paris, y_factor, delta_sigma, a_initial, a_critical, m_exp):
    """N_f integral Paris Y,Delta_sigma konstan; m!=2 bentuk pangkat,
    m=2 bentuk log ln(a_c/a_i)/[C(Y*Delta_sigma*sqrt(pi))^2]."""
    _pos("c_paris", c_paris); _pos("a_initial", a_initial); _pos("a_critical", a_critical)
    if a_critical <= a_initial:
        raise ValueError("a_critical harus > a_initial")
    base = c_paris * (y_factor * delta_sigma * math.sqrt(math.pi)) ** m_exp
    _pos("C*(Y*delta_sigma*sqrt(pi))^m", base)
    if m_exp == 2.0:
        return math.log(a_critical / a_initial) / base
    exp = 1.0 - m_exp / 2.0
    return (a_critical ** exp - a_initial ** exp) / (base * exp)


def critical_crack_size(k_ic, y_factor, sigma_max, crack_length=None):
    """a_c=(1/pi)(K_IC/(Y*sigma_max))^2; sigma_c=K_IC/(Y*sqrt(pi*a)) bila a diberi."""
    _pos("k_ic", k_ic); _pos("y_factor", y_factor); _pos("sigma_max", sigma_max)
    out = {"a_critical": (k_ic / (y_factor * sigma_max)) ** 2 / math.pi}
    if crack_length is not None:
        _pos("crack_length", crack_length)
        out["sigma_critical"] = k_ic / (y_factor * math.sqrt(math.pi * crack_length))
    return out


# --- AERO-5: aerodinamika rotor ---
def hover_induced_velocity(thrust, rho, disk_area):
    """v_h=sqrt(T/(2*rho*A)) [m/s], hover OGE disk ideal."""
    _nonneg("thrust", thrust); _pos("rho", rho); _pos("disk_area", disk_area)
    return math.sqrt(thrust / (2.0 * rho * disk_area))


def ideal_hover_power(thrust, rho, disk_area):
    """P_i=T*v_h=T^(3/2)/sqrt(2*rho*A) [W] (batas bawah ideal)."""
    return thrust * hover_induced_velocity(thrust, rho, disk_area)


def disk_loading(thrust, disk_area, rho=None, weight=None):
    """DL=T/A; P_i/W=sqrt((W/A)/(2 rho)) bila rho dan weight diberi."""
    _pos("disk_area", disk_area)
    out = {"disk_loading_n_m2": thrust / disk_area}
    if rho is not None and weight is not None:
        _pos("rho", rho); _pos("weight", weight)
        out["ideal_power_per_weight"] = math.sqrt((weight / disk_area) / (2.0 * rho))
    return out


def figure_of_merit(p_ideal=None, p_actual=None, k_induced=None, p_induced=None,
                    p_profile=None):
    """FM=P_ideal/P_aktual; model P=k*P_i+P_0 bila komponen diberi."""
    out = {}
    if k_induced is not None and p_induced is not None and p_profile is not None:
        p_actual = k_induced * p_induced + p_profile
        out["p_actual_model_w"] = p_actual
        if p_ideal is None:
            p_ideal = p_induced
    if p_ideal is not None and p_actual is not None:
        _pos("p_actual", p_actual)
        out["figure_of_merit"] = p_ideal / p_actual
    if not out:
        raise ValueError("beri (p_ideal,p_actual) atau (k_induced,p_induced,p_profile)")
    return out


def profile_power(solidity, cd0, rho, disk_area, tip_speed):
    """P_0=(sigma_s*C_d0/8)*rho*A*(OmegaR)^3; C_P0=sigma_s*C_d0/8."""
    _nonneg("solidity", solidity); _nonneg("cd0", cd0)
    _pos("rho", rho); _pos("disk_area", disk_area); _nonneg("tip_speed", tip_speed)
    cp0 = solidity * cd0 / 8.0
    return {"c_p0": cp0, "p_profile_w": cp0 * rho * disk_area * tip_speed ** 3}


def thrust_power_coefficients(thrust, rho, disk_area, tip_speed, power=None):
    """C_T=T/(rho*A*(OmegaR)^2); C_P=P/(rho*A*(OmegaR)^3);
    C_P,ideal=C_T^(3/2)/sqrt(2)."""
    _pos("rho", rho); _pos("disk_area", disk_area); _pos("tip_speed", tip_speed)
    denom = rho * disk_area
    c_t = thrust / (denom * tip_speed ** 2)
    out = {"c_t": c_t, "c_p_ideal": c_t ** 1.5 / math.sqrt(2.0) if c_t >= 0 else None}
    if power is not None:
        out["c_p"] = power / (denom * tip_speed ** 3)
    return out


# --- AERO-6: getaran rotorcraft ---
def campbell_critical_speed(f_natural=None, order=None, rpm=None):
    """f_eks=k*n/60; n_kritis=60*f_n/k (f_n konstan)."""
    out = {}
    if order is not None and rpm is not None:
        out["f_excitation_hz"] = order * rpm / 60.0
    if f_natural is not None and order is not None:
        _pos("order", order)
        out["n_critical_rpm"] = 60.0 * f_natural / order
    if not out:
        raise ValueError("beri (order,rpm) atau (f_natural,order)")
    return out


def n_per_rev_frequency(n_blades, rpm):
    """f_N=N_b*n/60 [Hz]."""
    _pos("n_blades", n_blades)
    return n_blades * rpm / 60.0


def gear_mesh_frequency(n_teeth, rpm, harmonic=1, sideband_order=None):
    """f_m=Z*n/60; harmonik k*f_m; sideband f_m +/- j*f_shaft."""
    _pos("n_teeth", n_teeth)
    f_shaft = rpm / 60.0
    f_m = n_teeth * f_shaft
    out = {"f_shaft_hz": f_shaft, "f_mesh_hz": f_m,
           "f_harmonic_hz": harmonic * f_m}
    if sideband_order is not None:
        out["sideband_low_hz"] = f_m - sideband_order * f_shaft
        out["sideband_high_hz"] = f_m + sideband_order * f_shaft
    return out


ENTRIES = ({'code': 'AERO-1.1',
  'name': 'Ruang lingkup AGMA 911-B21 (spur/helical/bevel, sistem gearbox)',
  'source': 'ANSI Webstore, scope/foreword AGMA 911-B21',
  'range': 'Kendaraan udara/antariksa; bukan worm/face/proprietary',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '— Bukan rumus: lembar informasi (information sheet) praktik desain sistem roda '
                  'gigi aerospace. Mencakup praktik desain roda gigi kendaraan udara/antariksa '
                  'melampaui mesh gigi saja: faktor-faktor yang membentuk sistem kerja '
                  '(transmisi/gearbox/mekanisme khusus), termasuk pelumasan, lingkungan, kondisi '
                  'aplikasi, manufaktur, inspeksi, perakitan. Hanya roda gigi spur, helical, dan '
                  'bevel konvensional. Simbol/satuan: tidak ada di bagian terbuka.',
  'impl': None,
  'reason': 'Bukan rumus: ruang lingkup panduan; isi teknis AGMA 911 berbayar/terkunci, tidak '
            'tersedia terbuka.'},
 {'code': 'AERO-1.2',
  'name': 'P = T·ω; T_out = η·i·T_in; pembagian daya OEI',
  'source': 'Szilágyi (2023) contoh helikopter ultralight; NovaSolver gear ratio',
  'range': 'Poros berputar tunak; η diketahui',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '- P = T·ω; ω = 2πn/60. P [W], T torsi poros [N·m], ω kecepatan sudut [rad/s], n '
                  '[rpm]. - Rasio reduksi i = n_in/n_out = ω_in/ω_out [−]; n_out = n_in/i; P_out = '
                  'η·P_in; T_out = η·i·T_in. η efisiensi transmisi [−]. - Cabang daya: P_in,total '
                  '= Σ P_cabang/η_cabang (konvensi harus dinyatakan); torsi cabang T_cabang = '
                  'P_cabang/ω_cabang. - OEI (one engine inoperative): daya tersedia = jumlah '
                  'rating OEI mesin yang hidup pada durasi rating itu; torsi yang harus ditahan '
                  'jalur bersama dihitung pada ω yang sama: T_bersama = P_OEI,total/ω_bersama. '
                  'Rating OEI berdurasi (mis. 30 detik/2 menit, 2,5 menit, 30 menit, kontinu — '
                  'lihat §5) bukan satu angka bebas durasi.',
  'impl': 'shaft_power_torque',
  'reason': None},
 {'code': 'AERO-1.3',
  'name': 'Penilaian desain + susunan jalur daya 29.917',
  'source': '14 CFR 29.917 (eCFR dibuka)',
  'range': 'Rotorcraft kategori transport (Part 29); relevan dengan CS-29.917',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '— Sistem penggerak rotor = semua bagian untuk menyalurkan daya dari mesin ke '
                  'hub rotor: gearbox, poros, universal joint, kopling, rem rotor, clutch, '
                  'bantalan pendukung poros, pad/drive aksesori, kipas pendingin yang terkait. '
                  'Penilaian desain wajib mencakup analisis kegagalan rinci: identifikasi '
                  'kegagalan yang mencegah penerbangan aman/pendaratan aman dan cara meminimalkan '
                  'kemungkinannya, untuk seluruh rentang kondisi sertifikasi. Susunan: (a) '
                  'multi-mesin — tiap rotor yang perlu untuk operasi/kontrol tetap digerakkan '
                  'mesin tersisa bila satu mesin gagal; (b) satu mesin — rotor yang perlu untuk '
                  'kontrol autorotasi tetap digerakkan rotor utama setelah mesin dilepas; (c) tiap '
                  'mesin punya unit yang otomatis melepasnya bila gagal; (d) pembatas torsi, bila '
                  'ada, ditempatkan agar kontrol tetap terjaga saat bekerja; (e) rotor '
                  'intermeshing harus menjaga hubungan fase konstan-positif; (f) alat dephasi …',
  'impl': None,
  'reason': 'Aturan kualitatif penilaian desain/susunan jalur daya regulasi, bukan rumus eksplisit '
            'sederhana; bunyi CS persis tidak yakin.'},
 {'code': 'AERO-1.4',
  'name': 'Logika freewheel/overrunning clutch',
  'source': '29.917(c)(2)-(3); paten EP3693271; RotaryXC',
  'range': 'Satu unit per mesin; autorotasi',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '- Mode menggerakkan (driving): ω_in ≥ ω_out (arah menggerakkan) → torsi '
                  'diteruskan mesin → gearbox/rotor: T_out = T_in (di poros clutch, sebelum '
                  'reduksi berikutnya). - Mode overrunning: ω_in < ω_out → clutch lepas, T yang '
                  'diteruskan ke mesin ≈ 0 (ideal); rotor bebas berputar (autorotasi) tanpa '
                  'menyeret mesin mati. - ω_in, ω_out kecepatan sudut sisi mesin dan sisi rotor '
                  'pada clutch [rad/s]; T [N·m]. Pada sprag clutch, elemen sprag mengganjal '
                  '(wedging) antara race dalam/luar pada satu arah relatif dan lepas pada arah '
                  'sebaliknya.',
  'impl': 'freewheel_torque',
  'reason': None},
 {'code': 'AERO-1.5',
  'name': 'Uji ketahanan 29.923: ≥200 jam, siklus 10 jam',
  'source': '14 CFR 29.923 (eCFR dibuka)',
  'range': 'Part 29; rating OEI bila diminta',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '— Uji sistem penggerak rotor + mekanisme kontrol ≥200 jam plus waktu uji OEI '
                  '(b)(2),(b)(3),(k); siklus 10 jam (diperpanjang memuat uji OEI bila rating OEI '
                  'diminta); di atas rotorcraft; torsi & kecepatan uji ditentukan batas powerplant '
                  'dan diserap rotor yang akan disetujui. Per siklus 10 jam antara lain: 1 jam '
                  'takeoff run (selang-seling 5 menit torsi takeoff/kecepatan maksimum dan 5 menit '
                  'idle serendah praktis, declutch + rem rotor menit pertama idle bila memang '
                  'dimaksudkan, akselerasi maksimum, deselerasi cukup cepat untuk mengoperasikan '
                  'overrunning clutch); 3 jam kontinu maksimum dengan siklus kontrol ≥15 kali/jam; '
                  '1 jam 90% kontinu maksimum; 1 jam 80%; 2 jam 60% (1 jam bila rating OEI 30 '
                  'menit/kontinu diminta); 1 jam overspeed pada torsi kontinu maksimum dan '
                  'overspeed power-on maksimum yang diharapkan; run malfungsi mesin 1 jam/siklus '
                  'bila kondisi merugikan ditemukan. OEI: 2,5 menit (r …',
  'impl': None,
  'reason': 'Jadwal uji ketahanan regulasi (durasi/siklus), bukan rumus eksplisit sederhana; bunyi '
            'CS persis tidak yakin.'},
 {'code': 'AERO-1.6',
  'name': 'Uji ketahanan 27.923: ≥100 jam (60/30/10)',
  'source': '14 CFR 27.923 (Cornell/govinfo)',
  'range': 'Part 27 kategori normal',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '— Uji ≥100 jam di rotorcraft (fasilitas lain hanya bila tumpuan/getaran meniru '
                  'kondisi rotorcraft dan torsi diserap rotor yang dipasang atau metode setara). '
                  'Pembagian: 60 jam pada ≥torsi kontinu maksimum & kecepatan maksimumnya (kontrol '
                  'disetel simulasi terbang maju); 30 jam (25 jam bila rating OEI 30 menit/kontinu '
                  'diminta) pada ≥75% torsi kontinu maksimum & kecepatan minimumnya; 10 jam pada '
                  '≥torsi takeoff & kecepatan maksimumnya, termasuk run OEI 2,5 menit (12 run) '
                  'atau 30 detik/2 menit (10 run) bila rating diminta. Interval: bagian 60/30 jam '
                  'dalam interval ≥30 menit; bagian takeoff interval ≥5 menit. Tiap ≤5 jam mesin '
                  'dihentikan cukup cepat agar mesin & penggerak otomatis lepas dari rotor. Siklus '
                  'kontrol: 500 siklus penuh lateral, 500 longitudinal, 500 tiap rotor bantu pada '
                  'kondisi (c).',
  'impl': None,
  'reason': 'Jadwal uji ketahanan regulasi (durasi/pembagian jam), bukan rumus eksplisit '
            'sederhana; bunyi CS persis tidak yakin.'},
 {'code': 'AERO-1.7',
  'name': 'Pelumas, engagement clutch/brake, komponen kritis lelah 29.923(j)(m)(o)(p)',
  'source': '14 CFR 29.923 (eCFR dibuka)',
  'range': 'Selama uji ketahanan Part 29',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '— Total ≥400 engagement clutch dan brake selama uji (termasuk takeoff run); '
                  'tiap engagement clutch mengakselerasi poros sisi tergerak dari diam, dengan '
                  'kecepatan/metode yang ditentukan pemohon; saat deselerasi mesin dihentikan '
                  'cukup cepat agar otomatis lepas. Bila rem rotor ada: clutch lepas di atas 40% '
                  'kecepatan rotor kontinu maksimum, rotor melambat ke 40%, lalu rem diterapkan '
                  '(pengecualian bila desain clutch tidak memungkinkan). Komponen yang terpengaruh '
                  'beban manuver/gust diselidiki pada kondisi terbang yang sama dengan rotor '
                  'utama; umur layan ditentukan uji lelah/metode yang diterima; tingkat '
                  'keselamatan setara rotor utama untuk: komponen yang kegagalannya menyebabkan '
                  'pendaratan tak terkendali, komponen fase rotor/kontrol autorotasi, komponen '
                  'bersama dua mesin atau lebih. Sistem dua rasio gigi atau lebih: uji khusus. '
                  'Pelumas: sekurang-kurangnya tiga siklus 10 jam pada suhu pelumas t …',
  'impl': None,
  'reason': 'Aturan kualitatif uji pelumas/clutch/komponen kritis; batas suhu/tekanan oli spesifik '
            'tipe tidak tersedia terbuka.'},
 {'code': 'AERO-2.1',
  'name': 'n = L/W; belok n = 1/cos φ; pull-up n = 1+V²/(gR)',
  'source': 'University2u AE303; AiCanCode',
  'range': 'Manuver simetris, definisi gaya normal',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '- n = L/W. n faktor beban [−, sering ditulis "g"], L gaya angkat/gaya '
                  'aerodinamik normal terhadap lintasan [N], W = m·g berat [N], m massa [kg], g = '
                  '9,81 m/s² (nilai dipakai contoh sumber). - Belok terkoordinasi datar, sudut '
                  'bank φ [rad/°]: komponen vertikal L·cos φ = W → n = 1/cos φ. - Pull-up simetris '
                  'di dasar lingkaran vertikal jari-jari R [m], kecepatan V [m/s]: n = 1 + '
                  'V²/(g·R). - Beban inersia komponen bermassa m_i pada faktor n: F_i = n·m_i·g '
                  '[N] (arah berlawanan percepatan; tanda harus konsisten).',
  'impl': 'load_factor',
  'reason': None},
 {'code': 'AERO-2.2',
  'name': 'Batas stall n=(V/V_S)²; V_A = V_S·√n_1',
  'source': 'University2u contoh pesawat ringan',
  'range': 'C_Lmax tetap, konfigurasi tetap',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '- Lift maksimum pada kecepatan ekivalen V [m/s]: L_max = ½·ρ·V²·S·C_Lmax. ρ '
                  'massa jenis udara acuan untuk kecepatan ekivalen [kg/m³], S luas sayap [m²], '
                  'C_Lmax koefisien lift maksimum konfigurasi itu [−]. - n_stall(V) = '
                  'ρ·V²·S·C_Lmax/(2W) = (V/V_S)², dengan V_S kecepatan stall 1g: V_S = '
                  '√(2(W/S)/(ρ·C_Lmax)) [m/s], W/S beban sayap [N/m²]. - V_A = V_S·√n_1, n_1 '
                  'faktor beban limit positif [−]; V_A [m/s] titik temu parabola stall dengan '
                  'garis n_1. - Diagram V-n: sumbu V (ekivalen) vs n; batas = parabola stall '
                  'positif/negatif, garis n limit positif/negatif, garis vertikal V_D (kecepatan '
                  'selam desain); garis gust (§4) digambar pada sumbu sama; envelope gabungan '
                  'adalah batas luar manuver+gust.',
  'impl': 'stall_boundary',
  'reason': None},
 {'code': 'AERO-2.3',
  'name': 'n limit manuver CS/FAR 25.337: 2,1+24000/(W+10000), jepit 2,5–3,8; negatif −1,0',
  'source': '14 CFR 25.337; ringkasan CS 25.337 terbuka',
  'range': 'Pesawat besar; W dalam lb',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '- n positif limit untuk kecepatan sampai V_D: tidak kurang dari n = 2,1 + '
                  '24000/(W + 10000), dengan jepitan: n tidak kurang dari 2,5 dan tidak perlu '
                  'lebih dari 3,8. W = berat lepas landas maksimum desain dalam lb pada rumus ini; '
                  'n [−]. - n negatif limit: tidak kurang dari −1,0 (yaitu sekurang-kurangnya '
                  'sebesar itu dalam arah negatif) sampai V_C, lalu berubah linear dengan '
                  'kecepatan dari nilai di V_C menjadi 0 di V_D. - Pengecualian: n lebih rendah '
                  'boleh dipakai bila fitur desain membuat nilai itu mustahil dilampaui dalam '
                  'terbang (klausul (d)). - Konteks kategori kecil (ringkasan terbuka, bukan rumus '
                  'di atas): normal 3,8; utility 4,4; aerobatic 6,0; negatif 0,4×positif '
                  '(normal/utility) dan 0,5×positif (aerobatic) menurut ringkasan ATPL terbuka — '
                  'verifikasi ke CS-23/Part 23 berlaku sebelum pakai.',
  'impl': 'limit_load_factor_25_337',
  'reason': None},
 {'code': 'AERO-2.4',
  'name': 'Gust Δn = K_g·ρ0·U_e·V_e·a/(2W/S); K_g=0,88μ/(5,3+μ)',
  'source': 'University2u; 14 CFR 23.341/25.341 konteks',
  'range': 'Gust tajam/alleviation klasik; transport modern diskrit+turbulensi',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '- Gust vertikal tajam (sharp-edged) kecepatan ekivalen U_e [m/s] pada kecepatan '
                  'ekivalen V_e [m/s]: Δn_tajam = ρ0·U_e·V_e·a/(2·(W/S)). ρ0 = 1,225 kg/m³, a '
                  'kemiringan kurva lift sayap [1/rad], W/S [N/m²], Δn [−]. - Dengan alleviation '
                  'klasik: Δn = K_g·Δn_tajam; n_gust = 1 ± Δn. - K_g = 0,88·μ/(5,3 + μ) [−]; μ = '
                  '2(W/S)/(ρ·c̄·a·g) rasio massa [−]; c̄ chord geometrik rata-rata [m], ρ massa '
                  'jenis pada ketinggian kasus [kg/m³], g [m/s²]. - Transport modern (konteks '
                  'klausul): gust diskrit bentuk 1-cosine dengan jarak gradien 30–350 ft dan '
                  'kecepatan gust desain U_ds = U_ref·F_g·(H/350)^(1/6), U_ref 56 ft/s EAS antara '
                  'V_B–V_C di permukaan laut (turun linear ke 44 ft/s di 15000 ft, lalu ke 20,86 '
                  'ft/s di 60000 ft), di V_D setengahnya; plus kriteria turbulensi kontinu. Rumus '
                  'tajam di atas adalah estimasi awal/tren, bukan pengganti analisis dinamik '
                  'fleksibel itu.',
  'impl': 'gust_load_factor',
  'reason': None},
 {'code': 'AERO-2.5',
  'name': 'Ultimate = 1,5 × limit; limit tanpa deformasi merugikan, ultimate ≥3 detik',
  'source': '14 CFR 25.301/25.303/25.305',
  'range': 'Kecuali ditentukan lain',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '- P_ult = 1,5·P_limit untuk beban eksternal limit yang ditentukan, kecuali '
                  'ditentukan lain. P [N] atau momen [N·m]; faktor [−]. - Bila kondisi beban sudah '
                  'ditentukan sebagai beban ultimate, faktor keamanan tidak diterapkan lagi '
                  'kecuali ditentukan lain. - Limit = beban maksimum yang diharapkan dalam '
                  'layanan; ultimate = limit × faktor keamanan yang ditentukan.',
  'impl': 'ultimate_load',
  'reason': None},
 {'code': 'AERO-2.6',
  'name': 'Faktor fitting ≥1,15; faktor khusus dikalikan ke 1,5 (yang tertinggi relevan)',
  'source': '14 CFR 25.619/25.625',
  'range': 'Fitting tak terbukti uji limit+ultimate representatif',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '- P_desain,fitting = 1,5 · K_fit · P_limit, dengan K_fit ≥ 1,15 bila kekuatan '
                  'fitting tidak terbukti uji beban limit dan ultimate yang mensimulasikan kondisi '
                  'tegangan sebenarnya pada fitting dan struktur sekitarnya. - K_fit diterapkan '
                  'pada tiap bagian: fitting itu sendiri, sarana penyambungan (attachment), dan '
                  'bearing pada anggota yang disambung. - Faktor khusus umum: faktor keamanan '
                  '25.303 dikalikan faktor khusus tertinggi yang relevan dari 25.621–25.625 untuk '
                  'tiap bagian struktur yang kekuatannya terkait (25.619; kalimat lengkap '
                  'syaratnya terpotong di cuplikan terbuka — rincian syarat tidak yakin). - '
                  'Fitting = bagian/terminal untuk menyambung satu anggota struktur ke anggota '
                  'lain. Semua faktor [−], P [N].',
  'impl': 'fitting_design_load',
  'reason': None},
 {'code': 'AERO-2.7',
  'name': 'Faktor casting 1,0/1,25/1,5/2,0 terkait inspeksi & kritikalitas',
  'source': '14 CFR 25.621 (edisi 2024 terlihat)',
  'range': 'Casting struktural; bearing dibatasi 1,25',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '- P_desain,casting = 1,5 · K_cast · P_limit, K_cast faktor casting [−] dipilih '
                  'bersama tingkat inspeksi/kualifikasi; faktor khusus yang dipakai adalah yang '
                  'tertinggi relevan menurut 25.619. - Bearing: K_cast untuk tegangan bearing '
                  'tidak perlu melebihi 1,25 apa pun metode inspeksinya; tidak perlu dipakai pada '
                  'permukaan bearing bila faktor bearing lebih besar dari K_cast yang berlaku '
                  '(25.621(b)). - Casting kritis (kegagalan menghalangi penerbangan/pendaratan '
                  'aman atau cedera serius): edisi lama yang terlihat mensyaratkan K_cast ≥1,25 '
                  'dan inspeksi 100% visual + radiografi + partikel magnetik/penetran (atau NDT '
                  'setara yang disetujui); bila K_cast <1,50, tiga casting sampel diuji statik '
                  'memenuhi kekuatan ultimate setara K_cast 1,25 dan deformasi pada 1,15×limit. - '
                  'Casting nonkritis (tabel edisi lama terlihat): K_cast ≥2,0 → inspeksi visual '
                  '100%; >1,5 s.d. <2,0 → visual 100% + partikel magneti …',
  'impl': 'casting_design_load',
  'reason': None},
 {'code': 'AERO-3.1',
  'name': 'Tekuk pelat tekan σ_cr = kπ²E/(12(1−ν²))·(t/b)²',
  'source': 'NavArch Handbook 2.10; SkillMD plate buckling',
  'range': 'Pelat datar elastis, tumpuan sederhana',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '- σ_cr = k·π²E/(12(1−ν²))·(t/b)². Untuk ν = 0,3: σ_cr ≈ 0,904·k·E·(t/b)². - '
                  'σ_cr tegangan tekuk elastis kritis [Pa/MPa], E modulus Young [Pa/MPa], ν rasio '
                  'Poisson [−], t tebal pelat [m/mm], b lebar pelat tegak lurus arah tekan (jarak '
                  'penegar) [m/mm], a panjang panel searah tekan [m/mm], k koefisien tekuk [−], m '
                  'jumlah setengah gelombang searah a [−]. - Tumpuan sederhana empat tepi: k = '
                  '(m·b/a + a/(m·b))², diminimalkan atas m; pelat panjang a/b ≥ 1 → k_min = 4,0. '
                  'Tepi panjang terjepit: k ≈ 6,97. Satu tepi bebas satu tumpuan sederhana (flange '
                  'outstand): k ≈ 0,425.',
  'impl': 'plate_buckling_stress',
  'reason': None},
 {'code': 'AERO-3.2',
  'name': 'Tekuk pelat geser τ_cr = k_s·0,904E(t/b)², k_s=5,34+4(b/a)²',
  'source': 'NavArch Handbook 2.10',
  'range': 'Panel geser tumpuan sederhana, a≥b',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '- τ_cr = k_s·π²E/(12(1−ν²))·(t/b)² ≈ k_s·0,904·E·(t/b)² (ν = 0,3). τ_cr '
                  'tegangan geser tekuk kritis [MPa], b sisi pendek panel [mm], a sisi panjang '
                  '[mm]. - Tumpuan sederhana, a ≥ b: k_s = 5,34 + 4(b/a)² [−]. - Beban gabungan '
                  'tekan+geser (+tekan melintang): rumus interaksi dirujuk sumber ke DNV-RP-C201; '
                  'bentuk interaksi persisnya tidak tersedia terbuka dalam riset ini — jangan '
                  'mengarang eksponen interaksi.',
  'impl': 'plate_shear_buckling_stress',
  'reason': None},
 {'code': 'AERO-3.3',
  'name': 'Lebar efektif pasca-tekuk + koreksi Johnson–Ostenfeld',
  'source': 'NavArch Handbook 2.10',
  'range': 'Panel berpenegar, β≥1 untuk Faulkner',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '- Kelangsingan pelat β = (b/t)·√(σ_y/E) [−]; σ_y tegangan yield [MPa]. β < 1: '
                  'gemuk (yield sebelum tekuk menurut sumber); β ≈ 2 khas pelat dek kapal pada '
                  'sumber. - Lebar efektif Faulkner: b_eff/b = 2/β − 1/β² untuk β ≥ 1; = 1 untuk β '
                  '< 1. Von Kármán: b_eff/b = √(σ_cr/σ_y). b_eff [mm] lebar yang dianggap bekerja '
                  'pada tegangan tepi/yield dalam model kekuatan ultimit panel berpenegar. - '
                  'Johnson–Ostenfeld: bila σ_E > σ_y/2, σ_cr = σ_y(1 − σ_y/(4σ_E)); bila σ_E ≤ '
                  'σ_y/2, σ_cr = σ_E. σ_E tegangan tekuk elastis (kolom atau pelat) [MPa]. - Euler '
                  'kolom terkait: P_E = π²EI/(KL)², σ_E = π²E/λ², λ = KL/r, r = √(I/A). P_E [N], I '
                  'momen inersia [mm⁴], K faktor panjang efektif [−], L panjang tak tertumpu [mm], '
                  'A luas [mm²].',
  'impl': 'postbuckling_correction',
  'reason': None},
 {'code': 'AERO-3.4',
  'name': 'Shell silinder aksial σ_cl=0,605Et/r; desain γ·σ_cl (SP-8007)',
  'source': 'REF·DB shell buckling; NASA SP-8007 dirujuk',
  'range': 'Silinder isotropik tak berpenegar, elastis, r/t<1500',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '- Klasik (shell sempurna): σ_cl = E·t/(r√(3(1−ν²))) ≈ 0,605·E·t/r untuk ν = '
                  '0,3. σ_cl [MPa], r jari-jari shell [mm], t tebal [mm]. - Desain: σ_cr = γ·σ_cl, '
                  'dengan φ = (1/16)√(r/t) [−]; γ_aksial = 1 − 0,901(1 − e^(−φ)); γ_bending = 1 − '
                  '0,731(1 − e^(−φ)). - Beban aksial kritis P_cr = σ_cr·2πrt [N bila σ dalam N/mm² '
                  'dan r,t mm].',
  'impl': 'shell_axial_buckling',
  'reason': None},
 {'code': 'AERO-3.5',
  'name': 'Shell bending + tekanan luar + interaksi R_a+R_b+R_p≤1',
  'source': 'REF·DB shell buckling',
  'range': 'Ujung ditahan bulat, tanpa tekanan dalam',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '- Tegangan bending shell tipis σ_b = M/(πr²t) [MPa], M momen [N·mm]; kapasitas '
                  'M_cr = γ_bending·σ_cl·πr²t. - Tekanan luar, silinder panjang sedang ujung '
                  'ditahan bulat (Batdorf menurut sumber): p_cl = 1,04√Z·π²Et³/(12(1−ν²)rL²), Z = '
                  '(L²/(rt))√(1−ν²); tabung sangat panjang: p_cl = E(t/r)³/(4(1−ν²)). p [MPa], L '
                  'panjang tak tertumpu [mm]. Faktor korelasi SP-8007 tekanan lateral 0,56 menurut '
                  'sumber: p_allow = 0,56·p_cl (sebelum FS program). - Interaksi garis lurus '
                  '(screening sumber): R_a + R_b + R_p ≤ 1, R = terapan/allowable tiap mode; '
                  'dengan FS: FS(R_a+R_b+R_p) ≤ 1. Tekanan pada tutup ujung menambah beban aksial '
                  'qπr².',
  'impl': 'shell_combined',
  'reason': None},
 {'code': 'AERO-3.6',
  'name': 'Crippling Gerard/Needham σ_cc',
  'source': 'HandCalcs (unverified); cuplikan presentasi',
  'range': 'Elemen penegar logam, pasca-tekuk lokal',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': '- Crippling = kegagalan pasca-tekuk lokal penampang aksial tersusun dari elemen '
                  'pelat yang tersambung di tepinya; σ_cc tegangan crippling rata-rata saat elemen '
                  'remuk [MPa], dibatasi σ_cc ≤ σ_y (dan dalam praktik dibatasi fraksi F_cy per '
                  'tipe penampang menurut cuplikan). - Bentuk korelasi Gerard (umum): σ_cc/σ_y = '
                  'β_G·[(b/t)√(σ_y/E)]^(−m), m ±0,4–0,85 tergantung tipe elemen/penampang; β_G dan '
                  'm pasangan empiris per tipe. b lebar flat elemen [mm], t tebal [mm]. - Metode '
                  'sudut Needham: penampang dibagi menjadi sudut-sudut; kekuatan crippling total '
                  'jumlah kontribusi sudut; σ_cc penampang = ΣP_cc,sudut/ΣA_sudut (rata-rata '
                  'tertimbang luas). Koefisien c_e cuplikan: 0,316 dua tepi bebas; 0,342 satu tepi '
                  'bebas; 0,366 tanpa tepi bebas — rumus lengkap pemakaian c_e pada cuplikan '
                  'terpotong/rusak OCR, jadi tidak yakin dan tidak dipakai menghitung di sini. - '
                  'Bentuk Gerard per keluarga penampang terlih …',
  'impl': None,
  'reason': 'Status tidak yakin: koefisien persis Gerard/Needham (Bruhn/Niu) tidak tersedia '
            'terbuka; cuplikan tidak utuh.'},
 {'code': 'AERO-3.7',
  'name': 'Rivet: geser, bearing, sobek/tear, efisiensi',
  'source': 'MechSimulator; NovaSolver riveted joint',
  'range': 'Sambungan lap/butt, beban statik',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '- Geser rivet: P_s = n_s·n·(πd²/4)·τ_allow. P_s [N], n jumlah rivet per '
                  'pitch/grup yang dihitung, n_s jumlah bidang geser per rivet (lap tunggal 1, '
                  'butt dua strap 2), d diameter rivet/lubang [mm], τ_allow tegangan geser '
                  'izin/ultimit rivet sesuai tingkat beban [MPa = N/mm²]. - Bearing: P_b = '
                  'n·d·t·σ_b,allow; t tebal pelat yang menanggung bearing [mm] (periksa tiap '
                  'pelat/strap), σ_b,allow [MPa]. - Sobek pelat pada baris lubang (tearing/net '
                  'section): P_t = (p − d)·t·σ_t,allow per pitch; p pitch [mm], σ_t,allow [MPa]. '
                  'Tear-out ke tepi dikendalikan jarak tepi: aturan sumber umum m ≥ 1,5d; panduan '
                  'perawatan pesawat terbuka menyebut jarak tepi ≥2,0D universal dan ≥2,5D '
                  'countersunk — dua konteks berbeda, pilih basis proyek dan nyatakan. - Kekuatan '
                  'sambungan P_joint = min(P_s, P_b, P_t, …); efisiensi η = '
                  'P_joint/(p·t·σ_t,allow)·100%. - Ukuran awal Unwin (praktik boiler/struktur baja '
                  'lama): d = 6√ …',
  'impl': 'rivet_joint_strength',
  'reason': None},
 {'code': 'AERO-4.1',
  'name': 'K_I = Y·σ·√(πa)',
  'source': 'Unseel, Paris Law; Matsciroom',
  'range': 'LEFM, retak tajam, yielding skala kecil',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`K_I = Y·σ·√(π·a)`. K_I [Pa√m, lazim MPa√m]; Y [–] faktor geometri; σ [Pa] '
                  'tegangan jauh; a [m] panjang retak (retak tepi) atau setengah panjang (retak '
                  'tengah 2a) — definisi harus dinyatakan. ΔK = Y·Δσ·√(πa), Δσ=σmax−σmin [Pa], '
                  'R=σmin/σmax [–].',
  'impl': 'stress_intensity_factor',
  'reason': None},
 {'code': 'AERO-4.2',
  'name': 'da/dN = C(ΔK)^m (Paris)',
  'source': 'Unseel (Paris–Erdogan)',
  'range': 'Region II saja, ΔK di atas threshold, Kmax jauh dari K_IC',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`da/dN = C·(ΔK)^m`. da/dN [m/siklus]; ΔK [MPa√m bila C disesuaikan]; C '
                  '[(m/siklus)/(MPa√m)^m] konstanta empiris; m [–] eksponen, logam umumnya ~2–4 '
                  '(Unseel).',
  'impl': 'paris_crack_growth_rate',
  'reason': None},
 {'code': 'AERO-4.3',
  'name': 'Integral umur N_f a_i→a_c',
  'source': 'Unseel',
  'range': 'Y, Δσ konstan; m≠2 (m=2 bentuk log)',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`N_f = ∫_{a_i}^{a_c} da/[C(YΔσ√(πa))^m]`; untuk Y,Δσ konstan dan m≠2: '
                  '`N_f=[a_c^(1−m/2)−a_i^(1−m/2)]/[C(YΔσ√π)^m(1−m/2)]`. N_f [siklus]; a_i,a_c [m]; '
                  'simbol lain seperti §1–2. Untuk m=2 bentuknya logaritmik (disebut di sumber '
                  'NumberAnalytics; tidak yakin untuk detail di file ini — turunkan/integrasikan '
                  'numerik).',
  'impl': 'crack_growth_life',
  'reason': None},
 {'code': 'AERO-4.4',
  'name': 'a_c=(1/π)(K_IC/(Yσmax))², gagal bila Kmax≥K_IC',
  'source': 'Unseel; Matsciroom',
  'range': 'Plane-strain K_IC, LEFM',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Kriteria `Kmax ≥ K_IC` → patah tak stabil; `a_c=(1/π)(K_IC/(Yσmax))²`; tegangan '
                  'patah `σ_c=K_IC/(Y√(πa))`. K_IC [MPa√m] ketangguhan plane-strain Mode I; a_c '
                  '[m]; σ [MPa].',
  'impl': 'critical_crack_size',
  'reason': None},
 {'code': 'AERO-4.5',
  'name': 'Interval inspeksi ≈ N(a_det→a_c)/2',
  'source': 'Unseel; ringkasan AC 25.571 di sumber terbuka',
  'range': 'Retak terdeteksi < a_c, inspeksi berulang',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': '`N_interval ≈ N(a_det → a_c)/2`, dengan N(...) dari integral §3; a_det [m] '
                  'ukuran retak terkecil yang andal terdeteksi metode NDT terpilih; N_interval '
                  '[siklus/penerbangan/jam, konsisten dengan definisi siklus]. Threshold inspeksi '
                  'pertama ditetapkan dari pertumbuhan flaw awal asumsi (konsep di 14 CFR '
                  '25.571(a)(3), teks terbuka).',
  'impl': None,
  'reason': 'Status tidak yakin: faktor 2 interval inspeksi adalah praktik umum sumber terbuka, '
            'bukan kutipan klausul; faktor resmi per program tidak tersedia terbuka.'},
 {'code': 'AERO-4.6',
  'name': 'Tabel C,m,ΔKth,K_IC per paduan spesifik sertifikasi',
  'source': 'ASTM E647/E399 (berbayar/terkunci)',
  'range': '—',
  'status_raw': 'tidak tersedia terbuka',
  'confident': False,
  'formula_text': '',
  'impl': None,
  'reason': 'Status tidak tersedia terbuka: tabel C,m,DeltaKth,K_IC sertifikasi di ASTM E647/E399 '
            'berbayar/terkunci.'},
 {'code': 'AERO-5.1',
  'name': 'v_h=√(T/(2ρA)), T=2ρAv_h²',
  'source': 'Mehanicon Hover; University2u SPA305',
  'range': 'Hover OGE, aliran tunak inkompresibel, disk ideal',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Disk aktuator A=πR² [m²], R [m] jari-jari rotor; ṁ=ρAv_i [kg/s], ρ [kg/m³]; '
                  'wake jauh w=2v_i [m/s]; `T=ṁ·w=2ρAv_i²` [N]; `v_h=√(T/(2ρA))` [m/s] kecepatan '
                  'induksi hover di disk.',
  'impl': 'hover_induced_velocity',
  'reason': None},
 {'code': 'AERO-5.2',
  'name': 'P_ideal=T·v_h=T^3/2/√(2ρA)',
  'source': 'Mehanicon; OpenEngineering',
  'range': 'Batas bawah ideal hover',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`P_i=T·v_h=T^(3/2)/√(2ρA)` [W]; T [N], ρ [kg/m³], A [m²]. Skala: P_i ∝ T^1,5, '
                  '∝1/√A, ∝1/√ρ.',
  'impl': 'ideal_hover_power',
  'reason': None},
 {'code': 'AERO-5.3',
  'name': 'Disk loading DL=T/A; P_i/W=√((W/A)/(2ρ))',
  'source': 'Mehanicon §3',
  'range': 'Hover, T≈W',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`DL=T/A` [N/m²] (kadang kg/m² = DL/g); `P_i/W=√((W/A)/(2ρ))` [W/N = m/s]; power '
                  'loading `T/P=FM/v_h=FM·√(2ρ/(T/A))` [N/W] (OpenEngineering).',
  'impl': 'disk_loading',
  'reason': None},
 {'code': 'AERO-5.4',
  'name': 'FM=P_ideal/P_aktual; P=k·P_i+P_0',
  'source': 'Mehanicon §4; University2u',
  'range': 'Hover saja',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`FM=P_ideal/P_aktual` [–], hover saja; model komponen `P=k·P_i+P_0` [W], k [–] '
                  'faktor daya induksi (inflow tak seragam, swirl, tip loss), P_0 [W] daya profil '
                  '(§5). Bentuk koefisien (University2u): '
                  '`FM=(C_T^3/2/√2)/(κC_T^3/2/√2+σ_sC_d0/8)`.',
  'impl': 'figure_of_merit',
  'reason': None},
 {'code': 'AERO-5.5',
  'name': 'P_0=(σ_s C_d0/8)ρA(ΩR)³; C_P0=σ_s C_d0/8',
  'source': 'Mehanicon Problem 3; University2u',
  'range': 'Bilah persegi, C_d0 konstan',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Solidity `σ_s=N_b·c/(πR)` [–], N_b jumlah bilah, c [m] chord; '
                  '`P_0=(σ_s·C_d0/8)·ρA(ΩR)³` [W], C_d0 [–] koefisien drag profil rata-rata, Ω '
                  '[rad/s], ΩR [m/s] kecepatan ujung; `C_T=T/(ρA(ΩR)²)`, `C_P=P/(ρA(ΩR)³)` [–]; '
                  'ideal `C_P,i=C_T^(3/2)/√2`; `C_P0=σ_sC_d0/8`.',
  'impl': 'profile_power',
  'reason': None},
 {'code': 'AERO-5.6',
  'name': 'C_T=T/(ρA(ΩR)²), C_P=P/(ρA(ΩR)³), C_P,ideal=C_T^3/2/√2',
  'source': 'University2u',
  'range': 'Hover ideal untuk bentuk C_P',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Solidity `σ_s=N_b·c/(πR)` [–], N_b jumlah bilah, c [m] chord; '
                  '`P_0=(σ_s·C_d0/8)·ρA(ΩR)³` [W], C_d0 [–] koefisien drag profil rata-rata, Ω '
                  '[rad/s], ΩR [m/s] kecepatan ujung; `C_T=T/(ρA(ΩR)²)`, `C_P=P/(ρA(ΩR)³)` [–]; '
                  'ideal `C_P,i=C_T^(3/2)/√2`; `C_P0=σ_sC_d0/8`.',
  'impl': 'thrust_power_coefficients',
  'reason': None},
 {'code': 'AERO-5.7',
  'name': 'Koreksi climb v_i=−V_c/2+√(V_c²/4+v_h²)',
  'source': 'OpenEngineering',
  'range': 'Climb vertikal tunak; bukan descent/VRS',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': '`v_i=−V_c/2+√(V_c²/4+v_h²)` [m/s], V_c [m/s] kecepatan climb (positif naik); '
                  '`P=T(V_c+v_i)/FM` [W] menurut OpenEngineering.',
  'impl': None,
  'reason': 'Status tidak yakin: koreksi climb hanya satu sumber terbuka; descent/VRS di luar '
            'validitas momentum theory.'},
 {'code': 'AERO-6.1',
  'name': 'Campbell: f_eks=k·n/60, kritis n_kritis=60·f_n/k',
  'source': 'Vibromera Campbell calculator/glossary',
  'range': 'Mesin berputar, orde harmonik tetap',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Sumbu x kecepatan putar n [rpm] (atau Hz), sumbu y frekuensi [Hz]. Garis orde '
                  'eksitasi `f_eks=k·n/60` [Hz], k [–] orde (1× unbalance, 2× misalignment, Z× '
                  'gear mesh, N_b× blade pass); kurva frekuensi alami f_n(n) [Hz] per mode. '
                  'Perpotongan = kecepatan kritis: untuk f_n konstan, `n_kritis=60·f_n/k` [rpm].',
  'impl': 'campbell_critical_speed',
  'reason': None},
 {'code': 'AERO-6.2',
  'name': 'Frekuensi N/rev ke fuselage f_N=N_b·n/60; 1/rev dari ketidakseimbangan',
  'source': 'Mehanicon Vibration §1',
  'range': 'Rotor N bilah identik berjarak sama',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`f_N=N_b·n/60=N_b·f_rotor` [Hz]; N_b [–] jumlah bilah; n [rpm]; f_rotor=n/60 '
                  '[Hz] = 1/rev. Harmonik yang diteruskan ideal: N/rev, 2N/rev, …; 1/rev muncul '
                  'bila bilah beda massa/track.',
  'impl': 'n_per_rev_frequency',
  'reason': None},
 {'code': 'AERO-6.3',
  'name': 'Gear mesh f_m=Z·n/60, harmonik k·f_m, sideband f_m±f_shaft',
  'source': 'Huake GMF guide; Vibromera orde gear mesh',
  'range': 'Pasangan gear, Z gigi pada shaft itu',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`f_m=Z·f_shaft=Z·n/60` [Hz]; Z [–] jumlah gigi gear pada shaft berkecepatan n '
                  '[rpm]; pasangan mesh: `f_m=Z_p·f_p=Z_g·f_g`; harmonik k·f_m; sideband '
                  '`f_m±j·f_shaft` [Hz], j=1,2,…',
  'impl': 'gear_mesh_frequency',
  'reason': None},
 {'code': 'AERO-6.4',
  'name': 'Margin pemisahan frekuensi ±10% (fuselage vs N/rev) / 20% (kecepatan operasi vs kritis)',
  'source': 'Mehanicon (±10%); Vibromera (20%)',
  'range': 'Aturan praktis sumber terbuka, konteks berbeda',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'Kriteria sumber: frekuensi alami fuselage/kabin cukup jauh dari f_N, lazimnya '
                  'minimal ±10% (Mehanicon); Vibromera menyarankan ≥20% jauh dari kecepatan '
                  'kritis. Aturan praktis dua konteks berbeda, bukan ambang regulasi.',
  'impl': None,
  'reason': 'Status tidak yakin: margin +-10%/20% aturan praktis sumber terbuka dengan konteks '
            'berbeda, bukan ambang regulasi.'},
 {'code': 'AERO-6.5',
  'name': 'Ground resonance: eksitasi regresif \\|Ω−ω_δ\\| dekat frekuensi alami fuselage di gear',
  'source': 'Paten US20120269630 (terbuka); FAA HFH Ch.11 via ringkasan terbuka',
  'range': 'Rotor artikulasi penuh ≥3 bilah, di tanah, rotor berputar',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'Bilah berosilasi lead-lag pada frekuensi alami ω_δ [rad/s] dalam kerangka '
                  'berputar; rotor berputar Ω [rad/s]. Fuselage tereksitasi pada |Ω±ω_δ| [rad/s]; '
                  'mode regresif `f_reg=|Ω−ω_δ|/(2π)` [Hz]. Risiko instabilitas bila f_reg dekat '
                  'frekuensi alami fuselage di atas landing gear (roll/pitch) dan damping gabungan '
                  '(damper lead-lag + gear/ban) tidak cukup. Mekanisme: bilah keluar dari jarak '
                  'sama (contoh 3 bilah 122°/122°/116° vs 120°), pusat massa disk bergeser dari '
                  'mast, gaya 1/rev menggoyang fuselage, kontak tanah memberi umpan balik.',
  'impl': None,
  'reason': 'Status tidak yakin: konsep penyaringan saja; kriteria stabilitas kuantitatif/damping '
            'ground resonance tidak tersedia terbuka.'})



def _not_checked_reason(entry):
    """Reason not_checked; entri belum yakin selalu diawali frasa perintah."""
    reason = entry["reason"] or "rumus belum terverifikasi"
    if not entry["confident"] and "rumus belum terverifikasi" not in reason:
        reason = "rumus belum terverifikasi — " + reason
    return reason

def evaluate(entry_name, **kwargs):
    """Hitung entri berdasarkan name persis (atau code).

    impl=None -> {'status': 'not_checked', ...reason...} tanpa mengarang angka.
    impl ada  -> {'status': 'ok', 'value': hasil fungsi}.
    """
    for entry in ENTRIES:
        if entry["name"] == entry_name or entry["code"] == entry_name:
            if entry["impl"] is None or not entry["confident"]:
                return {"status": "not_checked", "code": entry["code"],
                        "entry": entry["name"], "reason": _not_checked_reason(entry)}
            return {"status": "ok", "code": entry["code"], "entry": entry["name"],
                    "value": globals()[entry["impl"]](**kwargs)}
    raise KeyError(f"entri tidak ditemukan: {entry_name!r}")

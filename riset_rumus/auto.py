"""Implementasi mandiri riset rumus AUTO-1..AUTO-4 (IDRIS).

Sumber: file riset riset-muse-AUTO-*.md
Setiap baris tabel ringkasan = satu entri di ENTRIES.
Hanya rumus eksplisit sederhana berstatus persis 'yakin' yang diimplementasikan
(fungsi murni, math saja, SI kecuali dinyatakan lain). Entri tidak yakin /
tidak tersedia terbuka / algoritma-proses bukan rumus sederhana:
impl=None + reason; evaluate() mengembalikan status 'not_checked'.
Tidak ada angka tabel/OEM yang dikarang: mu, allowable, faktor selalu input.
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


# --- AUTO-1: drivetrain ---
def gear_ratio(z_out, z_in, n_in=None):
    """i=z_out/z_in=n_in/n_out; n_out=n_in/i bila n_in diberi."""
    _pos("z_out", z_out); _pos("z_in", z_in)
    i = z_out / z_in
    out = {"ratio": i}
    if n_in is not None:
        out["n_out"] = n_in / i
    return out


def drivetrain_output(t_in, ratio_total, eta, engine_rpm=None, wheel_radius=None,
                      traction_ratio=None, traction_eta=None):
    """T_out=T_in*i*eta; v=2*pi*r*N_e/(60*i); F_t=T_e*i_g*i_f*eta_t/r
    (traction_ratio=i_g*i_f) bila inputnya diberi."""
    _pos("ratio_total", ratio_total); _pos("eta", eta)
    out = {"t_out_nm": t_in * ratio_total * eta}
    if engine_rpm is not None and wheel_radius is not None:
        _pos("wheel_radius", wheel_radius)
        out["vehicle_speed_ms"] = (2.0 * math.pi * wheel_radius * engine_rpm
                                   / (60.0 * ratio_total))
    if traction_ratio is not None and traction_eta is not None and wheel_radius is not None:
        _pos("wheel_radius", wheel_radius)
        out["traction_force_n"] = t_in * traction_ratio * traction_eta / wheel_radius
    return out


def total_efficiency(etas, p_in=None):
    """eta_total=prod(eta_stage); P_loss=P_in(1-eta_total) bila p_in diberi.
    etas: iterable efisiensi per tahap (input, bukan tabel tipikal)."""
    etas = tuple(etas)
    if not etas:
        raise ValueError("etas tidak boleh kosong")
    eta_total = 1.0
    for e in etas:
        _pos("eta_stage", e)
        eta_total *= e
    out = {"eta_total": eta_total}
    if p_in is not None:
        out["p_out_w"] = eta_total * p_in
        out["p_loss_w"] = p_in * (1.0 - eta_total)
    return out


def worm_gear_efficiency(lead_angle_rad, mu):
    """eta=tan(gamma)/tan(gamma+rho), rho=arctan(mu); worm menggerakkan wheel."""
    _nonneg("mu", mu)
    rho = math.atan(mu)
    denom = math.tan(lead_angle_rad + rho)
    if denom == 0:
        raise ValueError("tan(gamma+rho) = 0")
    return {"friction_angle_rad": rho, "eta": math.tan(lead_angle_rad) / denom}


def planetary_ratio(z_ring, z_sun, mode="ring_fixed"):
    """Willis planetari sederhana: ring diam sun masuk carrier keluar
    i=1+Z_R/Z_S; carrier diam i=-Z_R/Z_S; terkunci i=1."""
    _pos("z_ring", z_ring); _pos("z_sun", z_sun)
    if mode == "ring_fixed":
        return 1.0 + z_ring / z_sun
    if mode == "carrier_fixed":
        return -z_ring / z_sun
    if mode == "locked":
        return 1.0
    raise ValueError(f"mode tidak dikenal: {mode!r}")


def open_differential(n_left=None, n_right=None, t_carrier=None):
    """n_c=(n_L+n_R)/2; T_L=T_R=T_c/2 (gesekan diabaikan, bevel simetris)."""
    out = {}
    if n_left is not None and n_right is not None:
        out["n_carrier"] = (n_left + n_right) / 2.0
    if t_carrier is not None:
        out["t_left"] = t_carrier / 2.0
        out["t_right"] = t_carrier / 2.0
    if not out:
        raise ValueError("beri (n_left,n_right) dan/atau t_carrier")
    return out


def friction_clutch_torque(n_surfaces, mu, clamp_force, r_outer, r_inner,
                           mode="uniform_wear"):
    """T=N*mu*F*r_e; r_e wear=(r_o+r_i)/2; pressure=(2/3)(r_o^3-r_i^3)/(r_o^2-r_i^2).
    mu lining adalah input (data pabrikan tidak tersedia terbuka)."""
    _pos("n_surfaces", n_surfaces); _nonneg("mu", mu); _nonneg("clamp_force", clamp_force)
    _pos("r_outer", r_outer); _nonneg("r_inner", r_inner)
    if r_outer <= r_inner:
        raise ValueError("r_outer harus > r_inner")
    if mode == "uniform_wear":
        r_e = (r_outer + r_inner) / 2.0
    elif mode == "uniform_pressure":
        r_e = (2.0 / 3.0) * (r_outer ** 3 - r_inner ** 3) / (r_outer ** 2 - r_inner ** 2)
    else:
        raise ValueError(f"mode tidak dikenal: {mode!r}")
    return {"r_effective_m": r_e,
            "torque_capacity_nm": n_surfaces * mu * clamp_force * r_e}


# --- AUTO-2: rem ---
def braking_energy(mass, v_initial, v_final=0.0, effective_mass=None,
                   delta_h_drop=0.0, g=9.80665, e_resist=0.0):
    """E=0.5*m_eff*(v1^2-v2^2)+m*g*Delta_h_turun-E_resist [J].
    m_eff (termasuk rotasi tereduksi) input bila diketahui."""
    _pos("mass", mass)
    m_eff = mass if effective_mass is None else _pos("effective_mass", effective_mass)
    return 0.5 * m_eff * (v_initial ** 2 - v_final ** 2) + mass * g * delta_h_drop - e_resist


def braking_power(e_brake=None, t_stop=None, t_brake=None, v_initial=None,
                  wheel_radius=None):
    """P_avg=E_b/t_s; P_peak=T_b*v0/r_w (torsi penuh di awal event)."""
    out = {}
    if e_brake is not None and t_stop is not None:
        _pos("t_stop", t_stop); out["p_avg_w"] = e_brake / t_stop
    if t_brake is not None and v_initial is not None and wheel_radius is not None:
        _pos("wheel_radius", wheel_radius)
        out["p_peak_w"] = t_brake * v_initial / wheel_radius
    if not out:
        raise ValueError("beri (e_brake,t_stop) dan/atau (t_brake,v_initial,wheel_radius)")
    return out


def disc_brake_pad(torque=None, f_pad=None, n_faces=2, mu_pad=None,
                   r_effective=None, r_outer=None, r_inner=None, pad_area=None,
                   mode="uniform_wear"):
    """T=n_f*mu_pad*F_pad*r_e; F_pad=T/(n_f*mu_pad*r_e); p_pad=F_pad/A_pad.
    r_e dari r_outer/r_inner (wear/pressure) bila r_effective tidak diberi.
    F_pad = gaya normal per pad (definisi dinyatakan, jangan tertukar clamp)."""
    if r_effective is None:
        if r_outer is None or r_inner is None:
            raise ValueError("beri r_effective atau (r_outer,r_inner)")
        _pos("r_outer", r_outer); _nonneg("r_inner", r_inner)
        if r_outer <= r_inner:
            raise ValueError("r_outer harus > r_inner")
        r_effective = ((r_outer + r_inner) / 2.0 if mode == "uniform_wear"
                       else (2.0 / 3.0) * (r_outer ** 3 - r_inner ** 3)
                       / (r_outer ** 2 - r_inner ** 2))
    _pos("n_faces", n_faces); _pos("r_effective", r_effective)
    if mu_pad is None:
        raise ValueError("mu_pad wajib (input, bukan angka tabel)")
    _pos("mu_pad", mu_pad)
    out = {"r_effective_m": r_effective}
    if f_pad is None and torque is not None:
        f_pad = torque / (n_faces * mu_pad * r_effective)
    if f_pad is not None:
        out["f_pad_n"] = f_pad
        out["torque_nm"] = n_faces * mu_pad * f_pad * r_effective
        if pad_area is not None:
            _pos("pad_area", pad_area)
            out["p_pad_pa"] = f_pad / pad_area
    if len(out) == 1:
        raise ValueError("beri torque atau f_pad")
    return out


def stopping_distance_mfdd(v_initial=None, v_final=0.0, deceleration=None,
                           distance=None, v_b_kmh=None, v_e_kmh=None,
                           s_b=None, s_e=None):
    """s=(v1^2-v2^2)/(2a) [m/s]; MFDD d_m=(v_b^2-v_e^2)/(25.92*(s_e-s_b))
    dengan v_b,v_e dalam km/h dan s dalam m (interval 0.8v0->0.1v0)."""
    out = {}
    if v_initial is not None and deceleration is not None:
        _pos("deceleration", deceleration)
        out["stopping_distance_m"] = (v_initial ** 2 - v_final ** 2) / (2.0 * deceleration)
    if v_initial is not None and distance is not None:
        _pos("distance", distance)
        out["deceleration_ms2"] = (v_initial ** 2 - v_final ** 2) / (2.0 * distance)
    if None not in (v_b_kmh, v_e_kmh, s_b, s_e):
        if s_e <= s_b:
            raise ValueError("s_e harus > s_b")
        out["mfdd_ms2"] = (v_b_kmh ** 2 - v_e_kmh ** 2) / (25.92 * (s_e - s_b))
    if not out:
        raise ValueError("beri (v_initial,deceleration/distance) dan/atau data MFDD")
    return out


def longitudinal_load_transfer(mass, deceleration, cg_height, wheelbase,
                               cg_to_rear, g=9.80665):
    """DeltaF_z=m*a_x*h/L; F_z,f=m*g*b/L+DeltaF_z; F_z,r=m*g*a/L-DeltaF_z
    (a=jarak CG ke as depan=L-b, b ke as belakang);
    beta_f,ideal=b/L+(a_x/g)(h/L). a_x positif saat mengerem."""
    _pos("mass", mass); _pos("wheelbase", wheelbase); _pos("g", g)
    if not 0.0 < cg_to_rear < wheelbase:
        raise ValueError("cg_to_rear harus di antara 0 dan wheelbase")
    a = wheelbase - cg_to_rear
    delta = mass * deceleration * cg_height / wheelbase
    f_front = mass * g * cg_to_rear / wheelbase + delta
    f_rear = mass * g * a / wheelbase - delta
    return {"delta_fz_n": delta, "fz_front_n": f_front, "fz_rear_n": f_rear,
            "beta_front_ideal": cg_to_rear / wheelbase
            + (deceleration / g) * (cg_height / wheelbase)}


# --- AUTO-3: suspensi & chassis ---
def helical_spring_shear_rate(shear_modulus, wire_diameter, coil_diameter,
                              active_coils, force=None):
    """k_s=G*d^4/(8*D^3*N_a); C=D/d; K_W=(4C-1)/(4C-4)+0.615/C;
    tau=K_W*8*F*D/(pi*d^3); delta=F/k_s. G material = input."""
    _pos("shear_modulus", shear_modulus); _pos("wire_diameter", wire_diameter)
    _pos("coil_diameter", coil_diameter); _pos("active_coils", active_coils)
    k_s = shear_modulus * wire_diameter ** 4 / (8.0 * coil_diameter ** 3 * active_coils)
    c_index = coil_diameter / wire_diameter
    if c_index <= 1.0:
        raise ValueError("indeks pegas C=D/d harus > 1 (rentang sumber 4-12)")
    k_wahl = (4.0 * c_index - 1.0) / (4.0 * c_index - 4.0) + 0.615 / c_index
    out = {"spring_rate_n_m": k_s, "spring_index": c_index, "wahl_factor": k_wahl}
    if force is not None:
        out["deflection_m"] = force / k_s
        out["shear_stress_pa"] = (k_wahl * 8.0 * force * coil_diameter
                                  / (math.pi * wire_diameter ** 3))
    return out


def wheel_rate(spring_rate, motion_ratio):
    """K_w=K_s*MR^2, MR=Delta x_pegas/Delta x_roda (definisi file sumber)."""
    _nonneg("motion_ratio", motion_ratio)
    return spring_rate * motion_ratio ** 2


def ride_rate_frequency(wheel_rate_value, tyre_rate, sprung_mass_corner):
    """K_ride=K_w*K_t/(K_w+K_t); f_ride=(1/2pi)sqrt(K_ride/m_s,corner)."""
    _pos("wheel_rate_value", wheel_rate_value); _pos("tyre_rate", tyre_rate)
    _pos("sprung_mass_corner", sprung_mass_corner)
    k_ride = wheel_rate_value * tyre_rate / (wheel_rate_value + tyre_rate)
    return {"k_ride_n_m": k_ride,
            "f_ride_hz": math.sqrt(k_ride / sprung_mass_corner) / (2.0 * math.pi)}


def wheel_hop_damping(k_suspension_wheel, k_tyre, unsprung_mass,
                      damping_at_wheel=None, k_ride=None, sprung_mass=None):
    """f_wheelhop~=(1/2pi)sqrt((k_s+k_t)/m_u); zeta_s~=c_s/(2 sqrt(K_ride*m_s)).
    Aproksimasi mode terpisah (m_u<<m_s, k_t>>k_s)."""
    _pos("unsprung_mass", unsprung_mass)
    out = {"f_wheel_hop_hz": math.sqrt((k_suspension_wheel + k_tyre) / unsprung_mass)
           / (2.0 * math.pi)}
    if damping_at_wheel is not None and k_ride is not None and sprung_mass is not None:
        _pos("k_ride", k_ride); _pos("sprung_mass", sprung_mass)
        out["zeta_sprung"] = damping_at_wheel / (2.0 * math.sqrt(k_ride * sprung_mass))
    return out


def static_deflection_frequency(delta_static=None, frequency=None, g=9.80665):
    """f=(1/2pi)sqrt(g/delta); delta=g/(2pi f)^2 (defleksi ekuivalen ride)."""
    out = {}
    if delta_static is not None:
        _pos("delta_static", delta_static)
        out["frequency_hz"] = math.sqrt(g / delta_static) / (2.0 * math.pi)
    if frequency is not None:
        _pos("frequency", frequency)
        out["delta_static_m"] = g / (2.0 * math.pi * frequency) ** 2
    if not out:
        raise ValueError("beri delta_static dan/atau frequency")
    return out


def roll_stiffness(wheel_rate_value, track, shear_modulus=None, bar_outer_d=None,
                   bar_inner_d=0.0, bar_length=None, arm_length=None,
                   motion_ratio_bar=1.0):
    """K_phi,pegas=0.5*K_w*t^2 [N*m/rad]; ARB: J=pi(D^4-D_i^4)/32,
    K_bar,roll=(G*J/L_bar)*(MR_bar*t/a_arm)^2 bila data bar diberi."""
    _pos("track", track)
    k_springs = 0.5 * wheel_rate_value * track ** 2
    out = {"k_roll_springs_nm_rad": k_springs}
    if None not in (shear_modulus, bar_outer_d, bar_length, arm_length):
        _pos("bar_outer_d", bar_outer_d); _pos("bar_length", bar_length)
        _pos("arm_length", arm_length); _nonneg("bar_inner_d", bar_inner_d)
        j = math.pi * (bar_outer_d ** 4 - bar_inner_d ** 4) / 32.0
        k_bar = (shear_modulus * j / bar_length) * (motion_ratio_bar * track / arm_length) ** 2
        out["bar_polar_moment_m4"] = j
        out["k_roll_bar_nm_rad"] = k_bar
        out["k_roll_total_nm_rad"] = k_springs + k_bar
    return out


def load_transfer_distribution(mass, lateral_accel=None, cg_height=None, track=None,
                               k_roll_front=None, k_roll_rear=None,
                               longitudinal_accel=None, wheelbase=None):
    """Total lateral DeltaF_z=m*a_y*h/t; longitudinal m*a_x*h/L;
    distribusi elastik depan=K_phi,f/(K_phi,f+K_phi,r). Total steady tidak
    diubah pegas/ARB."""
    _pos("mass", mass)
    out = {}
    if lateral_accel is not None and cg_height is not None and track is not None:
        _pos("track", track)
        out["delta_fz_lateral_total_n"] = mass * lateral_accel * cg_height / track
    if longitudinal_accel is not None and cg_height is not None and wheelbase is not None:
        _pos("wheelbase", wheelbase)
        out["delta_fz_longitudinal_n"] = mass * longitudinal_accel * cg_height / wheelbase
    if k_roll_front is not None and k_roll_rear is not None:
        total = k_roll_front + k_roll_rear
        _pos("k_roll_front+k_roll_rear", total)
        out["front_elastic_share"] = k_roll_front / total
        if "delta_fz_lateral_total_n" in out:
            out["delta_fz_front_elastic_n"] = (out["delta_fz_lateral_total_n"]
                                               * out["front_elastic_share"])
            out["delta_fz_rear_elastic_n"] = (out["delta_fz_lateral_total_n"]
                                              - out["delta_fz_front_elastic_n"])
    if not out:
        raise ValueError("beri data lateral/longitudinal dan/atau kekakuan roll")
    return out


# --- AUTO-4: durability / fatik ---
def basquin_life(sigma_a, sigma_f_prime=None, b_exp=None, n_knee=None,
                 sigma_knee=None, k_slope=None):
    """Basquin N=0.5*(sigma_a/sigma'_f)^(1/b) (b negatif);
    bentuk knee N=N_D*(sigma_D/sigma_a)^k untuk sigma_a>=sigma_D."""
    _pos("sigma_a", sigma_a)
    out = {}
    if sigma_f_prime is not None and b_exp is not None:
        _pos("sigma_f_prime", sigma_f_prime)
        if b_exp == 0:
            raise ValueError("b_exp tidak boleh 0")
        out["n_basquin"] = 0.5 * (sigma_a / sigma_f_prime) ** (1.0 / b_exp)
    if None not in (n_knee, sigma_knee, k_slope):
        _pos("n_knee", n_knee); _pos("sigma_knee", sigma_knee)
        out["n_knee_form"] = n_knee * (sigma_knee / sigma_a) ** k_slope
    if not out:
        raise ValueError("beri (sigma_f_prime,b_exp) dan/atau (n_knee,sigma_knee,k_slope)")
    return out


def endurance_limit(ultimate_strength_rm, marin_factors=()):
    """S'_e~=0.5*R_m (R_m<=1400 MPa), ~=700 MPa di atasnya;
    S_e=(prod faktor Marin)*S'_e. Faktor Marin = input (tabel tidak diisi)."""
    _pos("ultimate_strength_rm", ultimate_strength_rm)
    s_e_prime = 0.5 * ultimate_strength_rm if ultimate_strength_rm <= 1400.0 else 700.0
    factor = 1.0
    for f in marin_factors:
        _pos("marin_factor", f)
        factor *= f
    return {"s_e_prime_mpa": s_e_prime, "marin_factor_product": factor,
            "s_e_mpa": factor * s_e_prime}


def mean_stress_correction(sigma_a, sigma_m, s_e, ultimate_strength_rm):
    """Goodman: sigma_a/S_e+sigma_m/R_m=1/n; sigma_ar=sigma_a/(1-sigma_m/R_m).
    Gerber: n*sigma_a/S_e+(n*sigma_m/R_m)^2=1 (akar positif). Mean tarik."""
    _pos("s_e", s_e); _pos("ultimate_strength_rm", ultimate_strength_rm)
    _nonneg("sigma_a", sigma_a)
    denom = sigma_a / s_e + sigma_m / ultimate_strength_rm
    out = {}
    if denom > 0:
        out["n_goodman"] = 1.0 / denom
    if sigma_m < ultimate_strength_rm:
        out["sigma_ar_goodman"] = sigma_a / (1.0 - sigma_m / ultimate_strength_rm)
    # Gerber kuadrat: A n^2 + B n - 1 = 0
    a_coef = (sigma_m / ultimate_strength_rm) ** 2
    b_coef = sigma_a / s_e
    if a_coef > 0:
        out["n_gerber"] = (-b_coef + math.sqrt(b_coef ** 2 + 4.0 * a_coef)) / (2.0 * a_coef)
    elif b_coef > 0:
        out["n_gerber"] = 1.0 / b_coef
    if not out:
        raise ValueError("input tidak menghasilkan faktor koreksi")
    return out


def miner_damage(cycles, d_allow=1.0):
    """D=sum(n_i/N_i); utilisasi=D/D_allow; pengulangan tahan H=D_allow/D.
    cycles: iterable pasangan (n_i, N_i) pada R/mean yang sama.
    Varian bawah-knee (original/elementary/Haibach) menentukan N_i di luar
    fungsi ini; D_allow adalah input (nilai FKM persis tidak dikarang)."""
    _pos("d_allow", d_allow)
    damage = 0.0
    total_applied = 0.0
    count = 0
    for n_i, n_life in cycles:
        _nonneg("n_i", n_i); _pos("N_i", n_life)
        damage += n_i / n_life
        total_applied += n_i
        count += 1
    if count == 0:
        raise ValueError("cycles tidak boleh kosong")
    out = {"damage": damage, "utilisation": damage / d_allow,
           "total_applied_cycles": total_applied}
    if damage > 0:
        out["spectrum_repeats_to_allow"] = d_allow / damage
    return out


ENTRIES = ({'code': 'AUTO-1.1',
  'name': 'Rasio pasangan gigi i=z2/z1=n1/n2',
  'source': 'AiCanCode formula sheet',
  'range': 'Pasangan gigi eksternal',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'i = z_out/z_in = n_in/n_out [—]; n_out=n_in/i; rasio total i_o=i_g·i_t·i_f '
                  '(gearbox × transfer × final drive); final drive i_f=Z_crown/Z_pinion. Simbol: z '
                  'jumlah gigi [—], n kecepatan [rpm], i_g rasio gigi transmisi, i_f final drive.',
  'impl': 'gear_ratio',
  'reason': None},
 {'code': 'AUTO-1.2',
  'name': 'Rasio total & torsi keluar T_out=T_in·i·η',
  'source': 'AiCanCode; WrenchRig',
  'range': 'Tunak, kopling terkunci',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'T_out = T_in·i·η [N·m]; F_t = T_e·i_g·i_f·η_t/r [N]; v = 2π·r·N_e/(60·i_g·i_f) '
                  '[m/s]. Simbol: T torsi [N·m], η efisiensi [—], r jari-jari gelinding dinamis '
                  'ban [m], N_e putaran mesin [rpm], F_t gaya traksi total di roda penggerak [N].',
  'impl': 'drivetrain_output',
  'reason': None},
 {'code': 'AUTO-1.3',
  'name': 'Efisiensi total η=Πη_stage',
  'source': 'Brown GearTech; Meadinfo',
  'range': 'Tahap seri',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'η = P_out/P_in [—]; η_total = η1·η2·…·ηn; P_loss=P_in(1−η_total). Simbol: P '
                  'daya [W].',
  'impl': 'total_efficiency',
  'reason': None},
 {'code': 'AUTO-1.4',
  'name': 'Efisiensi worm η=tanγ/tan(γ+ρ)',
  'source': 'FabFlow gears guide',
  'range': 'Worm menggerakkan wheel',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'η = tanγ / tan(γ+ρ); ρ=arctan μ; tanγ = m·z1/d_w1 (worm modul). Simbol: γ lead '
                  'angle worm [rad/°], ρ sudut gesek [°], μ koefisien gesek mesh [—], m modul '
                  '[mm], z1 jumlah start, d_w1 diameter pitch worm [mm].',
  'impl': 'worm_gear_efficiency',
  'reason': None},
 {'code': 'AUTO-1.5',
  'name': 'Planetari Willis & i=1+Zr/Zs',
  'source': 'AiCanCode',
  'range': 'Planetari sederhana',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '(n_S−n_C)/(n_R−n_C) = −Z_R/Z_S; ring diam, sun masuk, carrier keluar: '
                  'i=1+Z_R/Z_S; carrier diam: i=−Z_R/Z_S; dua elemen terkunci: i=1. Simbol: '
                  'n_S,n_R,n_C putaran sun/ring/carrier [rpm, bertanda], Z_R,Z_S gigi ring/sun.',
  'impl': 'planetary_ratio',
  'reason': None},
 {'code': 'AUTO-1.6',
  'name': 'Diferensial terbuka: n_c=(nL+nR)/2, TL=TR=Tc/2',
  'source': 'AiCanCode; ApexaPro',
  'range': 'Bevel simetris, gesekan diabaikan',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'n_c = (n_L+n_R)/2; T_L=T_R=T_c/2 (gesekan diabaikan). Simbol: n_c putaran '
                  'carrier/ring gear [rpm], n_L,n_R roda kiri/kanan [rpm], T_c torsi carrier '
                  '[N·m], T_L,T_R torsi poros roda [N·m].',
  'impl': 'open_differential',
  'reason': None},
 {'code': 'AUTO-1.7',
  'name': 'Kopling gesek T=N·μ·F·r_e',
  'source': 'IUCalc; NovaSolver',
  'range': 'Pelat anulus, μ diketahui',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'T = N·μ·F·r_e [N·m]; uniform wear (sudah bedded-in): r_e=(r_o+r_i)/2; uniform '
                  'pressure (baru): r_e=(2/3)(r_o³−r_i³)/(r_o²−r_i²); p_max wear = '
                  'F/[2π·r_i(r_o−r_i)] [Pa]. Simbol: N jumlah permukaan gesek [—] (kopling cakram '
                  'tunggal N=2), μ koefisien gesek lining [—], F gaya jepit aksial [N], r_o,r_i '
                  'jari-jari luar/dalam lining [m].',
  'impl': 'friction_clutch_torque',
  'reason': None},
 {'code': 'AUTO-1.8',
  'name': 'Faktor margin kopling 1,3–2,0',
  'source': 'NovaSolver',
  'range': 'Panduan desain ringkasan',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'T = N·μ·F·r_e [N·m]; uniform wear (sudah bedded-in): r_e=(r_o+r_i)/2; uniform '
                  'pressure (baru): r_e=(2/3)(r_o³−r_i³)/(r_o²−r_i²); p_max wear = '
                  'F/[2π·r_i(r_o−r_i)] [Pa]. Simbol: N jumlah permukaan gesek [—] (kopling cakram '
                  'tunggal N=2), μ koefisien gesek lining [—], F gaya jepit aksial [N], r_o,r_i '
                  'jari-jari luar/dalam lining [m].',
  'impl': None,
  'reason': 'Status tidak yakin: faktor margin kopling 1,3-2,0 panduan ringkasan, bukan batas '
            'standar terverifikasi.'},
 {'code': 'AUTO-1.9',
  'name': 'μ lining & tekanan muka izin resmi',
  'source': 'Data pabrikan lining',
  'range': '—',
  'status_raw': 'tidak tersedia terbuka',
  'confident': False,
  'formula_text': 'T = N·μ·F·r_e [N·m]; uniform wear (sudah bedded-in): r_e=(r_o+r_i)/2; uniform '
                  'pressure (baru): r_e=(2/3)(r_o³−r_i³)/(r_o²−r_i²); p_max wear = '
                  'F/[2π·r_i(r_o−r_i)] [Pa]. Simbol: N jumlah permukaan gesek [—] (kopling cakram '
                  'tunggal N=2), μ koefisien gesek lining [—], F gaya jepit aksial [N], r_o,r_i '
                  'jari-jari luar/dalam lining [m].',
  'impl': None,
  'reason': 'Status tidak tersedia terbuka: mu lining dan tekanan muka izin resmi adalah data '
            'pabrikan.'},
 {'code': 'AUTO-2.1',
  'name': 'Energi pengereman translasi+rotasi+turunan',
  'source': 'Tribonet; NovaSolver; HubCalculators',
  'range': 'Satu event pengereman, jalan datar kecuali suku turunan ditambah',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`E_trans = ½·m·(v1²−v2²)`; bila rotasi dan turunan dimasukkan: `E_rem ≈ '
                  '½·m_eff·(v1²−v2²) + m·g·Δh_turun − E_resist`, dengan `m_eff = m + Σ(I_i/r_w²)`. '
                  'Simbol: m massa kendaraan [kg], v kecepatan [m/s], I_i inersia rotasi '
                  'roda/drivetrain tereduksi ke roda [kg·m²], r_w radius gelinding beban [m], '
                  'g=9,80665 m/s², Δh penurunan elevasi positif saat menurun [m], E_resist energi '
                  'diserap drag/rolling/regen [J], E [J].',
  'impl': 'braking_energy',
  'reason': None},
 {'code': 'AUTO-2.2',
  'name': 'Daya pengereman rata-rata & puncak',
  'source': 'Tribonet',
  'range': 'Torsi/deselerasi konstan untuk bentuk sederhana',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`P_avg,per_rem = E_b/t_s`; `P_peak,per_rem = T_b·ω_w = T_b·v0/r_w`; total '
                  '`P=F_b·v`. T_b torsi per rem [N·m], ω_w kecepatan sudut roda [rad/s], t_s waktu '
                  'berhenti [s], P [W].',
  'impl': 'braking_power',
  'reason': None},
 {'code': 'AUTO-2.3',
  'name': 'Torsi cakram, gaya kampas, tekanan pad, radius efektif',
  'source': 'Tribonet; FireCAD (mengutip Shigley 10th ch.16)',
  'range': 'Cakram kaliper, μ efektif konstan',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`T = n_f·μ_pad·F_pad·r_e` → `F_pad = T/(n_f·μ_pad·r_e)`; `p_pad = F_pad/A_pad`; '
                  'radius efektif aus seragam `r_e,wear=(r_o+r_i)/2`; tekanan seragam '
                  '`r_e,pressure=(2/3)(r_o³−r_i³)/(r_o²−r_i²)`. T [N·m], n_f jumlah muka gesek '
                  'aktif (kaliper dua sisi umumnya 2), μ_pad koefisien gesek kampas-cakram [-], '
                  'F_pad gaya normal per pad [N], r_e/r_i/r_o [m], A_pad luas satu pad [m²], p '
                  '[Pa].',
  'impl': 'disc_brake_pad',
  'reason': None},
 {'code': 'AUTO-2.4',
  'name': 'Kenaikan suhu cakram adiabatik lumped',
  'source': 'HubCalculators; EngineeringHulk; NovaSolver',
  'range': 'Satu stop pendek, tanpa pendinginan berarti',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': '`ΔT = η_disc·E_b/(m_disc,termal·c_p)`; `T_akhir=T_awal+ΔT`. η_disc fraksi '
                  'energi rem yang masuk cakram [-], E_b energi per rem [J], m_disc,termal massa '
                  'cakram yang benar-benar menyerap panas selama event [kg], c_p kalor jenis '
                  '[J/(kg·K)], ΔT [K].',
  'impl': None,
  'reason': 'Status tidak yakin: fraksi panas ke cakram dan massa termal aktif sangat menentukan; '
            'contoh sumber tidak konsisten internal.'},
 {'code': 'AUTO-2.5',
  'name': 'Jarak henti kinematik & MFDD',
  'source': 'UNECE R13-H (salinan terbuka Ghana DGS 4013H:2019 / docslib)',
  'range': 'Relevan dengan R13-H Annex 3 untuk M1/N1',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Kinematik deselerasi konstan: `s=(v1²−v2²)/(2a)`, `a=(v1²−v2²)/(2s)`. MFDD '
                  'R13-H: `d_m=(v_b²−v_e²)/(25,92·(s_e−s_b))` dengan v dalam km/h, s dalam m, d_m '
                  '[m/s²]; v_b=0,8·v0, v_e=0,1·v0, s_b/s_e jarak dari awal pengereman sampai '
                  'v_b/v_e. Konstanta 25,92=2·3,6².',
  'impl': 'stopping_distance_mfdd',
  'reason': None},
 {'code': 'AUTO-2.6',
  'name': 'Transfer beban longitudinal & bias ideal',
  'source': 'OpenEngineering Race Vehicle Dynamics; YourEquation VEH-15',
  'range': 'Steady, jalan datar, μ ban sama depan-belakang',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`ΔF_z = m·a_x·h/L`; `F_z,f = m·g·b/L + ΔF_z`; `F_z,r = m·g·a/L − ΔF_z`; fraksi '
                  'gaya rem depan ideal `β_f,ideal = F_z,f/(m·g) = b/L + (a_x/g)(h/L)`. a_x '
                  'deselerasi [m/s²] (positif saat mengerem), h tinggi CG [m], L wheelbase [m], a '
                  'jarak CG ke as depan, b jarak CG ke as belakang, a+b=L [m], F_z beban as [N].',
  'impl': 'longitudinal_load_transfer',
  'reason': None},
 {'code': 'AUTO-2.7',
  'name': 'Gaya clamp hidraulik piston',
  'source': 'MakarovPhysics (model terbuka); Tribonet untuk p=F/A',
  'range': 'Tekanan kaliper diketahui, segel/efisiensi diabaikan',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': '`F_clamp,sisi = p_line·A_piston,total,sisi`; `A=πd²/4` per piston; lalu T dari '
                  'butir 3 dengan F_pad=F_clamp,sisi (kaliper fixed dua sisi) — definisi harus '
                  'dinyatakan. p [Pa], A [m²], d diameter piston [m], F [N].',
  'impl': None,
  'reason': 'Status tidak yakin: efisiensi kaliper serta booster/master cylinder spesifik tidak '
            'tersedia terbuka.'},
 {'code': 'AUTO-2.8',
  'name': 'Fade & batas suhu material kampas/cakram',
  'source': 'NovaSolver; JART gray cast iron',
  'range': 'Kualitatif / material contoh pada sumber',
  'status_raw': 'tidak tersedia terbuka',
  'confident': False,
  'formula_text': 'Tidak ada rumus tertutup universal: μ_pad=μ(T,p,v,riwayat). Aturan kerja: nilai '
                  'T cakram/pad hasil butir 4 + uji hot/fade, bukan satu ambang. Model mainan '
                  'MakarovPhysics: μ turun linear ke 60% antara 350–650 °C — itu asumsi model '
                  'halaman tersebut, bukan data kampas.',
  'impl': None,
  'reason': 'Status tidak tersedia terbuka: kurva mu(T) kampas produksi dan ambang lulus OEM tidak '
            'tersedia terbuka.'},
 {'code': 'AUTO-3.1',
  'name': 'Kekakuan pegas heliks + tegangan Wahl',
  'source': 'Shigley 10th ch.10 via sumber terbuka',
  'range': 'Pegas heliks kawat bulat, sudut heliks kecil, C=4–12',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`k_s = G·d⁴/(8·D³·N_a)`; `δ=F/k_s`; indeks pegas `C=D/d`; faktor Wahl '
                  '`K_W=(4C−1)/(4C−4)+0,615/C`; tegangan geser maks `τ=K_W·8·F·D/(π·d³)`. G '
                  'modulus geser kawat [Pa], d diameter kawat [m], D diameter coil rata-rata '
                  '(=OD−d) [m], N_a coil aktif [-], k_s [N/m], F [N], τ [Pa].',
  'impl': 'helical_spring_shear_rate',
  'reason': None},
 {'code': 'AUTO-3.2',
  'name': 'Wheel rate dari motion ratio',
  'source': 'NRTechStudio; YourEquation VEH-31',
  'range': 'MR konstan di sekitar posisi statis',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`MR = Δx_pegas/Δx_roda`; `K_w = K_s·MR²` (tambah suku ARB/bump stop bila '
                  'bekerja paralel di roda). K_w kekakuan di pusat roda [N/m], K_s rate pegas '
                  '[N/m], MR [-].',
  'impl': 'wheel_rate',
  'reason': None},
 {'code': 'AUTO-3.3',
  'name': 'Ride rate seri ban + frekuensi ride',
  'source': 'NRTechStudio; Gillespie ch.5 via catatan terbuka',
  'range': 'Quarter-car, massa unsprung diabaikan untuk mode bodi',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`K_ride = K_w·K_t/(K_w+K_t)`; `f_ride = (1/2π)·√(K_ride/m_s,corner)`. K_t '
                  'kekakuan vertikal ban [N/m], m_s massa sprung per sudut [kg], f [Hz].',
  'impl': 'ride_rate_frequency',
  'reason': None},
 {'code': 'AUTO-3.4',
  'name': 'Wheel hop + rasio redaman quarter-car',
  'source': 'Control.Education; CAE Research; catatan Gillespie',
  'range': 'm_u≪m_s, k_t≫k_s untuk aproksimasi',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Persamaan: `m_s·z̈_s = −k_s(z_s−z_u) − c_s(ż_s−ż_u)`; `m_u·z̈_u = '
                  'k_s(z_s−z_u)+c_s(ż_s−ż_u)−k_t(z_u−z_r)`. Aproksimasi: '
                  '`f_wheelhop≈(1/2π)√((k_s+k_t)/m_u)`; `ζ_s≈c_s/(2√(K_ride·m_s))`; frekuensi '
                  'teredam `ω_d=ω_n√(1−ζ²)`. Di sini k_s = wheel rate suspensi [N/m], c_s '
                  'koefisien redaman di roda [N·s/m], m_u unsprung per sudut [kg], z perpindahan '
                  'vertikal [m].',
  'impl': 'wheel_hop_damping',
  'reason': None},
 {'code': 'AUTO-3.5',
  'name': 'Defleksi statis ↔ frekuensi',
  'source': 'NRTechStudio',
  'range': 'Linear di sekitar statis',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`δ_statis = m_s·g/K_ride`; `f=(1/2π)√(g/δ_statis)`. δ [m].',
  'impl': 'static_deflection_frequency',
  'reason': None},
 {'code': 'AUTO-3.6',
  'name': 'Roll stiffness as + anti-roll bar',
  'source': 'CAE Research anti-roll bar; AAU monocoque paper',
  'range': 'Roll kecil, linear',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Dari pegas (dua roda): `K_φ,springs = ½·K_w·t²` [N·m/rad], t track [m]. ARB: '
                  '`J=π(D⁴−D_i⁴)/32`; `K_bar,roll=(G·J/L_bar)·(MR_bar·t/a_arm)²`. D diameter luar '
                  'bar, D_i dalam (0 solid), L_bar panjang torsi, a_arm panjang lengan, MR_bar '
                  'rasio gerak ujung lengan terhadap roda. Konversi: 1 N·m/deg=57,2958 N·m/rad.',
  'impl': 'roll_stiffness',
  'reason': None},
 {'code': 'AUTO-3.7',
  'name': 'Transfer beban lateral/longitudinal + distribusi roll',
  'source': 'OpenEngineering; CAE Research',
  'range': 'Steady-state',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Total lateral: `ΔF_z,f+ΔF_z,r = m·a_y·h/t` (track sama); longitudinal: '
                  '`ΔF_z,long=m·a_x·h/L`. Distribusi elastik sederhana: '
                  '`ΔF_z,f/(total)=K_φ,f/(K_φ,f+K_φ,r)`. Model penuh memisah jalur geometrik (roll '
                  'centre), elastik (pegas/ARB), unsprung. a_y lateral [m/s²], h tinggi CG [m].',
  'impl': 'load_transfer_distribution',
  'reason': None},
 {'code': 'AUTO-3.8',
  'name': 'Kekakuan torsi chassis K=T/φ & target relatif',
  'source': 'AAU paper (mengutip [2] di dalamnya)',
  'range': 'Perbandingan antar-axle, Formula Student konteks sumber',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': '`K_chassis = T_torsi/φ_antar_as` [N·m/rad atau N·m/deg — nyatakan]. Aturan '
                  'relatif yang dikutip AAU paper dari referensinya [2]: kekakuan torsi memadai '
                  'diperkirakan minimal 3–5× roll stiffness suspensi.',
  'impl': None,
  'reason': 'Status tidak yakin: aturan relatif 3-5x roll stiffness belum terverifikasi langsung; '
            'target absolut OEM tidak tersedia terbuka.'},
 {'code': 'AUTO-3.9',
  'name': 'Kasus beban chassis/suspensi (bump/corner/brake/pothole, faktor g)',
  'source': 'Eng-Tips (forum, bukan standar); LS-DYNA VPG paper',
  'range': 'Orientasi awal saja',
  'status_raw': 'tidak tersedia terbuka',
  'confident': False,
  'formula_text': 'Susun load case sebagai kombinasi gaya di contact patch / pusat roda: vertikal '
                  '(bump), longitudinal (brake/drive/pothole fore-aft), lateral (cornering/curb), '
                  'torsi chassis (satu roda bump), dan kombinasinya, masing-masing dengan jumlah '
                  'kejadian (untuk fatik, AUTO-4) atau sebagai beban ultimit sesekali. Gaya awal: '
                  '`F_z=n_z·m_corner·g` dst., lalu cascade melalui geometri link ke komponen.',
  'impl': None,
  'reason': 'Status tidak tersedia terbuka: angka g forum saling berbeda; kasus beban/target OEM '
            'proprietary.'},
 {'code': 'AUTO-4.1',
  'name': 'Kurva S-N Basquin / bentuk knee',
  'source': 'MSTECH (Shigley); MaschinenbauRechner',
  'range': 'High-cycle, amplitudo konstan, R tetap',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': "`σ_a = σ'_f·(2N)^b` ⇔ `N=½(σ_a/σ'_f)^(1/b)`; bentuk knee komponen: "
                  '`N(σ_a)=N_D·(σ_D/σ_a)^k` untuk σ_a≥σ_D. σ_a amplitudo tegangan [MPa = N/mm²], N '
                  "siklus sampai gagal [-], 2N reversal, σ'_f koefisien kekuatan fatik [MPa], b "
                  'eksponen Basquin (negatif) [-], σ_D amplitudo knee/endurance komponen [MPa], '
                  'N_D siklus knee, k kemiringan S-N (k≈−1/b pada konvensi siklus; periksa '
                  'definisi sumber).',
  'impl': 'basquin_life',
  'reason': None},
 {'code': 'AUTO-4.2',
  'name': 'Endurance limit specimen + faktor Marin',
  'source': 'MSTECH mengutip Shigley',
  'range': 'Baja tempa, bukan las/aluminium/cast iron',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': "Specimen poles rotating bending: `S'_e≈0,5·R_m` (R_m≤1.400 MPa), `≈700 MPa` di "
                  "atasnya. Komponen: `S_e=k_a·k_b·k_c·k_d·k_e·k_f·S'_e`. R_m kekuatan tarik "
                  'ultimit [MPa]; k_a permukaan, k_b ukuran, k_c beban, k_d suhu, k_e '
                  'reliabilitas, k_f lain-lain [-].',
  'impl': 'endurance_limit',
  'reason': None},
 {'code': 'AUTO-4.3',
  'name': 'Koreksi tegangan rata-rata Goodman/Gerber',
  'source': 'MSTECH; NRTechStudio fatigue',
  'range': 'Mean tarik, bukan detail las',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Goodman: `σ_a/S_e + σ_m/R_m = 1/n`; amplitudo ekuivalen fully-reversed '
                  '`σ_ar=σ_a/(1−σ_m/R_m)`. Gerber: `n·σ_a/S_e+(n·σ_m/R_m)²=1`. σ_m tegangan '
                  'rata-rata (tarik positif) [MPa], n faktor terhadap garis kriteria [-].',
  'impl': 'mean_stress_correction',
  'reason': None},
 {'code': 'AUTO-4.4',
  'name': 'Faktor takik fatik Kf=1+q(Kt−1)',
  'source': 'MSTECH',
  'range': 'Takik elastis, q dari data',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': '`K_f=1+q(K_t−1)`; tegangan nominal amplitudo (dan mean, untuk duktil tanpa '
                  'yielding lokal menurut ringkasan Shigley di MSTECH) dikalikan K_f, atau S_e '
                  'dibagi K_f. K_t faktor konsentrasi tegangan elastis [-], q sensitivitas takik '
                  '0–1 [-].',
  'impl': None,
  'reason': 'Status tidak yakin: q sensitivitas takik per geometri/material, tabel lengkap tidak '
            'tersedia terbuka di riset ini.'},
 {'code': 'AUTO-4.5',
  'name': 'Rainflow counting',
  'source': 'ASTM E1049-85(2017) via ringkasan terbuka CAEFlow/Siemens',
  'range': 'Riwayat beban irregular terukur/simulasi',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Reduksi riwayat ke titik balik (peak-valley), lalu aturan tiga titik: untuk '
                  'tiga titik berurutan dengan range terbaru X=|S_k−S_{k−1}| dan sebelumnya '
                  'Y=|S_{k−1}−S_{k−2}|: bila X<Y lanjut; bila X≥Y dan Y tidak memuat titik awal, Y '
                  'siklus tertutup penuh (hitung 1, hapus dua titiknya); bila Y memuat titik awal, '
                  'hitung ½ siklus dan hapus titik awal. Residu akhir = setengah siklus. Tiap '
                  'siklus dilaporkan range ΔS, amplitudo S_a=ΔS/2, mean S_m=(S_1+S_2)/2.',
  'impl': None,
  'reason': 'Algoritma ekstraksi siklus (bukan rumus eksplisit sederhana) dan teks ASTM E1049 '
            'berbayar/terkunci; tidak diimplementasikan dari ringkasan.'},
 {'code': 'AUTO-4.6',
  'name': 'Miner + Haibach + D_allow',
  'source': 'MaschinenbauRechner (praktik FKM diringkas terbuka)',
  'range': 'Spektrum & S-N R/mean sama',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`D=Σ_i n_i/N_i`; utilisasi `a=D/D_allow`; pengulangan spektrum yang tahan '
                  '`H=D_allow/D`; total siklus `N_total=H·Σn_i`. Varian di bawah knee: original '
                  'Miner N=∞ (nol kerusakan); elementary perpanjangan slope k sama; Haibach slope '
                  '2k−1. n_i siklus terapan level i, N_i umur S-N level i (R/mean sama), D [-].',
  'impl': 'miner_damage',
  'reason': None},
 {'code': 'AUTO-4.7',
  'name': 'Skala uji dipercepat dari kemiringan S-N',
  'source': 'Turunan Basquin/Miner sumber di atas',
  'range': 'Mekanisme gagal sama, tanpa yielding makro',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'Karena N∝σ_a^−k, kerusakan per siklus ∝σ_a^k. Menaikkan amplitudo faktor λ '
                  'memotong umur faktor λ^k; spektrum diganti amplitudo ekuivalen konstan: '
                  '`σ_eq=(Σ n_i σ_{a,i}^k / Σ n_i)^(1/k)` (mean/R sama, di atas knee atau varian '
                  'dinyatakan). λ, σ_eq [MPa].',
  'impl': None,
  'reason': 'Status tidak yakin sebagai metode baku: turunan aljabar Basquin/Miner; faktor '
            'percepatan OEM/proving ground tidak tersedia terbuka.'},
 {'code': 'AUTO-4.8',
  'name': 'Konsep beban uji durability (RLD, proving ground, rig)',
  'source': 'Springer DBLTF terbuka; LS-DYNA VPG',
  'range': 'Kerangka proses, bukan angka target',
  'status_raw': 'tidak tersedia terbuka',
  'confident': False,
  'formula_text': 'Alur: (i) definisi penggunaan pelanggan & target umur; (ii) ukur road load data '
                  '(wheel force transducer, strain, akselerasi) di proving ground/jalan publik '
                  'atau simulasi virtual proving ground; (iii) reduksi ke spektrum (rainflow untuk '
                  'event, PSD/FDS untuk stokastik); (iv) target kerusakan D per komponen; (v) '
                  'turunkan profil uji rig (multi-axial spindle-coupled / component rig) atau '
                  'jadwal proving ground yang damage-equivalent; (vi) uji + inspeksi retak, '
                  'korelasi model. Springer DBLTF merumuskan enam langkah: '
                  'acquisition→preprocessing→representation→damage evaluation→target '
                  'derivation→output translation.',
  'impl': None,
  'reason': 'Status tidak tersedia terbuka: spektrum, target umur, dan kriteria retak durability '
            'OEM proprietary; kerangka proses saja.'})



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

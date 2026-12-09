from __future__ import annotations
from typing import Any
r"""
Modèle mathématique et physique complet de la thèse de Suzanne Salles (2025)
"Vulnerability of aviation to climate change" -- méthode "Magic Line".

Organisation (numéros de section / équation = ceux de la thèse) :

    PARTIE A - Climat (chap. 3 & 4)
        A1. Densité et altitude-densité ............................ (3.1), (3.2)
        A2. Vent projeté sur la piste ................................ (3.3), (3.10), (5.49)
        A3. Agrégation journalière ERA5 ............................... (3.5)-(3.7)
        A4. Sélection du point de grille (masque terre/mer) ........... Fig. 3.3
        A5. Correction de biais CDF-t ................................. (3.8), (3.9)
        A6. Moyenne d'ensemble "un modèle, une voix" .................. (3.4)
        A7. Seuil thermique opérationnel .............................. (4.1), (4.2)

    PARTIE B - Performance au décollage (chap. 5)
        B1. Paramètres Boeing 737-800 / CFM56-7B24 .................... 5.5.1
        B2. Atmosphère ISA ............................................ (5.25)-(5.27)
        B3. Poussée : flat-rating, derate, correction altitude ....... (5.21), (5.28)-(5.34)
        B4. Physique du roulage (Newton, polaire, distance exacte) ... (5.5)-(5.13)
        B5. Contrainte de 2e segment (pente de montée OEI) ........... (5.14), (5.35)-(5.43)
        B6. Paramètre Magic Line et longueur de piste ................ (5.15)-(5.19), (5.44), (5.45)
        B7. Effet du vent ............................................ (5.46)-(5.52)
        B8. Sensibilités analytiques à la température ................ (5.20), (5.22)
        B9. Longueur certifiée (BFL) .................................. (5.4)
        B10. Modèle complet (Fig. 5.3) ................................

    PARTIE C - Vulnérabilité des aéroports (chap. 7)
        C1. Jour inopérable, défaillance opérationnelle .............. 7.1.2
        C2. Agrégation multi-pistes .................................. 7.1.1
        C3. Décollage "flex" (poussée réduite) ....................... 7.2.4

Conventions d'unités (SI) : m, kg, N, s, K (les écarts ISA en °C = K).
Dans F_TOL, W est la MASSE en kg (=> F_TOL en s², cf. Fig. 5.2 : valeurs 60-140 s²) ;
dans la pente de montée, W est le POIDS en N (m·g).

/!\ Points où la thèse est ambiguë ou contient une coquille, et choix faits ici :
  - (5.26) : T0 doit être en Kelvin (288.15 K), l'exposant vaut g0/(R·L) = 5.256
    (et non g0/(R·L) - 1, qui est l'exposant de la densité, 4.256).
  - (3.3) et (5.49) donnent deux formules différentes pour le vent de face. Avec la
    convention météo (u vers l'est, v vers le nord) et ψ cap piste depuis le nord
    (sens horaire), la direction de l'avion est (sin ψ, cos ψ) et le vent de face
    est  -(u·sin ψ + v·cos ψ). C'est cette formule qui est codée.
  - (3.9) est mal retranscrite dans le PDF ; on code la CDF-t standard de
    Michelangeli et al. (2009).
  - Le critère "flex" (7.2.4) n'est pas formalisé : on cherche la plus grande
    réduction de poussée (≤ 25 %) telle que TOFL ≤ longueur de piste et S2 respecté.
"""

from dataclasses import dataclass, replace, field

import math
import warnings
import json
import numpy as np


###############################################################################
################## PARTIE B1 - Paramètres (Boeing 737-800) (5.5.1) ###########
###############################################################################

""" Constantes atmosphériques """

T0 = 288.15 # sea-level standard temperature - K
L = 0.0065 # temperature lapse rate - K/m
P0 = 101325 # sea-level standard pressure - Pa
G0 = 9.80665 # standard gravitational acceleration - m/s^2
R = 287.05 # specific gas constant for air - J/(kg·K)
RHO_0 = 1.225 # sea-level standard density - kg/m^3
C_RHO = 0.985 # empirical humidity correction factor - (5.27)
H_TROPOPAUSE = 11000 # validity limit of the tropospheric model - m
KELVIN = 273.15

GAMMA_RHO = 27.6 / 1000 # effective density-altitude lapse rate - °C/m (3.2)

""" Contraintes réglementaires (CS-25 / FAR 25) """

K_VS1G_MIN = 1.13 # minimum speed margin above stall (V2 = 1.13 Vs1g)
TOL_AEO_FACTOR = 1.15 # safety factor on all-engines take-off length (5.4)
GAMMA_S2_MIN = {2: 0.024, 3: 0.027, 4: 0.030} # min 2nd segment gradient by engine count (5.3.4)

""" Corrélation Magic Line (5.19) et calibrations """

MAGIC_LINE_UNIFIED = (29.41, -10.50) # (alpha, beta) 29 aircraft, R²=0.77, σ=185 m
MAGIC_LINE_TWIN = (32.44, -347.40) # twin-engine fit
MAGIC_LINE_QUAD = (1.87, 2911.80) # four-engine fit
MAGIC_LINE_B738 = (30.34, -323.0) # B737-800 specific (RMSE 377 m), used for validation

""" Algorithme S2 (5.5.4) """

S2_TOLERANCE = 1e-4
S2_MAX_ITER = 50
S2_ALPHA_STEP = 0.5

""" Paramètres opérationnels """

THRUST_FLOOR = 0.35 # minimum thrust fraction (5.34)
FLEX_MAX_REDUCTION = 0.25 # flex thrust >= 75 % of rated (7.2.4.1)


@dataclass(frozen=False)
class Aircraft:
    """Paramètres avion (5.5.1). Valeurs par défaut : Boeing 737-800, CFM56-7B24, volets 5°."""

    name: str = "B737-800"

    # Geometry and aerodynamics
    S: float = 124.6 # reference surface - m^2
    C_L_max: float = 2.10 # max lift coefficient in take-off configuration
    C_D0: float = 0.0780 # zero-lift drag coefficient
    K: float = 0.0366 # induced drag factor

    # Propulsion
    n_engines: int = 2
    F_to_base: float = 117000 # take-off thrust per engine - N
    F_climb_base: float = 112000 # climb thrust per engine - N
    T_flat: float = 15.0 # flat-rating limit, as ISA deviation - °C
    k_derate_to: float = 900 # take-off thrust derate rate - N/°C/engine
    k_derate_climb: float = 850 # climb thrust derate rate - N/°C/engine

    # Weights and runway
    OEW: float = 41400 # operating empty weight - kg
    MTOW: float = 79000 # maximum take-off weight - kg
    mu_r: float = 0.02 # rolling friction coefficient (dry runway)
    
    # Magic Line coefficients (TOFL = alpha * F_TOL + beta)
    alpha: float = MAGIC_LINE_B738[0]
    beta: float = MAGIC_LINE_B738[1]

    @property
    def gamma_s2_min(self):
        return GAMMA_S2_MIN[self.n_engines]

    @classmethod
    def from_json(cls, name: str, **overrides: Any) -> Aircraft:
        with open("Avions/aircraft_performance.json") as j:
            data = json.load(j)["aircraft"][name]
        aero = data["geometric_aerodynamic"]
        prop = data["propulsion"]
        ops = data["operational"]
        n_engines=prop["number_of_engines"]["value"]
        if n_engines == 4:
            alpha = MAGIC_LINE_QUAD[0]
            beta = MAGIC_LINE_QUAD[1]
        elif n_engines == 2:
            alpha = MAGIC_LINE_TWIN[0]
            beta = MAGIC_LINE_TWIN[1]
        else:
            alpha = MAGIC_LINE_UNIFIED[0]
            beta = MAGIC_LINE_UNIFIED[1]
        return cls(
            name=name,
            S=aero["wing_reference_area"]["value"],
            C_L_max=aero["CL_max"]["value"],
            C_D0=aero["CD0"]["takeoff"],
            K=aero["K"]["takeoff"],
            n_engines=prop["number_of_engines"]["value"],
            F_to_base=prop["F_TO_base"]["value"],
            F_climb_base=prop["F_climb_base"]["value"],
            T_flat=prop["T_flat"]["takeoff"]["isa_deviation"],
            k_derate_to=prop["k_derate_TO"]["value"],
            k_derate_climb=prop["k_derate_climb"]["value"],
            OEW=ops["operating_empty_weight"]["value"],
            MTOW=ops["max_takeoff_weight"]["value"],
            mu_r=ops["rolling_friction_coefficient"]["value"],
            alpha=alpha,
            beta=beta
        )


@dataclass(frozen=False)
class Piste:
    nom: str
    longueur_m: int
    cap_deg: int
    tora_m: int
    toda_m: int
    remarque_distances: str = ""


@dataclass(frozen=False)
class Aeroport:
    code: str  # clé du dictionnaire, ex. "ATL"
    rang: int
    ville: str
    pays: str
    passagers_2025: int
    lat: float
    lon: float
    altitude_m: int
    pistes: list[Piste] = field(default_factory=list)

    @classmethod
    def from_json(cls, code: str) -> Aeroport:
        with open("Aeroport/airports_data.json") as j:
            data = json.load(j)[code]
        return cls(
            code=code,
            rang=data["rang"],
            ville=data["ville"],
            pays=data["pays"],
            passagers_2025=data["passagers_2025"],
            lat=data["lat"],
            lon=data["lon"],
            altitude_m=data["altitude_m"],
            pistes=[Piste(**p) for p in data.get("pistes", [])],
        )
    
    def longest_runway(self) -> Piste:
        try:
            piste_max = max(self.pistes, key=lambda piste: piste.tora_m) 
        except TypeError:
            piste_max = max(self.pistes, key=lambda piste: piste.longueur_m) 
        return piste_max




B738 = Aircraft()

###############################################################################
################## PARTIE B2 - Atmosphère ISA (5.5.2) #########################
###############################################################################

def _check_altitude(h):
    if np.any(np.asarray(h) > H_TROPOPAUSE):
        raise ValueError("ISA tropospheric model only valid below 11 000 m")


def temperature_isa(h):
    """Température ISA en K à l'altitude h (m) - (5.25) / (4.2)."""
    _check_altitude(h)
    return T0 - L * h

def temperature_actual(h, delta_T_isa):
    """Température réelle en K : T = T_ISA(h) + ΔT_ISA."""
    return temperature_isa(h) + delta_T_isa

def delta_isa(h, T_celsius):
    """Écart ISA (°C) d'une température mesurée T (°C) à l'altitude h."""
    return T_celsius + KELVIN - temperature_isa(h)

def pressure(h):
    """Pression en Pa, équilibre hydrostatique à gradient constant - (5.26).

    p/p0 = (1 - L·h/T0)^(g0/(R·L)) = (1 - h/44330.8)^5.256
    """
    _check_altitude(h)
    return P0 * (1 - L * h / T0) ** (G0 / (R * L))

def density(h, T_kelvin, humidity_correction=True):
    """Masse volumique de l'air en kg/m³ - (5.27).

    ρ = ρ0 · (p/p0) · (T_ISA(0)/T) · c_ρ
    """
    c = C_RHO if humidity_correction else 1.0
    return RHO_0 * (pressure(h) / P0) * (T0 / T_kelvin) * c

###############################################################################
################## PARTIE B3 - Poussée (5.4.3, 5.5.3) #########################
###############################################################################

def altitude_correction_factor(h, method="none", T_kelvin=None):
    """Facteur de correction de poussée avec l'altitude f_alt (5.5.3, step 2).

    method :
        "none"    -> 1.0 (configuration validée, 6.2.2)
        "density" -> ρ(h)/ρ0
        "linear25"-> 1 - 0.025·h/1000  (pénalité réduite)
        "linear6" -> 1 - 0.06·h/1000   (règle traditionnelle)
    """
    if method == "none":
        return 1.0
    if method == "density":
        T = temperature_isa(h) if T_kelvin is None else T_kelvin
        return density(h, T) / RHO_0
    if method == "linear25":
        return 1 - 0.025 * (h / 1000)
    if method == "linear6":
        return 1 - 0.06 * (h / 1000)
    raise ValueError(f"unknown altitude correction method: {method}")


def thrust_regime(ac: Aircraft, delta_T_isa):
    """Régime moteur : 'flat-rating' si ΔT_ISA ≤ T_flat, sinon 'derate'."""
    return "flat-rating" if delta_T_isa <= ac.T_flat else "derate"


def engine_thrust(ac: Aircraft, delta_T_isa, h=0.0, rating="takeoff", alt_correction="none"):
    """Poussée par moteur en N (5.28)-(5.34).

    1. flat-rating : F = F_base                                (5.28), (5.29)
       derate      : F = F_base - k_derate·(ΔT_ISA - T_flat)   (5.30), (5.31) / (5.21)
    2. F_corr = F · f_alt                                      (5.32), (5.33)
    3. F_final = max(F_corr, 0.35·F_base)                      (5.34)
    """
    if rating == "takeoff":
        F_base, k = ac.F_to_base, ac.k_derate_to
    elif rating == "climb":
        F_base, k = ac.F_climb_base, ac.k_derate_climb
    else:
        raise ValueError("rating must be 'takeoff' or 'climb'")

    F = F_base
    if delta_T_isa > ac.T_flat:
        F = F_base - k * (delta_T_isa - ac.T_flat)
    F *= altitude_correction_factor(h, alt_correction, temperature_actual(h, delta_T_isa))
    return max(F, THRUST_FLOOR * F_base)


###############################################################################
################## PARTIE B4 - Physique du roulage (5.3.3) ####################
###############################################################################

def drag_coefficient(ac: Aircraft, C_L):
    """Polaire parabolique C_D = C_D0 + K·C_L² - (5.7) / (5.39)."""
    return ac.C_D0 + ac.K * C_L ** 2


def take_off_lift_coefficient(ac: Aircraft, K_vs1g=K_VS1G_MIN):
    """C_L,TO = C_L,max / K_VS1g² - (5.12) / (5.35)."""
    return ac.C_L_max / K_vs1g ** 2


# def stall_speed(ac: Aircraft, mass, rho):
#     """V_S1g = sqrt(2W / (ρ S C_L,max)) - (5.11)."""
#     return math.sqrt(2 * mass * G0 / (rho * ac.S * ac.C_L_max))


def lift_off_speed(ac: Aircraft, mass, rho, C_L_TO):
    """Vitesse air de décollage (= V2 dans le modèle) - (5.12) / (5.37) : V² = 2W / (ρ S C_L,TO)."""
    return math.sqrt(2 * mass * G0 / (rho * ac.S * C_L_TO))


def acceleration(ac: Aircraft, V, mass, rho, thrust_total, C_L):
    """Accélération au roulage, 2e loi de Newton - (5.5), (5.6).

    m dV/dt = T - D(V) - μ_r (W - L(V))
    """
    q = 0.5 * rho * V ** 2
    lift = q * ac.S * C_L
    drag = q * ac.S * drag_coefficient(ac, C_L)
    return (thrust_total - drag - ac.mu_r * (mass * G0 - lift)) / mass


###############################################################################
################## PARTIE B5 - Contrainte de 2e segment (5.3.4, 5.5.4) ########
###############################################################################

def lift_to_drag(ac: Aircraft, C_L):
    """Finesse L/D = C_L / C_D - (5.40)."""
    return C_L / drag_coefficient(ac, C_L)

def C_L_optimal(ac: Aircraft):
    """C_L de finesse maximale, sqrt(C_D0/K) - (6.3). Plafond de l'optimisation S2 (6.6.1)."""
    return math.sqrt(ac.C_D0 / ac.K)

def climb_gradient_s2(ac: Aircraft, mass, F_climb, C_L):
    """Pente de montée moteur en panne - (5.14) / (5.41).

    γ_S2 = (N-1)·F / W - 1/(L/D)
    """
    return (ac.n_engines - 1) * F_climb / (mass * G0) - 1 / lift_to_drag(ac, C_L)

@dataclass
class S2Result:
    K_vs1g: float
    C_L_TO: float
    gamma_s2: float
    status: str # "not-binding" | "converged" | "max-iter" | "infeasible"
    iterations: int


def solve_second_segment(ac: Aircraft, mass, F_climb,
                         tol=S2_TOLERANCE, max_iter=S2_MAX_ITER, alpha_step=S2_ALPHA_STEP):
    """Algorithme itératif de la thèse (5.5.4) : augmente K_VS1g jusqu'à γ_S2 ≥ γ_min.

    K^(n+1) = K^(n) + α_step·|Δγ|   (5.43)

    Comme C_L,climb = C_L,TO (5.38), γ_S2 ne dépend pas de ρ et V2 : seule la poussée
    transmet l'effet de la température (origine du biais d'altitude, 6.6 / 6.8.2).
    Si C_L,TO passe sous sqrt(C_D0/K), augmenter K dégrade L/D : opération infaisable.
    """
    gamma_min = ac.gamma_s2_min
    C_L_opt = C_L_optimal(ac)
    K = K_VS1G_MIN
    previous = []

    for n in range(1, max_iter + 1):
        C_L = take_off_lift_coefficient(ac, K) # Step 1 (5.35)
        gamma = climb_gradient_s2(ac, mass, F_climb, C_L) # Steps 2-6 (5.36)-(5.41)
        d_gamma = gamma - gamma_min # Step 7 (5.42)
        previous.append(d_gamma)

        if abs(d_gamma) < tol:
            return S2Result(K, C_L, gamma, "converged" if n > 1 else "not-binding", n)
        if d_gamma > tol:
            return S2Result(K, C_L, gamma, "not-binding" if n == 1 else "converged", n)
        if C_L <= C_L_opt:
            # L/D ceiling reached (6.6.1): no aerodynamic fix left
            return S2Result(K, C_L, gamma, "infeasible", n)
        K = K + alpha_step * abs(d_gamma)

    monotonic = all(b >= a for a, b in zip(previous, previous[1:]))
    warnings.warn("S2 iteration did not converge"
                  + (" (monotonic, keeping last K)" if monotonic else " (oscillating)"))
    return S2Result(K, C_L, gamma, "max-iter", max_iter)


###############################################################################
################## PARTIE B6 - Paramètre Magic Line (5.4) #####################
####################################### OK ####################################
###############################################################################

def magic_line_parameter(ac: Aircraft, mass, rho, C_L_TO, F_to):
    """F_TOL = W² / (ρ S C_L,TO N F_TO)  - (5.16) / (5.44), W en kg -> F_TOL en s²."""
    return mass ** 2 / (rho * ac.S * C_L_TO * ac.n_engines * F_to)


def take_off_field_length(F_TOL, alpha=MAGIC_LINE_B738[0], beta=MAGIC_LINE_B738[1]):
    """TOFL = α F_TOL + β - (5.17) / (5.45)."""
    return alpha * F_TOL + beta

###############################################################################
################## PARTIE B10 - Modèle complet (Fig. 5.3) #####################
#################################### OK #######################################
###############################################################################

@dataclass
class TakeOffResult:
    TOFL: float # take-off field length incl. wind - m (inf if infeasible)
    TOFL_no_wind: float
    F_TOL: float # Magic Line parameter - s²
    rho: float
    delta_T_isa: float
    regime: str # "flat-rating" | "derate" | "S2-limited"
    K_vs1g: float
    C_L_TO: float
    V_LOF: float # lift-off airspeed - m/s
    gamma_s2: float
    F_to: float # take-off thrust per engine - N
    F_climb: float
    s2_status: str
    feasible: bool


def take_off_performance(mass, T_celsius, h=0.0, ac: Aircraft = B738,
                         thrust_factor=1.0, s2_thrust="takeoff", alt_correction="none"):
    """Modèle Magic Line complet pour une condition (masse kg, T °C, altitude m, vent m/s).

    s2_thrust : poussée utilisée pour le 2e segment. "takeoff" = configuration
                validée (6.2.2), "climb" = formulation du chap. 5.
    thrust_factor : < 1 pour un décollage flex (poussée réduite).
    """
    # 1. Atmosphere
    T_K = T_celsius + KELVIN
    dT = delta_isa(h, T_celsius)
    rho = density(h, T_K)

    # 2. Thrust regime + altitude correction + floor
    F_to = thrust_factor * engine_thrust(ac, dT, h, "takeoff", alt_correction)
    F_climb = thrust_factor * engine_thrust(ac, dT, h, s2_thrust, alt_correction)

    # 3. Second segment iteration
    s2 = solve_second_segment(ac, mass, F_climb)
    feasible = s2.status in ("not-binding", "converged")

    # 4. Magic Line
    F_TOL = magic_line_parameter(ac, mass, rho, s2.C_L_TO, F_to)
    tofl0 = take_off_field_length(F_TOL, ac.alpha, ac.beta)

    tofl = tofl0
    V_LOF = lift_off_speed(ac, mass, rho, s2.C_L_TO)

    regime = "S2-limited" if s2.status == "converged" else thrust_regime(ac, dT)
    return TakeOffResult(
        TOFL=tofl if feasible else math.inf, TOFL_no_wind=tofl0, F_TOL=F_TOL, rho=rho,
        delta_T_isa=dT, regime=regime, K_vs1g=s2.K_vs1g, C_L_TO=s2.C_L_TO, V_LOF=V_LOF,
        gamma_s2=s2.gamma_s2, F_to=F_to, F_climb=F_climb, s2_status=s2.status,
        feasible=feasible)


###############################################################################
################## PARTIE A6 / A7 - Ensemble et seuil (3.3.4, 4.1.1) ##########
###############################################################################

def thermal_threshold(h):
    """Seuil thermique opérationnel T_lim = T_ISA(h) + 35 °C, en °C - (4.1)."""
    return temperature_isa(h) - KELVIN + 35.0


def exceedance_days(T_max_celsius, h):
    """Nombre de jours où T_max dépasse T_lim."""
    return int(np.sum(np.asarray(T_max_celsius) > thermal_threshold(h)))


###############################################################################
################## PARTIE C - Vulnérabilité des aéroports (chap. 7) ###########
######################################## Ok ###################################
###############################################################################

def is_inoperable(result: TakeOffResult, runway_length):
    """Jour inopérable : TOFL > piste disponible ou γ_S2 < minimum (7.1.2)."""
    return (not result.feasible) or result.TOFL > runway_length


def inoperable_days_piste(T_max_celsius, h, piste: Piste,
                    reduction_mass_vs_max, ac: Aircraft = B738, **kwargs):
    """Compte les jours inopérables d'une piste sur une série journalière."""
    count = 0
    max_take_off = ac.MTOW
    if piste.tora_m:
        runway_length=piste.tora_m
    else:
        runway_length=piste.longueur_m
    with warnings.catch_warnings():
        warnings.simplefilter("ignore") # non-convergence = infeasible day, already counted
        for T in T_max_celsius:
            r = take_off_performance(max_take_off-reduction_mass_vs_max, T, h, ac, **kwargs)
            count += is_inoperable(r, runway_length)
    return count

def inoperable_days(T_max_celsius,ae:Aeroport,ac:Aircraft,reduction_mass_vs_max,**kwargs):
    pistes = ae.pistes
    s = 0
    h = ae.altitude_m
    piste_max = ae.longest_runway()
    s = inoperable_days_piste(T_max_celsius,h,piste_max,reduction_mass_vs_max,ac,**kwargs)
    return s



def inoperable_days_annuels(
    df_journalier, ae: Aeroport, ac: Aircraft, reduction_mass_vs_max, **kwargs
):
    """Renvoie {année: nombre de jours inopérables} pour une série journalière."""
    donnees = df_journalier.dropna(subset=["annee", "tasmax_C"])

    return {
        int(annee): inoperable_days(
            groupe["tasmax_C"].to_numpy(),
            ae,
            ac,
            reduction_mass_vs_max,
            **kwargs,
        )
        for annee, groupe in donnees.groupby("annee", sort=True)
    }

###############################################################################
######################### PARTIE C - Flex Loss (chap. 7) ######################
###############################################################################

def flex_capability(mass, T_celsius, ae: Aeroport, ac: Aircraft = B738,
                    max_reduction=FLEX_MAX_REDUCTION, step=0.005, **kwargs):
    """Réduction de poussée flex maximale (%) admissible ce jour-là (7.2.4).

    Interprétation : plus grande réduction r ∈ [0, max_reduction] telle que la
    TOFL à poussée (1-r) tienne dans la piste et que le 2e segment soit respecté.
    Retourne 0 si le flex n'est pas possible (jour de "flex loss").
    """
    best = 0.0
    h = ae.altitude_m
    runway_length = ae.longest_runway().longueur_m
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for r in np.arange(step, max_reduction + 1e-9, step):
            res = take_off_performance(mass, T_celsius, h, ac, thrust_factor=1 - r, **kwargs)
            if is_inoperable(res, runway_length):
                break
            best = r
    return 100 * best

def flex_capability_mean(mass, df_journalier, ae: Aeroport, ac: Aircraft = B738,
                    max_reduction=FLEX_MAX_REDUCTION, step=0.005, **kwargs):
        T_celsius = df_journalier["tasmax_C"]
        flex_evolution = np.array([flex_capability(mass,T,ae,ac,max_reduction,step,**kwargs) for T in T_celsius] )
        flex_mean = np.mean(flex_evolution)
        return flex_mean


def flex_capability_mean_annuel(
    mass,df_journalier, ae: Aeroport, ac: Aircraft, max_reduction=FLEX_MAX_REDUCTION, step=0.005, **kwargs
):
    """Renvoie {année: mean flex} pour une série journalière."""
    donnees = df_journalier.dropna(subset=["annee", "tasmax_C"])

    return {
        int(annee): flex_capability_mean(
            mass,
            groupe,
            ae,
            ac,
            max_reduction=FLEX_MAX_REDUCTION,
            step=0.005,
            **kwargs,
        )
        for annee, groupe in donnees.groupby("annee", sort=True)
    }

def flex_metrics(capabilities_percent):
    """Métriques flex (7.2.4.2) sur une série journalière de capacités (%).

    availability (%) = part des jours où le flex est possible
    capability (%)   = réduction moyenne quand le flex est possible
    effective (%)    = availability × capability / 100
    """
    c = np.asarray(capabilities_percent, float)
    available = c > 0
    availability = 100 * available.mean()
    capability = c[available].mean() if available.any() else 0.0
    return {"availability": availability, "capability": capability,
            "effective": availability * capability / 100,
            "flex_loss_days": int((~available).sum())}

def flex_impact_scores(baseline, future, days_per_year=365):
    """Scores d'impact (7.2.4.2) entre deux périodes (dicts issus de flex_metrics).

    composite = 0.7·perte de disponibilité + 0.3·perte de capacité
    economic  = jours perdus + 0.5·dégradation de capacité
    """
    availability_loss = baseline["availability"] - future["availability"]
    capability_loss = baseline["capability"] - future["capability"]
    days_lost = availability_loss / 100 * days_per_year
    return {"composite": 0.7 * availability_loss + 0.3 * capability_loss,
            "economic": days_lost + 0.5 * capability_loss}


def reduction_biais(df, aeroport, avion,seuil_jour_inop=5,annee_ref=2026,reduction_max=0.2):
    """Trouve la plus petite réduction (à 1 % près) donnant moins de n jours d'inopérabilité en 2026."""
    temperatures_2026 = {}
    for modele in df.dropna().nunique():
        donnees_modele = df
        
        donnees_2026 = donnees_modele[donnees_modele["annee"] == annee_ref]
        if donnees_2026.empty or donnees_2026["tasmax_C"].notna().sum() == 0:
            raise ValueError(f"Aucune donnée pour {modele} en {annee_ref}.")
        temperatures_2026[modele] = donnees_2026

    if not temperatures_2026:
        raise ValueError(
            f"Aucune donnée climatique pour {aeroport.code}."
        )

    def tous_sous_le_seuil(reduction_kg):
        return all(
            inoperable_days_annuels(donnees, aeroport, avion, reduction_kg)
            [annee_ref] < seuil_jour_inop
            for donnees in temperatures_2026.values()
        )

    if tous_sous_le_seuil(0):
        return 0.0

    borne_haute = reduction_max * avion.MTOW
    if not tous_sous_le_seuil(borne_haute):
        raise ValueError(
            f"Impossible de passer sous {seuil_jour_inop} jours en "
            f"{annee_ref} avec une réduction de masse maximale de "
            f"{reduction_max:.0%} pour {avion.name} à {aeroport.code}."
        )

    borne_basse = 0.0
    precision_kg = 0.01 * avion.MTOW
    while borne_haute - borne_basse > precision_kg:
        milieu = (borne_basse + borne_haute) / 2
        if tous_sous_le_seuil(milieu):
            borne_haute = milieu
        else:
            borne_basse = milieu
    return borne_haute

"""
Calcul de la température maximale journalière de surface de piste (tsurf_max_C)
par la formule de Barber (1957), à partir du CSV extrait des projections CMIP6.

Entrée attendue (colonnes minimales) :
    aeroport, scenario, date, tasmax_C, rsds_Wm2
Colonnes optionnelles (utilisées automatiquement si présentes) :
    tas_C       : température moyenne journalière (°C)
    sfcWind_ms  : vitesse du vent à 10 m (m/s)
"""

import os
import numpy as np
import pandas as pd
from matplotlib import pyplot as plt

# ---------------------------------------------------------------------------
# Paramètres
# ---------------------------------------------------------------------------
FICHIER_ENTREE = 'CMIP/CSV/Pavement/climat_pavement_CDG_day_2026-2100_CNRM-CM6-1.csv'
FICHIER_SORTIE = 'CMIP/CSV/Pavement/Barber_CDG.csv'
DOSSIER_GRAPHES = 'CMIP/Graphes'

# Paramètres physiques du revêtement (enrobé bitumineux aéronautique)
FACTEUR_R = 0.67            # 0.67 pour enrobé bitumineux ; ~0.55 pour béton de ciment
SEUIL_CRITIQUE_C = 60.0     # Seuil d'orniérage / fluage en surface (°C)

# Valeurs de repli si tas_C ou sfcWind_ms sont absentes du CSV
VENT_DEFAUT_MS = 3.0        # Vitesse moyenne du vent en surface (m/s)
AMPLITUDE_DIURNE_C = 8.0    # Écart moyen (tasmax - tasmin) pour estimer tas_C (°C)

GENERER_GRAPHES = True


def calculer_tmax_barber(df, facteur_r=FACTEUR_R, vent_defaut=VENT_DEFAUT_MS,
                         amplitude_diurne=AMPLITUDE_DIURNE_C):
    """
    Calcule la température maximale de surface (°C) selon Barber (1957)
    convertie en unités SI (W/m², m/s, °C).
    """
    # 1. Température moyenne journalière de l'air (°C)
    if 'tas_C' in df.columns and df['tas_C'].notna().any():
        t_air_moy = df['tas_C']
    else:
        print(f"Info : 'tas_C' absente -> estimation via tasmax_C - {amplitude_diurne / 2:.1f} °C")
        t_air_moy = df['tasmax_C'] - (amplitude_diurne / 2.0)

    # 2. Vitesse du vent en surface (m/s)
    if 'sfcWind_ms' in df.columns and df['sfcWind_ms'].notna().any():
        vent = df['sfcWind_ms'].fillna(vent_defaut).clip(lower=0.0)
    else:
        print(f"Info : 'sfcWind_ms' absente -> utilisation de {vent_defaut:.1f} m/s par défaut")
        vent = vent_defaut

    # 3. Coefficient d'échange convectif hc [W/(m²·K)]
    hc = 7.38 + 6.44 * np.power(vent, 0.75)

    # 4. Échauffement radiatif et température maximale de surface (°C)
    delta_t_surf = facteur_r * ((2.736 * df['rsds_Wm2']) / hc + 0.278)
    return t_air_moy + delta_t_surf


def analyser_depassements(df, seuil=SEUIL_CRITIQUE_C):
    """Affiche les statistiques de température de surface et jours > seuil par décennie."""
    df = df.copy()
    df['annee'] = df['date'].str[:4].astype(int)
    df['depassement'] = df['tsurf_max_C'] > seuil

    annee_min, annee_max = df['annee'].min(), df['annee'].max()
    periodes = [
        (annee_min, annee_min + 9),
        (2050, 2059),
        (annee_max - 9, annee_max),
    ]

    print(f"\nAnalyse des températures de surface (seuil critique : {seuil:.1f} °C) :")
    for (aeroport, scenario), grp in df.groupby(['aeroport', 'scenario'], sort=False):
        print(f"\n  {aeroport} — {scenario}")
        for deb, fin in periodes:
            sub = grp[(grp['annee'] >= deb) & (grp['annee'] <= fin)]
            if sub.empty:
                continue
            tmax_abs = sub['tsurf_max_C'].max()
            p99 = sub['tsurf_max_C'].quantile(0.99)
            jours_an = sub.groupby('annee')['depassement'].sum().mean()
            print(f"    {deb}-{fin} | Max absolu : {tmax_abs:5.1f} °C | "
                  f"P99 : {p99:5.1f} °C | Jours > {seuil:.0f} °C : {jours_an:4.1f} j/an")


def tracer_tsurf(df, seuil=SEUIL_CRITIQUE_C):
    """Trace l'évolution de la température de surface et le seuil critique par aéroport."""
    os.makedirs(DOSSIER_GRAPHES, exist_ok=True)
    couleurs = plt.rcParams['axes.prop_cycle'].by_key()['color']

    for code, data in df.groupby('aeroport', sort=False):
        fig, ax = plt.subplots(figsize=(13, 4.5))
        for i, (scenario, sub) in enumerate(data.groupby('scenario', sort=False)):
            x = pd.to_datetime(sub['date'], format='%Y-%m-%d', errors='coerce')
            ok = x.notna().to_numpy()
            c = couleurs[i % len(couleurs)]

            ax.plot(x[ok], sub['tsurf_max_C'].to_numpy()[ok], color=c, lw=0.4, alpha=0.25)
            lisse = sub['tsurf_max_C'].rolling(365, center=True).mean().to_numpy()
            ax.plot(x[ok], lisse[ok], color=c, lw=2,
                    label=f'{scenario} (moyenne glissante 1 an)')

        ax.axhline(seuil, color='crimson', ls='--', lw=1.5,
                   label=f'Seuil critique revêtement ({seuil:.0f} °C)')
        ax.set_title(f"{code} — Température maximale de surface de piste (Formule de Barber)")
        ax.set_ylabel("Température de surface (°C)")
        ax.grid(alpha=0.3)
        ax.legend(loc='upper left', fontsize=9)
        fig.tight_layout()

        chemin_png = os.path.join(DOSSIER_GRAPHES, f"tsurf_barber_{code}.png")
        fig.savefig(chemin_png, dpi=150)
        plt.close(fig)
        print(f"  Graphique enregistré : {chemin_png}")


def main():
    if not os.path.exists(FICHIER_ENTREE):
        raise SystemExit(f"Fichier introuvable : {FICHIER_ENTREE}")

    df = pd.read_csv(FICHIER_ENTREE)
    colonnes_requises = {'aeroport', 'scenario', 'date', 'tasmax_C', 'rsds_Wm2'}
    manquantes = colonnes_requises - set(df.columns)
    if manquantes:
        raise SystemExit(f"Colonnes manquantes dans le CSV : {', '.join(manquantes)}")

    df['tsurf_max_C'] = calculer_tmax_barber(df)

    os.makedirs(os.path.dirname(FICHIER_SORTIE), exist_ok=True)
    df.to_csv(FICHIER_SORTIE, index=False, float_format='%.4f')
    print(f"CSV enrichi enregistré dans : {FICHIER_SORTIE}")

    analyser_depassements(df)

    if GENERER_GRAPHES:
        print("\nGénération des graphiques :")
        tracer_tsurf(df)


if __name__ == '__main__':
    main()
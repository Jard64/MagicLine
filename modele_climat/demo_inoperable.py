from modele_climatique_simple import take_off_performance,thermal_threshold,flex_capability,inoperable_days,flex_metrics,flex_impact_scores, inoperable_days_annuels
from modele_climatique_simple import Aircraft,Aeroport
from modele_climatique_simple import reduction_biais
from extract_csv import filtrer,charger_donnees
import pandas as pd
import json




from pathlib import Path
import matplotlib.pyplot as plt

from extract_csv import charger_donnees, filtrer
from modele_climatique_simple import Aeroport, Aircraft, inoperable_days_annuels

SCENARIO = "ssp585"
ANNEE_REFERENCE = 2026
SEUIL_JOURS_INOPERABLES = 5
REDUCTION_MASSE_MAX = 0.20
PRECISION_REDUCTION = 0.001
DOSSIER_FIGURES = Path("modele_climat/figures/jours_inoperables_annuels")





def tracer_evolution_annuelle(df, aeroport, avion):
    df_aeroport = filtrer(df, aeroports=aeroport.code, scenarios=SCENARIO)
    if df_aeroport.empty:
        raise ValueError(
            f"Aucune donnée climatique pour {aeroport.code} en {SCENARIO}."
        )

    def calculer_comptes(reduction_kg):
        comptes = {}
        for modele in df_aeroport["modele"].dropna().unique():
            donnees_modele = df_aeroport[df_aeroport["modele"] == modele]
            comptes[modele] = inoperable_days_annuels(
                donnees_modele, aeroport, avion, reduction_kg
            )
        return comptes

    comptes_a_mtow = calculer_comptes(0)
    if sum(sum(comptes.values()) for comptes in comptes_a_mtow.values()) == 0:
        print(
            f"Aucun jour inopérable à MTOW pour {avion.name} à {aeroport.code} ; "
            "graphique ignoré."
        )
        return

    reduction_kg = reduction_biais(df_aeroport, aeroport, avion)
    reduction_pct = 100 * reduction_kg / avion.MTOW

    comptes_par_modele = calculer_comptes(reduction_kg)

    if any(
        comptes[ANNEE_REFERENCE] >= SEUIL_JOURS_INOPERABLES
        for comptes in comptes_par_modele.values()
    ):
        raise RuntimeError(
            f"Le seuil de {SEUIL_JOURS_INOPERABLES} jours n'est pas respecté "
            f"pour {avion.name} à {aeroport.code} après le calcul de réduction."
        )

    fig, ax = plt.subplots(figsize=(11, 6))
    annees = sorted(
        {annee for comptes in comptes_par_modele.values() for annee in comptes}
    )
    nb_modeles = len(comptes_par_modele)
    largeur_barre = 0.8 / nb_modeles
    for index, (modele, comptes) in enumerate(comptes_par_modele.items()):
        decalage = (index - (nb_modeles - 1) / 2) * largeur_barre
        annees_modele = sorted(comptes)
        ax.bar(
            [annee + decalage for annee in annees_modele],
            [comptes[annee] for annee in annees_modele],
            width=largeur_barre,
            label=str(modele),
        )

    debut = min(annees)
    fin = max(annees)
    premier_tick = ((debut + 9) // 10) * 10
    ax.set_xticks(range(premier_tick, fin + 1, 10))
    ax.set_xlim(debut - 0.5, fin + 0.5)
    ax.set_xlabel("Année")
    ax.set_ylabel("Jours inopérables")
    ax.set_title(
        f"{avion.name} – {aeroport.code} – réduction de masse : {reduction_pct:.1f} %"
    )
    ax.grid(True, alpha=0.3)
    if len(comptes_par_modele) > 1:
        ax.legend(title="Modèle climatique")
    fig.tight_layout()

    DOSSIER_FIGURES.mkdir(parents=True, exist_ok=True)
    chemin = DOSSIER_FIGURES / f"{avion.name}_{aeroport.code}.png"
    fig.savefig(chemin, dpi=150)
    plt.close(fig)
    print(
        f"{avion.name} – {aeroport.code} : réduction {reduction_pct:.1f} % "
        f"({chemin})"
    )


def main():
    with open("Aeroport/airports_data.json") as j:
        list_aeroport = json.load(j)
    with open("Avions/aircraft_performance.json") as j:
        list_avion = json.load(j)["aircraft"]
    list_aeroport_code=[ai for ai in list_aeroport.keys()]
    list_aircraft_name=[ae for ae in list_avion.keys()]

    df_climat = charger_donnees()
    
    for code in list_aeroport_code:
        aeroport = Aeroport.from_json(code)
        cdg = filtrer(df_climat, aeroports=aeroport.code, scenarios='ssp585')
        if cdg.empty:
            print(f"Aucune donnée pour {code}, aéroport ignoré.")
            continue
        for nom_avion in list_aircraft_name:
            avion = Aircraft.from_json(nom_avion)
            objet_aeroport = Aeroport.from_json(code)
            df = charger_donnees()                                   
            cdg = filtrer(df, aeroports=aeroport.code, scenarios='ssp585')
            tracer_evolution_annuelle(df_climat, aeroport, avion)


if __name__ == "__main__":
    main()













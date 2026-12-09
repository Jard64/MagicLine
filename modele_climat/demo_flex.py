import json
from pathlib import Path

import matplotlib.pyplot as plt

from extract_csv import charger_donnees, filtrer
from modele_climatique_simple import (
    Aeroport,
    Aircraft,
    flex_capability_mean_annuel,
)

SCENARIO = "ssp585"
DOSSIER_FIGURES = Path("modele_climat/figures/flex_annuel")


def tracer_evolution_annuelle(df, aeroport, avion):
    df_aeroport = filtrer(df, aeroports=aeroport.code, scenarios=SCENARIO)
    donnees_valides = df_aeroport.dropna(subset=["annee", "tasmax_C"])
    if donnees_valides.empty:
        print(
            f"Aucune donnée météo pour {aeroport.code} en {SCENARIO} ; "
            f"graphique {avion.name} ignoré."
        )
        return

    flex_par_modele = {}
    for modele in donnees_valides["modele"].dropna().unique():
        donnees_modele = donnees_valides[donnees_valides["modele"] == modele]
        evolution = flex_capability_mean_annuel(
            avion.MTOW, donnees_modele, aeroport, avion
        )
        if evolution:
            flex_par_modele[modele] = evolution

    if not any(
        len(valeurs) > 1 and len(set(valeurs.values())) > 1
        for valeurs in flex_par_modele.values()
    ):
        print(
            f"Aucune évolution du flex pour {avion.name} à {aeroport.code} ; "
            "graphique ignoré."
        )
        return

    fig, ax = plt.subplots(figsize=(11, 6))
    annees = [
        annee
        for evolution in flex_par_modele.values()
        for annee in evolution
    ]
    debut, fin = min(annees), max(annees)
    nb_modeles = len(flex_par_modele)
    largeur_barre = 0.8 / nb_modeles
    for index, (modele, evolution) in enumerate(flex_par_modele.items()):
        decalage = (index - (nb_modeles - 1) / 2) * largeur_barre
        annees_modele = sorted(evolution)
        ax.bar(
            [annee + decalage for annee in annees_modele],
            [evolution[annee] for annee in annees_modele],
            width=largeur_barre,
            label=str(modele),
        )

    premier_tick = ((debut + 9) // 10) * 10
    if premier_tick <= fin:
        ax.set_xticks(range(premier_tick, fin + 1, 10))
    ax.set_xlim(debut - 0.5, fin + 0.5)
    ax.set_xlabel("Année")
    ax.set_ylabel("Capacité flex moyenne (%)")
    ax.set_title(f"{avion.name} – {aeroport.code}")
    ax.grid(axis="y", alpha=0.3)
    if len(flex_par_modele) > 1:
        ax.legend(title="Modèle climatique")
    fig.tight_layout()

    DOSSIER_FIGURES.mkdir(parents=True, exist_ok=True)
    chemin = DOSSIER_FIGURES / f"{avion.name}_{aeroport.code}.png"
    fig.savefig(chemin, dpi=150)
    plt.close(fig)
    print(f"{avion.name} – {aeroport.code} : graphique enregistré dans {chemin}")


def main():
    with open("Aeroport/airports_data.json") as fichier:
        codes_aeroports = json.load(fichier).keys()
    with open("Avions/aircraft_performance.json") as fichier:
        noms_avions = json.load(fichier)["aircraft"].keys()

    donnees_climat = charger_donnees()
    for code_aeroport in codes_aeroports:
        aeroport = Aeroport.from_json(code_aeroport)
        donnees_aeroport = filtrer(
            donnees_climat, aeroports=aeroport.code, scenarios=SCENARIO
        )
        if donnees_aeroport.dropna(subset=["annee", "tasmax_C"]).empty:
            print(
                f"Aucune donnée météo pour {aeroport.code} en {SCENARIO} ; "
                "aéroport ignoré."
            )
            continue

        for nom_avion in noms_avions:
            avion = Aircraft.from_json(nom_avion)
            tracer_evolution_annuelle(donnees_aeroport, aeroport, avion)


if __name__ == "__main__":
    main()

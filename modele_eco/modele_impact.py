"""
Modèle d'impact financier du réchauffement climatique, version 1.

Implémentation de la note de méthode : seul le mécanisme des jours
inopérables est traité. Le modèle calcule uniquement des écarts par rapport
à une situation sans réchauffement supplémentaire.

Données d'entrée
----------------
inoperable_days : DataFrame, index = aéroports de départ, colonnes = types d'avion,
                  valeurs = jours inopérables sur la période.
frequencies     : DataFrame, index = types d'avion, colonnes = routes,
                  valeurs = vols sur la période.
routes          : DataFrame indexé par route. Colonne obligatoire : 'depart'.
                  Selon la méthode, colonnes de paramètres (voir plus bas).
aircraft        : DataFrame indexé par type d'avion. Colonne 'sieges' (méthode A).
route_aircraft  : DataFrame optionnel indexé par (route, type_avion). Toute colonne
                  présente ici remplace la valeur définie au niveau de la route,
                  pour ce couple uniquement (utile si le CASK ou la recette par vol
                  dépend du type d'avion).

Paramètres de la méthode A (route ou couple route/type) :
    load_factor        taux de remplissage, en fraction (0.85) ou en % (85)
    distance_km        distance moyenne d'un vol
    yield_usc_rpk      recette par passager-km, en centimes de USD
    cask_usc_ask       coût par siège-km offert, en centimes de USD
    part_variable_cask part du CASK évitée si le vol est annulé, fraction ou %

Paramètres de la variante B (route ou couple route/type) :
    recette_par_vol        USD par vol effectué
    cout_variable_par_vol  USD par vol effectué
    cout_fixe_par_vol      USD par vol (optionnel, sans effet sur l'écart)

Utilisation rapide
------------------
    python modele_impact.py                      # calcule l'exemple de la note
    python modele_impact.py --modele modele.xlsx # écrit un classeur à remplir
    python modele_impact.py donnees.xlsx         # calcule à partir d'un classeur
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass

import pandas as pd

JOURS_PAR_AN = 365

COLONNES_A = ["load_factor", "distance_km", "yield_usc_rpk", "cask_usc_ask", "part_variable_cask"]
COLONNES_B = ["recette_par_vol", "cout_variable_par_vol"]


# ---------------------------------------------------------------------------
# Préparation des données
# ---------------------------------------------------------------------------

def _en_fraction(serie: pd.Series) -> pd.Series:
    """Accepte 0.85 ou 85 et renvoie 0.85. Une valeur > 1 est lue comme un %."""
    serie = serie.astype(float)
    return serie.where(serie <= 1, serie / 100)


def construire_table_longue(
    inoperable_days: pd.DataFrame,
    frequencies: pd.DataFrame,
    routes: pd.DataFrame,
    aircraft: pd.DataFrame | None = None,
    route_aircraft: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Une ligne par couple (route, type d'avion) avec une fréquence non nulle,
    complétée des jours inopérables du départ et de tous les paramètres."""

    freq = frequencies.rename_axis(index="type_avion", columns="route").stack()
    freq = freq[freq > 0].rename("frequence").reset_index()

    routes_inconnues = set(freq["route"]) - set(routes.index)
    if routes_inconnues:
        raise KeyError(f"Routes absentes de la table des routes : {sorted(routes_inconnues)}")

    table = freq.merge(routes, left_on="route", right_index=True, how="left")

    if aircraft is not None:
        types_inconnus = set(table["type_avion"]) - set(aircraft.index)
        if types_inconnus:
            raise KeyError(f"Types d'avion absents de la table avions : {sorted(types_inconnus)}")
        table = table.merge(aircraft, left_on="type_avion", right_index=True, how="left")

    # Surcharges par couple (route, type d'avion)
    if route_aircraft is not None and not route_aircraft.empty:
        ra = route_aircraft.copy()
        ra.index = ra.index.set_names(["route", "type_avion"])
        table = table.set_index(["route", "type_avion"])
        for col in ra.columns:
            valeurs = ra[col].dropna()
            if col not in table.columns:
                table[col] = pd.NA
            idx = valeurs.index.intersection(table.index)
            table.loc[idx, col] = valeurs.loc[idx]
        table = table.reset_index()

    # Jours inopérables de l'aéroport de départ pour ce type d'avion
    jours = inoperable_days.rename_axis(index="depart", columns="type_avion").stack()
    jours = jours.rename("jours_inoperables").reset_index()
    table = table.merge(jours, on=["depart", "type_avion"], how="left")

    manquants = table[table["jours_inoperables"].isna()]
    if not manquants.empty:
        couples = sorted(set(zip(manquants["depart"], manquants["type_avion"])))
        raise KeyError(f"Jours inopérables manquants pour (aéroport, type d'avion) : {couples}")

    colonnes_tete = ["route", "depart", "type_avion", "frequence", "jours_inoperables"]
    autres = [c for c in table.columns if c not in colonnes_tete]
    return table[colonnes_tete + autres]


def _verifier_colonnes(table: pd.DataFrame, colonnes: list[str], methode: str) -> None:
    absentes = [c for c in colonnes if c not in table.columns]
    if absentes:
        raise KeyError(f"Méthode {methode} : colonnes manquantes {absentes}")
    vides = table[table[colonnes].isna().any(axis=1)]
    if not vides.empty:
        couples = list(zip(vides["route"], vides["type_avion"]))
        raise ValueError(f"Méthode {methode} : paramètres non renseignés pour {couples}")


# ---------------------------------------------------------------------------
# Calcul
# ---------------------------------------------------------------------------

@dataclass
class Resultats:
    methode: str
    detail: pd.DataFrame          # une ligne par (route, type d'avion)
    par_route: pd.DataFrame       # agrégé par route
    total: pd.Series              # totaux du réseau

    def __str__(self) -> str:
        lignes = [f"Méthode {self.methode}", "", "Total réseau :"]
        for nom, val in self.total.items():
            lignes.append(f"  {nom:<28} {val:,.2f}")
        return "\n".join(lignes)


def calculer(
    inoperable_days: pd.DataFrame,
    frequencies: pd.DataFrame,
    routes: pd.DataFrame,
    aircraft: pd.DataFrame | None = None,
    route_aircraft: pd.DataFrame | None = None,
    methode: str = "A",
    jours_periode: int = JOURS_PAR_AN,
) -> Resultats:
    """Calcule les vols annulés et la perte, selon la méthode A ou la variante B.

    jours_periode : nombre de jours de la période couverte par les fréquences et
    les jours inopérables (365 pour une année, 30 pour un mois de 30 jours...).
    """
    methode = methode.upper()
    if methode not in ("A", "B"):
        raise ValueError("methode doit valoir 'A' ou 'B'")

    t = construire_table_longue(inoperable_days, frequencies, routes, aircraft, route_aircraft)

    if (t["jours_inoperables"] > jours_periode).any() or (t["jours_inoperables"] < 0).any():
        raise ValueError(f"Les jours inopérables doivent être compris entre 0 et {jours_periode}")

    # 4.1 Vols annulés
    t["part_vols_annules"] = t["jours_inoperables"] / jours_periode
    t["vols_annules"] = t["frequence"] * t["part_vols_annules"]

    if methode == "A":
        _verifier_colonnes(t, ["sieges"] + COLONNES_A, "A")
        lf = _en_fraction(t["load_factor"])
        pv = _en_fraction(t["part_variable_cask"])

        # 4.2 Effet d'un vol annulé
        t["passagers_par_vol"] = t["sieges"] * lf
        t["revenu_perdu_par_vol"] = t["passagers_par_vol"] * t["distance_km"] * t["yield_usc_rpk"] / 100
        t["cout_evite_par_vol"] = t["sieges"] * t["distance_km"] * t["cask_usc_ask"] / 100 * pv
        t["perte_par_vol_annule"] = t["revenu_perdu_par_vol"] - t["cout_evite_par_vol"]

        # 4.4 Agrégats sur la période
        t["revenu_perdu"] = t["vols_annules"] * t["revenu_perdu_par_vol"]
        t["cout_evite"] = t["vols_annules"] * t["cout_evite_par_vol"]
        t["perte"] = t["vols_annules"] * t["perte_par_vol_annule"]
        t["ask_perdus"] = t["vols_annules"] * t["sieges"] * t["distance_km"]
        t["rpk_perdus"] = t["vols_annules"] * t["passagers_par_vol"] * t["distance_km"]

        sommes = ["frequence", "vols_annules", "revenu_perdu", "cout_evite", "perte", "ask_perdus", "rpk_perdus"]
    else:
        _verifier_colonnes(t, COLONNES_B, "B")

        # 4.3 Variante B : un vol annulé fait perdre sa marge sur coût variable
        t["marge_par_vol"] = t["recette_par_vol"] - t["cout_variable_par_vol"]
        t["perte_par_vol_annule"] = t["marge_par_vol"]
        t["revenu_perdu"] = t["vols_annules"] * t["recette_par_vol"]
        t["cout_evite"] = t["vols_annules"] * t["cout_variable_par_vol"]
        t["perte"] = t["vols_annules"] * t["perte_par_vol_annule"]

        sommes = ["frequence", "vols_annules", "revenu_perdu", "cout_evite", "perte"]

    par_route = t.groupby(["route", "depart"], as_index=False)[sommes].sum()
    total = t[sommes].sum()

    if methode == "A":
        # Perte rapportée à la capacité perdue, en centimes de USD par ASK
        par_route["perte_par_ask_usc"] = _ratio_usc(par_route["perte"], par_route["ask_perdus"])
        t["perte_par_ask_usc"] = _ratio_usc(t["perte"], t["ask_perdus"])
        total["perte_par_ask_usc"] = (total["perte"] / total["ask_perdus"] * 100) if total["ask_perdus"] else float("nan")

    return Resultats(methode=methode, detail=t, par_route=par_route, total=total)


def _ratio_usc(perte: pd.Series, ask: pd.Series) -> pd.Series:
    return (perte / ask.where(ask != 0)) * 100


# ---------------------------------------------------------------------------
# Entrées / sorties Excel
# ---------------------------------------------------------------------------

FEUILLES = {
    "jours_inoperables": "Aéroports en lignes, types d'avion en colonnes",
    "frequences": "Types d'avion en lignes, routes en colonnes",
    "routes": "Une ligne par route",
    "avions": "Une ligne par type d'avion",
    "route_avion": "Optionnel : surcharges par couple (route, type d'avion)",
}


def lire_excel(chemin: str) -> dict:
    """Lit un classeur au format de ecrire_modele_excel et renvoie les arguments de calculer()."""
    xls = pd.ExcelFile(chemin)
    entrees = {
        "inoperable_days": pd.read_excel(xls, "jours_inoperables", index_col=0),
        "frequencies": pd.read_excel(xls, "frequences", index_col=0),
        "routes": pd.read_excel(xls, "routes", index_col=0),
    }
    if "avions" in xls.sheet_names:
        entrees["aircraft"] = pd.read_excel(xls, "avions", index_col=0)
    if "route_avion" in xls.sheet_names:
        ra = pd.read_excel(xls, "route_avion", index_col=[0, 1])
        if not ra.empty:
            entrees["route_aircraft"] = ra
    return entrees


def ecrire_modele_excel(chemin: str) -> None:
    """Écrit un classeur d'entrée pré-rempli avec les valeurs fictives de la note."""
    ex = exemple_note()
    with pd.ExcelWriter(chemin) as w:
        ex["inoperable_days"].to_excel(w, sheet_name="jours_inoperables")
        ex["frequencies"].to_excel(w, sheet_name="frequences")
        ex["routes"].to_excel(w, sheet_name="routes")
        ex["aircraft"].to_excel(w, sheet_name="avions")
        ex["route_aircraft"].to_excel(w, sheet_name="route_avion")


def ecrire_resultats_excel(res: Resultats, chemin: str) -> None:
    with pd.ExcelWriter(chemin) as w:
        res.total.rename("total").to_frame().to_excel(w, sheet_name="total")
        res.par_route.to_excel(w, sheet_name="par_route", index=False)
        res.detail.to_excel(w, sheet_name="detail", index=False)


# ---------------------------------------------------------------------------
# Jeu d'exemple (valeurs fictives de la note, complétées pour pouvoir calculer)
# ---------------------------------------------------------------------------

def exemple_note() -> dict:
    types = ["Type d'avion 1", "Type d'avion 2", "Type d'avion 3"]

    inoperable_days = pd.DataFrame(
        [[12, 4, 0], [25, 9, 3], [0, 0, 0]],
        index=["Aéroport A", "Aéroport B", "Aéroport C"],
        columns=types,
    )
    frequencies = pd.DataFrame(
        [[520, 0, 260], [0, 730, 104], [0, 365, 0]],
        index=types,
        columns=["Route 1", "Route 2", "Route 3"],
    )
    # Le rattachement des routes aux aéroports et les paramètres économiques
    # ne figurent pas dans la note : valeurs inventées pour l'exemple.
    routes = pd.DataFrame(
        {
            "depart": ["Aéroport A", "Aéroport B", "Aéroport C"],
            "distance_km": [1200, 5500, 800],
            "load_factor": [0.85, 0.82, 0.78],
            "yield_usc_rpk": [9.0, 7.5, 11.0],
            "cask_usc_ask": [8.0, 6.5, 10.0],
            "part_variable_cask": [0.60, 0.60, 0.60],
        },
        index=pd.Index(["Route 1", "Route 2", "Route 3"], name="route"),
    )
    aircraft = pd.DataFrame(
        {"sieges": [180, 300, 400]},
        index=pd.Index(types, name="type_avion"),
    )
    # Exemple de surcharge : un CASK différent pour le type 2 sur la route 3
    route_aircraft = pd.DataFrame(
        {"cask_usc_ask": [9.0]},
        index=pd.MultiIndex.from_tuples([("Route 3", "Type d'avion 2")], names=["route", "type_avion"]),
    )
    return dict(
        inoperable_days=inoperable_days,
        frequencies=frequencies,
        routes=routes,
        aircraft=aircraft,
        route_aircraft=route_aircraft,
    )


# ---------------------------------------------------------------------------
# Ligne de commande
# ---------------------------------------------------------------------------

def main() -> None:
    p = argparse.ArgumentParser(description="Modèle d'impact financier, jours inopérables (v1)")
    p.add_argument("classeur", nargs="?", help="Classeur Excel d'entrée (sinon : exemple de la note)")
    p.add_argument("--methode", choices=["A", "B"], default="A")
    p.add_argument("--jours", type=int, default=JOURS_PAR_AN, help="Jours de la période (365 par défaut)")
    p.add_argument("--sortie", help="Écrit les résultats dans ce fichier Excel")
    p.add_argument("--modele", help="Écrit un classeur d'entrée à remplir et s'arrête")
    args = p.parse_args()

    if args.modele:
        ecrire_modele_excel(args.modele)
        print(f"Classeur d'entrée écrit : {args.modele}")
        return

    entrees = lire_excel(args.classeur) if args.classeur else exemple_note()
    res = calculer(**entrees, methode=args.methode, jours_periode=args.jours)

    pd.set_option("display.width", 200)
    pd.set_option("display.float_format", "{:,.2f}".format)
    print(res)
    print("\nPar route :")
    print(res.par_route.to_string(index=False))

    if args.sortie:
        ecrire_resultats_excel(res, args.sortie)
        print(f"\nRésultats écrits : {args.sortie}")


if __name__ == "__main__":
    main()

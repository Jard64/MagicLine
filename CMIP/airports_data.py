"""
Les 20 aéroports les plus fréquentés du monde en 2025 (passagers),
d'après le classement définitif d'ACI World publié en juillet 2026.

Les données sont lues dans airports_data.json, placé dans le même dossier
que ce fichier (ou dans un sous-dossier Aeroport/).

Coordonnées approximatives (au centième de degré), largement suffisantes
pour choisir un point de grille CMIP6 (mailles d'environ 100 à 250 km).

altitude_m : altitude de référence de l'aéroport, en mètres au-dessus du niveau
de la mer (arrondie au mètre). Elle sert à calculer la pression au sol à partir
de la pression au niveau de la mer (psl).

pistes : liste des pistes en service (nom, longueur_m, cap_deg), de la plus
longue à la plus courte :
    nom        : désignation des deux sens, ex. '08L/26R'
    longueur_m : longueur physique de la piste (m)
    cap_deg    : cap vrai (degrés depuis le nord géographique, sens horaire)
                 du sens de décollage cité en premier ; l'autre sens vaut
                 cap_deg + 180. C'est le ψ de la thèse pour le vent de face.
    tora_m     : TORA (m), distance de roulement utilisable au décollage
    toda_m     : TODA (m), distance utilisable au décollage (TORA + prolongement
                 dégagé)
    remarque_distances : présent seulement quand le cas sort de l'ordinaire

TORA et TODA viennent de la rubrique AD 2.13 des AIP (distances déclarées,
décollage pleine longueur). Pour chaque piste on garde la plus courte des
deux valeurs des QFU. Quand un QFU est interdit au décollage, seule la valeur
de l'autre QFU compte. Quand un QFU n'a pas de décollage pleine longueur
publié (Amsterdam), on prend sa meilleure intersection. Les valeurs FAA
(ATL, DFW, ORD, DEN, LAX) sont publiées en pieds et converties en mètres
arrondis vers le bas. Les 4 aéroports chinois (PVG, CAN, PEK, SZX) ont
tora_m et toda_m à None : l'AIP chinois n'est pas consultable publiquement.
Les fermetures temporaires (travaux, SUP AIP, NOTAM) ne sont pas prises en
compte.

Source des pistes : base OurAirports (domaine public, téléchargée le 23/11/2026),
caps recalculés à partir des coordonnées des seuils. Pistes fermées et bandes
en herbe exclues. Remarques à garder en tête (absentes du JSON) :
    PVG 15/33   : statut incertain (peut-être hors service), cap déduit du nom
    DEL 11L/29R : 4e piste (2023), longueur officielle du ministère indien
    SIN 02R/20L : usage militaire, non disponible au civil d'après l'AIP récent
    MAD 14R/32L : longueur Aena (certaines sources : 4100 m)

Attention : c'est la longueur physique, pas la distance déclarée TORA de
l'AIP (souvent identique, parfois plus courte d'un sens). Pour une étude
fine d'un aéroport, vérifier dans son AIP.

Usage dans le script CMIP6 :
    from airports_data import AIRPORTS
    lat, lon = AIRPORTS['CDG']['lat'], AIRPORTS['CDG']['lon']
    altitude = AIRPORTS['CDG']['altitude_m']

Usage avec le modèle (modele_climatique.py) :
    pistes = AIRPORTS['CDG']['pistes']
    longueurs = [p['longueur_m'] for p in pistes]      # pour aggregate_runways
    inoperable_days(..., runway_length=pistes[0]['longueur_m'],
                    runway_heading=pistes[0]['cap_deg'], ...)

    # TORA si elle est connue, sinon longueur physique
    tora = pistes[0]['tora_m'] or pistes[0]['longueur_m']
"""

import json
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_CANDIDATS = [
    _HERE / 'airports_data.json',
    _HERE / 'Aeroport' / 'airports_data.json',
]


def load_airports(path=None):
    """Charge le dictionnaire des aéroports depuis le fichier JSON.

    Sans argument, cherche airports_data.json à côté de ce module,
    puis dans le sous-dossier Aeroport/.
    """
    if path is None:
        path = next((p for p in _CANDIDATS if p.is_file()), None)
        if path is None:
            raise FileNotFoundError(
                'airports_data.json introuvable. Emplacements essayés : '
                + ', '.join(str(p) for p in _CANDIDATS)
            )
    with open(path, encoding='utf-8') as f:
        return json.load(f)


AIRPORTS = load_airports()

# Accès direct aux pistes par code OACI/IATA, comme l'ancien tableau PISTES
PISTES = {code: data['pistes'] for code, data in AIRPORTS.items()}
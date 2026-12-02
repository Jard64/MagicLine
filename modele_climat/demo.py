from modele_climatique_simple import take_off_performance,thermal_threshold,flex_capability,inoperable_days,flex_metrics,flex_impact_scores
from modele_climatique_simple import Aircraft,Aeroport
from modele_climatique_simple import MAGIC_LINE_QUAD,MAGIC_LINE_TWIN,MAGIC_LINE_UNIFIED
from extract_csv import filtrer,charger_donnees
import pandas as pd
import json

with open("Aeroport/airports_data.json") as j:
    list_aeroport = json.load(j)

with open("Avions/aircraft_performance.json") as j:
    list_avion = json.load(j)["aircraft"]

list_aeroport_code=[ai for ai in list_aeroport.keys()]
list_aircraft_name=[ae for ae in list_avion.keys()]

for code in list_aeroport_code:    
    for name in ["A380-800"]:
        objet_aeroport = Aeroport.from_json(code)
        objet_avion = Aircraft()
        df = charger_donnees()                                   
        cdg = filtrer(df, aeroports=objet_aeroport.code, scenarios='ssp585')
        temp_m = cdg["tasmax_C"]
        print(inoperable_days(temp_m,objet_aeroport,objet_avion,mass=75000))















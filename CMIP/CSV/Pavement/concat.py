import pandas as pd

FICHIER_PRINCIPAL = 'climat_pavement_CDG_day_2026-2100_CNRM-CM6-1.csv'
FICHIER_VENT = 'climat_aeroports_day_2026-2100_CNRM-CM6-1.csv'
FICHIER_SORTIE = 'climat_complet_CDG_day_2026-2100_CNRM-CM6-1.csv'

df_principal = pd.read_csv(FICHIER_PRINCIPAL)
df_vent = pd.read_csv(FICHIER_VENT)

# Fusion 1-pour-1 sur les clés communes (aeroport, scenario, date)
df_fusion = pd.merge(
    df_principal,
    df_vent,
    on=['aeroport', 'scenario', 'date'],
    how='outer',
    validate='one_to_one'
)

df_fusion.to_csv(FICHIER_SORTIE, index=False, float_format='%.4f')
print(f"Fichier créé : {FICHIER_SORTIE} ({len(df_fusion)} lignes, {len(df_fusion.columns)} colonnes)")
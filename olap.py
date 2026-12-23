"""Opérations OLAP sur l'entrepôt retail_dw (pandas).
Utilisé par le notebook 05 et, plus tard, par l'interface Streamlit."""
import psycopg2
import pandas as pd

# Hiérarchies du cube : du niveau le plus agrégé au plus détaillé
HIERARCHIES = {
    "Temps":   ["annee", "trimestre", "annee_mois", "date_complete"],
    "Pays":    ["continent", "id_pays"],
    "Client":  ["type_client", "id_client"],
    "Produit": ["description"],
}

# Mesures : nom affiché -> (colonne, fonction d'agrégation)
MESURES = {
    "Chiffre d'affaires":  ("montant", "sum"),
    "Quantité vendue":     ("quantite", "sum"),
    "Nombre de factures":  ("no_facture", "nunique"),
    "Nombre de lignes":    ("id_vente", "count"),
}


def charger_cube(db, dbname, schema):
    """Charge l'étoile (faits + dimensions) dans un seul DataFrame, prêt pour l'analyse."""
    sql = f"""
    SELECT v.id_vente, v.no_facture,
           t.date_complete, t.annee, t.trimestre, t.annee_mois, t.nom_mois, t.nom_jour,
           p.continent, v.id_pays,
           c.type_client, v.id_client,
           pr.description,
           v.quantite, v.prix_unitaire, v.montant, v.est_annulation
    FROM {schema}.ventes v
    JOIN {schema}.temps   t  ON v.id_temps   = t.id_temps
    JOIN {schema}.pays    p  ON v.id_pays    = p.id_pays
    JOIN {schema}.client  c  ON v.id_client  = c.id_client
    JOIN {schema}.produit pr ON v.id_produit = pr.id_produit
    """
    conn = psycopg2.connect(dbname=dbname, **db)
    cur = conn.cursor()
    cur.execute(sql)
    cols = [d[0] for d in cur.description]
    cube = pd.DataFrame(cur.fetchall(), columns=cols)
    conn.close()
    # Les colonnes texte répétitives en 'category' : beaucoup moins de mémoire, agrégations plus rapides
    for c in ["continent", "id_pays", "type_client", "annee_mois", "nom_mois", "nom_jour", "description"]:
        cube[c] = cube[c].astype("category")
    cube["montant"] = cube["montant"].astype(float)
    cube["prix_unitaire"] = cube["prix_unitaire"].astype(float)
    return cube


def requete_olap(cube, mesure, lignes, colonnes=None, filtres=None):
    """Interroge le cube.

    mesure   : clé de MESURES
    lignes   : liste de niveaux en lignes, ex. ["continent", "id_pays"]
    colonnes : liste de niveaux en colonnes (tableau croisé), ou None
    filtres  : {niveau: valeur ou liste de valeurs}
               - un seul niveau, une seule valeur  -> SLICE
               - plusieurs valeurs et/ou plusieurs niveaux -> DICE
    """
    df = cube
    for niveau, valeurs in (filtres or {}).items():
        if not isinstance(valeurs, (list, tuple, set)):
            valeurs = [valeurs]
        df = df[df[niveau].isin(valeurs)]

    colonne_source, agregation = MESURES[mesure]
    niveaux = list(lignes) + list(colonnes or [])
    resultat = df.groupby(niveaux, observed=True)[colonne_source].agg(agregation)

    if colonnes:                                   # tableau croisé (PIVOT)
        return resultat.unstack(list(colonnes), fill_value=0)
    return resultat.to_frame(mesure)


def niveau_parent(hierarchie, niveau):
    """ROLL-UP : niveau juste au-dessus (plus agrégé). None si on est déjà au sommet."""
    niveaux = HIERARCHIES[hierarchie]
    i = niveaux.index(niveau)
    return niveaux[i - 1] if i > 0 else None


def niveau_enfant(hierarchie, niveau):
    """DRILL-DOWN : niveau juste en dessous (plus détaillé). None si on est déjà en bas."""
    niveaux = HIERARCHIES[hierarchie]
    i = niveaux.index(niveau)
    return niveaux[i + 1] if i < len(niveaux) - 1 else None


def chemin(hierarchie, niveau):
    """Niveaux de la hiérarchie depuis le sommet jusqu'à `niveau` (inclus).
    Nécessaire pour un vrai roll-up/drill-down : 'trimestre' seul mélangerait les années."""
    niveaux = HIERARCHIES[hierarchie]
    return niveaux[: niveaux.index(niveau) + 1]

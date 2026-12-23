import csv, time, itertools
from datetime import datetime
from functools import lru_cache

import psycopg2
import pygrametl
from pygrametl.datasources import CSVSource
from pygrametl.tables import Dimension, BulkFactTable

MOIS = {1: "Janvier", 2: "Février", 3: "Mars", 4: "Avril", 5: "Mai", 6: "Juin", 7: "Juillet",
        8: "Août", 9: "Septembre", 10: "Octobre", 11: "Novembre", 12: "Décembre"}
JOURS = {1: "Lundi", 2: "Mardi", 3: "Mercredi", 4: "Jeudi", 5: "Vendredi", 6: "Samedi", 7: "Dimanche"}

CONTINENT = {
    "United Kingdom": "Europe", "EIRE": "Europe", "Channel Islands": "Europe", "European Community": "Europe",
    "France": "Europe", "Germany": "Europe", "Spain": "Europe", "Netherlands": "Europe", "Belgium": "Europe",
    "Switzerland": "Europe", "Portugal": "Europe", "Italy": "Europe", "Austria": "Europe", "Sweden": "Europe",
    "Norway": "Europe", "Denmark": "Europe", "Finland": "Europe", "Iceland": "Europe", "Poland": "Europe",
    "Lithuania": "Europe", "Czech Republic": "Europe", "Greece": "Europe", "Malta": "Europe", "Cyprus": "Europe",
    "Australia": "Océanie",
    "USA": "Amérique", "Canada": "Amérique", "Brazil": "Amérique",
    "Japan": "Asie", "Singapore": "Asie", "Hong Kong": "Asie", "Israel": "Asie", "Lebanon": "Asie",
    "Saudi Arabia": "Asie", "United Arab Emirates": "Asie", "Bahrain": "Asie",
    "RSA": "Afrique",
}  # tout pays absent de ce dictionnaire (ex. 'Unspecified') reçoit « Inconnu »


@lru_cache(maxsize=None)
def attributs_temps(date_iso):
    """Dérive tous les niveaux de la hiérarchie temporelle (mis en cache : il n'y a que ~300 dates)."""
    d = datetime.strptime(date_iso, "%Y-%m-%d")
    return {
        "id_temps": int(d.strftime("%Y%m%d")),
        "date_complete": d.date(),
        "jour": d.day,
        "mois": d.month,
        "nom_mois": MOIS[d.month],
        "trimestre": (d.month - 1) // 3 + 1,
        "annee": d.year,
        "annee_mois": d.strftime("%Y-%m"),
        "jour_semaine": d.isoweekday(),
        "nom_jour": JOURS[d.isoweekday()],
    }


def transformer(row):
    """TRANSFORM : passe des colonnes du CSV propre aux colonnes de l'entrepôt."""
    row.update(attributs_temps(row["date"]))

    row["id_produit"] = row["StockCode"]
    row["description"] = row["Description"]

    row["id_client"] = row["CustomerID"]
    row["type_client"] = "Inconnu" if row["CustomerID"] == "INCONNU" else "Identifié"

    row["id_pays"] = row["Country"]
    row["continent"] = CONTINENT.get(row["Country"], "Inconnu")

    row["no_facture"] = row["InvoiceNo"]
    row["quantite"] = pygrametl.getint(row["Quantity"])
    row["prix_unitaire"] = pygrametl.getfloat(row["UnitPrice"])
    row["montant"] = pygrametl.getfloat(row["montant"])
    row["est_annulation"] = row["est_annulation"] == "True"
    return row


def run_etl(db, dbname, schema, csv_path, limit=None, progress=None):
    """Charge l'entrepôt à partir du CSV propre. Retourne un journal d'exécution (dict).

    db       : dict host/port/user/password
    progress : fonction optionnelle f(nb_lignes_lues), utile pour une barre de progression
    limit    : ne charger que les N premières lignes (tests)
    """
    debut = time.time()
    journal = {"lues": 0, "chargees": 0, "erreurs": [], "duree_s": 0, "dimensions": {}}

    pgconn = psycopg2.connect(dbname=dbname, **db)
    connection = pygrametl.ConnectionWrapper(pgconn)
    connection.setasdefault()
    connection.execute(f"set search_path to {schema}")

    # Repartir d'un entrepôt vide : le chargement peut être relancé sans doublons
    connection.execute("truncate ventes, temps, produit, client, pays restart identity")

    # ---- Dimensions (abstractions pygrametl) ----
    temps_dim = Dimension(name="temps", key="id_temps", lookupatts=["id_temps"],
        attributes=["date_complete", "jour", "mois", "nom_mois", "trimestre",
                    "annee", "annee_mois", "jour_semaine", "nom_jour"])
    produit_dim = Dimension(name="produit", key="id_produit", lookupatts=["id_produit"],
        attributes=["description"])
    client_dim = Dimension(name="client", key="id_client", lookupatts=["id_client"],
        attributes=["type_client"])
    pays_dim = Dimension(name="pays", key="id_pays", lookupatts=["id_pays"],
        attributes=["continent"])

    # ---- Table de faits : chargement en masse (COPY), bien plus rapide que ligne par ligne ----
    def bulkloader(name, attributes, fieldsep, rowsep, nullsubst, tempdest):
        tempdest.seek(0)
        cur = pgconn.cursor()
        cur.copy_expert(
            f"COPY {name} ({', '.join(attributes)}) FROM STDIN WITH (FORMAT text, DELIMITER E'\\t', NULL '')",
            tempdest)

    ventes_fact = BulkFactTable(name="ventes", bulkloader=bulkloader, encoding="utf-8",
        keyrefs=["no_facture", "id_temps", "id_produit", "id_client", "id_pays"],
        measures=["quantite", "prix_unitaire", "montant", "est_annulation"],
        bulksize=100000)

    # ---- EXTRACT : lecture du CSV ----
    with open(csv_path, "r", encoding="utf-8", newline="") as f:
        source = CSVSource(f, delimiter=";")
        if limit:
            source = itertools.islice(source, limit)

        for row in source:
            journal["lues"] += 1
            try:
                transformer(row)
                # LOAD : on charge d'abord les dimensions (ensure = chercher, sinon insérer)...
                temps_dim.ensure(row)
                produit_dim.ensure(row)
                client_dim.ensure(row)
                pays_dim.ensure(row)
                # ... puis le fait, qui référence les clés des dimensions
                ventes_fact.insert(row)
                journal["chargees"] += 1
            except Exception as e:
                if len(journal["erreurs"]) < 50:          # on garde les 50 premières erreurs
                    journal["erreurs"].append((journal["lues"], repr(e)))
            if progress and journal["lues"] % 25000 == 0:
                progress(journal["lues"])

    ventes_fact.endload()
    connection.commit()

    cur = pgconn.cursor()
    for t in ["temps", "produit", "client", "pays", "ventes"]:
        cur.execute(f"select count(*) from {t}")
        journal["dimensions"][t] = cur.fetchone()[0]

    connection.close()
    pgconn.close()
    journal["duree_s"] = round(time.time() - debut, 1)
    return journal

"""Fonctions utilitaires de l'interface (connexion, aperçu des sources, historique, pipeline).
Aucune dépendance à Streamlit : la logique reste séparée de l'interface (app.py)."""
import json
import os
from datetime import datetime

import pandas as pd
import psycopg2

import etl

HISTORIQUE = "historique_etl.json"
TABLES = ["temps", "produit", "client", "pays", "ventes"]


# --------------------------------------------------------------------------- erreurs
def expliquer_erreur(e):
    """Traduit une erreur technique en message compréhensible pour le décideur."""
    if isinstance(e, UnicodeDecodeError):
        # PostgreSQL en français sous Windows : le message d'erreur n'est pas décodable en UTF-8
        return ("Connexion refusée : vérifiez l'utilisateur, le mot de passe, l'hôte et le port "
                "(et que le service PostgreSQL est démarré).")
    if isinstance(e, FileNotFoundError):
        return f"Fichier introuvable : {e.filename or e}"
    m = str(e)
    ml = m.lower()
    if "password authentication failed" in ml or "authentification par mot de passe" in ml:
        return "Mot de passe ou nom d'utilisateur incorrect."
    if "database" in ml and ("does not exist" in ml or "n'existe pas" in ml):
        return "La base de données n'existe pas encore : utilisez « Créer / réinitialiser l'entrepôt »."
    if "relation" in ml and ("does not exist" in ml or "n'existe pas" in ml):
        return "Les tables de l'entrepôt n'existent pas : utilisez « Créer / réinitialiser l'entrepôt »."
    if any(s in ml for s in ["connection refused", "could not connect", "timeout expired",
                             "could not translate host", "connexion refusée"]):
        return "Impossible de joindre PostgreSQL : vérifiez l'hôte, le port et que le service est démarré."
    return m.strip() or repr(e)


# --------------------------------------------------------------------------- connexion
def _connect(db, dbname):
    return psycopg2.connect(dbname=dbname, connect_timeout=5, **db)


def tester_connexion(db, dbname, schema):
    """Retourne (niveau, message, comptages). niveau : 'ok' | 'warn' | 'err'."""
    try:
        conn = _connect(db, dbname)
    except Exception as e:
        # Le serveur répond-il, même si la base n'existe pas encore ?
        try:
            _connect(db, "postgres").close()
            return ("warn", f"Serveur PostgreSQL joignable, mais la base « {dbname} » est inaccessible : "
                            f"{expliquer_erreur(e)}", {})
        except Exception:
            return "err", expliquer_erreur(e), {}
    try:
        cur = conn.cursor()
        cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = %s", (schema,))
        presentes = {r[0] for r in cur.fetchall()}
        manquantes = [t for t in TABLES if t not in presentes]
        if manquantes:
            return ("warn", f"Connexion réussie, mais il manque des tables dans le schéma « {schema} » : "
                            f"{', '.join(manquantes)}.", {})
        comptages = {}
        for t in TABLES:
            cur.execute(f"SELECT count(*) FROM {schema}.{t}")
            comptages[t] = cur.fetchone()[0]
        return "ok", f"Connexion réussie à « {dbname} » (schéma « {schema} »).", comptages
    except Exception as e:
        return "err", expliquer_erreur(e), {}
    finally:
        conn.close()


def creer_entrepot(db, dbname, sql_path):
    """Crée la base si besoin, puis exécute le script SQL (RetailDW.sql). Retourne un message."""
    with open(sql_path, encoding="utf-8") as f:
        script = f.read()
    conn = _connect(db, "postgres")
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (dbname,))
    if not cur.fetchone():
        cur.execute(f'CREATE DATABASE "{dbname}"')
    conn.close()
    conn = _connect(db, dbname)
    conn.autocommit = True
    conn.cursor().execute(script)
    conn.close()
    return f"Entrepôt créé dans la base « {dbname} » (5 tables vides)."


# --------------------------------------------------------------------------- sources
def apercu_csv(chemin, n=10):
    """Retourne (10 premières lignes, nb de lignes, nb de colonnes)."""
    if not os.path.isfile(chemin):
        raise FileNotFoundError(chemin)
    tete = pd.read_csv(chemin, sep=";", nrows=n, dtype=str, encoding="utf-8")
    return tete, compter_lignes_csv(chemin), tete.shape[1]


def compter_lignes_csv(chemin):
    """Nombre de lignes de données (sans l'en-tête)."""
    with open(chemin, "rb") as f:
        return max(sum(1 for _ in f) - 1, 0)


# --------------------------------------------------------------------------- historique
def enregistrer_historique(journal, source="manuel", statut="Succès"):
    ligne = {
        "date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "mode": source,
        "statut": statut,
        "lignes_lues": journal.get("lues", 0),
        "lignes_chargees": journal.get("chargees", 0),
        "erreurs": len(journal.get("erreurs", [])),
        "duree_s": journal.get("duree_s", 0),
    }
    histo = lire_historique()
    histo.append(ligne)
    with open(HISTORIQUE, "w", encoding="utf-8") as f:
        json.dump(histo, f, ensure_ascii=False, indent=2)


def lire_historique():
    if not os.path.isfile(HISTORIQUE):
        return []
    try:
        with open(HISTORIQUE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


# --------------------------------------------------------------------------- pipeline complet
def executer_pipeline(db, dbname, schema, csv_path, sql_path, progress=None, log=None):
    """Enchaîne : test de connexion -> (création de l'entrepôt si besoin) -> ETL.
    Retourne (ok: bool, journal ETL ou None). `log(texte)` reçoit les messages d'avancement."""
    log = log or (lambda *_: None)

    log("1/3 Test de la connexion…")
    niveau, msg, _ = tester_connexion(db, dbname, schema)
    if niveau == "warn" and os.path.isfile(sql_path):
        log(f"   {msg}")
        log("   Création de l'entrepôt à partir du script SQL…")
        try:
            log("   " + creer_entrepot(db, dbname, sql_path))
        except Exception as e:
            log("   ÉCHEC : " + expliquer_erreur(e))
            return False, None
        niveau, msg, _ = tester_connexion(db, dbname, schema)
    log("   " + msg)
    if niveau != "ok":
        return False, None

    log("2/3 Chargement ETL…")
    if not os.path.isfile(csv_path):
        log(f"   ÉCHEC : fichier source introuvable ({csv_path}). Exécutez d'abord le notebook 01.")
        return False, None
    try:
        journal = etl.run_etl(db, dbname, schema, csv_path, progress=progress)
    except Exception as e:
        log("   ÉCHEC : " + expliquer_erreur(e))
        return False, None
    log(f"   {journal['chargees']:,} lignes chargées en {journal['duree_s']} s, "
        f"{len(journal['erreurs'])} erreur(s).".replace(",", " "))
    enregistrer_historique(journal, source="automatique")
    return True, journal

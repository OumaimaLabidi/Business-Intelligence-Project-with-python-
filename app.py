"""Interface Streamlit de pilotage du processus BI – Online Retail (Projet 7).
Lancement : streamlit run app.py
Toute la logique métier est dans etl.py, dashboard.py, olap.py, ml.py et utils.py."""
import io
import os

import pandas as pd
import plotly.express as px
import streamlit as st

import dashboard
import etl
import ml
import olap
import utils

st.set_page_config(page_title="Online Retail – Pilotage BI", layout="wide")

# --------------------------------------------------------------------------- configuration partagée
CFG = st.session_state.setdefault("cfg", {
    "host": "localhost", "port": "5432", "dbname": "retail_dw", "schema": "retail_dw",
    "user": "postgres", "password": "",
    "csv_path": "online_retail_clean.csv", "sql_path": "RetailDW.sql",
})


def champ(label, cle, **kw):
    """Champ texte dont la valeur survit au changement de page."""
    st.session_state.setdefault("w_" + cle, CFG[cle])
    CFG[cle] = st.text_input(label, key="w_" + cle, **kw)


def db():
    return {"host": CFG["host"], "port": CFG["port"], "user": CFG["user"], "password": CFG["password"]}


def fmt(v):
    return f"{v:,.0f}".replace(",", " ")


def to_excel(df):
    buf = io.BytesIO()
    df.to_excel(buf)
    return buf.getvalue()


def boutons_export(df, nom):
    c1, c2 = st.columns(2)
    c1.download_button("⬇ Exporter en CSV", df.to_csv().encode("utf-8-sig"), f"{nom}.csv", "text/csv")
    c2.download_button("⬇ Exporter en Excel", to_excel(df), f"{nom}.xlsx")


def afficher_niveau(niveau, msg):
    {"ok": st.success, "warn": st.warning, "err": st.error}[niveau](msg)


# --------------------------------------------------------------------------- chargements en cache
@st.cache_data(show_spinner="Chargement des données depuis PostgreSQL…")
def charger_dashboard(host, port, user, password, dbname, schema):
    return dashboard.charger_donnees({"host": host, "port": port, "user": user, "password": password}, dbname, schema)


@st.cache_data(show_spinner="Construction du cube OLAP…")
def charger_cube(host, port, user, password, dbname, schema):
    return olap.charger_cube({"host": host, "port": port, "user": user, "password": password}, dbname, schema)


@st.cache_data(show_spinner="Lecture de la série journalière…")
def charger_serie(host, port, user, password, dbname, schema, mesure):
    return ml.charger_serie({"host": host, "port": port, "user": user, "password": password}, dbname, schema, mesure)


def args_db():
    return (CFG["host"], CFG["port"], CFG["user"], CFG["password"], CFG["dbname"], CFG["schema"])


def entrepot_pret():
    """Vérifie que l'entrepôt est joignable et rempli ; affiche une erreur claire sinon."""
    niveau, msg, comptages = utils.tester_connexion(db(), CFG["dbname"], CFG["schema"])
    if niveau != "ok":
        st.error(msg)
        st.info("Allez d'abord dans « 1. Configuration ».")
        return False
    if comptages.get("ventes", 0) == 0:
        st.warning("L'entrepôt est vide : lancez d'abord l'ETL (page « 3. ETL »).")
        return False
    return True


# --------------------------------------------------------------------------- pages
def page_configuration():
    st.header("1. Configuration de la connexion PostgreSQL")
    c1, c2 = st.columns(2)
    with c1:
        champ("Hôte", "host")
        champ("Port", "port")
        champ("Utilisateur", "user")
        champ("Mot de passe", "password", type="password")
    with c2:
        champ("Base de données", "dbname")
        champ("Schéma", "schema")
        champ("Script SQL de l'entrepôt", "sql_path")

    b1, b2 = st.columns(2)
    if b1.button("🔌 Tester la connexion", type="primary"):
        niveau, msg, comptages = utils.tester_connexion(db(), CFG["dbname"], CFG["schema"])
        afficher_niveau(niveau, msg)
        if comptages:
            st.table(pd.DataFrame({"Lignes": comptages}).rename_axis("Table"))
    if b2.button("🏗 Créer / réinitialiser l'entrepôt"):
        try:
            with st.spinner("Exécution du script SQL…"):
                st.success(utils.creer_entrepot(db(), CFG["dbname"], CFG["sql_path"]))
            st.cache_data.clear()
        except Exception as e:
            st.error(utils.expliquer_erreur(e))
    st.caption("« Créer / réinitialiser » supprime et recrée les 5 tables (l'entrepôt sera vide : relancez l'ETL ensuite).")


def page_sources():
    st.header("2. Sources de données")
    champ("Fichier source (CSV nettoyé)", "csv_path")
    try:
        tete, nb_lignes, nb_cols = utils.apercu_csv(CFG["csv_path"])
    except Exception as e:
        st.error(utils.expliquer_erreur(e))
        st.info("Le CSV est produit par le notebook 01_exploration_nettoyage. Placez-le dans le dossier de l'application.")
        return
    c1, c2 = st.columns(2)
    c1.metric("Nombre de lignes", fmt(nb_lignes))
    c2.metric("Nombre de colonnes", nb_cols)
    st.subheader("10 premières lignes")
    st.dataframe(tete, use_container_width=True)


def page_etl():
    st.header("3. Chargement de l'entrepôt (ETL pygrametl)")
    st.write("Charge les dimensions puis la table des faits. L'entrepôt est vidé avant chaque chargement.")
    limite = st.number_input("Limiter aux N premières lignes (0 = tout charger, utile pour tester)",
                             min_value=0, value=0, step=10000)
    if st.button("🚀 Lancer l'ETL", type="primary"):
        niveau, msg, _ = utils.tester_connexion(db(), CFG["dbname"], CFG["schema"])
        if niveau != "ok":
            st.error(msg)
            return
        if not os.path.isfile(CFG["csv_path"]):
            st.error(f"Fichier source introuvable : {CFG['csv_path']} (voir page « 2. Sources »).")
            return
        total = utils.compter_lignes_csv(CFG["csv_path"])
        if limite:
            total = min(total, int(limite))
        barre = st.progress(0.0, text="Démarrage…")

        def progression(n):
            barre.progress(min(n / total, 1.0), text=f"{fmt(n)} / {fmt(total)} lignes lues")

        try:
            journal = etl.run_etl(db(), CFG["dbname"], CFG["schema"], CFG["csv_path"],
                                  limit=int(limite) or None, progress=progression)
        except Exception as e:
            st.error("L'ETL a échoué : " + utils.expliquer_erreur(e))
            return
        barre.progress(1.0, text="Chargement terminé")
        utils.enregistrer_historique(journal, source="manuel")
        st.cache_data.clear()
        st.success(f"{fmt(journal['chargees'])} lignes chargées en {journal['duree_s']} s.")
        c = st.columns(4)
        c[0].metric("Lignes lues", fmt(journal["lues"]))
        c[1].metric("Lignes chargées", fmt(journal["chargees"]))
        c[2].metric("Erreurs", len(journal["erreurs"]))
        c[3].metric("Durée (s)", journal["duree_s"])
        st.subheader("Journal d'exécution")
        st.table(pd.DataFrame({"Lignes": journal["dimensions"]}).rename_axis("Table"))
        if journal["erreurs"]:
            with st.expander(f"Détail des erreurs ({len(journal['erreurs'])} premières)"):
                st.write(pd.DataFrame(journal["erreurs"], columns=["Ligne", "Erreur"]))


def page_dashboard():
    st.header("4. Tableau de bord")
    if not entrepot_pret():
        return
    try:
        df = charger_dashboard(*args_db())
    except Exception as e:
        st.error(utils.expliquer_erreur(e))
        return
    mois = dashboard.liste_mois(df)
    with st.expander("Filtres", expanded=True):
        c1, c2, c3 = st.columns(3)
        debut = c1.selectbox("Mois de début", mois, index=0)
        fin = c2.selectbox("Mois de fin", mois, index=len(mois) - 1)
        type_client = c3.selectbox("Type de client", ["Tous", "Identifié", "Inconnu"])
        continents = st.multiselect("Continents (vide = tous)", sorted(df["continent"].astype(str).unique()))
        c4, c5 = st.columns(2)
        sans_uk = c4.checkbox("Exclure le Royaume-Uni", value=False)
        avec_annul = c5.checkbox("Inclure les annulations", value=True)
    if debut > fin:
        st.error("Le mois de début doit précéder le mois de fin.")
        return
    f = dashboard.filtrer(df, debut, fin, continents or None, type_client, sans_uk, avec_annul)
    if f.empty:
        st.warning("Aucune donnée pour ces filtres.")
        return

    k = dashboard.calculer_kpis(f)
    cols = st.columns(len(k))
    for col, (nom, v) in zip(cols, k.items()):
        col.metric(nom, f"{v:.1%}" if "Taux" in nom else fmt(v))

    st.plotly_chart(dashboard.fig_courbe_mensuelle(f), use_container_width=True)
    a, b = st.columns(2)
    a.plotly_chart(dashboard.fig_top_pays(f), use_container_width=True)
    b.plotly_chart(dashboard.fig_top_produits(f), use_container_width=True)
    c, d = st.columns(2)
    c.plotly_chart(dashboard.fig_histogramme_paniers(f), use_container_width=True)
    d.plotly_chart(dashboard.fig_jour_semaine(f), use_container_width=True)

    mensuel = f.groupby("annee_mois", observed=True)["montant"].sum().sort_index().rename("CA net (£)").to_frame()
    boutons_export(mensuel, "ca_mensuel")


# --- OLAP : callbacks (exécutés avant le rendu des widgets)
def _cb_dim():
    st.session_state["olap_niv"] = olap.HIERARCHIES[st.session_state["olap_dim"]][0]


def _cb_rollup():
    p = olap.niveau_parent(st.session_state["olap_dim"], st.session_state["olap_niv"])
    if p:
        st.session_state["olap_niv"] = p


def _cb_drill():
    e = olap.niveau_enfant(st.session_state["olap_dim"], st.session_state["olap_niv"])
    if e:
        st.session_state["olap_niv"] = e


def page_olap():
    st.header("5. Analyse OLAP")
    if not entrepot_pret():
        return
    try:
        cube = charger_cube(*args_db())
    except Exception as e:
        st.error(utils.expliquer_erreur(e))
        return
    ss = st.session_state
    ss.setdefault("olap_dim", "Temps")
    ss.setdefault("olap_niv", olap.HIERARCHIES["Temps"][0])
    if ss["olap_niv"] not in olap.HIERARCHIES[ss["olap_dim"]]:
        ss["olap_niv"] = olap.HIERARCHIES[ss["olap_dim"]][0]

    mesure = st.selectbox("Mesure", list(olap.MESURES))
    c1, c2, c3, c4 = st.columns([2, 2, 1, 1])
    dim = c1.selectbox("Dimension en lignes", list(olap.HIERARCHIES), key="olap_dim", on_change=_cb_dim)
    niv = c2.selectbox("Niveau", olap.HIERARCHIES[dim], key="olap_niv")
    c3.write("")
    c3.button("⬆ Roll-up", on_click=_cb_rollup, disabled=olap.niveau_parent(dim, niv) is None)
    c4.write("")
    c4.button("⬇ Drill-down", on_click=_cb_drill, disabled=olap.niveau_enfant(dim, niv) is None)
    lignes = olap.chemin(dim, niv)

    colonnes = None
    if st.checkbox("Tableau croisé (pivot) : ajouter une dimension en colonnes"):
        d2, n2 = st.columns(2)
        dim_c = d2.selectbox("Dimension en colonnes", list(olap.HIERARCHIES), index=1)
        niv_c = n2.selectbox("Niveau en colonnes", olap.HIERARCHIES[dim_c], key="olap_niv_col")
        colonnes = olap.chemin(dim_c, niv_c)
        nb = cube[colonnes].drop_duplicates().shape[0]
        if nb > 60:
            st.warning(f"{nb} colonnes : trop pour un tableau lisible. Choisissez un niveau plus agrégé.")
            return

    st.subheader("Filtres (slice / dice)")
    filtres = {}
    choix = {"annee": "Année", "trimestre": "Trimestre", "continent": "Continent",
             "id_pays": "Pays", "type_client": "Type de client"}
    cols = st.columns(len(choix))
    for col, (niveau, libelle) in zip(cols, choix.items()):
        valeurs = sorted(cube[niveau].astype(str).unique()) if str(cube[niveau].dtype) == "category" \
            else sorted(cube[niveau].unique())
        sel = col.multiselect(libelle, valeurs)
        if sel:
            filtres[niveau] = sel
    if len(filtres) == 1 and len(next(iter(filtres.values()))) == 1:
        st.info("Opération : SLICE (une valeur fixée sur une dimension).")
    elif filtres:
        st.info("Opération : DICE (restriction sur plusieurs valeurs et/ou plusieurs dimensions).")

    try:
        res = olap.requete_olap(cube, mesure, lignes, colonnes, filtres or None)
    except Exception as e:
        st.error("Requête OLAP impossible : " + utils.expliquer_erreur(e))
        return
    if res.empty:
        st.warning("Aucun résultat pour cette combinaison.")
        return
    st.caption(f"Lignes : {' → '.join(lignes)}" + (f" | Colonnes : {' → '.join(colonnes)}" if colonnes else ""))
    st.dataframe(res.head(2000), use_container_width=True)
    if len(res) > 2000:
        st.caption(f"Affichage limité aux 2 000 premières lignes sur {len(res)} (l'export contient tout).")
    if not colonnes and len(res) <= 40:
        d = res.reset_index()
        d["_lib"] = d[lignes].astype(str).agg(" / ".join, axis=1)
        st.plotly_chart(px.bar(d, x="_lib", y=mesure, labels={"_lib": ""}), use_container_width=True)
    boutons_export(res, "analyse_olap")


def page_prevision():
    st.header("6. Prévision (optionnel)")
    if not entrepot_pret():
        return
    nom_mesure = st.selectbox("Mesure à prévoir", list(ml.MESURES))
    part = st.slider("Part de la période gardée pour le test", 0.10, 0.30, 0.15, 0.05)
    if st.button("🤖 Entraîner le modèle", type="primary"):
        try:
            serie = charger_serie(*args_db(), ml.MESURES[nom_mesure])
            with st.spinner("Entraînement des modèles…"):
                st.session_state["ml_res"] = (nom_mesure, ml.entrainer_et_evaluer(serie, part))
        except Exception as e:
            st.error("Prévision impossible : " + utils.expliquer_erreur(e))
            return
    if "ml_res" not in st.session_state:
        return
    nom, res = st.session_state["ml_res"]
    st.subheader(f"Résultats : {nom}")
    st.dataframe(res["tableau"].style.format({"MAE": "{:,.0f}", "RMSE": "{:,.0f}",
                                              "Erreur relative (WAPE)": "{:.1%}", "R²": "{:.2f}"}),
                 use_container_width=True)
    choix = st.selectbox("Modèle affiché", list(res["tableau"].index),
                         index=list(res["tableau"].index).index(res["meilleur"]))
    st.plotly_chart(ml.figure_prevision(res, choix), use_container_width=True)
    imp = res["importances"]
    st.plotly_chart(px.bar(x=imp.values, y=imp.index, orientation="h",
                           title="Importance des variables (Random Forest)", labels={"x": "", "y": ""}),
                    use_container_width=True)
    st.caption("Le modèle prédit la valeur d'un jour à partir de l'historique des jours précédents ; "
               "la comparaison à la règle simple « moyenne des 7 derniers jours » montre l'apport réel du ML.")


def page_automatisation():
    st.header("7. Exécuter tout le processus")
    st.write("Enchaîne : test de connexion → (création de l'entrepôt si besoin) → ETL → actualisation du tableau de bord.")
    if st.button("▶ Exécuter tout le processus", type="primary"):
        zone = st.empty()
        lignes_log = []

        def log(t):
            lignes_log.append(t)
            zone.code("\n".join(lignes_log))

        barre = st.progress(0.0, text="En attente…")
        total = 1
        if os.path.isfile(CFG["csv_path"]):
            total = max(utils.compter_lignes_csv(CFG["csv_path"]), 1)

        def progression(n):
            barre.progress(min(n / total, 1.0), text=f"ETL : {fmt(n)} / {fmt(total)} lignes")

        ok, journal = utils.executer_pipeline(db(), CFG["dbname"], CFG["schema"], CFG["csv_path"],
                                              CFG["sql_path"], progress=progression, log=log)
        if not ok:
            st.error("Le processus s'est arrêté : voir le journal ci-dessus.")
            return
        barre.progress(1.0, text="ETL terminé")
        log("3/3 Actualisation du tableau de bord…")
        st.cache_data.clear()
        try:
            df = charger_dashboard(*args_db())
            k = dashboard.calculer_kpis(df)
            log("   Tableau de bord actualisé.")
        except Exception as e:
            st.error(utils.expliquer_erreur(e))
            return
        st.success("Processus terminé de bout en bout.")
        cols = st.columns(len(k))
        for col, (nom, v) in zip(cols, k.items()):
            col.metric(nom, f"{v:.1%}" if "Taux" in nom else fmt(v))
        st.info("Ouvrez « 4. Tableau de bord » pour explorer les graphiques à jour.")


def page_historique():
    st.header("8. Historique des exécutions de l'ETL")
    histo = utils.lire_historique()
    if not histo:
        st.info("Aucune exécution enregistrée pour le moment.")
        return
    d = pd.DataFrame(histo).iloc[::-1].reset_index(drop=True)
    st.dataframe(d, use_container_width=True)
    boutons_export(d, "historique_etl")


PAGES = {
    "1. Configuration": page_configuration,
    "2. Sources de données": page_sources,
    "3. ETL": page_etl,
    "4. Tableau de bord": page_dashboard,
    "5. Analyse OLAP": page_olap,
    "6. Prévision": page_prevision,
    "7. Exécuter tout": page_automatisation,
    "8. Historique": page_historique,
}

st.sidebar.title("Online Retail")
choix_page = st.sidebar.radio("Navigation", list(PAGES))
st.sidebar.caption("Pilotage du processus BI : entrepôt → ETL → dashboard → OLAP → prévision")
try:
    PAGES[choix_page]()
except Exception as e:  # filet de sécurité : jamais de plantage brut
    st.error("Une erreur inattendue est survenue : " + utils.expliquer_erreur(e))

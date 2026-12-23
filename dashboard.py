"""Tableau de bord Online Retail : calculs et graphiques (plotly).
Sans dépendance à Jupyter : réutilisable tel quel dans l'interface Streamlit."""
import psycopg2
import pandas as pd
import plotly.express as px

COULEUR = "#BE582B"
COULEUR_2 = "#6B4A3A"
ORDRE_JOURS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]


def charger_donnees(db, dbname, schema):
    """Lit l'étoile (faits + dimensions) dans un seul DataFrame."""
    sql = f"""
    SELECT v.id_vente, v.no_facture, t.date_complete, t.annee_mois, t.nom_jour, t.jour_semaine,
           p.continent, v.id_pays, c.type_client, v.id_client, pr.description,
           v.quantite, v.montant, v.est_annulation
    FROM {schema}.ventes v
    JOIN {schema}.temps   t  ON v.id_temps   = t.id_temps
    JOIN {schema}.pays    p  ON v.id_pays    = p.id_pays
    JOIN {schema}.client  c  ON v.id_client  = c.id_client
    JOIN {schema}.produit pr ON v.id_produit = pr.id_produit
    """
    conn = psycopg2.connect(dbname=dbname, **db)
    cur = conn.cursor()
    cur.execute(sql)
    df = pd.DataFrame(cur.fetchall(), columns=[d[0] for d in cur.description])
    conn.close()
    df["date_complete"] = pd.to_datetime(df["date_complete"])
    df["montant"] = df["montant"].astype(float)
    for c in ["continent", "id_pays", "type_client", "annee_mois", "nom_jour", "description"]:
        df[c] = df[c].astype("category")
    return df


def liste_mois(df):
    """Liste triée des mois disponibles ('2010-12', '2011-01', ...)."""
    return sorted(df["annee_mois"].astype(str).unique())


def filtrer(df, mois_debut=None, mois_fin=None, continents=None, type_client="Tous",
            exclure_uk=False, avec_annulations=True):
    """Applique les filtres du décideur et retourne le sous-ensemble de données."""
    masque = pd.Series(True, index=df.index)
    if mois_debut:
        masque &= df["date_complete"] >= pd.Period(mois_debut).start_time
    if mois_fin:
        masque &= df["date_complete"] <= pd.Period(mois_fin).end_time
    if continents:
        masque &= df["continent"].isin(continents)
    if type_client and type_client != "Tous":
        masque &= df["type_client"] == type_client
    if exclure_uk:
        masque &= df["id_pays"] != "United Kingdom"
    if not avec_annulations:
        masque &= ~df["est_annulation"]
    return df[masque]


def calculer_kpis(df):
    """Indicateurs clés. Les annulations (montants négatifs) sont comptées dans le CA net."""
    ventes = df[~df["est_annulation"]]
    annul = df[df["est_annulation"]]
    nb_factures = ventes["no_facture"].nunique()
    brut = ventes["montant"].sum()
    return {
        "CA net (£)": df["montant"].sum(),
        "Factures": nb_factures,
        "Clients identifiés": ventes.loc[ventes["id_client"] != "INCONNU", "id_client"].nunique(),
        "Panier moyen (£)": brut / nb_factures if nb_factures else 0,
        "Taux d'annulation (en valeur)": (-annul["montant"].sum() / brut + 0.0) if brut else 0,
    }


def kpis_html(k):
    """Bandeau d'indicateurs en HTML (affichage Jupyter)."""
    fmt = {
        "CA net (£)": lambda v: f"{v:,.0f}".replace(",", " "),
        "Factures": lambda v: f"{v:,.0f}".replace(",", " "),
        "Clients identifiés": lambda v: f"{v:,.0f}".replace(",", " "),
        "Panier moyen (£)": lambda v: f"{v:,.0f}".replace(",", " "),
        "Taux d'annulation (en valeur)": lambda v: f"{v:.1%}",
    }
    cartes = "".join(
        f'<div style="flex:1;min-width:150px;background:#f6f1ed;border-left:5px solid {COULEUR};'
        f'padding:10px 14px;border-radius:4px;margin:4px">'
        f'<div style="font-size:12px;color:#555">{nom}</div>'
        f'<div style="font-size:24px;font-weight:bold;color:#333">{fmt[nom](v)}</div></div>'
        for nom, v in k.items())
    return f'<div style="display:flex;flex-wrap:wrap">{cartes}</div>'


def _vide(titre):
    fig = px.scatter(title=titre)
    fig.add_annotation(text="Aucune donnée pour ces filtres", showarrow=False, font=dict(size=16))
    return fig


def fig_courbe_mensuelle(df):
    """COURBE : évolution du CA net par mois."""
    if df.empty:
        return _vide("Chiffre d'affaires mensuel")
    s = df.groupby("annee_mois", observed=True)["montant"].sum()
    s = s.sort_index()
    fig = px.line(x=s.index.astype(str), y=s.values, markers=True,
                  title="Évolution du chiffre d'affaires net par mois",
                  labels={"x": "Mois", "y": "CA net (£)"})
    fig.update_traces(line_color=COULEUR)
    if "2011-12" in s.index.astype(str):
        fig.add_annotation(x="2011-12", y=float(s.iloc[-1]), text="mois partiel<br>(données au 9/12)",
                           showarrow=True, arrowhead=2, ax=0, ay=-45)
    return fig


def fig_top_pays(df, n=10):
    """BARRES : pays qui rapportent le plus."""
    if df.empty:
        return _vide("Top pays")
    s = df.groupby("id_pays", observed=True)["montant"].sum().nlargest(n).sort_values()
    fig = px.bar(x=s.values, y=s.index.astype(str), orientation="h",
                 title=f"Top {n} des pays par CA net", labels={"x": "CA net (£)", "y": ""})
    fig.update_traces(marker_color=COULEUR_2)
    return fig


def fig_histogramme_paniers(df):
    """HISTOGRAMME : répartition du montant des factures (hors annulations)."""
    ventes = df[~df["est_annulation"]]
    if ventes.empty:
        return _vide("Répartition des montants de factures")
    par_facture = ventes.groupby("no_facture", observed=True)["montant"].sum()
    plafond = par_facture.quantile(0.99)
    visibles = par_facture[par_facture <= plafond]
    fig = px.histogram(x=visibles.values, nbins=50,
                       title=f"Répartition des montants de factures (99 % des factures, jusqu'à {plafond:,.0f} £)".replace(",", " "),
                       labels={"x": "Montant de la facture (£)", "y": "Nombre de factures"})
    fig.update_traces(marker_color=COULEUR)
    fig.update_layout(yaxis_title="Nombre de factures", bargap=0.05)
    fig.add_vline(x=float(par_facture.median()), line_dash="dash",
                  annotation_text=f"médiane {par_facture.median():,.0f} £".replace(",", " "))
    return fig


def fig_top_produits(df, n=10):
    """BARRES : produits les plus rentables (CA net : une commande annulée ne compte pas)."""
    if df.empty:
        return _vide("Top produits")
    s = df.groupby("description", observed=True)["montant"].sum().nlargest(n).sort_values()
    noms = [str(x)[:35] for x in s.index]
    fig = px.bar(x=s.values, y=noms, orientation="h",
                 title=f"Top {n} des produits par CA net", labels={"x": "CA net (£)", "y": ""})
    fig.update_traces(marker_color=COULEUR)
    return fig


def fig_jour_semaine(df):
    """BARRES : CA net par jour de la semaine."""
    if df.empty:
        return _vide("CA par jour de la semaine")
    s = df.groupby("nom_jour", observed=True)["montant"].sum().reindex(ORDRE_JOURS).fillna(0)
    fig = px.bar(x=s.index, y=s.values, title="CA net par jour de la semaine (aucune vente le samedi)",
                 labels={"x": "", "y": "CA net (£)"})
    fig.update_traces(marker_color=COULEUR_2)
    return fig

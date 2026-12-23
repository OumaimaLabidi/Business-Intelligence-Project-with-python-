"""Prévision d'une mesure de la table de faits (machine learning, partie D).
On prédit la valeur d'un jour à partir de l'historique des jours précédents.
Sans dépendance à Jupyter : réutilisable dans l'interface Streamlit."""
import psycopg2
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from sklearn.ensemble import RandomForestRegressor, HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

MESURES = {"Chiffre d'affaires net (£)": "montant", "Quantité vendue": "quantite"}
FEATURES = ["jour_semaine", "veille_rel", "sem_rel", "moy7_rel"]


def charger_serie(db, dbname, schema, mesure="montant"):
    """Série journalière de la mesure choisie, agrégée depuis l'entrepôt."""
    assert mesure in MESURES.values(), "mesure inconnue"
    conn = psycopg2.connect(dbname=dbname, **db)
    cur = conn.cursor()
    cur.execute(f"""SELECT t.date_complete, SUM(v.{mesure})
                    FROM {schema}.ventes v JOIN {schema}.temps t ON v.id_temps = t.id_temps
                    GROUP BY t.date_complete ORDER BY t.date_complete""")
    s = pd.DataFrame(cur.fetchall(), columns=["date", "valeur"])
    conn.close()
    s["date"] = pd.to_datetime(s["date"])
    s["valeur"] = s["valeur"].astype(float)
    return s.set_index("date")["valeur"]


def preparer_features(serie):
    """Construit les variables explicatives. TOUTES n'utilisent que le passé : pas de fuite d'information.
    On travaille sur les jours d'activité (il n'y a ni vente le samedi, ni pendant certaines fermetures)."""
    X = pd.DataFrame({"valeur": serie})
    X["jour_semaine"] = X.index.dayofweek + 1
    X["mois"] = X.index.month
    X["tendance"] = np.arange(len(X))                        # progression dans le temps
    X["veille"] = X["valeur"].shift(1)                       # dernier jour d'activité
    X["meme_jour_sem_prec"] = X["valeur"].reindex(X.index - pd.Timedelta(days=7)).values   # même jour, semaine d'avant
    X["moy_7j"] = X["valeur"].shift(1).rolling(7).mean()     # niveau récent
    X["moy_28j"] = X["valeur"].shift(1).rolling(28).mean()   # niveau de fond
    # Pas de même jour la semaine d'avant (fermeture, jour férié) : on retombe sur le niveau récent
    X["meme_jour_sem_prec"] = X["meme_jour_sem_prec"].fillna(X["moy_7j"])
    X = X.dropna(subset=["veille", "moy_7j", "moy_28j"])
    # Variables RELATIVES au niveau de fond : le modèle apprend la forme (quel jour, quel élan)
    # et non le niveau absolu, ce qui lui permet de suivre la hausse de fin d'année qu'il n'a jamais vue.
    X["veille_rel"] = X["veille"] / X["moy_28j"]
    X["sem_rel"] = X["meme_jour_sem_prec"] / X["moy_28j"]
    X["moy7_rel"] = X["moy_7j"] / X["moy_28j"]
    X["ratio"] = X["valeur"] / X["moy_28j"]                  # la cible apprise : valeur / niveau de fond
    return X


def _modeles():
    return {
        "Régression linéaire (Ridge)": make_pipeline(StandardScaler(), Ridge(alpha=10.0)),
        "Random Forest": RandomForestRegressor(n_estimators=300, min_samples_leaf=3, random_state=42),
        "Gradient Boosting": HistGradientBoostingRegressor(max_depth=3, learning_rate=0.05, max_iter=200, random_state=42),
    }


def _scores(reel, prevu):
    mae = float(np.mean(np.abs(reel - prevu)))
    rmse = float(np.sqrt(np.mean((reel - prevu) ** 2)))
    wape = float(np.sum(np.abs(reel - prevu)) / np.sum(np.abs(reel)))
    r2 = float(1 - np.sum((reel - prevu) ** 2) / np.sum((reel - reel.mean()) ** 2))
    return {"MAE": mae, "RMSE": rmse, "Erreur relative (WAPE)": wape, "R²": r2}


def entrainer_et_evaluer(serie, part_test=0.15):
    """Sépare chronologiquement (le futur sert de test), entraîne les modèles, compare à une référence simple."""
    X = preparer_features(serie)
    coupure = int(len(X) * (1 - part_test))
    train, test = X.iloc[:coupure], X.iloc[coupure:]

    resultats, predictions, modeles = {}, pd.DataFrame({"reel": test["valeur"]}), {}

    # Référence : « demain = moyenne des 7 derniers jours » (un modèle ML doit faire mieux)
    predictions["Référence (moyenne 7 j)"] = test["moy_7j"]
    resultats["Référence (moyenne 7 j)"] = _scores(test["valeur"].values, test["moy_7j"].values)

    for nom, modele in _modeles().items():
        modele.fit(train[FEATURES], train["ratio"])
        p = modele.predict(test[FEATURES]) * test["moy_28j"].values     # on revient à l'unité d'origine
        predictions[nom] = p
        resultats[nom] = _scores(test["valeur"].values, p)
        modeles[nom] = modele

    tableau = pd.DataFrame(resultats).T.sort_values("MAE")
    meilleur = next(n for n in tableau.index if n != "Référence (moyenne 7 j)")

    # Importance des variables du Random Forest (lisible par un non-spécialiste)
    rf = modeles["Random Forest"]
    importances = pd.Series(rf.feature_importances_, index=FEATURES).sort_values()

    return {"tableau": tableau, "predictions": predictions, "meilleur": meilleur, "modeles": modeles,
            "importances": importances, "train": train, "test": test,
            "date_coupure": test.index[0]}


def figure_prevision(res, nom_modele=None, titre="Valeurs réelles et valeurs prévues"):
    """Graphique : réel vs prévu sur la période de test."""
    nom = nom_modele or res["meilleur"]
    p = res["predictions"]
    fig = go.Figure()
    hist = res["train"]["valeur"].iloc[-40:]
    fig.add_scatter(x=hist.index, y=hist.values, name="Historique (entraînement)", line=dict(color="#BBBBBB"))
    fig.add_scatter(x=p.index, y=p["reel"], name="Réel", mode="lines+markers", line=dict(color="#6B4A3A"))
    fig.add_scatter(x=p.index, y=p[nom], name=f"Prévu : {nom}", mode="lines+markers", line=dict(color="#BE582B", dash="dash"))
    # Ligne verticale « début du test » : add_shape + add_annotation (add_vline plante avec une date sur certaines versions)
    coupure = str(res["date_coupure"].date())
    fig.add_shape(type="line", x0=coupure, x1=coupure, y0=0, y1=1, yref="paper", line=dict(dash="dot", color="#666666"))
    fig.add_annotation(x=coupure, y=1, yref="paper", text="début du test", showarrow=False, xanchor="left", yanchor="bottom")
    fig.update_layout(title=titre, xaxis_title="", yaxis_title="Valeur journalière")
    return fig

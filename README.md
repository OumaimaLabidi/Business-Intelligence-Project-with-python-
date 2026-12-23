# Projet LE&BI – Online Retail (Projet 7)

Chaîne BI complète : nettoyage → entrepôt PostgreSQL en étoile → ETL pygrametl → tableau de bord → OLAP → prévision, pilotée par une interface Streamlit.

## Contenu du dossier
| Fichier | Rôle |
|---|---|
| `app.py` | Interface Streamlit (8 pages) |
| `utils.py` | Connexion, aperçu des sources, historique, pipeline complet |
| `etl.py`, `dashboard.py`, `olap.py`, `ml.py` | Logique métier (générés par les notebooks 03 à 06) |
| `RetailDW.sql` | Script de création du Data Warehouse (généré par le notebook 02) |
| `online_retail_clean.csv` | Données nettoyées (généré par le notebook 01) |
| `01_` … `06_*.ipynb` | Notebooks de développement |

## Prérequis
- Python 3.11, PostgreSQL (port 5432) avec un utilisateur disposant des droits de création de base
- Source de données : Projet 7 (Online Retail)

## Installation
```
conda create -n bi python=3.11 -y
conda activate bi
pip install -r requirements.txt
```

## Préparer les données (une seule fois)
Exécuter dans JupyterLab, dans l'ordre : `01_exploration_nettoyage.ipynb` puis `02_creation_entrepot.ipynb` (ou laisser l'interface créer l'entrepôt avec `RetailDW.sql`), et `03` à `06` pour régénérer les modules `.py`.

## Lancement
Depuis un terminal, dans ce dossier (hors JupyterLab) :
```
streamlit run app.py
```
Puis : page 1 (saisir le mot de passe PostgreSQL, « Tester la connexion »), puis page 7 « Exécuter tout le processus ».

## Remarque
L'OLAP de l'interface utilise pandas (`olap.py`) ; la version atoti est présentée dans le notebook 05.

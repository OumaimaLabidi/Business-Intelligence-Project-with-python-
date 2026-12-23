# Online Retail: End-to-End Business Intelligence Project

A complete BI pipeline built with Python on online retail invoice data (December 2010 to December 2011): data cleaning, a PostgreSQL star-schema warehouse, ETL with pygrametl, a dashboard, OLAP analysis and sales forecasting, all driven from a Streamlit interface.

Academic project (LE&BI module, 3rd year LNBI) at the Institut Supérieur de Gestion de Tunis.

## Features

- **Data cleaning**: duplicates, non-product codes, invalid prices, unknown customers and cancellations.
- **Data warehouse**: star schema in PostgreSQL with one fact table and four dimensions.
- **ETL**: pygrametl loading with bulk `COPY` for the fact table. It can be re-run without creating duplicates.
- **Dashboard**: KPIs and Plotly charts, filtered by period, continent and customer type.
- **OLAP**: roll-up, drill-down, slice, dice and pivot with pandas, plus SQL `ROLLUP`/`CUBE` and an atoti cube in the notebook.
- **Forecasting**: daily net revenue or quantity sold, comparing Ridge, Random Forest and Gradient Boosting with a 7-day average baseline.
- **Interface**: a Streamlit app to run and monitor the whole process, with CSV and Excel exports.

## Data warehouse model

![Star schema](schema_etoile.png)

| Table | Content |
|---|---|
| `ventes` (fact) | One row per invoice line: quantity, unit price, amount (£), cancellation flag |
| `temps` | Day, month, quarter, year, weekday |
| `produit` | Stock code and description |
| `client` | Customer ID, identified or unknown |
| `pays` | Country and continent |

## Project structure

| File | Role |
|---|---|
| `01_exploration_nettoyage.ipynb` | Data exploration and cleaning |
| `02_creation_entrepot.ipynb` | Warehouse modelling and creation |
| `03_etl_pygrametl.ipynb` | ETL process |
| `04_dashboard.ipynb` | Dashboard |
| `05_olap.ipynb` | OLAP analysis |
| `06_prevision.ipynb` | Machine learning forecast |
| `app.py` | Streamlit interface (8 pages) |
| `etl.py`, `dashboard.py`, `olap.py`, `ml.py` | Business logic |
| `utils.py` | Connection, data preview, run history, full pipeline |
| `RetailDW.sql` | Warehouse creation script |

## Getting started

### Prerequisites

- Python 3.11
- PostgreSQL, with a user allowed to create databases
- The source file `Projet7.xlsx` (sheet *Online Retail*)

### Installation

```bash
git clone https://github.com/OumaimaLabidi/Business-Intelligence-Project-with-python-.git
cd Business-Intelligence-Project-with-python-
conda create -n bi python=3.11 -y
conda activate bi
pip install -r requirements.txt
```

### Prepare the data

Place `Projet7.xlsx` in the project folder, then run `01_exploration_nettoyage.ipynb` in JupyterLab. It creates `online_retail_clean.csv`.

In the notebooks, set your own PostgreSQL port and password before running them.

### Run the app

```bash
streamlit run app.py
```

1. On page **1. Configuration**, enter your PostgreSQL settings (the default port is 5432) and test the connection.
2. On page **7. Exécuter tout**, run the full process. It creates the warehouse if needed, runs the ETL and refreshes the dashboard.

The interface and notebooks are in French.

## Tools

Python, pandas, NumPy, PostgreSQL, psycopg2, pygrametl, Plotly, scikit-learn, atoti, Streamlit, JupyterLab.

## Notes

- The atoti section of notebook 05 needs an internet connection to check its licence.
- December 2011 is a partial month (data up to 9 December).

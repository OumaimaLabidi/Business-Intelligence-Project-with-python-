-- =====================================================================
-- Entrepôt de données : Online Retail (Projet 7)
-- Modèle en étoile : 1 table de faits (ventes) + 4 dimensions
-- À exécuter dans la base PostgreSQL "retail_dw"
-- =====================================================================
begin;

drop schema if exists retail_dw cascade;
create schema retail_dw;
set search_path to retail_dw;

-- ---------------------------------------------------------------------
-- DIMENSIONS
-- ---------------------------------------------------------------------
create table temps (
    id_temps      int          primary key,   -- format AAAAMMJJ, ex : 20110315
    date_complete date         not null,
    jour          int          not null,      -- 1 à 31
    mois          int          not null,      -- 1 à 12
    nom_mois      varchar(15)  not null,
    trimestre     int          not null,      -- 1 à 4
    annee         int          not null,
    annee_mois    varchar(7)   not null,      -- ex : 2011-03 (pratique pour trier)
    jour_semaine  int          not null,      -- 1 = lundi ... 7 = dimanche
    nom_jour      varchar(15)  not null
);

create table produit (
    id_produit   varchar(20)  primary key,    -- StockCode
    description  varchar(255) not null
);

create table client (
    id_client    varchar(20)  primary key,    -- CustomerID ou 'INCONNU'
    type_client  varchar(15)  not null        -- 'Identifié' ou 'Inconnu'
);

create table pays (
    id_pays      varchar(50)  primary key,    -- nom du pays (Country)
    continent    varchar(20)  not null
);

-- ---------------------------------------------------------------------
-- TABLE DES FAITS : une ligne = une ligne de facture
-- ---------------------------------------------------------------------
create table ventes (
    id_vente        bigserial     primary key,
    no_facture      varchar(20)   not null,    -- dimension dégénérée (InvoiceNo)
    id_temps        int           not null references temps(id_temps),
    id_produit      varchar(20)   not null references produit(id_produit),
    id_client       varchar(20)   not null references client(id_client),
    id_pays         varchar(50)   not null references pays(id_pays),
    quantite        int           not null,
    prix_unitaire   numeric(10,2) not null,
    montant         numeric(12,2) not null,    -- quantite x prix_unitaire
    est_annulation  boolean       not null
);

-- Index sur les clés étrangères (accélère les jointures et l'OLAP)
create index idx_ventes_temps   on ventes(id_temps);
create index idx_ventes_produit on ventes(id_produit);
create index idx_ventes_client  on ventes(id_client);
create index idx_ventes_pays    on ventes(id_pays);
create index idx_ventes_facture on ventes(no_facture);

-- ---------------------------------------------------------------------
-- MÉTADONNÉES (descriptions visibles dans pgAdmin et exportables)
-- ---------------------------------------------------------------------
comment on table temps   is 'Dimension temps, granularité jour';
comment on table produit is 'Dimension produit (articles vendus)';
comment on table client  is 'Dimension client (identifié ou inconnu)';
comment on table pays    is 'Dimension pays de la facture';
comment on table ventes  is 'Table des faits : une ligne de facture';

comment on column temps.id_temps      is 'Clé primaire, date au format AAAAMMJJ';
comment on column temps.date_complete is 'Date calendaire';
comment on column temps.jour          is 'Jour du mois (1 à 31)';
comment on column temps.mois          is 'Numéro du mois (1 à 12)';
comment on column temps.nom_mois      is 'Nom du mois';
comment on column temps.trimestre     is 'Trimestre (1 à 4)';
comment on column temps.annee         is 'Année';
comment on column temps.annee_mois    is 'Année et mois, format AAAA-MM';
comment on column temps.jour_semaine  is 'Jour de la semaine (1 = lundi, 7 = dimanche)';
comment on column temps.nom_jour      is 'Nom du jour de la semaine';

comment on column produit.id_produit  is 'Clé primaire, code article (StockCode)';
comment on column produit.description is 'Désignation de l''article';

comment on column client.id_client    is 'Clé primaire, numéro client (CustomerID) ou INCONNU';
comment on column client.type_client  is 'Identifié si le client a un numéro, Inconnu sinon';

comment on column pays.id_pays        is 'Clé primaire, nom du pays de la facture';
comment on column pays.continent      is 'Continent du pays';

comment on column ventes.id_vente       is 'Clé primaire technique (auto-incrément)';
comment on column ventes.no_facture     is 'Numéro de facture (dimension dégénérée), préfixe C si annulation';
comment on column ventes.id_temps       is 'Clé étrangère vers temps';
comment on column ventes.id_produit     is 'Clé étrangère vers produit';
comment on column ventes.id_client      is 'Clé étrangère vers client';
comment on column ventes.id_pays        is 'Clé étrangère vers pays';
comment on column ventes.quantite       is 'Mesure : quantité vendue (négative si annulation)';
comment on column ventes.prix_unitaire  is 'Mesure : prix unitaire en livres sterling';
comment on column ventes.montant        is 'Mesure : quantité x prix unitaire (négatif si annulation)';
comment on column ventes.est_annulation is 'Vrai si la ligne appartient à une facture d''annulation';

commit;

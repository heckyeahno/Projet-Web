
# Projet-Web
# PlasmidForge

Application web de préparation et de simulation de campagnes d'assemblage de
plasmides par MoClo et Golden Gate. Elle sert d'interface à l'outil en ligne
de commande InSillyClo : on y dépose un template de campagne rempli, on
choisit les plasmides d'entrée, et l'application calcule les plasmides
produits, les volumes de dilution et les gels de contrôle attendus.

Projet de l'UE Projet Web, M2 BIBS-IA, Université Paris-Saclay.

## Membres du groupe

- Abderrahim Toumi
- Clément Marzook-Aprohim
- Arthur Borges
- Stéphane Ding
- Ziyan Li

Dépôt : https://github.com/toumiab02-wq/Projet-Web

## Prérequis

- Python 3.12 ou plus récent
- Git
- Un système Debian ou Ubuntu, directement ou via WSL sous Windows

InSillyClo utilise la bibliothèque `pycairo`, qui se compile à l'installation
et réclame les paquets de développement de Cairo. Il faut les installer
**avant** tout le reste, sans quoi `pip install` échoue :

```bash
sudo apt install -y build-essential pkg-config libcairo2-dev python3-dev
```

Aucun serveur de base de données n'est nécessaire : l'application utilise
SQLite, fourni avec Python.

## Installation

```bash
git clone https://github.com/toumiab02-wq/Projet-Web.git
cd Projet-Web
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Si  l'invite affiche `(base)`, un environnement conda est actif et entre en
conflit avec le `.venv`. Lancez `conda deactivate` avant d'activer celui du
projet.

## Mise en route

```bash
python manage.py migrate
python manage.py createsuperuser
python manage.py import_public_data
python manage.py runserver
```

- `migrate` crée les tables de la base.
- `createsuperuser` crée un compte administrateur (identifiant : une adresse
  email).
- `import_public_data` charge les collections publiques de plasmides, leurs
  annotations, le template de campagne public et les tables de correspondance.
  La commande est idempotente : on peut la relancer sans créer de doublons.

Le site est alors accessible sur http://localhost:8000 et l'administration
Django sur http://localhost:8000/admin.

## Utilisation

1. **Récupérer un template.** Menu *Templates*, puis télécharger
   `Campaign_display_L1`. C'est un fichier xlsx décrivant la campagne : une
   ligne par plasmide à produire, et les parties d'entrée à assembler.
2. **Le remplir** dans un tableur, hors de l'application.
3. **Lancer la simulation.** Menu *Nouvelle simulation*. Trois champs sont
   obligatoires : le template rempli, une ou plusieurs collections de
   plasmides, une ou plusieurs tables de correspondance. Les paramètres
   optionnels — enzymes de restriction, amorces PCR, concentrations et
   dilutions — sont transmis tels quels à InSillyClo. Renseigner au moins une
   enzyme, par exemple `BsaI`, pour obtenir les gels digérés.
4. **Lire les résultats.** La page de détail affiche le statut, les paramètres
   utilisés, les gels simulés, et propose deux téléchargements : l'archive
   complète des résultats, et les seuls plasmides produits au format GenBank.

## Montée en charge

```bash
python manage.py generate_bulk_data
```

Options : `--collections`, `--templates`, `--reset`. Pour revenir à l'état
initial :

```bash
python manage.py generate_bulk_data --reset --collections 0 --templates 0
```

## Tests

```bash
python manage.py test
```

## Jeu de données

Le dossier `data/` contient les données fournies avec le sujet :

- `pYTK/`, `pYS/`, `pMYTK/`, `pMISC/` : séquences de plasmides au format GenBank
- `Simple_assembly/`, `Typed_assembly/` : exemples de campagnes et tables de
  correspondance

## Structure du projet

- `accounts/` : utilisatrices et authentification
- `plasmids/` : plasmides, annotations, collections et tables de correspondance
- `campaigns/` : templates de campagne, simulations et gels
- `plasmidforge/` : configuration du projet

## Documents

- `rapport-projet-web.docx` : documentation technique et retour d'expérience

## Fonctionnalités

La liste des fonctionnalités, réalisées comme abandonnées, est tenue dans les
[issues du dépôt](https://github.com/toumiab02-wq/Projet-Web/issues?q=is%3Aissue).

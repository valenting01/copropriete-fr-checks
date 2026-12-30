# copropriete-fr-checks

Outils Python pour convertir et auditer les comptes d'une copropriété française
à partir d'un grand livre Copromatic.

## Contenu

| Fichier | Rôle |
| --- | --- |
| `convert_fec.py` | Convertit un grand livre Copromatic (`.xlsx`) au format FEC (fichier des écritures comptables). |
| `audit_fec.py` | Audite un FEC de copropriété : trésorerie réelle, engagements, impayés, travaux hors budget, etc. |

## Prérequis

- Python 3.9+
- Dépendances :

```bash
pip install openpyxl pandas
```

## Utilisation

### 1. Convertir un grand livre en FEC

```bash
python convert_fec.py grand_livre.xlsx [sortie.txt]
```

- `grand_livre.xlsx` : export du grand livre Copromatic.
- `sortie.txt` : fichier FEC généré (par défaut `FEC_grand_livre.txt`).

Le script :

- mappe les journaux Copromatic vers les codes FEC (`AN`, `AC`, `BQ`, `OD`, …) ;
- regroupe les écritures par pièce équilibrée (ou par date + journal si la pièce est déséquilibrée) ;
- scinde les lignes portant à la fois un débit et un crédit ;
- vérifie l'équilibre global débit/crédit et échoue si le fichier est déséquilibré.

Attention : Le fichier exporté par Copromatic est en xls, faite un enregistrement en xlsx avant.
Il faut que je vois pour changer la bibliothèque afin de permettre une lecture native pour ceux qui n'ont pas Windows.

### 2. Auditer un FEC

```bash
python audit_fec.py
```

Par défaut le script lit `FEC_2026_2027.txt` et demande une date d'arrêté
(`JJ/MM/AAAA`, ou Entrée pour tout le fichier). Pour l'utiliser sur un autre
fichier, modifiez l'appel dans le bloc `if __name__ == "__main__":` ou appelez
la fonction directement :

```python
from audit_fec import auditer_fec_copropriete

auditer_fec_copropriete("mon_fec.txt", date_arrete="31/12/2026")
```

Le rapport couvre notamment :

1. Trésorerie réelle en banque (classe 5)
2. Engagements et fonds bloqués (fonds ALUR, enveloppes travaux, dettes, trop-perçus)
3. Trésorerie nette libre disponible
4. Simulation d'atterrissage avec rentrées potentielles
5. Impayés copropriétaires et avances de trésorerie
6. Fournisseurs débiteurs
7. A-nouveaux fournisseurs non soldés
8. Comptes d'attente, fiscaux, divers et sinistres
9. Indemnités d'assurance (713/714)
10. Enveloppes de travaux hors budget (102/702 vs 67)
11. Suivi du budget courant (701 vs 60–66)

## Licence

Ce projet est distribué sous licence GNU GPL v3 — voir [LICENSE](LICENSE).

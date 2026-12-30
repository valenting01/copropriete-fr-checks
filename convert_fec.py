#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Convertit un grand livre Copromatic (.xlsx) au format FEC (fichier des ecritures comptables).

Usage:
    python convert_fec.py grand_livre.xlsx [sortie.txt]
"""

import sys
from collections import OrderedDict
from datetime import datetime

import openpyxl

# Journal Copromatic -> (code FEC, libelle FEC)
JOURNAUX = {
    "Syst.": ("AN", "Journal des a-nouveaux"),
    "Fac.": ("AC", "Journal des achats"),
    "Rég.": ("OD", "Operations diverses"),
    "Règ.": ("BQ", "Journal de banque"),
    "ADF.": ("AD", "Journal des appels de fonds"),
    "Enc.": ("EN", "Journal des encaissements"),
    "Mut.": ("MU", "Journal des mutations"),
    "F.N.P.": ("FN", "Journal des factures non parvenues"),
    "OD": ("OD", "Operations diverses"),
    "Dép.": ("DE", "Journal des depots"),
    "Déc.": ("OD", "Operations diverses"),
    "Clo.": ("OD", "Operations diverses"),
    "C.C.A.": ("OD", "Operations diverses"),
    "Prod.": ("BQ", "Journal de banque"),
    "Trans.": ("BQ", "Journal de banque"),
}

ENTETE = [
    "JournalCode", "JournalLib", "EcritureNum", "EcritureDate",
    "CompteNum", "CompteLib", "CompAuxNum", "CompAuxLib",
    "PieceRef", "PieceDate", "EcritureLib",
    "Debit", "Credit", "EcritureLet", "DateLet", "ValidDate",
    "Montantdevise", "Idevise",
]


def est_ligne_total(libelle):
    l = libelle.strip()
    return (
        l in ("Total", "TOTAUX")
        or l.startswith("Total ")
        or l.startswith("Total sous-classe")
        or l.startswith("Total classe")
    )


def decouper_libelle(libelle):
    """'Fac.\\n    \\nORONA 2604...' -> ('Fac.', 'ORONA 2604...')"""
    morceaux = [m.strip() for m in str(libelle).split("\n") if m.strip()]
    if not morceaux:
        return "", ""
    return morceaux[0], " ".join(morceaux[1:]) if len(morceaux) > 1 else morceaux[0]


def montant(valeur):
    """Formate un montant au format FEC (2 decimales, virgule)."""
    if valeur is None:
        return "0,00"
    return f"{float(valeur):.2f}".replace(".", ",")


def lire_grand_livre(chemin):
    wb = openpyxl.load_workbook(chemin, data_only=True)
    ws = wb.active
    lignes = []
    compte = None
    compte_lib = None

    for ligne in ws.iter_rows(min_row=2, values_only=True):
        date, libelle, debit, credit = ligne[0], ligne[1], ligne[2], ligne[3]

        # Ligne d'en-tete de compte : la date est en fait le numero de compte
        if isinstance(date, str):
            compte = date.strip()
            compte_lib = (libelle or "").strip()
            continue

        if date is None or not libelle:
            continue
        if est_ligne_total(str(libelle)):
            continue
        if compte is None:
            continue

        journal, texte = decouper_libelle(libelle)
        # Certaines lignes n'ont pas de prefixe de journal : le libelle complet
        # commence directement par "Decompte ...". Ce sont des decomptes.
        if journal.startswith("Décompte"):
            journal, texte = "Déc.", journal
        # Copromatic exporte les clotures de comptes de travaux dans le journal
        # des a-nouveaux : ce sont des operations diverses.
        if journal == "Syst." and texte.startswith("Cloture du compte travaux"):
            journal = "OD"
        lignes.append({
            "date": date,
            "journal": journal,
            "texte": texte,
            "compte": compte,
            "compte_lib": compte_lib,
            "debit": float(debit or 0),
            "credit": float(credit or 0),
        })
    return lignes


def construire_ecritures(lignes):
    """Regroupe par piece (date, journal, texte) si elle est equilibree.

    Les pieces desequilibrees (contreparties libellees differemment par
    Copromatic) sont regroupees par (date, journal), seul niveau toujours
    equilibre.
    """
    pieces = OrderedDict()
    for l in lignes:
        cle = (l["date"].date(), l["journal"], l["texte"])
        pieces.setdefault(cle, []).append(l)

    groupes = OrderedDict()
    for (date, journal, texte), lignes_piece in pieces.items():
        d = sum(l["debit"] for l in lignes_piece)
        c = sum(l["credit"] for l in lignes_piece)
        if abs(d - c) <= 0.005:
            cle = (date, journal, texte)
        else:
            cle = (date, journal, None)
        groupes.setdefault(cle, []).extend(lignes_piece)
    return groupes


def generer_fec(lignes, chemin_sortie):
    groupes = construire_ecritures(lignes)
    # Le FEC doit etre trie par journal puis par numero d'ecriture.
    groupes = OrderedDict(sorted(
        groupes.items(),
        key=lambda kv: (JOURNAUX.get(kv[0][1], ("OD", ""))[0], kv[0][0]),
    ))
    compteurs = {}
    sortie = ["\t".join(ENTETE)]
    total_debit = 0.0
    total_credit = 0.0

    for (date, journal, _texte), lignes_groupe in groupes.items():
        code, lib_journal = JOURNAUX.get(journal, ("OD", "Operations diverses"))
        compteurs[code] = compteurs.get(code, 0) + 1
        num = f"{code}-{compteurs[code]:05d}"
        date_fec = date.strftime("%Y%m%d")

        # Controle d'equilibre de l'ecriture
        d = sum(l["debit"] for l in lignes_groupe)
        c = sum(l["credit"] for l in lignes_groupe)
        if abs(d - c) > 0.005:
            raise ValueError(
                f"Ecriture desequilibree le {date_fec} journal {code}: "
                f"debit={d:.2f} credit={c:.2f}"
            )

        for l in lignes_groupe:
            # Les comptes Copromatic sont deja nominatifs (ex. 40100003 =
            # fournisseur 0003) : pas de compte auxiliaire a renseigner.
            compte_num = l["compte"].replace(" ", "")

            # Une ligne Copromatic peut porter a la fois un debit et un credit :
            # on la scinde en deux lignes FEC pour rester au format standard.
            montants = []
            if l["debit"]:
                montants.append((l["debit"], 0.0))
            if l["credit"]:
                montants.append((0.0, l["credit"]))
            if not montants:
                montants.append((0.0, 0.0))

            # Ligne neutre (debit = credit sur le meme compte) : mouvement
            # interne sans effet sur les soldes, signale par un tag.
            neutre = l["debit"] and l["credit"] and abs(l["debit"] - l["credit"]) < 0.005
            texte = ("[NEUTRE] " + l["texte"]) if neutre else l["texte"]

            for deb, cre in montants:
                total_debit += deb
                total_credit += cre
                sortie.append("\t".join([
                    code,
                    lib_journal,
                    num,
                    date_fec,
                    compte_num,
                    l["compte_lib"] or "",
                    "",
                    "",
                    texte[:100],
                    date_fec,
                    texte[:100],
                    montant(deb),
                    montant(cre),
                    "", "", "",
                    "", "",
                ]))

    if abs(total_debit - total_credit) > 0.005:
        raise ValueError(
            f"Fichier desequilibre: debit={total_debit:.2f} credit={total_credit:.2f}"
        )

    with open(chemin_sortie, "w", encoding="utf-8", newline="") as f:
        f.write("\r\n".join(sortie) + "\r\n")

    return len(sortie) - 1, total_debit, total_credit


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    source = sys.argv[1]
    sortie = sys.argv[2] if len(sys.argv) > 2 else "FEC_grand_livre.txt"

    lignes = lire_grand_livre(source)
    nb, td, tc = generer_fec(lignes, sortie)
    print(f"FEC genere : {sortie}")
    print(f"Lignes      : {nb}")
    print(f"Total debit : {td:.2f}")
    print(f"Total credit: {tc:.2f}")


if __name__ == "__main__":
    main()

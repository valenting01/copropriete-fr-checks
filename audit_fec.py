import pandas as pd

def auditer_fec_copropriete(chemin_fichier, date_arrete=None, exclure_cloture=True):
    with open(chemin_fichier, 'r', encoding='utf-8-sig', errors='replace') as f:
        premiere_ligne = f.readline()
        separateur = '\t' if '\t' in premiere_ligne else ';'

    df = pd.read_csv(
        chemin_fichier,
        sep=separateur,
        dtype={'CompteNum': str, 'CompAuxNum': str, 'JournalCode': str, 'EcritureDate': str},
        encoding='utf-8-sig'
    )

    # Conversion de la date d'ecriture (format standard FEC : AAAAMMJJ ou JJ/MM/AAAA)
    df['Date_Obj'] = pd.to_datetime(df['EcritureDate'].str.strip(), format='mixed', dayfirst=True)

    # 1. Filtre sur la date d'arrete si renseignee
    if date_arrete:
        date_limite = pd.to_datetime(date_arrete, dayfirst=True)
        df = df[df['Date_Obj'] <= date_limite].copy()

    # 2. Exclusion des ecritures automatiques de fermeture de bilan ('Cloture Exercice...')
    if exclure_cloture:
        mask_clo = (
            df['JournalCode'].str.upper().str.startswith('CLO', na=False) |
            df['EcritureLib'].str.lower().str.contains('cloture exercice|clôture exercice', na=False)
        )
        df = df[~mask_clo].copy()

    for col in ['Debit', 'Credit']:
        df[col] = (
            df[col].astype(str)
            .str.replace(',', '.', regex=False)
            .str.replace(' ', '', regex=False)
            .astype(float)
        )

    df['CompteNum'] = df['CompteNum'].str.strip()
    df['CompteLib'] = df['CompteLib'].fillna('').str.strip() if 'CompteLib' in df.columns else ''
    df['CompAuxNum'] = df['CompAuxNum'].fillna('').str.strip() if 'CompAuxNum' in df.columns else ''
    df['CompAuxLib'] = df['CompAuxLib'].fillna('').str.strip() if 'CompAuxLib' in df.columns else ''
    df['JournalCode'] = df['JournalCode'].fillna('').str.strip() if 'JournalCode' in df.columns else ''
    df['EcritureLib'] = df['EcritureLib'].fillna('').str.strip() if 'EcritureLib' in df.columns else ''

    df['Tiers_ID'] = df.apply(
        lambda r: f"{r['CompteNum']} - {r['CompAuxNum']} ({r['CompAuxLib']})" if r['CompAuxNum'] != '' else f"{r['CompteNum']} ({r['CompteLib']})",
        axis=1
    )

    bal_compte = df.groupby('CompteNum')[['Debit', 'Credit']].sum().reset_index()
    bal_compte['Solde_Debiteur'] = (bal_compte['Debit'] - bal_compte['Credit']).clip(lower=0)
    bal_compte['Solde_Crediteur'] = (bal_compte['Credit'] - bal_compte['Debit']).clip(lower=0)
    bal_compte['Solde_Net'] = bal_compte['Debit'] - bal_compte['Credit']

    bal_tiers = df.groupby(['CompteNum', 'Tiers_ID'])[['Debit', 'Credit']].sum().reset_index()
    bal_tiers['Solde_Debiteur'] = (bal_tiers['Debit'] - bal_tiers['Credit']).clip(lower=0)
    bal_tiers['Solde_Crediteur'] = (bal_tiers['Credit'] - bal_tiers['Debit']).clip(lower=0)

    # PARTIE 1 : TRESORERIE & ENGAGEMENTS
    treso_totale = bal_compte[bal_compte['CompteNum'].str.startswith(('50', '51', '53'))]['Solde_Net'].sum()
    fonds_alur = bal_tiers[bal_tiers['CompteNum'].str.startswith('105')]['Solde_Crediteur'].sum()
    avances_treso = bal_tiers[bal_tiers['CompteNum'].str.startswith('103')]['Solde_Crediteur'].sum()
    dettes_fournisseurs = bal_tiers[bal_tiers['CompteNum'].str.startswith(('401', '408'))]['Solde_Crediteur'].sum()
    dettes_sociales_fiscales = bal_tiers[bal_tiers['CompteNum'].str.startswith(('42', '43', '44'))]['Solde_Crediteur'].sum()
    dettes_diverses_46 = bal_tiers[bal_tiers['CompteNum'].str.startswith('46')]['Solde_Crediteur'].sum()

    # Calcul des enveloppes travaux non consommees (Provisions 102/702 - Depenses 67)
    provisions_travaux = bal_compte[bal_compte['CompteNum'].str.startswith(('102', '702'))]['Credit'].sum()
    annulations_travaux = bal_compte[bal_compte['CompteNum'].str.startswith(('102', '702'))]['Debit'].sum()
    net_appele_travaux = provisions_travaux - annulations_travaux

    depenses_travaux = bal_compte[bal_compte['CompteNum'].str.startswith('67')]['Debit'].sum()
    avoirs_travaux = bal_compte[bal_compte['CompteNum'].str.startswith('67')]['Credit'].sum()
    net_depense_travaux = depenses_travaux - avoirs_travaux

    reliquat_travaux_reserve = max(0.0, net_appele_travaux - net_depense_travaux)

    # Coproprietaires (450)
    df_450 = df[df['CompteNum'].str.startswith('450')].copy()
    if not df_450.empty:
        bal_450 = df_450.groupby('Tiers_ID')[['Debit', 'Credit']].sum()
        impayes_copros = (bal_450['Debit'] - bal_450['Credit']).clip(lower=0).sum()
        trop_percus_copros = (bal_450['Credit'] - bal_450['Debit']).clip(lower=0).sum()
    else:
        impayes_copros = 0.0
        trop_percus_copros = 0.0
        
    # Solde du budget courant non consomme a date (Appels 701 - Charges courantes 60 a 66)
    appels_courants = bal_compte[bal_compte['CompteNum'].str.startswith('701')]['Credit'].sum() - bal_compte[bal_compte['CompteNum'].str.startswith('701')]['Debit'].sum()
    charges_courantes = bal_compte[bal_compte['CompteNum'].str.startswith(('60', '61', '62', '63', '64', '65', '66'))]['Debit'].sum() - bal_compte[bal_compte['CompteNum'].str.startswith(('60', '61', '62', '63', '64', '65', '66'))]['Credit'].sum()
    reliquat_budget_courant = max(0.0, appels_courants - charges_courantes)

    tresorerie_engagee = (
        fonds_alur +
        reliquat_travaux_reserve +
        reliquat_budget_courant +
        dettes_fournisseurs +
        dettes_sociales_fiscales +
        dettes_diverses_46 +
        trop_percus_copros
    )
    tresorerie_nette_libre = treso_totale - tresorerie_engagee

    titre_date = f"AU {date_arrete}" if date_arrete else "(COMPLET)"
    print("=" * 80)
    print(f"          RAPPORT D'AUDIT COPROPRIETE {titre_date}")
    print("=" * 80)
    print(f"1. TRESORERIE REELLE EN BANQUE (Classe 5)        : {treso_totale:>12.2f} EUR")
    print("-" * 80)
    print("2. ENGAGEMENTS & FONDS BLOQUES :")
    print(f"   - Fonds travaux ALUR (105)                   : {fonds_alur:>12.2f} EUR")
    print(f"   - Reliquat enveloppes travaux (102/702 - 67) : {reliquat_travaux_reserve:>12.2f} EUR")
    print(f"   - Reliquat budget courant (701 - 60 a 66)     : {reliquat_budget_courant:>12.2f} EUR")
    print(f"   - Dettes fournisseurs & FNP (401/408)        : {dettes_fournisseurs:>12.2f} EUR")
    fourn_crediteurs = bal_tiers[
        bal_tiers['CompteNum'].str.startswith(('401', '408')) & (bal_tiers['Solde_Crediteur'] > 0.01)
    ].sort_values(by='Solde_Crediteur', ascending=False)
    for _, r in fourn_crediteurs.iterrows():
        print(f"       * {r['Tiers_ID'][:50]:<50} : {r['Solde_Crediteur']:>10.2f} EUR")
    print(f"   - Dettes sociales & fiscales (42/43/44)      : {dettes_sociales_fiscales:>12.2f} EUR")
    print(f"   - Crediteurs divers (46 Cr.)                 : {dettes_diverses_46:>12.2f} EUR")
    print(f"   - Trop-percus coproprietaires (450 Cr.)      : {trop_percus_copros:>12.2f} EUR")
    print(f"   TOTAL DES ENGAGEMENTS                        : {tresorerie_engagee:>12.2f} EUR")
    print("-" * 80)
    print(f"3. TRESORERIE NETTE LIBRE DISPONIBLE            : {tresorerie_nette_libre:>12.2f} EUR")
    print("=" * 80)

    if tresorerie_nette_libre < 0:
        print("ALERTE TRESORERIE : Tresorerie nette negative ! Le syndic utilise")
        print("le fonds ALUR, les enveloppes travaux ou les avances pour le courant.")
    else:
        print("OK TRESORERIE SAINE : La banque couvre tous les fonds reserves et dettes.")
    
    # SIMULATION DES RENTREES D'ARGENT POTENTIELLES (PROJECTION DE TRESORERIE)
    sinistres_total_475 = bal_tiers[bal_tiers['CompteNum'].str.startswith('475')]['Solde_Debiteur'].sum()
    deja_encaisse_713 = bal_tiers[bal_tiers['CompteNum'].str.startswith(('713', '714'))]['Solde_Crediteur'].sum()
    sinistres_a_recevoir = max(0.0, sinistres_total_475 - deja_encaisse_713)
    creances_463 = bal_tiers[bal_tiers['CompteNum'].str.startswith('463')]['Solde_Debiteur'].sum()

    sim_apres_appels = tresorerie_nette_libre + impayes_copros
    sim_apres_sinistres = sim_apres_appels + sinistres_a_recevoir
    sim_optimiste_totale = sim_apres_sinistres + creances_463

    print("\n" + "=" * 80)
    print("3 BIS. SIMULATION D'ATTERRISSAGE (AVEC RENTREES D'ARGENT POTENTIELLES) :")
    print("=" * 80)
    print(f"   Base : Tresorerie nette libre actuelle          : {tresorerie_nette_libre:>12.2f} EUR")
    print(f"   + 100% encaissement appels/impayes (450 Deb.)   : {+impayes_copros:>12.2f} EUR")
    print(f"   => Solde apres appels coproprietaires           : {sim_apres_appels:>12.2f} EUR")
    print(f"   + Remboursement sinistres en attente (475 net)  : {+sinistres_a_recevoir:>12.2f} EUR")
    print(f"   => Solde apres indemnites d'assurance           : {sim_apres_sinistres:>12.2f} EUR")
    print(f"   + Recouvrement anciens copros / divers (463)    : {+creances_463:>12.2f} EUR")
    print(f"   => SOLDE MAXIMAL OPTIMISTE                      : {sim_optimiste_totale:>12.2f} EUR")
    
    print("\n" + "=" * 80)
    print("4. ANALYSE DES IMPAYES COPROPRIETAIRES & AVANCES")
    print("=" * 80)
    print(f"   - Total des impayes coproprietaires (450 Deb.): {impayes_copros:>12.2f} EUR")
    print(f"   - Avances de tresorerie votees (103)          : {avances_treso:>12.2f} EUR")
    if impayes_copros > avances_treso:
        print("ATTENTION : Les impayes depassent les avances de tresorerie (103).")
        if not df_450.empty:
            bal_450_det = df_450.groupby('Tiers_ID')[['Debit', 'Credit']].sum().reset_index()
            bal_450_det['Solde_Deb'] = bal_450_det['Debit'] - bal_450_det['Credit']
            debiteurs_450 = bal_450_det[bal_450_det['Solde_Deb'] > 0.01].sort_values(by='Solde_Deb', ascending=False)
            if not debiteurs_450.empty:
                print("\n   Detail des coproprietaires debiteurs (du plus eleve au plus faible) :")
                for _, r in debiteurs_450.iterrows():
                    print(f"   * {r['Tiers_ID'][:55]:<55} : {r['Solde_Deb']:>10.2f} EUR")

    print("\n" + "=" * 80)
    print("5. FOURNISSEURS DEBITEURS (Doubles paiements, acomptes, avoirs)")
    print("=" * 80)
    fourn_debiteurs = bal_tiers[
        bal_tiers['CompteNum'].str.startswith(('401', '408', '409')) & (bal_tiers['Solde_Debiteur'] > 0.01)
    ]
    if fourn_debiteurs.empty:
        print("   OK Aucun fournisseur debiteur detecte.")
    else:
        for _, row in fourn_debiteurs.iterrows():
            print(f"   - {row['Tiers_ID']:<55} : {row['Solde_Debiteur']:>10.2f} EUR")

    print("\n" + "=" * 80)
    print("6. COMPTES FOURNISSEURS AVEC A-NOUVEAUX TOUJOURS OUVERTS")
    print("=" * 80)
    mask_an = (
        df['JournalCode'].str.upper().str.contains('AN|OUV|RAN', na=False) |
        df['EcritureLib'].str.lower().str.contains('nouveau|report', na=False)
    )
    df_fourn = df[df['CompteNum'].str.startswith(('401', '408'))].copy()
    if not df_fourn.empty:
        an_fourn = df_fourn[mask_an].groupby('Tiers_ID')[['Debit', 'Credit']].sum()
        an_fourn['Solde_AN'] = an_fourn['Credit'] - an_fourn['Debit']
        fin_fourn = df_fourn.groupby('Tiers_ID')[['Debit', 'Credit']].sum()
        fin_fourn['Solde_Final'] = fin_fourn['Credit'] - fin_fourn['Debit']
        comparaison_an = an_fourn.join(fin_fourn['Solde_Final'])
        an_non_soldes = comparaison_an[(comparaison_an['Solde_AN'].abs() > 0.01) & (comparaison_an['Solde_Final'].abs() > 0.01)]
        if an_non_soldes.empty:
            print("   OK Tous les a-nouveaux fournisseurs ont ete soldes.")
        else:
            print(f"   {'Fournisseur':<50} | {'A-Nouveau':>11} | {'Solde Fin':>11}")
            print("   " + "-" * 76)
            for tiers, row in an_non_soldes.iterrows():
                print(f"   - {tiers[:46]:<46} | {row['Solde_AN']:>10.2f} | {row['Solde_Final']:>10.2f}")

    print("\n" + "=" * 80)
    print("7. COMPTES D'ATTENTE, FISCAUX, DIVERS & SINISTRES DEBITEURS (44 / 46 / 47)")
    print("=" * 80)
    attente_deb = bal_tiers[
        bal_tiers['CompteNum'].str.startswith(('44', '46', '47')) & (bal_tiers['Solde_Debiteur'] > 0.01)
    ]
    if attente_deb.empty:
        print("   OK Aucun compte d'attente, divers ou fiscal debiteur.")
    else:
        total_attente = 0.0
        for _, row in attente_deb.iterrows():
            print(f"   - {row['Tiers_ID']:<55} : {row['Solde_Debiteur']:>10.2f} EUR")
            total_attente += row['Solde_Debiteur']
        print("-" * 80)
        print(f"   TOTAL EN ATTENTE / DIVERS / SINISTRES            : {total_attente:>12.2f} EUR")

    print("\n" + "=" * 80)
    print("8. INDEMNITES D'ASSURANCE & PRODUITS EXCEPTIONNELS (713 / 714)")
    print("=" * 80)
    produits_assur = bal_tiers[
        bal_tiers['CompteNum'].str.startswith(('713', '714')) & (bal_tiers['Solde_Crediteur'] > 0.01)
    ]
    sinistres_475 = attente_deb[attente_deb['CompteNum'].str.startswith('475')]
    if produits_assur.empty:
        print("   OK Aucune indemnite d'assurance isolee en classe 713/714.")
    else:
        for _, row in produits_assur.iterrows():
            montant_713 = row['Solde_Crediteur']
            print(f"   - {row['Tiers_ID']:<55} : {montant_713:>10.2f} EUR (Credit)")
            match = sinistres_475[(sinistres_475['Solde_Debiteur'] - montant_713).abs() < 0.02]
            if not match.empty:
                for _, m_row in match.iterrows():
                    print(f"     -> CORRESPONDANCE TROUVEE : Solde le sinistre {m_row['Tiers_ID']} !")

    print("\n" + "=" * 80)
    print("9. AUDIT DES ENVELOPPES DE TRAVAUX HORS BUDGET (102/702 vs 67)")
    print("=" * 80)
    df_travaux = df[df['CompteNum'].str.startswith(('102', '702', '67'))].copy()
    if df_travaux.empty:
        print("   Aucune operation de travaux hors budget (102, 702, 67) dans ce FEC.")
    else:
        print(f"   - Provisions travaux appelees (102/702 net)     : {net_appele_travaux:>12.2f} EUR")
        print(f"   - Depenses travaux comptabilisees (67 net)      : {net_depense_travaux:>12.2f} EUR")
        solde_global_travaux = net_appele_travaux - net_depense_travaux
        print(f"   - Solde global des enveloppes travaux           : {solde_global_travaux:>12.2f} EUR")
        print("\n   Detail par sous-compte travaux :")
        bal_trav = df_travaux.groupby(['CompteNum', 'CompteLib'])[['Debit', 'Credit']].sum().reset_index()
        for _, r in bal_trav.iterrows():
            solde_ligne = r['Credit'] - r['Debit']
            sens = "Provision/Produit" if solde_ligne >= 0 else "Depense"
            print(f"   * {r['CompteNum']} ({r['CompteLib'][:35]:<35}) : {solde_ligne:>10.2f} EUR ({sens})")

    # PARTIE 7 : SUIVI DU BUDGET COURANT DE L'EXERCICE EN COURS (701 vs 60-66)
    print("\n" + "=" * 80)
    print("10. SUIVI DU BUDGET COURANT A DATE (Appels 701 vs Charges 60-66)")
    print("=" * 80)
    appels_courants = bal_compte[bal_compte['CompteNum'].str.startswith('701')]['Credit'].sum() - bal_compte[bal_compte['CompteNum'].str.startswith('701')]['Debit'].sum()
    charges_courantes = bal_compte[bal_compte['CompteNum'].str.startswith(('60', '61', '62', '63', '64', '65', '66'))]['Debit'].sum() - bal_compte[bal_compte['CompteNum'].str.startswith(('60', '61', '62', '63', '64', '65', '66'))]['Credit'].sum()
    ecart_budget = appels_courants - charges_courantes
    print(f"   - Provisions budget appelees (701 net)          : {appels_courants:>12.2f} EUR")
    print(f"   - Charges courantes comptabilisees (60 a 66)    : {charges_courantes:>12.2f} EUR")
    print(f"   - Solde de gestion courante a date              : {ecart_budget:>12.2f} EUR")

if __name__ == "__main__":
    date_choisie = input("Entrez la date d'arrete (JJ/MM/AAAA) ou Entree pour tout le fichier : ").strip()
    auditer_fec_copropriete("FEC_2026_2027.txt", date_arrete=date_choisie if date_choisie else None)

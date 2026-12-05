"""Mission F2.1 (05/12/2026) — référentiel officiel des noms Salesforce, tiré du coffre.

usage (depuis la racine du dépôt) :
  python tools/construire_referentiel_sf.py                 # régénère backend/app/data/referentiel_sf.json
  python tools/construire_referentiel_sf.py --verifier      # code 1 si le fichier versionné diffère du coffre

Le coffre (`/root/workspace/coffre-sf/coffre`, ou `--coffre`) est lu en LECTURE SEULE.

Sources, et règle de nom (le nom exact, avec sa casse, vient du titre de chaque fiche) :
- objets standard : fiches `object-reference--object-*.md` ; titre sans le suffixe de découpage
  « (n/m) ». Les titres qui ne sont pas un nom d'API (« Apex Execution Event Type »…) sont écartés
  et comptés ;
- familles d'objets associés : fiches `object-reference--sforce-api-associated-objects-*.md`
  (« StandardObjectName History », « … Share », « … Feed », « … ChangeEvent », « … OwnerSharingRule ») ;
  le suffixe est tiré du titre ;
- types de métadonnées : fiches `api-metadata--metadata-*.md` (titre) et lignes du rapport de
  couverture `metadata-coverage-report--*.md` (première cellule d'une ligne cochée ✔ ; liste entre
  parenthèses quand la fiche la donne ainsi).

« Versionné avec le coffre » : le fichier porte la version du coffre (release des fiches, date de
génération la plus récente, empreinte SHA-256 des fiches lues). `--verifier` recalcule tout et
compare : un coffre qui a bougé rend le référentiel périmé, et le test le dit.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
SORTIE = RACINE / "backend" / "app" / "data" / "referentiel_sf.json"
COFFRE_DEFAUT = Path(os.environ.get("DH_COFFRE_SF", "/root/workspace/coffre-sf/coffre"))

IDENT = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
DECOUPE = re.compile(r"\s*\(\d+/\d+\)\s*$")
_LIGNE_PUCE = re.compile(r"^-\s+([A-Za-z][A-Za-z0-9_]*)\s*(?::|—|–)\s*(.*)$")
_LIGNE_TABLE = re.compile(r"^\|\s*([A-Za-z][A-Za-z0-9_]*)\s*\|(.*)$")
_LISTE_PAREN = re.compile(r"metadata types[^()]*\(([^()]+)\)")


def _entete(chemin: Path) -> dict:
    meta = {}
    with open(chemin, encoding="utf-8") as f:
        if f.readline().strip() != "---":
            return meta
        for ligne in f:
            if ligne.strip() == "---":
                break
            if ":" in ligne:
                k, v = ligne.split(":", 1)
                meta[k.strip()] = v.strip().strip('"')
    return meta


def _titres(coffre: Path, motif: str):
    noms, ecartes, fiches = {}, [], []
    for chemin in sorted(coffre.glob(motif)):
        fiches.append(chemin)
        titre = DECOUPE.sub("", _entete(chemin).get("titre", ""))
        if IDENT.match(titre):
            noms.setdefault(titre, chemin.name)
        else:
            ecartes.append(titre)
    return noms, sorted(set(ecartes)), fiches


def _rapport_couverture(coffre: Path):
    noms, fiches = {}, []
    for chemin in sorted(coffre.glob("metadata-coverage-report--*.md")):
        fiches.append(chemin)
        for ligne in chemin.read_text(encoding="utf-8").splitlines():
            ligne = ligne.strip()
            m = _LIGNE_PUCE.match(ligne)
            if m and ("✔" in m.group(2) or "blank" in m.group(2)):
                noms.setdefault(m.group(1), chemin.name)
                continue
            m = _LIGNE_TABLE.match(ligne)
            if m and "✔" in m.group(2):
                noms.setdefault(m.group(1), chemin.name)
                continue
            m = _LISTE_PAREN.search(ligne)
            if m:
                for n in (x.strip() for x in m.group(1).split(",")):
                    if IDENT.match(n):
                        noms.setdefault(n, chemin.name)
    return noms, fiches


def _familles(coffre: Path):
    familles, fiches = {}, []
    for chemin in sorted(coffre.glob("object-reference--sforce-api-associated-objects-*.md")):
        fiches.append(chemin)
        titre = _entete(chemin).get("titre", "")
        m = re.match(r"^StandardObjectName\s*([A-Za-z]+)$", titre.replace(" ", " "))
        if m:
            familles.setdefault(m.group(1), chemin.name)
    return familles, fiches


def construire(coffre: Path) -> dict:
    if not coffre.is_dir():
        raise SystemExit(f"coffre introuvable : {coffre}")
    objets, objets_ecartes, f_obj = _titres(coffre, "object-reference--object-*.md")
    types_fiches, types_ecartes, f_meta = _titres(coffre, "api-metadata--metadata-*.md")
    types_couverture, f_cov = _rapport_couverture(coffre)
    familles, f_fam = _familles(coffre)
    types = dict(types_couverture)
    types.update(types_fiches)  # la fiche du type prime sur la ligne du rapport

    fiches = sorted(set(f_obj + f_meta + f_cov + f_fam))
    empreinte = hashlib.sha256()
    releases, generes = set(), []
    for chemin in fiches:
        empreinte.update(chemin.name.encode() + b"\0" + hashlib.sha256(chemin.read_bytes()).digest())
        meta = _entete(chemin)
        if meta.get("release"):
            releases.add(meta["release"])
        if meta.get("genere_le"):
            generes.append(meta["genere_le"])

    return {
        "description": "Référentiel officiel des noms Salesforce (mission F2.1), tiré du coffre en lecture seule. "
                       "Régénérer : python tools/construire_referentiel_sf.py",
        "version_coffre": {
            "releases": sorted(releases),
            "genere_le_max": max(generes) if generes else None,
            "empreinte_sha256": empreinte.hexdigest(),
            "fiches_lues": len(fiches),
        },
        "comptes": {
            "fiches_objets": len(f_obj),
            "objets_standard": len(objets),
            "titres_objets_ecartes": len(objets_ecartes),
            "fiches_types": len(f_meta),
            "types_depuis_fiches": len(types_fiches),
            "types_depuis_rapport_couverture": len(types_couverture),
            "types_metadonnees": len(types),
            "familles_associees": len(familles),
        },
        "familles_associees": dict(sorted(familles.items())),
        "objets_standard": dict(sorted(objets.items())),
        "types_metadonnees": dict(sorted(types.items())),
        "titres_objets_ecartes": objets_ecartes,
        "titres_types_ecartes": types_ecartes,
    }


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--coffre", default=str(COFFRE_DEFAUT))
    p.add_argument("--sortie", default=str(SORTIE))
    p.add_argument("--verifier", action="store_true")
    a = p.parse_args(argv)
    ref = construire(Path(a.coffre))
    texte = json.dumps(ref, ensure_ascii=False, indent=1, sort_keys=False) + "\n"
    sortie = Path(a.sortie)
    if a.verifier:
        actuel = sortie.read_text(encoding="utf-8") if sortie.exists() else ""
        if actuel != texte:
            print(f"référentiel PÉRIMÉ : {sortie} ne correspond plus au coffre {a.coffre}")
            return 1
        print(f"référentiel à jour ({ref['comptes']})")
        return 0
    sortie.parent.mkdir(parents=True, exist_ok=True)
    sortie.write_text(texte, encoding="utf-8")
    print(json.dumps({"sortie": str(sortie), **ref["comptes"], **ref["version_coffre"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

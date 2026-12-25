"""
Phase Aggregator - BUILD v2
Fusionne les outputs des sous-lots en un output de phase unifié.
"""
import logging
from typing import Dict, List, Any

logger = logging.getLogger(__name__)


#: Ce qu'une autre tâche peut ajouter à un ensemble d'autorisations déjà défini. Les droits sur les données, eux, ne
#: viennent que d'un seul lot.
COMPLEMENTS = ("tab_settings", "application_visibilities", "custom_permissions")


class PhaseAggregator:
    """
    Agrégateur de lots pour le BUILD v2.
    Fusionne les outputs de plusieurs lots en un output de phase unifié.
    """
    
    def aggregate(self, phase: int, batch_results: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Agrège les résultats de lots selon la phase.
        
        Args:
            phase: Numéro de phase (1-6)
            batch_results: Liste des outputs de lots
            
        Returns:
            Output agrégé pour la phase
        """
        logger.info(f"[PhaseAggregator] Aggregating {len(batch_results)} batches for phase {phase}")
        
        if not batch_results:
            return {"phase": phase, "operations": [], "files": {}}
        
        if phase == 1:
            return self.aggregate_data_model(batch_results)
        elif phase == 2:
            return self.aggregate_source_code(batch_results, "apex")
        elif phase == 3:
            return self.aggregate_source_code(batch_results, "lwc")
        elif phase == 4:
            return self.aggregate_automation(batch_results)
        elif phase == 5:
            return self.aggregate_security(batch_results)
        elif phase == 6:
            return self.aggregate_data_migration(batch_results)
        else:
            logger.warning(f"[PhaseAggregator] Unknown phase {phase}")
            return {"phase": phase, "operations": [], "files": {}}
    
    def aggregate_data_model(self, batch_results: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Phase 1: Fusionne les plans JSON Raj en un plan unifié.
        Vérifie les collisions d'API names.
        """
        aggregated = {
            "phase": 1,
            "phase_name": "data_model",
            "operations": [],
            "files": {},  # 205 : les fichiers XML de Raj (filtres, valeurs standard) disparaissaient ici
            "metadata": {
                "total_batches": len(batch_results),
                "objects_count": 0,
                "fields_count": 0,
            }
        }
        
        seen_objects = set()
        seen_fields = {}  # {object: set(fields)}
        operation_order = 1
        # 205 : un champ ajoute par le lot d'un AUTRE objet (ebauche) passait avant la definition du lot qui
        # cree l'objet. Celle-ci fait foi, quel que soit l'ordre des lots.
        createur = {}
        for i, batch in enumerate(batch_results):
            for op in batch.get("operations", []):
                if op.get("type") == "create_object":
                    createur.setdefault(op.get("api_name", ""), i)
        definis = {(i, op.get("object", ""), op.get("api_name", "")) for i, batch in enumerate(batch_results)
                   for op in batch.get("operations", []) if op.get("type") == "create_field"}
        
        for rang, batch in enumerate(batch_results):
            operations = batch.get("operations", [])
            for path, content in (batch.get("files") or {}).items():
                chemin = self._normalize_path(path)
                if chemin in aggregated["files"]:
                    logger.warning(f"[Aggregator] Duplicate file ignored: {chemin}")
                    continue
                aggregated["files"][chemin] = content
            
            for op in operations:
                op_type = op.get("type", "")
                api_name = op.get("api_name", "")
                obj = op.get("object", "")
                
                # Vérification collision objets
                if op_type == "create_object":
                    if api_name in seen_objects:
                        logger.warning(f"[Aggregator] Duplicate object ignored: {api_name}")
                        continue
                    seen_objects.add(api_name)
                    seen_fields[api_name] = set()
                    aggregated["metadata"]["objects_count"] += 1
                
                # Vérification collision champs
                elif op_type == "create_field":
                    if obj not in seen_fields:
                        seen_fields[obj] = set()
                    maitre = createur.get(obj)
                    if maitre is not None and maitre != rang and (maitre, obj, api_name) in definis:
                        logger.info(f"[Aggregator] {obj}.{api_name} : definition du lot qui cree l'objet retenue")
                        continue
                    
                    if api_name in seen_fields[obj]:
                        logger.warning(f"[Aggregator] Duplicate field ignored: {obj}.{api_name}")
                        continue
                    seen_fields[obj].add(api_name)
                    aggregated["metadata"]["fields_count"] += 1
                
                # Ajouter l'opération avec un order global
                op_copy = op.copy()
                op_copy["order"] = operation_order
                aggregated["operations"].append(op_copy)
                operation_order += 1
        
        from app.services import champs_metadonnees
        aggregated["operations"], fichiers = champs_metadonnees.normaliser(aggregated["operations"])
        for chemin, contenu in fichiers.items():
            aggregated["files"].setdefault(chemin, contenu)
        # Objets d'abord : le deploiement est unique, mais un plan lisible n'inquiete pas la relecture.
        aggregated["operations"].sort(key=lambda o: 0 if o.get("type") == "create_object" else 1)
        for n, o in enumerate(aggregated["operations"], 1):
            o["order"] = n
        logger.info(f"[Aggregator] Data model aggregated: {aggregated['metadata']}")
        return aggregated
    
    def aggregate_source_code(self, batch_results: List[Dict[str, Any]], code_type: str = None) -> Dict[str, Any]:
        """
        Phase 2 (Apex) et Phase 3 (LWC): Fusionne les fichiers source.
        """
        # Auto-detect code_type if not provided
        if code_type is None:
            for batch in batch_results:
                files = batch.get("files", {})
                for path in files.keys():
                    if ".cls" in path or ".trigger" in path:
                        code_type = "apex"
                        break
                    elif "/lwc/" in path:
                        code_type = "lwc"
                        break
                if code_type:
                    break
            code_type = code_type or "apex"  # Default
        
        phase = 2 if code_type == "apex" else 3
        phase_name = "business_logic" if code_type == "apex" else "ui_components"
        
        aggregated = {
            "phase": phase,
            "phase_name": phase_name,
            "files": {},
            "metadata": {
                "total_batches": len(batch_results),
                "files_count": 0,
            }
        }
        
        seen_files = set()
        
        for batch in batch_results:
            files = batch.get("files", {})
            
            for path, content in files.items():
                # Normaliser le path
                normalized_path = self._normalize_path(path)
                if code_type == "apex":
                    # Repetition 205 : un declencheur dont le `-meta.xml` est range sous classes/ bloquait toute la
                    # phase. Ces fichiers sont ecrits au deploiement (`_ecrire_fichiers`), et le dossier se deduit
                    # de l'extension : rien a redemander au developpeur.
                    if normalized_path.endswith((".cls-meta.xml", ".trigger-meta.xml")):
                        continue
                    nom = normalized_path.rsplit("/", 1)[-1]
                    if nom.endswith(".trigger"):
                        normalized_path = f"force-app/main/default/triggers/{nom}"
                    elif nom.endswith(".cls"):
                        normalized_path = f"force-app/main/default/classes/{nom}"
                
                if normalized_path in seen_files:
                    logger.warning(f"[Aggregator] Duplicate file ignored: {normalized_path}")
                    continue
                
                seen_files.add(normalized_path)
                aggregated["files"][normalized_path] = content
                aggregated["metadata"]["files_count"] += 1
        
        logger.info(f"[Aggregator] {code_type} code aggregated: {aggregated['metadata']['files_count']} files")
        return aggregated
    
    def aggregate_automation(self, batch_results: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Phase 4: Fusionne flows + validation rules complexes.
        Mix de JSON (VRs) et XML (Flows).
        """
        aggregated = {
            "phase": 4,
            "phase_name": "automation",
            "operations": [],  # VRs, Approval Processes
            "files": {},       # Flows (XML)
            "metadata": {
                "total_batches": len(batch_results),
                "flows_count": 0,
                "vrs_count": 0,
            }
        }
        
        seen_flows = set()
        seen_vrs = set()
        operation_order = 1
        
        for batch in batch_results:
            # Operations (VRs, Approvals)
            for op in batch.get("operations", []):
                op_type = op.get("type", "")
                api_name = op.get("api_name", "")
                obj = op.get("object", "")
                
                full_name = f"{obj}.{api_name}" if obj else api_name
                
                if op_type in ("complex_validation_rule", "create_validation_rule"):
                    if full_name in seen_vrs:
                        continue
                    seen_vrs.add(full_name)
                    aggregated["metadata"]["vrs_count"] += 1
                
                elif op_type == "create_flow":
                    if api_name in seen_flows:
                        continue
                    seen_flows.add(api_name)
                    aggregated["metadata"]["flows_count"] += 1
                
                op_copy = op.copy()
                op_copy["order"] = operation_order
                aggregated["operations"].append(op_copy)
                operation_order += 1
            
            # Files (Flow XML)
            for path, content in batch.get("files", {}).items():
                normalized_path = self._normalize_path(path)
                if normalized_path not in aggregated["files"]:
                    aggregated["files"][normalized_path] = content
                elif normalized_path.endswith((".object-meta.xml", ".app-meta.xml")):
                    # Un lot règle le partage, un autre active la page : le second était jeté (BUILD 205).
                    from app.services.champs_metadonnees import completer
                    aggregated["files"][normalized_path] = completer(aggregated["files"][normalized_path], content)
        
        logger.info(f"[Aggregator] Automation aggregated: {aggregated['metadata']}")
        return aggregated
    
    def aggregate_security(self, batch_results: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Phase 5: Fusionne permission sets, profiles, sharing rules, layouts.
        """
        aggregated = {
            "phase": 5,
            "phase_name": "security",
            "operations": [],
            "files": {},
            "metadata": {
                "total_batches": len(batch_results),
                "permission_sets_count": 0,
                "profiles_count": 0,
                "layouts_count": 0,
            }
        }
        
        seen_ps = set()
        seen_profiles = set()
        seen_layouts = set()
        operation_order = 1
        
        for batch in batch_results:
            for op in batch.get("operations", []):
                op_type = op.get("type", "")
                api_name = op.get("api_name", "")
                
                if op_type == "create_permission_set":
                    # 23/12/2026 : deux lots pour un meme ensemble (un profil ou une page en ajoute une
                    # ebauche) : on garde le plus complet, pas le premier venu.
                    if api_name in seen_ps:
                        rang = next(i for i, o in enumerate(aggregated["operations"])
                                    if o.get("type") == op_type and o.get("api_name") == api_name)
                        ancien = aggregated["operations"][rang]
                        garde, autre = (op, ancien) if self._droits(op) > self._droits(ancien) else (ancien, op)
                        # BUILD 205 : la tâche « onglets et application » ne porte pas de droits ; elle était jetée,
                        # et l'application restait invisible. Les droits, eux, ne viennent que d'un seul lot.
                        aggregated["operations"][rang] = {
                            **garde, "order": ancien["order"],
                            **{k: self._reunir(garde.get(k), autre.get(k)) for k in COMPLEMENTS
                               if garde.get(k) or autre.get(k)}}
                        continue
                    seen_ps.add(api_name)
                    aggregated["metadata"]["permission_sets_count"] += 1
                
                elif op_type in ("profile", "create_profile"):
                    if api_name in seen_profiles:
                        continue
                    seen_profiles.add(api_name)
                    aggregated["metadata"]["profiles_count"] += 1
                
                elif op_type in ("page_layout", "create_page_layout"):
                    if api_name in seen_layouts:
                        continue
                    seen_layouts.add(api_name)
                    aggregated["metadata"]["layouts_count"] += 1
                
                op_copy = op.copy()
                op_copy["order"] = operation_order
                aggregated["operations"].append(op_copy)
                operation_order += 1
            
            # Files (Profiles, Layouts XML)
            for path, content in batch.get("files", {}).items():
                normalized_path = self._normalize_path(path)
                if normalized_path not in aggregated["files"]:
                    aggregated["files"][normalized_path] = content
                elif normalized_path.endswith((".object-meta.xml", ".app-meta.xml")):
                    # Un lot règle le partage, un autre active la page : le second était jeté (BUILD 205).
                    from app.services.champs_metadonnees import completer
                    aggregated["files"][normalized_path] = completer(aggregated["files"][normalized_path], content)
        
        logger.info(f"[Aggregator] Security aggregated: {aggregated['metadata']}")
        return aggregated
    
    @staticmethod
    def _droits(op: Dict[str, Any]) -> int:
        """Droits décrits par un ensemble d'autorisations, hors onglets et applications."""
        return sum(len(v) for k, v in op.items() if isinstance(v, list) and k not in COMPLEMENTS)

    @staticmethod
    def _reunir(a, b) -> list:
        def cle(x):
            return str(x.get("tab") or x.get("application") or x.get("name") or x) if isinstance(x, dict) else str(x)
        sortie = list(a or [])
        vus = {cle(x) for x in sortie}
        return sortie + [x for x in b or [] if cle(x) not in vus]

    def aggregate_data_migration(self, batch_results: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Phase 6: Fusionne scripts migration (SDL, Apex anonymous, SOQL).
        """
        aggregated = {
            "phase": 6,
            "phase_name": "data_migration",
            "files": {},
            "scripts": [],  # Scripts Apex anonymous à exécuter
            "steps": [],    # B9 : etapes de chargement, dans l'ordre des lots
            "metadata": {
                "total_batches": len(batch_results),
                "files_count": 0,
                "scripts_count": 0,
            }
        }
        
        for batch in batch_results:
            # Files (SDL, CSV templates, SOQL)
            for path, content in batch.get("files", {}).items():
                normalized_path = self._normalize_path(path)
                if normalized_path not in aggregated["files"]:
                    aggregated["files"][normalized_path] = content
                    aggregated["metadata"]["files_count"] += 1
            
            aggregated["steps"].extend(batch.get("steps") or [])

            # Scripts Apex anonymous
            for script in batch.get("scripts", []):
                aggregated["scripts"].append(script)
                aggregated["metadata"]["scripts_count"] += 1
        
        logger.info(f"[Aggregator] Data migration aggregated: {aggregated['metadata']}")
        return aggregated
    
    def _normalize_path(self, path: str) -> str:
        """
        Normalise un chemin de fichier.
        Assure que le path commence par force-app/main/default/.

        SEC-03 (audit du 06/09, vague 1 / file A) : cette « normalisation »
        ne refusait ni `..` ni tous les chemins absolus — elle retirait un
        slash de tete, ce qui transforme `/etc/passwd` en `etc/passwd` au
        lieu de le refuser. Un chemin hors racine leve desormais
        `CheminInterdit` : une valeur non reconnue se refuse, elle ne se
        devine pas (regle « jamais de repli silencieux »).
        """
        from app.utils.path_guard import CheminInterdit, resoudre_sous_racine

        # Supprimer les marqueurs de fichier
        path = path.replace("// FILE:", "").replace("<!-- FILE:", "").replace("-->", "").strip()

        if path.startswith("/"):
            raise CheminInterdit(f"Chemin de livrable interdit : {path!r} est absolu.")

        # S'assurer que le path commence correctement
        if not path.startswith("force-app/"):
            if "classes/" in path or "triggers/" in path:
                path = f"force-app/main/default/{path}"
            elif "lwc/" in path:
                path = f"force-app/main/default/{path}"

        # Racine fictive : on ne valide ici que la FORME du chemin relatif.
        # L'ecriture reelle revalide contre sa racine d'execution.
        resoudre_sous_racine("/racine-de-validation", path)
        from app.services.chemins_metadonnees import completer_suffixe
        return completer_suffixe(path)
    
    def validate_aggregated_output(self, phase: int, aggregated: Dict[str, Any]) -> Dict[str, Any]:
        """
        Valide l'output agrégé et retourne un rapport de validation.
        """
        issues = []
        
        if phase == 1:
            # Vérifier que chaque champ référence un objet existant
            objects = {op["api_name"] for op in aggregated.get("operations", []) if op.get("type") == "create_object"}
            for op in aggregated.get("operations", []):
                if op.get("type") == "create_field":
                    if op.get("object") not in objects:
                        issues.append({
                            "severity": "critical",
                            "issue": f"Field {op.get('api_name')} references non-existent object {op.get('object')}"
                        })
        
        elif phase in (2, 3):
            # Vérifier que les fichiers ne sont pas vides
            for path, content in aggregated.get("files", {}).items():
                if not content or len(content.strip()) < 10:
                    issues.append({
                        "severity": "warning",
                        "issue": f"File {path} appears to be empty or very short"
                    })
        
        return {
            "valid": len([i for i in issues if i["severity"] == "critical"]) == 0,
            "issues": issues,
            "files_count": len(aggregated.get("files", {})),
            "operations_count": len(aggregated.get("operations", [])),
        }

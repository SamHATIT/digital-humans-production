"""BUILD 205 (25/12/2026) : les tests Apex appelaient des signatures inventées, deux passages de suite. Le contexte
donnait `findUnavailablePieceIds()` sans paramètre, et taisait les méthodes qui rendent `List<…>` ou `Set<…>`."""
from app.services.phase_context_registry import PhaseContextRegistry

CLASSE = """public with sharing class Controleur {
    public class Resultat { public String nom; }
    @AuraEnabled(cacheable=true)
    public static List<Exhibition_Piece__c> getAvailablePieces(Id loanId, Date departureDate,
            Date expectedReturnDate) {
        return null;
    }
    public static Set<Id> findUnavailablePieceIds(Id loanId, Date startDate, Date endDate) { return null; }
    @AuraEnabled
    public static void addPieces(Id loanId, List<Id> pieceIds) {}
    global Map<Id, List<Loan__c>> parPiece() { return null; }
    private static Boolean interne(Id x) { return true; }
    public Controleur(ApexPages.StandardController c) {}
}"""


def _contexte():
    r = PhaseContextRegistry()
    r.register_batch_output(2, {"files": {"force-app/main/default/classes/Controleur.cls": CLASSE}})
    return r.get_class_signatures()


def test_signatures_completes():
    t = _contexte()
    assert "List<Exhibition_Piece__c> getAvailablePieces(Id loanId, Date departureDate, Date expectedReturnDate)" in t
    assert "@AuraEnabled(cacheable=true)" in t and "static" in t
    assert "Set<Id> findUnavailablePieceIds(Id loanId, Date startDate, Date endDate)" in t
    assert "void addPieces(Id loanId, List<Id> pieceIds)" in t and "Map<Id, List<Loan__c>> parPiece()" in t


def test_controle_negatif_ni_prive_ni_classe_interne():
    t = _contexte()
    assert "interne" not in t and "class Resultat" not in t

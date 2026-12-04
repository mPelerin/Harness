"""Délégation applicative côté serveur de confiance, sur une note LAB en mémoire.

Le serveur crée et conserve l'exécuteur après avoir autorisé le projet et les
opérations. Il lui transmet des objets JSON décodés. L'exécuteur ne fournit
aucune isolation du processus et ne se raccorde à aucun service.
"""
import re
from threading import Lock

from .metadonnees import ecrire_entete


_OPERATIONS = frozenset({"lire", "qualifier_niveau"})
_LECTURE = {"project", "operation"}
_ECRITURE = _LECTURE | {"niveau", "revision"}
_NIVEAUX = ("light", "standard", "advanced")
_NOTE_INITIALE = "---\ntype: projet\nharness_niveau: standard\n---\n# Note fictive LAB\n"


class RefusLab(ValueError):
    """Refus de délégation."""


class ExecuteurLab:
    """Un projet, une note fictive et des opérations fixées à la construction."""

    def __init__(self, project, *, operations):
        if type(project) is not str or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", project):
            raise ValueError("project_invalide")
        capacites = frozenset(operations)
        if not capacites <= _OPERATIONS:
            raise ValueError("capacite_invalide")
        self._project = project
        self._operations = capacites
        self._note = _NOTE_INITIALE
        self._revision = 0
        self._verrou = Lock()

    def executer(self, requete):
        """Lit la note ou qualifie son niveau à la révision indiquée."""
        if type(requete) is not dict:
            raise RefusLab("requete_invalide")
        requete = requete.copy()
        projet, operation = requete.get("project"), requete.get("operation")
        if type(projet) is not str or type(operation) is not str:
            raise RefusLab("requete_invalide")
        if projet != self._project or operation not in self._operations:
            raise RefusLab("delegation_refusee")
        if operation == "lire":
            if requete.keys() != _LECTURE:
                raise RefusLab("requete_invalide")
            with self._verrou:
                return {"project": projet, "revision": self._revision, "note": self._note}

        if requete.keys() != _ECRITURE:
            raise RefusLab("requete_invalide")
        niveau, revision = requete["niveau"], requete["revision"]
        if type(niveau) is not str or niveau not in _NIVEAUX or type(revision) is not int or revision < 0:
            raise RefusLab("requete_invalide")
        with self._verrou:
            if revision != self._revision:
                raise RefusLab("revision_obsolete")
            self._note = ecrire_entete(self._note, {"harness_niveau": niveau})
            self._revision += 1
            return {"project": projet, "revision": self._revision}

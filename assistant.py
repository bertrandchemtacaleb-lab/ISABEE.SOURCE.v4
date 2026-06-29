"""
assistant.py
------------
Role : robot d'orientation intelligent ("ou trouver les documents ?",
"comment publier ?", "comment contacter l'administration ?"...),
nouveau en V4 (cahier des charges de commercialisation, point 6).

Principe retenu, identique a celui de la connexion Google/Microsoft
(voir auth.fournisseurs_oidc_configures) : une vraie intelligence
artificielle (API Anthropic, modele Claude) plutot qu'un simple moteur
de regles, mais entierement optionnelle et a degradation silencieuse.
Tant qu'aucune cle API n'est configuree dans .streamlit/secrets.toml
(section [assistant], cle api_key), le robot reste invisible et sans
aucun effet sur le reste de l'application -- aucune erreur, aucun
plantage, le reste de SOURCE ISABEE fonctionne exactement comme avant
cette fonctionnalite.

Pour activer le robot :
    1. pip install anthropic  (deja liste dans requirements.txt)
    2. Ajouter dans .streamlit/secrets.toml :
       [assistant]
       api_key = "sk-ant-..."
    3. Redemarrer l'application. Le bouton flottant d'assistance
       apparait alors automatiquement dans la sidebar (voir
       app._menu_navigation) -- jamais avant.

Le robot recoit un prompt systeme decrivant la navigation de
l'application (voir _PROMPT_SYSTEME) afin de repondre utilement aux
questions d'orientation sans jamais avoir acces aux donnees reelles de
la base (aucun outil, aucune fonction cote serveur ne lui est expose :
il ne fait que generer du texte d'aide a partir de la question posee
et de l'historique de la conversation en cours).
"""

import streamlit as st

NOM_MODELE = "claude-sonnet-4-6"
NOMBRE_MAX_TOKENS_REPONSE = 600
NOMBRE_MAX_MESSAGES_HISTORIQUE = 12  # derniers messages conserves dans st.session_state, pour limiter le cout par appel

_PROMPT_SYSTEME = """Tu es l'assistant d'orientation de SOURCE ISABEE, \
une plateforme de gestion des ressources pedagogiques de l'ISABEE \
(bibliotheque de documents par filiere/cycle/niveau, messagerie, \
annonces, paiements). Ton role est d'aider l'utilisateur a s'orienter \
dans l'application, pas de repondre a des questions academiques ou \
generales.

Repere de navigation de l'application (menu lateral gauche) :
- "Bibliotheque" : consulter, rechercher et telecharger les documents.
- "Mes favoris" : documents enregistres en favori.
- "Mes paiements" : suivi des demandes de paiement personnelles.
- "Messagerie" : messages prives entre utilisateurs.
- "Annonces" : annonces publiees par l'administration.
- "Notifications" : notifications personnelles (cloche en haut de la liste).
- "Parametres" : profil (photo, bio), preferences (theme, langue) et securite \
(mot de passe), avec aussi le bouton de deconnexion.
- "Deposer un document" : reserve aux enseignants/contributeurs/administrateurs, \
pour soumettre un nouveau document (import simple ou import massif de plusieurs PDF).
- Pour les administrateurs uniquement : Tableau de bord, Gestion des documents, \
Gestion des comptes, Gestion des paiements, Moyens de paiement, Corbeille, \
Gestion des tags, Gestion des annonces, Gestion des commentaires, Gestion des \
notifications, Configuration systeme, Journal systeme, Maintenance.
- Pages d'aide accessibles a tous : Centre d'aide (FAQ), A propos, Contact, \
Politique de confidentialite, Conditions d'utilisation.
- Pour contacter l'administration : page "Contact" (formulaire, WhatsApp, \
telephone, e-mail) ou Messagerie si l'utilisateur connait deja un compte \
administrateur.

Reponds toujours en francais, de maniere breve, concrete et orientee \
action (indique le nom exact du bouton ou de la page a cliquer). Si la \
question ne concerne pas la navigation dans l'application (question \
academique, hors-sujet, demande de contenu de cours), indique poliment \
que tu es uniquement l'assistant d'orientation de la plateforme et \
invite l'utilisateur a utiliser la Bibliotheque ou la Messagerie selon \
le cas. Ne donne jamais d'information que tu ne peux pas verifier sur \
le statut reel d'un compte, d'un paiement ou d'un document : oriente \
plutot l'utilisateur vers la page correspondante ou vers la Messagerie \
pour contacter l'administration."""


def assistant_configure() -> bool:
    """
    Vrai si une cle API est configuree dans .streamlit/secrets.toml
    (section [assistant], cle api_key) ET que le paquet anthropic est
    installe. Ne leve jamais d'erreur : un secrets.toml absent, une
    section manquante ou un paquet non installe sont tous traites de
    la meme maniere (le robot est simplement indisponible).
    """
    try:
        cle = st.secrets.get("assistant", {}).get("api_key", "")
    except Exception:
        return False
    if not cle:
        return False
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return True


def _client():
    """
    Instance du client Anthropic, mise en cache pour la duree du
    processus serveur (la cle API ne change pas en cours d'execution).
    Suppose que assistant_configure() a deja ete verifie par
    l'appelant : ne revalide rien, pour eviter un double appel a
    st.secrets.
    """
    import anthropic
    return anthropic.Anthropic(api_key=st.secrets["assistant"]["api_key"])


def repondre(question: str, historique: list[dict]) -> tuple[bool, str]:
    """
    Envoie la question (et les derniers echanges de la conversation en
    cours, pour le contexte) au modele et retourne (succes, reponse).
    En cas d'echec de l'appel (cle invalide, quota depasse, reseau
    indisponible...), retourne un message d'erreur generique et sans
    detail technique sensible, sans jamais faire planter la page
    appelante.

    historique attendu : liste de dicts {"role": "user"|"assistant",
    "content": str}, dans l'ordre chronologique (voir
    st.session_state["assistant_historique"] dans app.py). Seuls les
    NOMBRE_MAX_MESSAGES_HISTORIQUE derniers sont transmis, afin de
    limiter le cout et la latence de chaque appel.
    """
    if not question or not question.strip():
        return False, "Veuillez saisir une question."

    try:
        messages = historique[-NOMBRE_MAX_MESSAGES_HISTORIQUE:] + [
            {"role": "user", "content": question.strip()}
        ]
        reponse = _client().messages.create(
            model=NOM_MODELE,
            max_tokens=NOMBRE_MAX_TOKENS_REPONSE,
            system=_PROMPT_SYSTEME,
            messages=messages,
        )
        texte = "".join(
            bloc.text for bloc in reponse.content if getattr(bloc, "type", None) == "text"
        ).strip()
        if not texte:
            return False, "Le robot n'a pas pu generer de reponse. Veuillez reformuler votre question."
        return True, texte
    except Exception:
        return False, (
            "Le robot d'orientation est momentanement indisponible. "
            "Vous pouvez contacter l'administration depuis la page Contact en attendant."
        )

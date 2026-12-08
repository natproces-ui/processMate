# Navigation processMate : prompts pour Claude Code

Six prompts, à lancer **dans l'ordre**, une session Claude Code par prompt. Les cinq premiers corrigent les bizarreries N1 à N5 du pré-mortem du 2026-12-08 ; le sixième vérifie que l'ensemble se parcourt sans se perdre. Chaque prompt se termine par un rapport : ne passe au suivant qu'après l'avoir relu et testé.

| # | Lot | Dépend de |
|---|---|---|
| 1 | N1 : deux éditeurs, des entrées cohérentes | aucun |
| 2 | N2 : des mots simples et stables | 1 |
| 3 | N3 : reprendre une conversation, en le disant | 1 |
| 4 | N4 : une barre latérale stable, selon le rôle | 2 |
| 5 | N5 : des messages d'accès qui disent la vérité | aucun |
| 6 | Passe finale : parcours complets, sans se perdre | 1 à 5 |

---

## Règles communes (chaque prompt y renvoie)

Copie-les telles quelles si tu lances un prompt hors de ce fichier.

```
RÈGLES COMMUNES : à respecter pendant tout le lot

Langue : réponds, commente et écris l'interface en français.

S'inspirer de Claude et de ChatGPT (obligatoire, avant de coder)
- Fais une recherche sur la façon dont claude.ai et chatgpt.com traitent le sujet du lot :
  pages d'aide officielles (support.anthropic.com, help.openai.com), notes de version,
  captures récentes. Cite tes sources dans le rapport, avec la date.
- Retiens les principes, pas l'apparence : peu de mots, toujours les mêmes ; une seule
  façon d'ouvrir une chose ; l'utilisateur sait toujours où il est et comment revenir ;
  rien ne change sans qu'il l'ait voulu ; les actions rares sont dans un menu, les
  fréquentes sont visibles.
- Ne copie ni leurs noms, ni leurs icônes, ni leurs textes. processMate garde son identité.

Avant de coder
- État des lieux écrit : fichiers concernés, appelants réels, captures de l'existant.
  Ce dépôt contient des implémentations parallèles et du code mort : vérifie par les
  imports (grep) qu'un fichier est vraiment utilisé avant de le modifier.
- Présente un plan court et ATTENDS MON ACCORD avant : toute migration SQL, toute
  suppression d'écran, de route ou d'URL, tout renommage visible par les clients.

Design (non négociable)
- Accent pétrole #0B6E80 (tokens --color-petrole et --color-petrole-tint) ; neutres gris.
- L'ambre est réservé aux défaillances ; le rouge aux erreurs et aux suppressions.
- Pas de tics d'IA dans les textes visibles : ni flèches « → », ni tirets longs « — »,
  ni points médians en série « · », ni ✦, ni émojis. Ponctuation ordinaire.
- Les textes disent ce qui se passe, du point de vue de l'utilisateur, en phrases courtes.
- Un bouton par action ; les menus « ⋯ » sont courts et sans doublon.
- Tailwind : ne code jamais en dur relative/absolute dans un composant qui accepte className.

Navigation (non négociable)
- Chaque écran dit où l'on est (bandeau du haut : emplacement, avec un lien pour remonter).
- Le bouton « Précédent » du navigateur ramène là où l'on était, dans le même état.
- Une adresse copiée et rouverte affiche la même chose (l'état utile est dans l'URL).
- Aucune impasse : chaque écran vide ou refusé propose quoi faire ensuite.
- Les anciennes URL restent valides et redirigent.

Périmètre
- Backend : uniquement clinic/. Ne touche ni sfd/ ni backend/ sans me demander.
- Deux éditeurs de procédure existent et RESTENT deux : le panneau à côté du chat
  (SttPanel) et l'éditeur de l'espace de travail (ProcedureEditor dans WorkspaceShell).
  On ne les fusionne pas, on n'en supprime aucun. Une fonction par étape ajoutée à l'un
  passe par un composant partagé utilisé par les deux, jamais par une copie.

Éviter les bricolages (non négociable)
- Comprends avant de changer : lis le code qui produit le comportement, ses appelants et
  ses tests. Si tu ne sais pas pourquoi une chose est comme elle est, demande.
- Corrige la cause, pas le symptôme : pas de setTimeout pour « laisser le temps », pas de
  try/catch qui avale une erreur pour faire taire un écran, pas de CSS qui cache un
  élément au lieu de ne pas le rendre, pas de texte d'interface qui masque un problème
  du serveur.
- Pas de copier-coller d'un composant pour le modifier à côté : on factorise ou on
  paramètre le composant existant.
- Pas de second chemin parallèle (nouvelle route, nouveau store, nouvelle page) quand un
  chemin existe déjà : on le corrige.
- Pas de drapeau, de cas particulier ou de condition sur un nom de client, une adresse
  e-mail, un identifiant d'organisation ou un titre de procédure.
- Pas de changement de format de données, d'URL publique ou de contrat d'API « au
  passage » : c'est une décision à me présenter.
- Si la bonne correction est plus grosse que le lot, dis-le et propose de la découper,
  plutôt que livrer un contournement.
- Une demande ambiguë se clarifie par une question, pas par une interprétation large.

Vérifications obligatoires en fin de lot
- Backend : clinic/.venv/Scripts/python.exe -m pytest clinic/tests (tous verts).
- Frontend (dans frontend/) : npx tsc --noEmit (pas plus d'erreurs qu'avant le lot),
  npm run build.
- Captures Playwright à 1440 x 860 (chat ouvert) et à 390 x 844 (téléphone), pour chaque
  écran touché, avant et après. Regarde-les toi-même : texte coupé, chevauchement,
  bouton sans libellé, écran vide sans explication.
- Rapport final : ce qui a changé, captures, sources de la recherche, ce qui n'a PAS été
  fait et pourquoi, points à décider par moi.
```

---

## Prompt 1 : N1, deux éditeurs, des entrées cohérentes

```
Applique les RÈGLES COMMUNES de docs/prompts-navigation.md.

Constat (vérifié dans le code le 2026-12-08)
Une même procédure s'ouvre à des endroits différents selon l'endroit où l'on clique :
- Référentiel, clic sur le nom : onOpenEditor, qui ouvre l'éditeur de l'espace de travail
  (frontend/src/components/orchestration/ProceduresLibrary.tsx,
  frontend/src/app/(processmate)/orchestration/page.tsx, onOpenEditor vers l'onglet workspace).
- Référentiel, cases AS IS / TO BE ou « ⋯ > Ouvrir dans le chat » : le panneau à côté du
  chat (/?procedure=<id>, SttPanel). C'est le seul endroit qui a AS IS / TO BE, Comparer,
  Irritants et pistes, et la mise à niveau du TO BE par le chat.
- Barre latérale, menu « Plus » : « Studio complet » (/orchestration?module=stt), un troisième
  accès au même travail.
- Autres entrées à recenser : accueil /espace (« Mes procédures », « Reprendre »), tâches
  (« À faire »), emplacements de campagne, tableau croisé des irritants
  (IrritantsOverview.tsx), recherche (SearchDialog), notifications.
Résultat : l'utilisateur clique sur le nom, ne trouve pas le TO BE ni les pistes, et
conclut que la fonction n'existe pas. Le problème n'est pas qu'il y ait deux éditeurs :
c'est qu'on ne sait pas dans lequel on arrive, ni que l'autre existe.

Ce qu'il ne faut pas comprendre de travers
- On NE fusionne PAS les deux éditeurs et on n'en supprime aucun. Les deux restent.
- On ne recopie pas AS IS / TO BE, Comparer ou les irritants dans l'éditeur de l'espace
  de travail en dupliquant du code. Si une fonction doit exister des deux côtés, elle
  passe par un composant partagé, et seulement après mon accord.
- On ne retire pas « Studio complet » et on ne change pas son URL sans mon accord.
- On ne renvoie pas tout vers un seul éditeur « pour simplifier ».

Inspiration à chercher
Dans Claude, un artifact s'ouvre toujours au même endroit quelle que soit l'entrée
(message, liste, lien) ; dans ChatGPT, un canvas s'ouvre toujours à côté de sa
conversation, et l'on passe de la vue d'ensemble à l'édition sans perdre l'élément en
cours. Vérifie comment chacun : annonce où l'on arrive, permet de basculer d'une vue à
l'autre sur le même élément, et ramène à la liste.

Objectif
Deux éditeurs, des entrées cohérentes : chaque entrée mène à l'éditeur qui convient selon
une règle simple, la même partout ; dans chaque éditeur, on voit que l'autre existe et on
y passe en un clic, sur la même procédure, la même version (AS IS ou TO BE) et la même vue.

À faire
1. Recense TOUTES les entrées vers une procédure (grep des onOpenEditor, onOpenStudio,
   openEditorTab, href contenant ?procedure=, router.push vers une procédure). Tableau :
   entrée, fichier, destination actuelle.
2. Compare fonction par fonction les deux éditeurs et « Studio complet » : ce que chacun
   a, ce que l'autre n'a pas. Tableau. Dis aussi à quoi sert chacun, d'après le code et
   l'historique git, sans supposer.
3. Propose la règle d'orientation, en mots d'utilisateur (par exemple : « travailler la
   procédure avec l'assistant, ses versions et son analyse » d'un côté, « l'éditer en
   détail » de l'autre), et la destination de chaque entrée selon cette règle.
   ATTENDS MON ACCORD.
4. Après accord : chaque entrée suit la règle ; rien d'autre ne change.
5. Bascule visible dans les deux éditeurs : une action nommée clairement (par exemple
   « Ouvrir à côté du chat » / « Ouvrir dans l'éditeur ») qui garde la procédure, la
   version et la vue (paramètres d'URL existants : procedure, vue, axe ; propose un
   paramètre pour la version s'il manque).
6. Ce qui n'existe que d'un côté est signalé de l'autre, avec le lien, au lieu d'être
   absent en silence. Exemple : dans l'éditeur de l'espace de travail, une procédure qui a
   un TO BE l'indique (« Cette procédure a une version TO BE ») avec le lien pour l'ouvrir.
7. Le bouton « Précédent » ramène à la liste d'où l'on vient (référentiel ouvert au même
   endroit, filtres et recherche conservés).

Critères d'acceptation
- Chaque entrée recensée mène à l'éditeur prévu par la règle validée.
- Depuis chaque éditeur, on passe à l'autre en un clic sur la même procédure, version et vue.
- Une procédure qui a un TO BE ou des irritants le dit dans les deux éditeurs.
- Aucun composant copié : un grep montre que les éléments communs viennent du même fichier.
- Un lien copié depuis la barre d'adresse rouvre exactement la même procédure, version et vue.
```

---

## Prompt 2 : N2, des mots simples et stables

```
Applique les RÈGLES COMMUNES de docs/prompts-navigation.md. Le lot 1 est fait.

Constat (vérifié le 2026-12-08)
Trop de mots voisins pour des choses différentes :
- « Accueil » mène à /espace, alors que « Espace de travail » (onglet workspace, titre
  « Mon espace de travail » dans TAB_TITLES de orchestration/page.tsx) est autre chose ;
  la barre latérale montre aussi « L'espace de l'organisation ».
- Campagne et Projet se recoupent (docs/securite-et-espaces.md : la campagne dit quoi
  livrer, le projet où l'on travaille, un projet par campagne).
- « Studio », « Studio complet », « chat », « conversation », « assistant » désignent des
  morceaux du même travail.
- Libellés à recenser : frontend/src/components/home/AppShell.tsx (ORG_PAGES, sections
  « Mon travail », « Récents »), TAB_TITLES, en-têtes de pages, boutons, états vides,
  messages d'erreur, page /guide, courriels (clinic/email_sender.py).

Ce qu'il ne faut pas comprendre de travers
- On change des MOTS visibles, pas les objets : aucune table, colonne, valeur stockée,
  rôle ou route ne change de nom. Les URL restent (redirection si un chemin change).
- On ne fusionne pas Campagne et Projet, ni deux écrans, sous prétexte de vocabulaire.
- On ne renomme rien avant que j'aie validé le glossaire.
- Pas de remplacement aveugle par expression régulière : chaque occurrence est relue
  dans son contexte (un même mot peut être juste à un endroit et faux à un autre).

Inspiration à chercher
Claude et ChatGPT tiennent avec très peu de noms (conversations, projets, et l'objet
produit : artifact ou canvas) et ne les changent pas d'un écran à l'autre. Vérifie
comment chacun nomme : l'accueil, la liste des conversations, un projet et ce qu'il
contient, les réglages du compte et ceux de l'organisation (équipe, espace de travail
partagé).

Objectif
Un glossaire de sept mots au plus pour toute l'application, chacun avec une seule
définition, et le même mot partout (barre latérale, titres, boutons, courriels, guide).

À faire
1. Inventaire de tous les libellés de navigation et de leurs variantes (fichier, texte,
   écran). Signale les doublons et les collisions.
2. Propose le glossaire : mot, définition en une phrase, ce qu'il remplace, exemples
   d'écrans. Pistes à évaluer, sans les imposer : un seul mot pour l'accueil ; renommer
   « Espace de travail » (par exemple « Éditeur ») pour qu'il ne heurte plus « Accueil » ;
   dire clairement le lien entre campagne et projet là où les deux apparaissent.
   ATTENDS MON ACCORD : ces mots seront vus par les clients.
3. Après accord : applique le glossaire partout, y compris la page /guide, les titres de
   l'en-tête, les infobulles et les courriels. Les anciennes URL restent valides.
4. Ajoute le glossaire en tête de la page /guide.

Critères d'acceptation
- Un grep des anciens libellés ne trouve plus rien de visible par l'utilisateur.
- Aucun écran n'emploie deux mots pour la même chose ni le même mot pour deux choses.
```

---

## Prompt 3 : N3, reprendre une conversation, en le disant

```
Applique les RÈGLES COMMUNES de docs/prompts-navigation.md. Le lot 1 est fait.

Constat (vérifié le 2026-12-08)
Quand on ouvre une procédure, le panneau rouvre en silence la dernière conversation de
l'utilisateur sur cette procédure (frontend/src/components/ChatInterface.tsx :
conversationsApi.latestForProcedure dans l'effet d'ouverture ; ChatHome.tsx). On croit
partir de zéro et on retombe dans un ancien contexte, avec ses procédures jointes.

Ce qu'il ne faut pas comprendre de travers
- On ne supprime pas la reprise : reprendre la dernière conversation reste le comportement
  par défaut, simplement il est annoncé.
- On ne crée jamais une conversation sans action de l'utilisateur, et on n'en archive
  aucune automatiquement.
- On ne change pas la façon dont les procédures et leurs versions sont gardées côté
  serveur (docs/conversation-serveur.md).
- « Nouvelle conversation » ne copie pas l'historique de l'ancienne.

Inspiration à chercher
Dans Claude et ChatGPT, une conversation a une adresse à elle, son titre est affiché en
haut, et « Nouvelle conversation » part toujours de zéro ; dans un projet, la liste des
conversations du projet est visible. Vérifie comment chacun affiche la conversation en
cours, la renomme, et propose de repartir de zéro.

Objectif
L'utilisateur voit toujours quelle conversation est ouverte, et choisit entre reprendre
et repartir de zéro.

À faire
1. Quand une procédure est ouverte et qu'une conversation existe déjà sur elle : un
   bandeau discret au-dessus du chat, par exemple « Conversation du 24/11 reprise »,
   avec « Nouvelle conversation » à côté. Rien d'autre ne change sans clic.
2. L'en-tête du chat montre le titre de la conversation (renommable), comme dans le
   reste de l'application.
3. Une liste « Conversations sur cette procédure » accessible depuis le panneau (menu
   « ⋯ » ou en-tête du chat), triée par date.
4. L'URL porte la conversation (?c=) dès qu'elle existe, pour que « Précédent » et un lien
   copié rouvrent la même.
5. « Nouvelle conversation » depuis une procédure crée une conversation vierge où la
   procédure est jointe (comme on joint un fichier), et rien d'autre.

Critères d'acceptation
- Ouvrir une procédure déjà travaillée affiche le bandeau ; « Nouvelle conversation » part
  de zéro avec seulement la procédure jointe.
- Le titre de la conversation est visible et l'URL la désigne.
```

---

## Prompt 4 : N4, une barre latérale stable, selon le rôle

```
Applique les RÈGLES COMMUNES de docs/prompts-navigation.md. Le lot 2 est fait (glossaire).

Constat (vérifié le 2026-12-08)
- frontend/src/components/home/AppShell.tsx : les épingles sont gardées dans le
  navigateur seulement (localStorage pm-sidebar-pins, DEFAULT_PINS = Référentiel,
  Campagnes, Analyse, Espace de travail). Changer de PC les fait disparaître.
- « Équipe » et « Paramètres » sont réservés à l'administrateur mais cachés dans « Plus »
  par défaut, même pour lui.
- L'adresse e-mail et la déconnexion sont en haut à droite ; le profil est une page à part.
- Le bandeau du haut est vide sur plusieurs écrans (seule la procédure ouverte depuis le
  référentiel affiche « Référentiel > nom »).

Ce qu'il ne faut pas comprendre de travers
- On ne retire aucune page de la navigation et on ne change aucun droit : ce qui était
  accessible le reste, ce qui était réservé à l'administrateur le reste (le serveur
  décide, l'interface ne fait qu'afficher).
- Les épingles choisies par l'utilisateur gardent la priorité sur les épingles par défaut.
- Si la base n'est pas encore migrée, on garde le comportement actuel (navigateur) au
  lieu de casser la barre : pas d'erreur visible, pas de barre vide.
- On ne déplace pas la recherche ni « Nouvelle conversation ».

Inspiration à chercher
Dans Claude et ChatGPT, la barre latérale a toujours la même structure : en haut les
actions fréquentes (nouvelle conversation, recherche), puis les sections, puis la liste
des récents ; en bas à gauche le menu du compte (profil, réglages, organisation ou
espace de travail, aide, déconnexion). Vérifie comment chacun range les réglages de
l'organisation et ce qu'un administrateur voit en plus.

Objectif
Une barre latérale identique d'un PC à l'autre, adaptée au rôle, et un en-tête qui dit
toujours où l'on est.

À faire
1. Épingles par défaut selon le rôle (administrateur : Équipe en plus ; lecteur : ce qu'il
   peut ouvrir). Propose la liste par rôle.
2. Épingles gardées dans le compte, pas dans le navigateur. Si cela demande une colonne
   ou une table, donne-moi la migration SQL (idempotente, RLS) sans l'appliquer.
   ATTENDS MON ACCORD.
3. Menu du compte en bas à gauche : nom, organisation, Profil, Équipe (admin), Paramètres
   (admin), Guide, Se déconnecter. L'en-tête du haut ne garde que l'emplacement et les
   notifications.
4. Emplacement dans l'en-tête de chaque écran (Référentiel, Campagnes, une campagne, une
   procédure, Analyse, Équipe, Profil…), avec lien pour remonter. Réutilise ce qui existe
   (headerLeft d'AppShell, ChatHome).
5. La page en cours est toujours visible dans la barre, même si elle n'est pas épinglée.

Critères d'acceptation
- Même barre latérale sur deux navigateurs différents pour le même compte.
- Un administrateur voit Équipe sans ouvrir « Plus ».
- Chaque écran affiche son emplacement en haut.
```

---

## Prompt 5 : N5, des messages d'accès qui disent la vérité

```
Applique les RÈGLES COMMUNES de docs/prompts-navigation.md.

Constat (vérifié le 2026-12-08)
- Quand les droits ne peuvent pas être lus (serveur qui redémarre, réseau lent), l'écran
  affichait « L'accès au référentiel de l'organisation est donné par un administrateur »
  (frontend/src/components/home/AppShell.tsx), comme si le compte n'avait aucun droit.
  Le commit f1cbdea ajoute trois essais puis une relecture au retour sur l'onglet, mais
  l'état « serveur injoignable » n'a toujours pas d'écran à lui.
- Les refus du serveur (clinic/manager/access_control.py, clinic/manager/save_targets.py)
  ont chacun leur texte ; les écrans les affichent tels quels, ou pas du tout.
- Fichiers liés : frontend/src/context/AuthContext.tsx (fetchMe, NO_ACCESS),
  frontend/src/components/auth/MemberGuard.tsx, frontend/src/components/home/InvitationBanner.tsx.

Ce qu'il ne faut pas comprendre de travers
- On n'assouplit AUCUN contrôle d'accès pour faire disparaître un message : le serveur
  décide, l'interface explique.
- « Réessayer » relance la lecture des droits, il ne contourne pas un refus.
- On ne déduit pas les droits côté interface quand le serveur ne répond pas : l'écran dit
  « inconnu, serveur injoignable », il n'affiche ni accès ni refus.
- On ne change pas les textes de refus en devinant : un code stable par cas, et le texte
  vient de ce code.

Inspiration à chercher
Vérifie comment Claude et ChatGPT présentent : une panne ou une perte de connexion
(message court et « Réessayer »), un accès refusé dans un espace d'équipe, une invitation
en attente, une session expirée.

Objectif
Chaque situation a son message, qui dit ce qui se passe et quoi faire, sans confondre
« le serveur ne répond pas » et « vous n'avez pas accès ».

À faire
1. Liste les états et leur message : chargement ; serveur injoignable (avec Réessayer) ;
   session expirée (avec Se reconnecter) ; compte pas encore membre (qui contacter,
   adresse e-mail utilisée, invitation en attente si elle existe) ; organisation
   suspendue ; lecture seule ; action réservée (enregistrer sans être R ou A : dire qui
   peut donner l'accès, et proposer « Demander l'accès » si c'est faisable simplement).
2. AuthContext distingue « droits inconnus, serveur injoignable » de « pas membre » ;
   AppShell et MemberGuard affichent l'état juste.
3. Les refus du serveur gardent un code stable (par exemple dans le détail JSON) pour que
   l'interface choisisse le bon message sans dépendre du texte. Ajoute les tests.
4. Le message « pas encore membre » montre l'adresse du compte connecté : c'est la cause
   la plus fréquente d'invitation non reçue (inscription avec une autre adresse).

Critères d'acceptation
- Serveur coupé : « Serveur injoignable », bouton Réessayer, rien sur les droits.
- Compte non membre : le message dit avec quelle adresse on est connecté et quoi faire.
- Tests backend verts, dont un par code de refus.
```

---

## Prompt 6 : passe finale, parcours complets sans se perdre

```
Applique les RÈGLES COMMUNES de docs/prompts-navigation.md. Les lots 1 à 5 sont faits.

Objectif
Vérifier, comme un nouvel utilisateur, que l'on va de bout en bout sans se perdre, puis
corriger ce qui accroche (petites corrections seulement ; le reste en liste).

Ce qu'il ne faut pas comprendre de travers
- C'est un lot de vérification : pas de refonte. Une correction de plus de quelques lignes
  va dans la liste, avec sa proposition, et attend mon accord.
- On teste avec des données simulées : aucune écriture dans une organisation réelle.
- On ne « corrige » pas un test pour qu'il passe : si le parcours accroche, c'est l'écran
  qui est en cause.

Parcours à dérouler (Playwright avec données simulées, 1440 x 860 puis 390 x 844)
1. Administrateur qui arrive : accueil, référentiel, ouvrir une procédure, passer au TO BE,
   comparer, revenir au référentiel avec « Précédent », ouvrir Équipe, inviter quelqu'un.
2. Contributeur : retrouver la procédure dont il est R, la modifier dans le chat,
   l'enregistrer, soumettre.
3. Lecteur : consulter une procédure, ne voir aucune action d'écriture.
4. Compte pas encore membre, puis serveur coupé : messages du lot 5.
5. Lien copié d'une procédure (version TO BE, vue Irritants et pistes) ouvert dans un
   nouvel onglet : même écran.

Pour chaque parcours : nombre de clics, écrans traversés, moments où l'on ne sait pas
où l'on est ou quoi faire, textes encore incohérents avec le glossaire, tics d'IA restants.

Comparaison
Pour les trois parcours principaux, compare le nombre d'étapes et la clarté avec le
parcours équivalent dans Claude ou ChatGPT (ouvrir un élément d'un projet, le modifier,
le partager). Dis où processMate fait mieux, où il fait moins bien.

Rapport
Tableau des accrocs (parcours, écran, gravité, correction faite ou proposée), captures
avant / après, et la liste de ce qui reste.
```

# 1Screen Convert : guide d'utilisation

1Screen Convert transforme **votre propre** ROM Nintendo DS en une copie qui se joue sur **un seul écran**. Le fichier d'origine n'est jamais modifié : le résultat est un nouveau fichier.

> **Candidate de pré-version 2.1.0-rc.6** (`OSC-V2-1-RC6`). L'ergonomie n'a pas encore été essayée par des joueurs. La validation globale du produit n'est pas prononcée. English guide: `README.md`.

## Ce qui est pris en charge

| Jeu | Fichier exact | Sortie par défaut | Autres sorties |
|---|---|---|---|
| Pokémon Version Or HeartGold (France) | un seul dump précis, reconnu par son empreinte | `crossover-x7` | sortie historique, plusieurs variantes **expérimentales** (dont `crossover-x8`) |
| Pokémon Version Argent SoulSilver (France) | un seul dump précis, reconnu par son empreinte | aucune | **EXPERIMENTAL** seulement : à confirmer explicitement ; non pris en charge officiellement, aucun essai humain |

Le détail, sortie par sortie, est dans **`COMPATIBILITE.md`**.

**Les autres fichiers DS** passent par une voie générique, **expérimentale**, choisie automatiquement (case de confirmation obligatoire) :

| Voie | Fichiers | Résultat |
|---|---|---|
| `1screenhgss-generic` | HeartGold / SoulSilver dans toute langue, et romhacks qui gardent leur code de menus et de combat | menus, combats et questions sur l'écran du haut (transformation 1ScreenHGSS) |
| `lr-swap` | tout autre jeu DS du SDK Nintendo : Platine, Noire/Blanche, Noire 2/Blanche 2, romhacks, jeux non Pokémon | **L+R** montre l'autre écran. **Platine** : en combat, barre sur l'écran du haut (commandes, attaques, **L** maintenu pour les détails, languette « L Info ») ; sac, équipe et cible en plein écran. **Noire/Blanche, Noire 2/Blanche 2** : menu de combat et barre des attaques sur l'écran du haut ; sac, équipe, menu X et écran de sauvegarde viennent en haut |

Ce qui a vraiment été vérifié (melonDS 1.1) : barre Platine en **combats sauvages seulement** (dresseur, double, changement de Pokémon, K.O. non testés) ; Noire / Noire 2 en combat simple, et en double sur Noire 2 ; **combats triples et rotatifs non validés** (testés par le code seulement) ; **romhacks vérifiés au démarrage seulement**. Tout autre jeu, ou un jeu dont les données de combat ne sont pas confirmées (autres langues, hacks modifiés), reçoit **seulement l'échange L+R**. Tableau complet : `COMPATIBILITY.md` sur le dépôt GitHub.

Depuis la rc.6, les barres de combat du haut reprennent le style de l'écran du bas de chaque jeu (formes et couleurs redessinées par 1Screen Convert, aucun graphisme du jeu n'est fourni) : plaques hexagonales sombres pour Noire / Blanche et Noire 2 / Blanche 2, touches crème en relief sur fond vert pour Platine, et pour les sorties expérimentales HeartGold `crossover-x9` / SoulSilver `barre-attaques`, touches bicolores et cartes blanc et beige sur fond crème, page des commandes comprise. Le choix est marqué par des crochets, comme dans le jeu.

Sans référence pour votre fichier exact, le moteur le convertit deux fois et vérifie que les deux résultats sont identiques. Les fichiers illisibles et les ROM déjà converties sont refusés, avec une explication.

## Ce qu'il faut

- Windows 10 ou 11.
- **Python 3.12** avec la bibliothèque **`ndspy` 4.2.0**, et `tkinter` pour la fenêtre. Rien de cela n'est fourni dans ce dossier : désignez ce Python par la variable `OSC_PYTHON` (chemin complet de `python.exe`), ou rendez-le accessible par `py -3.12` ou `python`.
- Aucune connexion Internet.

## Démarrer

1. Copiez le dossier `1Screen-Convert-V2` dans un dossier **personnel** (par exemple vos Documents). Pas dans `Program Files`, ni sur un support en lecture seule : l'application doit pouvoir écrire ses rapports.
2. Double-cliquez sur **`Diagnostic-1Screen-Convert.cmd`**. Il vérifie l'installation et n'y laisse rien. Toutes les lignes doivent être `[OK]` (seule `tkinter` est facultative).
3. Double-cliquez sur **`1Screen-Convert.cmd`**. La fenêtre de 1Screen Convert s'ouvre.

Rien n'est installé, et ni le registre Windows ni `PATH` ne sont modifiés. Le lanceur ne cherche jamais de programme dans le dossier courant, ni de Python en dehors des trois sources ci-dessus ; il ignore l'alias « python » du Microsoft Store.

## Sur Mac (non testé sur un Mac)

- macOS avec **Python 3.12 ou plus récent** venant de python.org (il contient Tk, nécessaire à la fenêtre) et `ndspy` 4.2.0 (`python3 -m pip install ndspy==4.2.0`).
- Première fois : dans le Terminal, `chmod +x` suivi du chemin de **`1Screen-Convert.command`** (le paquet ne contient aucun fichier exécutable). Ensuite, double-cliquez dessus ; si macOS le bloque : clic droit (ou Ctrl+clic), puis **Ouvrir**.
- **Open folder** et **Reports** copient le chemin du dossier (à coller dans le Finder avec Cmd+Maj+G) : l'application ne lance aucun autre programme.
- Le glisser-déposer n'existe que sous Windows : sur Mac, utilisez le bouton **Choose a file**. Raccourcis : Cmd+O, Cmd+Entrée.
- Cette version Mac est préparée mais **n'a pas été essayée sur un Mac** : à vérifier avant de la considérer comme utilisable.

## Convertir, étape par étape

1. **Choisir une ROM** : bouton « Choisir une ROM… », puis votre fichier `.nds`. Le cadre 1 affiche ce qui est reconnu : jeu, code, taille et **empreinte SHA-256**.
2. **Si le fichier ne peut pas être converti** (illisible, déjà converti), le message le dit et rien d'autre n'est possible.
3. **Choisir la sortie** dans la liste du cadre 2. La sortie par défaut est déjà sélectionnée. Le texte en dessous indique ce qui a été démontré et **les limites**.
4. **Pour une sortie expérimentale**, cochez « Je demande explicitement cette sortie expérimentale ». Sans cette case, la conversion ne démarre pas. Gardez une copie de vos sauvegardes.
5. **Choisir le dossier de destination**, cadre 3. Il est vérifié aussitôt : un dossier en lecture seule est refusé avant toute conversion. Le nom du fichier est proposé ; vous pouvez le changer. Il doit finir par `.nds`, sans `\`, `/`, `:`, `..` ni nom réservé de Windows.
6. **Convertir**, cadre 4. La liste montre les **vraies étapes** de la conversion, cochées une à une. Il n'y a pas de pourcentage.
7. **À la fin**, le fichier est relu et son empreinte comparée à la référence : « Terminé (vérifiée) ». Pour la voie générique, c'est la seconde conversion qui sert de référence.

## Ce que l'application garantit

- **La ROM d'origine** n'est jamais ouverte en écriture, et elle est revérifiée avant et après.
- **La conversion porte sur la ROM analysée et produit la sortie choisie.** Si le fichier ou le catalogue a changé entre-temps (par exemple pendant une mise à jour), elle est refusée avant toute transformation.
- **Aucun fichier existant** n'est jamais écrasé.
- **En cas d'erreur ou d'interruption**, aucun fichier final n'est laissé, et les fichiers temporaires de la conversion sont retirés.
- **Vos sauvegardes `.sav`** ne sont jamais touchées.
- **Un rapport** est écrit dans `donnees-locales\rapports\` pour chaque tentative. Il ne contient aucun chemin complet.
- **Aucun réglage** ne permet de désactiver une vérification.

## Interrompre

Le bouton « Interrompre » agit **entre deux étapes**. L'étape « Transformation de la ROM » dure une dizaine de secondes et ne s'interrompt pas en son milieu : l'arrêt a lieu juste après. Dans tous les cas, rien n'est publié.

## Sans fenêtre

Pour un usage avancé, depuis une invite de commandes dans ce dossier :

```
1Screen-Convert.cmd --version
1Screen-Convert.cmd --diagnostic
1Screen-Convert.cmd --convertir "C:\Mes jeux\ma rom.nds" --dossier "C:\Mes jeux\sorties"
1Screen-Convert.cmd --convertir "..." --dossier "..." --sortie crossover-x8 --experimental
```

Codes de sortie : **0** réussite, **1** diagnostic en échec, **2** refus, **3** échec, **9** environnement incomplet (Python, `ndspy`, `tkinter` ou moteur introuvable).

## Vos données, la mise à jour et le retour arrière

- Tout ce que l'application écrit pour elle-même est dans **`donnees-locales\`** : `preferences.json` (deux réglages, jamais un chemin) et `rapports\`. Vos ROM converties sont là où vous les avez mises.
- **Mettre à jour** : fermez l'application, gardez `donnees-locales\` si vous voulez conserver rapports et préférences, remplacez le reste du dossier par la nouvelle version, relancez `Diagnostic-1Screen-Convert.cmd`.
- **Revenir en arrière** : même opération avec l'ancienne version. Les préférences restent compatibles : une clé inconnue est ignorée.
- Les ROM déjà produites ne changent jamais ; une sauvegarde `.sav` du jeu reste la vôtre, et n'est jamais lue ni écrite par 1Screen Convert.

## Dépannage

| Message | Que faire |
|---|---|
| « Python 3.12 introuvable » (code 9) | Installer Python 3.12 ou plus récent depuis python.org (3.13 convient aussi), ou utiliser l'EXE autonome de la page des versions ; sinon définir `OSC_PYTHON` vers un `python.exe` 3.12+ qui contient `ndspy` 4.2.0 |
| « Python 3.12 est exige (trouve : 3.11…) » (code 9) | Le Python trouvé est trop ancien : installer Python 3.12 ou plus récent, ou désigner un Python 3.12+ par `OSC_PYTHON` |
| « Dépendance manquante : ndspy » (code 9) | Copier la commande affichée sous le message (`"…python.exe" -m pip install ndspy==4.2.0`), l'exécuter dans un terminal, puis relancer ; un `ndspy` installé avec `pip --user` est trouvé. La fenêtre reste ouverte en cas d'erreur |
| « tkinter absent » (code 9) | La fenêtre ne peut pas s'ouvrir, mais le mode sans fenêtre fonctionne |
| « Moteur introuvable » (code 9) | Le dossier `moteur` manque : recopier le dossier complet |
| Diagnostic : copie de 1ScreenHGSS ou profils en échec | Le dossier `moteur` est incomplet ou modifié : recopier le dossier complet |
| Diagnostic : dossier de données en échec | Le dossier de 1Screen Convert est en lecture seule : le copier dans un dossier personnel |
| « Le dossier de destination n'est pas accessible en écriture » | Choisir un dossier personnel |
| « Ce fichier est verrouillé » | Fermer le programme qui utilise la ROM, par exemple un émulateur, puis réessayer |
| « Un fichier porte déjà ce nom » | Choisir un autre nom : rien n'est jamais écrasé |
| « La ROM a changé depuis son analyse » ou « Le catalogue a changé » | Choisir de nouveau la ROM |

## Limites connues

- La sortie par défaut, `crossover-x7`, est qualifiée seulement sur un début de partie, sur PC Windows, avec melonDS 1.1 et DeSmuME 0.9.13.
- Les sorties expérimentales, x8 comprise, ne sont pas validées en jeu.
- Voie générique : aucun résultat de référence pour votre fichier. La bascule automatique n'a été essayée que sur les premiers combats de Platine, Noire et Noire 2 français, et sur le sac, l'équipe et le résumé de Noire et Noire 2 (melonDS) ; Blanche et Blanche 2 ont le même code, sans essai. Ailleurs, `lr-swap` ne redessine rien : appuyez sur L+R quand le jeu a besoin de l'écran du bas.
- Il faut un Python 3.12 avec `ndspy` 4.2.0. Aucun exécutable autonome n'est fourni.
- Une fenêtre de console accompagne la fenêtre de l'application.

## Licence, auteur et marques

- **Licence** : 1Screen Convert (moteur, application, lanceurs, profils, recette) est un logiciel libre sous
  licence **GNU GPL version 3 ou ultérieure** (`GPL-3.0-or-later`). Texte intégral : `LICENCES/GPL-3.0.txt`.
  Il est fourni **sans aucune garantie**, dans les limites permises par la loi (articles 15 et 16 de la licence).
- **Auteur** : Copyright (C) 2026 Rob.nvr.
- **Composants tiers** : 1ScreenHGSS reste sous licence MIT (texte et avis dans `LICENCES/`). `ndspy` (GPLv3 ou
  ultérieure) et Python ne sont pas fournis dans ce dossier.
- **Marques** : 1Screen Convert est un projet indépendant. Il n'est ni affilié à Nintendo, The Pokémon
  Company, Game Freak ou Creatures, ni approuvé par eux. Les noms de jeux ne sont cités que pour indiquer la
  compatibilité ; ils appartiennent à leurs détenteurs. Aucune ROM ni donnée de jeu n'est fournie.
  *(Formulation à valider avant toute publication.)*

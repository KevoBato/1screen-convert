# Guide de première conversion

Ce guide permet de convertir sa propre ROM de Pokémon Version Or HeartGold (France) en une ROM qui se joue sur un seul écran, avec les boutons. Il ne demande pas de connaître le code.

Toutes les commandes de ce guide se tapent dans PowerShell, depuis le dossier `engine` du projet. Les tests automatiques du moteur les rejouent sur une ROM factice : `tests/test_guide.py`.

## 1. Présentation et limites de la V1

OSC lit un dump de jeu, vérifie son empreinte, puis écrit une **nouvelle** ROM `.nds`. Le fichier d'origine n'est jamais modifié. Le résultat est une vraie ROM transformée : elle ne dépend pas d'un réglage particulier de l'émulateur, en dehors de l'affichage d'un seul écran.

Par défaut, la sortie est la variante `crossover-x7` :
- menu X en deux colonnes de texte, façon GBA ;
- menu de combat en grille 2 × 2 (ATTAQUE, SAC, POKéMON, FUITE) avec un curseur triangulaire ;
- invites Oui/Non soulignées.

| Statut | Valeur |
|---|---|
| Esthétique de x7 | `VALIDATED_BY_USER` |
| Qualification technique de x7 | `PASS_LIMITED`, sur melonDS 1.1 (banc A0) et DeSmuME 0.9.13 (banc D0) |
| Validation globale du produit | `NO` |
| Dispositions spéciales | `NOT_RUN` |

Cette V1 ne prend en charge **qu'un seul dump** : HeartGold France, SHA-256 `ee540ea4eff5268e8b7a85bc63db654c627dd82c25ebe921211870646b25356a`. Toute autre ROM est refusée, même un autre dump du même jeu. Les limites sont détaillées aux sections 13 et 14.

## 2. Prérequis logiciels

| Élément | Version | Rôle |
|---|---|---|
| Windows | 10 ou 11 | Seul système essayé |
| Python | 3.12 | Exécute OSC |
| ndspy | 4.2.0 exactement | Lit et réécrit la ROM. Une autre version est refusée (`ENGINE_VERSION_MISMATCH`) |
| Le dossier `engine` | Tel que fourni | Contient OSC et une copie vérifiée de 1ScreenHGSS 0.3 |
| Un émulateur | melonDS 1.1 ou DeSmuME 0.9.13 | Pour jouer. Ce sont les seules versions essayées |

Il ne faut ni BIOS, ni firmware, ni compilateur. OSC ne fournit aucune ROM Nintendo et n'en télécharge aucune.

## 3. Préparation de l'environnement Windows

À faire une seule fois. L'installation de `ndspy` demande un accès à Internet.

1. Installez Python 3.12 pour Windows, avec le lanceur `py`.
2. Ouvrez PowerShell dans le dossier `engine`.
3. Créez l'environnement à côté de `engine`, dans `..\env\py312`, puis installez la dépendance :

```powershell
py -3.12 -m venv ..\env\py312
..\env\py312\Scripts\python.exe -m pip install -r requirements.txt
```

4. Vérifiez que tout est en place. La liste des profils doit s'afficher, sans erreur :

```powershell
..\env\py312\Scripts\python.exe -B -m osc profiles
```

Si l'environnement existe déjà (poste de développement), passez directement à la section 4.

## 4. Utiliser un dump personnel compatible

Utilisez uniquement un dump que vous avez fait vous-même, depuis votre propre cartouche. Ce guide ne dit pas où trouver une ROM, et le projet n'en distribue aucune.

Rangez le dump où vous voulez. Dans les exemples, il s'appelle `D:\MesRoms\HeartGold-FR.nds`. Évitez les espaces dans le chemin, ou mettez le chemin entre guillemets.

## 5. Vérifier et identifier la ROM

`identify` décrit le fichier : titre, code de jeu, taille et empreintes.

```powershell
..\env\py312\Scripts\python.exe -B -m osc identify D:\MesRoms\HeartGold-FR.nds
```

`check` dit si la ROM peut être convertie, et ce qui serait produit :

```powershell
..\env\py312\Scripts\python.exe -B -m osc check D:\MesRoms\HeartGold-FR.nds
```

Pour le bon dump, `check` affiche `Decision   : PROFILE_MATCH` et un motif qui cite `variante par defaut crossover-x7`. Le code de sortie vaut alors `0`. Pour tout autre fichier, il vaut `2` et le motif explique le refus (section 11).

## 6. Convertir

```powershell
..\env\py312\Scripts\python.exe -B -m osc convert D:\MesRoms\HeartGold-FR.nds -o out\heartgold-x7.nds
```

Aucune option n'est nécessaire : x7 est choisie automatiquement pour ce dump. Le résultat est toujours le même fichier, octet pour octet :

| Sortie | Taille | SHA-256 |
|---|---|---|
| `crossover-x7`, par défaut | 127 473 864 octets | `a558ec7e74e691a3609db9425d276aedecc7a809e9030dde8561a8ce6418542b` |

OSC vérifie cette empreinte avant de livrer le fichier. Si elle diffère, rien n'est livré.

## 7. Où trouver la sortie et les rapports

- La ROM convertie est dans `engine\out\`. OSC refuse d'écrire ailleurs, et n'écrase jamais un fichier existant : choisissez un autre nom.
- Sans `-o`, la sortie s'appelle `out\<nom du dump>-osc.nds`.
- Chaque conversion, réussie ou refusée, laisse un rapport dans `engine\reports\`, en `.json` et en `.txt`.
- Le rapport donne :
  - les empreintes ;
  - la sortie choisie (`Choix   : crossover-x7`) ;
  - ses validations et ses limites ;
  - les trois statuts : esthétique, qualification technique, validation du produit.

## 8. Jouer avec melonDS

Version essayée : melonDS 1.1, sous Windows.

1. Ouvrez `out\heartgold-x7.nds` (menu File, puis Open ROM).
2. Affichez seulement l'écran du haut : menu View, Screen sizing, **Top only**. C'est le réglage `ScreenSizing = 4` des campagnes. Laissez les écrans dans l'ordre normal, sans échange.
3. Dans Config, Input and hotkeys, associez les boutons A, B, X, Y, L, R, Start, Select et la croix aux touches de votre choix. L et R pressés ensemble échangent les écrans (section 15).
4. Jouez aux boutons. La souris et l'écran tactile ne sont pas nécessaires pour le parcours essayé.

Le banc qualifié (A0) utilisait le rendu logiciel, sans JIT, avec démarrage direct.

## 9. Jouer avec DeSmuME

Version essayée : DeSmuME 0.9.13, sous Windows.

1. Ouvrez `out\heartgold-x7.nds`.
2. Choisissez l'affichage **d'un seul écran**, écran du haut en premier. C'est le réglage `LCDsLayout=2` des campagnes, avec l'écran du haut en premier. N'utilisez pas « Main screen first » : la ROM convertie affiche tout sur l'écran du haut physique.
3. Associez les boutons dans la configuration des contrôles, L et R compris (section 15).

Le banc qualifié (D0) utilisait l'interpréteur et le rendu logiciel, avec démarrage direct.

## 10. Sauvegardes et reprise

- Sauvegarder en jeu (menu X, SAUVER), quitter, puis reprendre : vérifié sur melonDS A0 et DeSmuME D0 (scénario S5).
- La ROM convertie garde le format de sauvegarde du jeu, et les campagnes ont repris des copies de sauvegardes existantes. Faites toujours une copie de votre sauvegarde avant d'essayer.
- Chaque émulateur range ses sauvegardes à sa façon. melonDS cherche en général un fichier `.sav` au même nom que la ROM. Pour garder votre partie avec la nouvelle ROM, copiez la sauvegarde sous le nom de `heartgold-x7`.
- Une sauvegarde d'un émulateur n'est pas forcément lisible directement par l'autre.
- Le jeu garde ses boutons natifs OUI/NON pour confirmer une sauvegarde.
- Pour reprendre la même partie avec la sortie historique, puis revenir à x7 : section 14.

## 11. Codes d'erreur et solutions

Codes de sortie : `0` réussite, `2` refus (rien n'a été produit), `3` échec du moteur (ce qui avait été publié est retiré).

| Code | Sens | Que faire |
|---|---|---|
| `ROM_UNKNOWN` | Jeu reconnu, mais ce dump précis n'a pas de profil | Seul le dump HeartGold France de la section 1 est pris en charge |
| `ROM_ALREADY_PATCHED` | Le fichier est déjà une sortie d'OSC ou de 1ScreenHGSS | Fournir le dump d'origine, pas une ROM convertie |
| `GAME_UNSUPPORTED` | Autre jeu Pokémon, non pris en charge | Aucun contournement |
| `GAME_UNKNOWN` | Code de jeu inconnu | Vérifier le fichier |
| `ROM_INVALID`, `NOT_A_ROM` | En-tête invalide, ou fichier trop court | Refaire le dump |
| `PROFILE_MISMATCH` | Empreinte connue, mais taille, SHA-1 ou code différents | Refaire le dump |
| `INPUT_NOT_FOUND`, `INPUT_NOT_A_FILE`, `INPUT_UNREADABLE` | Chemin d'entrée faux ou illisible | Vérifier le chemin |
| `VARIANT_UNKNOWN` | Nom de variante inconnu | Voir `osc profiles` |
| `VARIANT_MISMATCH` | Variante prévue pour une autre empreinte | Utiliser le dump attendu |
| `EXPERIMENTAL_NOT_ALLOWED` | Variante expérimentale demandée sans `--experimental` | Ajouter `--experimental`, ou garder le défaut |
| `OUTPUT_EXISTS` | Le fichier de sortie existe déjà | Choisir un autre nom |
| `OUTPUT_OUTSIDE_ROOT` | Sortie demandée hors de `engine\out\` | Écrire dans `out\` |
| `OUTPUT_BAD_NAME`, `OUTPUT_BAD_PATH`, `OUTPUT_IS_INPUT` | Nom sans `.nds`, chemin impossible, ou sortie égale à l'entrée | Corriger `-o` |
| `DEPENDENCY_MISSING` | `ndspy` absent | Refaire la section 3 |
| `ENGINE_VERSION_MISMATCH` | Mauvaise version de `ndspy` ou de 1ScreenHGSS | Installer `ndspy` 4.2.0 via `requirements.txt` |
| `VENDOR_ALTERED` | La copie de 1ScreenHGSS a été modifiée | Restaurer le dossier `engine` d'origine |
| `REGISTRY_INVALID` | Un fichier de `profiles\` est invalide | Restaurer le dossier `profiles` d'origine |
| `OUTPUT_MISMATCH` | La sortie n'a pas l'empreinte attendue : rien n'est livré | Vérifier `ndspy` 4.2.0 et le dossier d'origine, puis signaler le rapport |
| `INPUT_CHANGED` | La ROM d'entrée a changé pendant la conversion | Relancer sans toucher au fichier |
| `REPORT_FAILED` | Le rapport n'a pas pu être écrit : la conversion est annulée | Vérifier l'espace disque et les droits sur `reports\` |
| `IO_ERROR` | Erreur d'écriture ou de lecture | Vérifier l'espace disque et les droits |

Le rapport de `reports\` donne toujours le code et le motif.

## 12. Variantes historiques et expérimentales

La liste complète s'affiche avec `osc profiles`. Chaque sortie a sa propre empreinte exacte.

La **sortie historique** est l'interface d'origine de 1ScreenHGSS 0.3, sans le menu GBA. Elle reste disponible par son nom, sans option supplémentaire :

```powershell
..\env\py312\Scripts\python.exe -B -m osc convert D:\MesRoms\HeartGold-FR.nds -o out\heartgold-historique.nds --variant 1screenhgss-historique
```

Elle produit `39a8324d31d45f130573748d9ef63db6528434f0cc95f29a94eeff2e552187e9` (127 410 376 octets). Elle a été qualifiée en FT-M01, FT-M03-A et FT-M03-B, et son interface n'est pas validée.

Les **variantes expérimentales**, de `crossover-x1` à `crossover-x6`, sont des étapes de travail. Elles exigent `--experimental` :

```powershell
..\env\py312\Scripts\python.exe -B -m osc convert D:\MesRoms\HeartGold-FR.nds -o out\heartgold-x5.nds --experimental --variant crossover-x5
```

L'ancienne commande `--experimental --variant crossover-x7` donne toujours exactement la même ROM que le défaut.

## 13. Compatibilités testées et non testées

| Élément | État |
|---|---|
| melonDS 1.1, Windows, banc A0 | Testé avec x7 |
| DeSmuME 0.9.13, Windows, banc D0 | Testé avec x7 |
| melonDS A1 à A3, DeSmuME D1 | Testés avec la sortie historique seulement |
| Autres émulateurs, autres versions, autres systèmes | Non testés |
| Console réelle, linker, RG35XX SP et autres consoles portables | Non testés ; non nécessaires pour cette V1 |
| HeartGold France, ce dump précis | Seul dump accepté |
| SoulSilver France, ce dump précis (`IPGF-ba78f6ff`) | **EXPERIMENTAL** : seulement avec `--experimental` ou la case de confirmation (annexe SoulSilver) |
| Autres dumps HeartGold, autres dumps SoulSilver, autres jeux | Refusés |

## 14. Limitations connues

**Testé avec x7, sur melonDS 1.1 (A0) et DeSmuME 0.9.13 (D0) :**
- démarrage, exploration, menu X, sauvegarde et reprise ;
- combat sauvage : menu 2 × 2, attaque, sac, fuite, capture avec une Poké Ball ;
- combat de dresseur, contre le rival et le Gamin Mandé de la Route 30, y compris le refus de FUITE ;
- Oui/Non de combat :
  - « Voulez-vous changer de Pokémon ? » contre un dresseur : OUI, NON et B ;
  - « Utiliser un autre Pokémon ? » après un K.O. en combat sauvage : OUI ouvre l'équipe, NON et B tentent la fuite ;
  - le surnom après une capture : OUI ouvre le clavier, NON garde le nom (choix joués sur DeSmuME) ;
- Oui/Non de terrain : l'infirmière du Centre Pokémon ;
- la même sauvegarde reprise avec la sortie historique, puis de nouveau avec x7 (voir plus bas).

**Limites des essais :**
- Ils couvrent seulement le début de l'aventure, jusqu'à la Route 30, sans badge.
- Sur melonDS seulement : le choix du genre, le Pr Chen, les autres Oui/Non de terrain, la démonstration de capture de la Route 29, l'appel du Pr Orme.
- Sur DeSmuME, le seul Oui/Non hors combat essayé est celui de l'infirmière.
- Après NON à l'invite « Utiliser un autre Pokémon ? », la fuite a toujours réussi pendant les essais. Une fuite ratée n'a pas été vue.

**Non testé avec x7 (`NOT_RUN`) :**
- apprentissage d'une capacité (« oublier une capacité ? »), évolution ;
- combat double, Safari, Concours, Parc. Ils utilisent le menu de combat que x7 modifie ;
- tout ce qui vient après la Route 30.

**Si un passage bloque avec x7 : la sortie historique.**
1. Avant tout, copiez votre fichier de sauvegarde dans un autre dossier. Gardez aussi une copie de secours régulière pendant la partie.
2. Convertissez la sortie historique (section 12). Elle garde l'interface d'origine de 1ScreenHGSS, sans le menu de combat 2 × 2.
3. Sur le même émulateur, copiez votre sauvegarde sous le nom de cette ROM, par exemple `heartgold-historique.sav` pour melonDS (section 10), puis reprenez la partie.
4. Une fois le passage franchi, sauvegardez en jeu. La sauvegarde peut ensuite revenir sur x7 de la même façon.

Ce trajet a été vérifié une fois sur chaque émulateur, pour une seule partie, sur la Route 30. À chaque étape, la position, la durée de jeu et l'équipe étaient conservées. Ce n'est pas une garantie pour toutes les parties, ni pour tous les moments du jeu : gardez toujours votre copie de secours.

**Autres limites :**
- Après l'ouverture du menu de combat, la première pression peut être consommée par le jeu. C'est un comportement natif, présent aussi sans x7.
- Une pression est parfois sans effet (réserve AN-04).
- Les fonctions avancées au stylet ne sont pas prises en charge.
- Les causes de certains artefacts visuels ne sont pas établies.
- Certains essais ont demandé un clic dans la fenêtre de l'émulateur pour lui donner le focus.
- Pendant l'appel du Pr Orme, le texte de l'appel est sur l'écran caché : il faut L+R (section 15).
- La compatibilité complète de HeartGold n'est pas démontrée : aucun parcours n'est garanti en dehors de ceux listés plus haut. La validation globale du produit n'est pas prononcée.
- **Distribution :** OSC ne contient aucune ROM ni aucune donnée de jeu. OSC est sous GPL-3.0-or-later (`LICENSE`) ; 1ScreenHGSS reste sous MIT et `ndspy` sous GPL. Ce guide n'autorise aucune distribution publique, ni d'OSC ni des ROM produites. Une ROM convertie est réservée à l'usage personnel de la personne qui possède le jeu.

## 15. Appels téléphoniques et Pokégear

**Ce qui a été constaté.** En sortant de la maison de M. Pokémon, le Pr Orme vous appelle. Le jeu ouvre alors le Pokégear, mais l'écran affiché montre la liste des contacts, assombrie. Le texte de l'appel est sur l'autre écran, qui n'est pas affiché : A et B semblent sans effet. Ce comportement vient de 1ScreenHGSS, dont x7 ne modifie pas le Pokégear.

**Ce qu'il faut faire :**
1. Appuyez sur **L et R en même temps**. L'horloge et la fenêtre « Orme » apparaissent, avec le texte de l'appel.
2. Faites avancer l'appel avec A, en lisant chaque message.
3. Quand l'appel se termine, la fenêtre de message se vide, mais le Pokégear reste ouvert. Appuyez sur B : le curseur passe sur la barre du bas.
4. Appuyez de nouveau sur **L et R** : la liste des contacts et la barre réapparaissent.
5. Allez à droite jusqu'à l'icône de sortie, puis appuyez sur A. Le terrain revient de lui-même à l'écran.

**N'appuyez pas sur A à l'aveugle.** Une fois l'appel terminé, la liste des contacts reste active, même quand elle n'est pas affichée. Un A de trop appelle le contact sélectionné : pendant les essais, cela a lancé un appel à Maman. C'est sans conséquence pour la partie. Laissez cet appel se terminer avec A, puis reprenez à l'étape 3.

**L+R en général :**
- L'échange d'écrans fait partie de la ROM convertie ; le jeu ne voit pas ces deux touches. Il marche partout, sauf dans les boîtes du PC.
- Une pression sur L ou R seule est transmise au jeu, avec un léger retard.
- Il faut donc avoir associé L et R dans l'émulateur (sections 8 et 9).

**Portée :**
- Confirmé pour un seul appel : celui du Pr Orme après la maison de M. Pokémon, sur melonDS A0. L'appel à Maman lancé par erreur depuis le Pokégear affichait son texte au même endroit.
- Les autres appels (dresseurs enregistrés, appels reçus plus tard dans l'aventure) n'ont pas été essayés. Rien ne dit qu'ils demandent tous L+R : si le Pokégear s'affiche et que rien ne réagit, essayez L+R.
- Ce passage n'a pas été joué sur DeSmuME.
- Aucune bascule automatique vers le texte de l'appel n'existe à ce jour.

## Annexe : SoulSilver France (expérimental)

Un seul dump SoulSilver France est reconnu, par son empreinte exacte (`IPGF-ba78f6ff`). Il est **expérimental** :
il n'est jamais converti sans demande explicite (`--experimental` en ligne de commande, case de confirmation dans
l'application), et tout autre dump SoulSilver est refusé.

| Élément | État (MACRO-07) |
|---|---|
| Conversion | sortie exacte attendue (empreinte vérifiée par le moteur), déterministe, sans dégradation |
| Observé sur melonDS 1.1, écran du haut seul, par un banc automatique | démarrage, nom, menu X (après le dialogue avec la mère), starter, déplacements, premier combat sauvage, sauvegarde et reprise |
| Non testé | combat de dresseur, capture, fuite, objets en combat, Centre, Boutique, Carte et Radio du Pokématos, sessions de 20 minutes et plus, DeSmuME, **aucun essai par une personne** |

Le menu X n'apparaît qu'après le premier dialogue avec la mère, et le Pokématos n'est remis qu'au retour à la
maison : c'est le déroulement normal du jeu. SoulSilver n'est **pas** pris en charge officiellement.

**Variante expérimentale `curseur-combat` (AN-04).** Sur la sortie SoulSilver, au premier tour d'un combat, ATTAQUE
paraît choisi mais la première touche ne déplace pas le curseur : le jeu l'active seulement, comme sur la console où
il apparaît alors sur l'écran tactile. La variante `curseur-combat` (`--variant curseur-combat --experimental`)
n'affiche aucune sélection tant que le curseur du jeu est inactif : la première touche fait apparaître la bande sur
ATTAQUE, la seconde la déplace. Observée en laboratoire (melonDS 1.1, banc automatique, 14 combats) ; sortie
confirmée par une conversion complète du dump. Sans cette variante, rien ne change.

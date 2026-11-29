# 1Screen Convert (OSC) : moteur de conversion mono-ecran de jeux DS

Produit une ROM `.nds` mono-ecran distincte, uniquement a partir d'un dump dont
l'empreinte exacte correspond a un profil verifie. Tout le reste est refuse.

**Etat actuel :** un seul profil, HeartGold France `IPKF-f0901656`, en
`PARTIALLY_SUPPORTED`. Sa sortie par defaut est la variante `crossover-x7`. L'architecture
accepte d'autres profils, mais aucun autre jeu n'est compatible a ce jour. La validation
globale du produit n'est pas prononcee : `GLOBAL_PRODUCT_VALIDATION: NO`.

Pour une premiere conversion, sans connaitre le code : [GUIDE.md](GUIDE.md).

## Utilisation

Python 3.12 et `ndspy` 4.2.0, deja presents dans `..\env\py312`. Depuis `engine\` :

```powershell
..\env\py312\Scripts\python.exe -B -m osc profiles
..\env\py312\Scripts\python.exe -B -m osc identify <rom>
..\env\py312\Scripts\python.exe -B -m osc check <rom>
..\env\py312\Scripts\python.exe -B -m osc convert <rom> -o out\nom.nds
```

Sans `--variant`, la conversion produit la variante par defaut du profil, `crossover-x7`.
La sortie historique 1ScreenHGSS reste disponible par son nom, `1screenhgss-historique`.
Les autres variantes sont experimentales et exigent `--experimental` :

```powershell
..\env\py312\Scripts\python.exe -B -m osc convert <rom> -o out\historique.nds --variant 1screenhgss-historique
..\env\py312\Scripts\python.exe -B -m osc convert <rom> -o out\x5.nds --experimental --variant crossover-x5
```

Codes de sortie : `0` reussite, `2` refus, `3` echec du moteur.

Les sorties vont dans `out\` et les rapports dans `reports\`, tous deux hors de Git.
Un fichier existant n'est jamais ecrase.

## Echecs et rapports

Chaque `convert` produit un rapport JSON et texte, sauf si son ecriture echoue : la
console affiche alors `Rapport : NON ECRIT`, et une conversion reussie est annulee.

Un controle qui echoue apres la publication retire la sortie de cette conversion, et
elle seule. Le rapport en donne l'etat dans `output.state` :

| Etat | Sens |
|---|---|
| `PUBLISHED` | Sortie livree |
| `REMOVED` | Sortie retiree apres un echec |
| `ALREADY_GONE` | Sortie disparue avant le retrait |
| `RETAINED_NOT_OURS` | Le fichier a ete remplace par un tiers : il reste intact |
| `RETRACT_FAILED` | Retrait impossible : examiner `out\` |

La section `provenance` donne les versions, le commit, l'etat Git et les empreintes
du profil et du manifeste amont. Toute donnee indisponible vaut `UNKNOWN`. Les rapports
ne citent aucun chemin absolu : le nom du fichier et son empreinte suffisent.

Le rapport nomme la sortie choisie, ses seules validations et ses limites. Sa derniere
ligne distingue trois statuts : validation esthetique, qualification technique et
validation globale du produit, qui reste `NO`.

## Tests

```powershell
..\env\py312\Scripts\python.exe -B -m unittest discover -s tests -t .
```

Ils utilisent des ROM synthetiques, sans donnee de jeu. Les commandes de `GUIDE.md` sont
jouees par `tests/test_guide.py`.

## Architecture

| Fichier | Role |
|---|---|
| `osc/identify.py` | En-tete, CRC, empreintes, marqueur de ROM deja patchee |
| `osc/registry.py` | Profils, variantes et familles, decision de compatibilite |
| `osc/pipeline.py` | Controles, transformation, verification, publication sans ecrasement |
| `osc/adapters/` | Une strategie par famille de jeux |
| `osc/report.py` | Rapport JSON et texte pour chaque tentative |
| `osc/provenance.py` | Versions, commit et etat Git des rapports |
| `osc/vendor.py` | Controle d'integrite de la copie amont |
| `osc/ui/` | Couches visuelles, en donnees seules |
| `profiles/` | Ce qui est demontre, et rien d'autre |
| `profiles/variants/` | Variantes d'un profil exact |

## Ajouter un profil

1. Creer `profiles/<id>.toml` avec l'empreinte exacte d'entree et le statut `EXPERIMENTAL` (un jeu
   reel servi par un adaptateur experimental va dans `profiles/experimental/`, toujours `EXPERIMENTAL`).
2. Choisir un adaptateur existant, ou en ajouter un dans `osc/adapters/`.
3. Convertir avec `--experimental`, puis valider en jeu.
4. Passer en `PARTIALLY_SUPPORTED` seulement avec l'empreinte de sortie et une validation.
5. Mettre a jour `ShippedRegistry` : ce test verrouille volontairement la liste des profils.

Une famille de `families.toml` n'autorise jamais rien. Meme jeu ne veut pas dire
meme code : aucune adresse ni aucun patch n'est suppose valable d'une ROM a l'autre.

## SoulSilver (experimental)

`hgss_ss_1screen` sert le seul dump SoulSilver France `IPGF-ba78f6ff` (`profiles/experimental/IPGF-ba78f6ff.toml`).
Il est livre mais EXPERIMENTAL : absent du catalogue standard (`python -m osc adapters --experimental` pour le
voir), jamais converti sans `--experimental` ou la confirmation de l'application. La garde est triple : le
registre refuse tout profil ou variante non experimental d'un adaptateur experimental, le contrat refuse toute
sortie qualifiee ou par defaut, le pipeline refuse la conversion sans demande explicite. La transformation est
celle de 1ScreenHGSS ; ce qui a ete observe et ce qui ne l'a pas ete est dans `GUIDE.md` (annexe SoulSilver).

Une seule variante SoulSilver existe, EXPERIMENTALE, jamais par defaut : `curseur-combat`
(`profiles/variants/IPGF-ba78f6ff-curseur-combat.toml`, `--variant curseur-combat --experimental`). Elle ne change
que `hook_patch_set = "battle-cursor-shown"` (`osc/adapters/hgss_hook.py`) : 40 octets de la charge utile du hook,
corriges le temps de la conversion, avant injection (AN-04). Au premier tour d'un combat le jeu ouvre le menu avec
son curseur inactif, et la premiere touche ne fait que l'activer ; l'amont surlignait pourtant ATTAQUE. La
variante ne surligne rien tant que le jeu n'a pas de curseur : la premiere touche fait apparaitre la bande, comme
l'ecran tactile d'origine. La sortie par defaut de SoulSilver ne change pas.

## Variantes

Une variante vit dans `profiles/variants/`, avec l'empreinte exacte de son entree et sa
propre empreinte de sortie. Pour HeartGold, elle ne peut changer que `ui_layer`, `resource_set` et
`code_patch_set` (et `resident_patch_set` pour x8) ; pour SoulSilver, seulement `hook_patch_set`. Elle ne reprend aucune validation du profil : seules les siennes comptent,
et les limites du profil s'ajoutent aux siennes.

Une variante est `EXPERIMENTAL`, et exige alors `--experimental`, ou `PARTIALLY_SUPPORTED`.
Le registre refuse une variante `PARTIALLY_SUPPORTED` sans `[[validations]]`, ou qui n'est
pas le `default_variant` de son profil. Le defaut doit etre qualifie, sur un profil qui
l'est aussi. Le nom `1screenhgss-historique` est reserve a la sortie propre du profil.

| Variante | Statut | Etat |
|---|---|---|
| `crossover-x7` | `PARTIALLY_SUPPORTED`, par defaut | Esthetique `VALIDATED_BY_USER`, qualification `PASS_LIMITED` sur melonDS A0 et DeSmuME D0 |
| `1screenhgss-historique` | Sortie du profil | Qualification `PASS_LIMITED` (FT-M01, FT-M03-A, FT-M03-B), interface non validee |
| `crossover-x5` | `EXPERIMENTAL` | Menu X repris par x7 : `PASS_LIMITED` et `VALIDATED_BY_USER` |
| `crossover-x1`, `crossover-x2` | `EXPERIMENTAL` | Jouees en emulateur, esthetique non validee |
| `crossover-x3`, `crossover-x4`, `crossover-x6` | `EXPERIMENTAL` | Jamais essayees en emulateur |

Pour x7, sont qualifies sur melonDS A0 et DeSmuME D0 : combat de dresseur (rival en RC2,
Gamin Mande en RC2-B), invite de changement et invite apres K.O. (OUI, NON et B), Oui/Non
de combat et de l'infirmiere, aller-retour de sauvegarde avec la sortie historique (RC4,
un trajet). Restent `NOT_RUN` : apprentissage d'une capacite, evolution, combat double,
Safari, Concours, Parc. Portee et limites : `GUIDE.md`, section 14.

## Interface

`osc/ui/crossover.py` ne change que le blob de libelles : cadre, palettes et bandes du
menu X. Le code resident et la copie amont restent identiques. Le cadre et les palettes
sont partages avec les panneaux Boutique et PC.

`crossover-x2` : panneau de 160 x 80 px, pastille sans curseur, huit icones provisoires.
`crossover-x3` reprend x2 et neutralise le fond et la fleche du bas du menu X.
`osc/resources.py` remplace des membres de NARC sur place, sans rien deplacer, et ne sait
que les formats Nitro. `osc/adapters/hgss_resources.py` dit lesquels, par empreinte exacte.

`crossover-x4` est le menu X GBA compact : deux colonnes de texte, un curseur, aucun
pictogramme, 144 x 80 px. `crossover-x5` est le meme menu en 160 x 80 px, la largeur retenue.

`crossover-x6` garde le menu X de x5 et accorde le menu de combat : bande `#a0b8e8`, selection
soulignee de 2 px.

`crossover-x7` garde le menu X de x5 et fait du menu de combat une grille 2 x 2, avec curseur
triangulaire et separateur. `osc/ui/gba_compact_grid.py` dessine, et souligne toutes les invites
sous une bande sombre. `osc/adapters/hgss_code.py`, nomme par `code_patch_set`, corrige la
navigation sur empreintes exactes : tableau et deux cas de l'overlay 12, table de donnees du
hook. L'overlay 12 est alors stocke non compresse. Un correctif de code exige sa couche visuelle.

Contraintes connues : 996 octets libres dans le blob de libelles avec x5, x6 et x7, 1 936 octets
d'ITCM, et l'ARM9 ne peut pas grandir. Le hook amont ne peut pas etre recompile ici.

## Licence

Copyright (C) 2026 Rob.nvr.

1Screen Convert (OSC) est un logiciel libre : vous pouvez le redistribuer et le modifier selon les termes
de la GNU General Public License publiée par la Free Software Foundation, version 3 de la licence ou (à votre
choix) toute version ultérieure (`GPL-3.0-or-later`). Il est distribué SANS AUCUNE GARANTIE. Texte intégral :
`LICENSE`. Composants tiers : `THIRD_PARTY.md` (1ScreenHGSS reste sous MIT).

Projet indépendant, non affilié à Nintendo, The Pokémon Company, Game Freak ou Creatures. Les noms de jeux ne
servent qu'à indiquer la compatibilité (formulation à valider).

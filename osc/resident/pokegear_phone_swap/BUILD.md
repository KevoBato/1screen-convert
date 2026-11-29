# Bloc résident `pokegear-phone-swap`

Code OSC, et non code amont. Le bloc affiche automatiquement le texte des appels du Pokégear (HeartGold FR `IPKF-f0901656`), au-dessus de la charge utile 1ScreenHGSS v36.

**Le moteur n'assemble rien.** `phone_swap.bin` est livré déjà assemblé, comme `hook.bin` côté amont. `osc\adapters\hgss_resident.py` vérifie son empreinte, sa taille, sa signature et ses 16 appels `bl` avant de l'utiliser.

| Fichier | SHA-256 |
|---|---|
| `phone_swap.s` | `8f8bd22c791d3e80b640a90bc9a00fa6b9698746cac8026560c5a42d2ebb8ac8` |
| `symboles_officiels.inc` | `ad80dcbd6c6fdff249c49a1f2d0cfcb96ae6025cea2e68a99909d11c250e8404` |
| `phone_swap.bin` (832 octets) | `1f8e4673d478c5cedc66207d4ece2f535acd3f7218eec0b59389264f44c33951` |

## Reconstruction (hors moteur)

**Chaîne** : Arm GNU Toolchain 15.3.Rel2, `arm-gnu-toolchain-15.3.rel2-mingw-w64-i686-arm-none-eabi.zip`, SHA-256 `93bfdac2fc5f8ed86db08689ca23fc18603efda299afd61b50f346494da6bc19`.

**Adresse de liaison** : `0x01FFF870`, soit `load_addr + size` de la charge utile v36 (`0x01FF8620 + 29264`).

**Commandes** :

```
arm-none-eabi-as -mcpu=arm946e-s -mthumb -I . -o phone_swap.o phone_swap.s
arm-none-eabi-ld -Ttext=0x01FFF870 -o phone_swap.elf phone_swap.o
arm-none-eabi-objcopy -O binary phone_swap.elf phone_swap.bin
```

**Point de comparaison** : le résultat doit donner l'empreinte ci-dessus. `symboles_officiels.inc` est généré depuis la table de symboles du hook témoin v36, identique à l'octet près à `hook.bin`, et n'est jamais édité à la main.

## Intégration

**Insertion.** Le bloc s'ajoute **après** la sortie `crossover-x7` vérifiée (`a558ec7e…`) :
1. il est inséré juste après la charge utile, dans la même entrée d'autochargement ;
2. la liste d'autochargement est déplacée ;
3. le `bl` de la boucle principale (`0x02000DB0`) est redirigé vers `PhoneSwap_FrameEntry` ;
4. `PhoneSwap_FrameEntry` appelle `OneScreen_Frame` intact.

**Ce qui n'est jamais modifié** : le hook amont et `third_party\`.

**Licence.** Code OSC. Il appelle trois routines de la charge utile MIT de 1ScreenHGSS et lit `lr_state`, sans en copier une ligne. Il ne contient aucune donnée du jeu, seulement des adresses.

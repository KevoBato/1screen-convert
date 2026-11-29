@ Genere par outils/symboles_officiels.py depuis build/baseline/hook.nm.txt (hook temoin identique a
@ l'octet pres a la charge utile officielle v36). Ne pas editer a la main.

    .thumb_set OneScreen_Frame, 0x01FFA6C8        @ T (code Thumb)
    .thumb_set OneScreen_SetSwap, 0x01FF8818        @ T (code Thumb)
    .thumb_set OneScreen_MainRamRange, 0x01FFA268        @ t (code Thumb)
    .set cfg_app_callback, 0x01FF862C              @ t (variable du hook)
    .set lr_state, 0x01FF8718              @ t (variable du hook)


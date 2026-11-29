# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Glisser-deposer de fichiers sur la fenetre, sous Windows, sans dependance (ctypes, API Shell documentee).

`DragAcceptFiles` + sous-classement de la procedure de fenetre de Tk pour recevoir `WM_DROPFILES`. Tout echec
(autre systeme, API absente) desactive simplement la fonction : `enable()` rend False et la fenetre garde le
bouton « Choisir un fichier ». Le rappel recoit la liste des chemins deposes ; rien n'est lu ici.
"""

from __future__ import annotations

import sys

WM_DROPFILES = 0x0233
GWLP_WNDPROC = -4


class DropTarget:
    def __init__(self):
        self.enabled = False
        self._keep = None          # references gardees vivantes (procedure ctypes)
        self._old = None
        self._hwnd = None

    def enable(self, widget, callback) -> bool:
        if sys.platform != "win32":
            return False
        try:
            import ctypes
            from ctypes import wintypes
            user32, shell32 = ctypes.windll.user32, ctypes.windll.shell32
            LRESULT = ctypes.c_ssize_t
            WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
            user32.CallWindowProcW.restype = LRESULT
            user32.CallWindowProcW.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
                                               wintypes.LPARAM]
            user32.SetWindowLongPtrW.restype = ctypes.c_void_p
            user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
            user32.GetParent.restype = wintypes.HWND
            user32.GetParent.argtypes = [wintypes.HWND]
            shell32.DragQueryFileW.restype = wintypes.UINT
            shell32.DragQueryFileW.argtypes = [ctypes.c_void_p, wintypes.UINT, wintypes.LPWSTR, wintypes.UINT]
            shell32.DragFinish.argtypes = [ctypes.c_void_p]
            shell32.DragAcceptFiles.argtypes = [wintypes.HWND, wintypes.BOOL]

            widget.update_idletasks()
            hwnd = user32.GetParent(widget.winfo_id()) or widget.winfo_id()

            def proc(h, msg, wparam, lparam):
                if msg == WM_DROPFILES:
                    paths = []
                    try:
                        count = shell32.DragQueryFileW(wparam, 0xFFFFFFFF, None, 0)
                        for index in range(min(count, 16)):
                            length = shell32.DragQueryFileW(wparam, index, None, 0)
                            buf = ctypes.create_unicode_buffer(length + 1)
                            shell32.DragQueryFileW(wparam, index, buf, length + 1)
                            paths.append(buf.value)
                    finally:
                        shell32.DragFinish(wparam)
                    try:
                        widget.after(0, callback, paths)
                    except Exception:      # fenetre en cours de fermeture : le depot est ignore
                        pass
                    return 0
                return user32.CallWindowProcW(self._old, h, msg, wparam, lparam)

            self._keep = WNDPROC(proc)
            self._old = user32.SetWindowLongPtrW(hwnd, GWLP_WNDPROC, ctypes.cast(self._keep, ctypes.c_void_p))
            if not self._old:
                return False
            shell32.DragAcceptFiles(hwnd, True)
            self._hwnd, self.enabled = hwnd, True
            return True
        except Exception:
            self.enabled = False
            return False

    def disable(self) -> None:
        """Rend la procedure d'origine (a appeler avant de detruire la fenetre)."""
        if not self.enabled:
            return
        try:
            import ctypes
            ctypes.windll.shell32.DragAcceptFiles(self._hwnd, False)
            ctypes.windll.user32.SetWindowLongPtrW(self._hwnd, GWLP_WNDPROC, self._old)
        except Exception:
            pass
        self.enabled = False

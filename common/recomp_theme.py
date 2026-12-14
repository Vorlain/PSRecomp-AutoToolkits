"""One look for every toolkit window: a deep-blue console-menu palette.

Call apply(root) once the window's widgets exist. It walks the widget tree and sets colours,
fonts and relief per widget class, so the windows keep their own layout code. A button that
the window gave a background colour is treated as a primary action (accent colour); other
buttons get the quieter secondary style.

Colours and layout only: no logos, button symbols or other marks of any console maker.
"""
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

BG = "#0b1d3a"          # window
PANEL = "#12294f"       # frames inside a LabelFrame, entries
FIELD = "#0e2347"       # entry and log background
BORDER = "#2b4a7a"
TEXT = "#e8eef8"
MUTED = "#9fb3d1"
ACCENT = "#2f6fd6"      # primary buttons, focus, selected checkbox
ACCENT_ACTIVE = "#4a8af0"
SECONDARY = "#1b3765"
SECONDARY_ACTIVE = "#25477f"
LOG_BG = "#071328"
LOG_TEXT = "#cfe0ff"

_DEFAULT_BUTTON_BG = None


def _fonts(root):
    base = tkfont.nametofont("TkDefaultFont")
    family = base.actual("family")
    size = max(base.actual("size"), 10)
    return {
        "body": (family, size),
        "bold": (family, size, "bold"),
        "title": (family, size + 6, "bold"),
        "mono": tkfont.nametofont("TkFixedFont").actual("family"),
    }


def _style_widget(w, f):
    global _DEFAULT_BUTTON_BG
    if getattr(w, "_recomp_theme_header", False):
        return  # the header band is styled where it is made
    cls = w.winfo_class()
    try:
        if cls in ("Tk", "Toplevel", "Frame"):
            w.configure(bg=BG)
        elif cls == "Labelframe":
            w.configure(bg=BG, fg=MUTED, bd=1, relief="solid", highlightbackground=BORDER,
                        font=f["bold"], padx=8, pady=6)
        elif cls == "Label":
            w.configure(bg=w.master.cget("bg"), fg=TEXT)
            if str(w.cget("font")) == "TkDefaultFont":  # keep a font the window chose itself
                w.configure(font=f["body"])
        elif cls == "Entry":
            w.configure(bg=FIELD, fg=TEXT, insertbackground=TEXT, relief="flat", bd=0,
                        highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT,
                        disabledbackground=PANEL, readonlybackground=PANEL, font=f["body"])
        elif cls == "Button":
            if _DEFAULT_BUTTON_BG is None:
                _DEFAULT_BUTTON_BG = tk.Button(w.master).cget("bg")
            primary = w.cget("bg") != _DEFAULT_BUTTON_BG
            w.configure(bg=ACCENT if primary else SECONDARY, fg="white",
                        activebackground=ACCENT_ACTIVE if primary else SECONDARY_ACTIVE,
                        activeforeground="white", relief="flat", bd=0, highlightthickness=0,
                        font=f["bold"] if primary else f["body"], cursor="hand2",
                        padx=14 if primary else 10, pady=6 if primary else 3)
        elif cls == "Checkbutton":
            w.configure(bg=w.master.cget("bg"), fg=TEXT, selectcolor=FIELD,
                        activebackground=w.master.cget("bg"), activeforeground=TEXT,
                        highlightthickness=0, font=f["body"])
        elif cls == "Text":
            w.configure(bg=LOG_BG, fg=LOG_TEXT, insertbackground=LOG_TEXT, relief="flat", bd=0,
                        highlightthickness=1, highlightbackground=BORDER, font=(f["mono"], 10))
        elif cls == "Scrollbar":
            w.configure(bg=SECONDARY, troughcolor=BG, activebackground=SECONDARY_ACTIVE,
                        highlightthickness=0, bd=0)
    except tk.TclError:
        pass  # an option this widget's Tk version lacks
    for child in w.winfo_children():
        _style_widget(child, f)


def apply(root, title=None, subtitle=None):
    """Style root and everything in it. With title, add a header band above the window's content."""
    f = _fonts(root)
    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")
    style.configure("TCombobox", fieldbackground=FIELD, background=SECONDARY, foreground=TEXT,
                    arrowcolor=TEXT, bordercolor=BORDER, lightcolor=FIELD, darkcolor=FIELD)
    style.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", TEXT)],
              selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", TEXT)])
    root.option_add("*TCombobox*Listbox.background", FIELD)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)

    if title:
        children = [c for c in root.winfo_children() if c.winfo_manager()]
        band = tk.Frame(root, bg=BG)
        band._recomp_theme_header = True
        tk.Label(band, text=title, bg=BG, fg=TEXT, font=f["title"]).pack(anchor="w")
        if subtitle:
            tk.Label(band, text=subtitle, bg=BG, fg=MUTED, font=f["body"]).pack(anchor="w")
        tk.Frame(band, bg=ACCENT, height=3).pack(fill="x", pady=(6, 0))
        if children and children[0].winfo_manager() == "pack":
            band.pack(fill="x", padx=12, pady=(12, 4), before=children[0])
        elif children and children[0].winfo_manager() == "grid":
            pass  # grid windows: no band, the window's own header stays
        else:
            band.pack(fill="x", padx=12, pady=(12, 4))
    _style_widget(root, f)
    # The header and the new paddings make the window taller: let Tk size it to its content
    # instead of a fixed geometry that would clip the bottom row.
    root.update_idletasks()
    root.geometry("")

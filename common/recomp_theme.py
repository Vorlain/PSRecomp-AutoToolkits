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
CARD = "#102a52"        # cards on the Projects and History pages
OK = "#2ea043"
FAIL = "#da3633"
WARN = "#d29922"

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
    if getattr(w, "_recomp_theme_header", False) or getattr(w, "_recomp_theme_skip", False):
        return  # styled where it is made (the header band, status pills)
    cls = w.winfo_class()
    try:
        if cls in ("Tk", "Toplevel", "Frame"):
            # A frame inside a card takes the card's colour.
            bg = getattr(w, "_recomp_theme_bg", None) or getattr(w.master, "_recomp_theme_inherit", None) or BG
            w.configure(bg=bg)
            w._recomp_theme_inherit = bg if bg != BG else None
        elif cls == "Labelframe":
            w.configure(bg=BG, fg=MUTED, bd=1, relief="solid", highlightbackground=BORDER,
                        font=f["bold"], padx=8, pady=6)
        elif cls == "Label":
            w.configure(bg=w.master.cget("bg"), fg=getattr(w, "_recomp_theme_fg", TEXT))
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


def restyle(widget):
    """Style widgets made after apply(), such as cards a page builds when it is shown."""
    _style_widget(widget, _fonts(widget))


def card(parent, **pack):
    """A frame in the card colour; widgets inside it take that background when styled."""
    f = tk.Frame(parent, bg=CARD, highlightthickness=1, highlightbackground=BORDER, padx=12, pady=10)
    f._recomp_theme_bg = CARD
    return f


def label(parent, text="", muted=False, **kw):
    """A label that keeps the muted text colour when styled."""
    lab = tk.Label(parent, text=text, **kw)
    if muted:
        lab._recomp_theme_fg = MUTED
    return lab


def pill(parent, text, kind="muted", width=None):
    """A small status label: kind is ok, fail, warn, accent or muted. The theme leaves its colours alone."""
    colours = {"ok": OK, "fail": FAIL, "warn": WARN, "accent": ACCENT, "muted": SECONDARY}
    base = tkfont.nametofont("TkDefaultFont")
    lab = tk.Label(parent, text=f" {text} ", bg=colours.get(kind, SECONDARY), fg="white",
                   font=(base.actual("family"), max(base.actual("size") - 1, 8), "bold"), padx=4, pady=1,
                   **({"width": width} if width else {}))
    lab._recomp_theme_skip = True
    return lab


def _ttk_styles(root, f):
    """ttk widgets (buttons, checkboxes, entries, scrollbars) in the same palette, for windows that use them."""
    style = ttk.Style(root)
    style.configure(".", background=BG, foreground=TEXT, font=f["body"], focuscolor=ACCENT)
    btn = dict(background=SECONDARY, foreground=TEXT, bordercolor=BORDER, lightcolor=SECONDARY,
               darkcolor=SECONDARY, padding=(12, 5), font=f["body"], anchor="center")
    style.configure("TButton", **btn)
    style.map("TButton",
              background=[("disabled", PANEL), ("pressed", ACCENT), ("active", SECONDARY_ACTIVE)],
              lightcolor=[("disabled", PANEL), ("active", SECONDARY_ACTIVE)],
              darkcolor=[("disabled", PANEL), ("active", SECONDARY_ACTIVE)],
              foreground=[("disabled", MUTED)], bordercolor=[("focus", ACCENT)])
    style.configure("Accent.TButton", background=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT,
                    bordercolor=ACCENT, foreground="white", font=f["bold"])
    style.map("Accent.TButton",
              background=[("disabled", PANEL), ("active", ACCENT_ACTIVE)],
              lightcolor=[("disabled", PANEL), ("active", ACCENT_ACTIVE)],
              darkcolor=[("disabled", PANEL), ("active", ACCENT_ACTIVE)], foreground=[("disabled", MUTED)])
    style.configure("Nav.TButton", anchor="w", padding=(12, 7), background=PANEL, lightcolor=PANEL,
                    darkcolor=PANEL, bordercolor=PANEL)
    style.map("Nav.TButton", background=[("active", SECONDARY_ACTIVE)], lightcolor=[("active", SECONDARY_ACTIVE)],
              darkcolor=[("active", SECONDARY_ACTIVE)])
    style.configure("NavOn.TButton", anchor="w", padding=(12, 7), background=ACCENT, lightcolor=ACCENT,
                    darkcolor=ACCENT, bordercolor=ACCENT, foreground="white", font=f["bold"])
    for name, bg in (("TCheckbutton", BG), ("Card.TCheckbutton", CARD)):
        style.configure(name, background=bg, foreground=TEXT, indicatorbackground=FIELD,
                        indicatorforeground="white", upperbordercolor=BORDER, lowerbordercolor=BORDER,
                        indicatormargin=(0, 0, 8, 0), padding=(2, 3), font=f["body"])
        style.map(name, background=[("active", bg)],
                  indicatorbackground=[("selected", ACCENT), ("active", SECONDARY_ACTIVE)],
                  upperbordercolor=[("selected", ACCENT), ("focus", ACCENT)],
                  lowerbordercolor=[("selected", ACCENT), ("focus", ACCENT)])
    style.configure("TEntry", fieldbackground=FIELD, foreground=TEXT, insertcolor=TEXT, bordercolor=BORDER,
                    lightcolor=FIELD, darkcolor=FIELD, padding=(6, 4))
    style.map("TEntry", bordercolor=[("focus", ACCENT)], lightcolor=[("focus", FIELD)])
    style.configure("Vertical.TScrollbar", background=SECONDARY, troughcolor=BG, bordercolor=BG,
                    lightcolor=SECONDARY, darkcolor=SECONDARY, arrowcolor=TEXT, gripsize=0)
    style.map("Vertical.TScrollbar", background=[("active", SECONDARY_ACTIVE)])


class Tooltip:
    """A short help text shown when the pointer rests on a widget."""

    def __init__(self, widget, text, delay=500):
        self.widget, self.text, self.delay = widget, text, delay
        self.tip = self.job = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _e=None):
        self._hide()
        self.job = self.widget.after(self.delay, self._show)

    def _show(self):
        if not self.text:
            return
        x = self.widget.winfo_rootx() + 12
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self.tip = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        base = tkfont.nametofont("TkDefaultFont")
        tk.Label(tw, text=self.text, justify="left", wraplength=360, bg="#1d3b6e", fg=TEXT,
                 font=(base.actual("family"), max(base.actual("size"), 10)), padx=8, pady=5,
                 highlightthickness=1, highlightbackground=ACCENT).pack()

    def _hide(self, _e=None):
        if self.job:
            self.widget.after_cancel(self.job)
            self.job = None
        if self.tip:
            self.tip.destroy()
            self.tip = None


def tip(widget, text):
    """Attach a tooltip to widget; returns the widget, so calls can be chained."""
    Tooltip(widget, text)
    return widget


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
    _ttk_styles(root, f)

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

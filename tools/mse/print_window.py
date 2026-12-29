"""The window behind "Print Cards.cmd": pick cards, paste a list or open a deck, get a PDF."""

import ctypes
import os
import re
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, font, messagebox, ttk

import build_sets
import print_sheets

ALL = "All finished sets"


def title(card):
    return " - ".join(part for part in (card["Name"], card["Version"]) if part)


def change_copies(text, card, by):
    """The deck list with more or fewer copies of one card."""
    lines = text.rstrip().splitlines()
    for at, line in enumerate(lines):
        try:
            code, copies = print_sheets.parse_line(line) or ("", 0)
        except ValueError:            # a line the user is still typing
            continue
        if code == card["Card Code"]:
            break
    else:
        at, copies = len(lines), 0
    copies += by
    lines[at:at + 1] = [f"{copies}x {title(card)} [{card['Card Code']}]"] if copies > 0 else []
    return "\n".join(lines)


def sentence(problem):
    text = str(problem) or type(problem).__name__
    return text[0].upper() + text[1:]


class Window(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Print VS System cards")
        self.cards = build_sets.load_cards()
        unfinished = set(print_sheets.without_art(c["Card Code"] for c in self.cards))
        self.ready = {c["Card Code"]: c for c in self.cards if c["Card Code"] not in unfinished}
        self.sets = {c["Card Set"]: c["Set Code"] for c in self.ready.values()}

        scale = self.winfo_fpixels("1i") / 96
        px = lambda size: int(size * scale)
        self.geometry(f"{px(1180)}x{px(680)}")
        self.minsize(px(980), px(560))
        ttk.Style(self).configure("Treeview", rowheight=font.nametofont("TkDefaultFont").metrics("linespace") + px(6))
        self.columnconfigure(0, weight=3)
        self.columnconfigure(2, weight=2)
        self.rowconfigure(0, weight=1)

        # Card selector
        left = ttk.Frame(self, padding=px(10))
        left.grid(row=0, column=0, sticky="nsew")
        left.columnconfigure(1, weight=1)
        left.rowconfigure(2, weight=1)
        ttk.Label(left, text="1. Pick cards (double-click adds one)").grid(columnspan=3, sticky="w")
        ttk.Label(left, text="Search").grid(row=1, sticky="w", pady=px(6))
        self.search = tk.StringVar()
        self.search_box = ttk.Entry(left, textvariable=self.search)
        self.search_box.grid(row=1, column=1, sticky="ew", padx=px(6))
        self.which = tk.StringVar(value=ALL)
        ttk.Combobox(left, textvariable=self.which, values=[ALL, *self.sets], state="readonly", width=24
                     ).grid(row=1, column=2)
        self.table = ttk.Treeview(left, columns=("number", "name", "type"), show="headings", selectmode="browse")
        for column, words, width in (("number", "Number", 70), ("name", "Card", 280), ("type", "Type", 90)):
            self.table.heading(column, text=words)
            self.table.column(column, width=px(width), stretch=column == "name")
        self.table.grid(row=2, columnspan=3, sticky="nsew")
        bar = ttk.Scrollbar(left, command=self.table.yview)
        bar.grid(row=2, column=3, sticky="ns")
        self.table["yscrollcommand"] = bar.set

        # The chosen card
        middle = ttk.Frame(self, padding=(0, px(34), 0, 0))
        middle.grid(row=0, column=1, sticky="n")
        self.preview = ttk.Label(middle)
        self.show_picture(tk.PhotoImage(width=250, height=350))
        self.preview.grid(columnspan=2)
        ttk.Button(middle, text="Add one", command=lambda: self.change(1)).grid(row=1, column=0, sticky="ew", pady=px(8))
        ttk.Button(middle, text="Remove one", command=lambda: self.change(-1)).grid(row=1, column=1, sticky="ew")

        # The list and the PDF
        right = ttk.Frame(self, padding=px(10))
        right.grid(row=0, column=2, sticky="nsew")
        right.columnconfigure((0, 1, 2), weight=1)
        right.rowconfigure(2, weight=1)
        ttk.Label(right, text="2. Or open a deck, or type or paste a list here").grid(columnspan=3, sticky="w")
        ttk.Button(right, text="Open deck .txt", command=self.open_deck).grid(row=1, column=0, sticky="ew", pady=px(6))
        ttk.Button(right, text="Paste", command=self.paste).grid(row=1, column=1, sticky="ew", padx=px(6))
        ttk.Button(right, text="Clear", command=self.clear).grid(row=1, column=2, sticky="ew")
        self.list = tk.Text(right, width=38, height=10, undo=True, wrap="none", font="TkDefaultFont")
        self.list.grid(row=2, columnspan=3, sticky="nsew")
        self.count = ttk.Label(right, wraplength=px(330))
        self.count.grid(row=3, columnspan=3, sticky="w", pady=px(6))
        ttk.Label(right, text="3. Name the PDF").grid(row=4, column=0, sticky="w")
        self.name = tk.StringVar(value="mycards")
        ttk.Entry(right, textvariable=self.name).grid(row=4, column=1, columnspan=2, sticky="ew")
        self.make = ttk.Button(right, text="Make PDF", command=self.make_pdf)
        self.make.grid(row=5, columnspan=3, sticky="ew", pady=px(8), ipady=px(6))
        self.status = ttk.Label(right, text='Print the PDF at "Actual size" (100%).', wraplength=px(330))
        self.status.grid(row=6, columnspan=3, sticky="w")

        self.search.trace_add("write", lambda *_: self.fill_table())
        self.which.trace_add("write", lambda *_: self.fill_table())
        self.table.bind("<<TreeviewSelect>>", lambda _: self.show())
        self.table.bind("<Double-1>", lambda event: self.table.identify_row(event.y) and self.change(1))
        self.table.bind("<Return>", lambda _: self.change(1))
        self.list.bind("<<Modified>>", self.edited)
        self.fill_table()
        self.edited()
        self.search_box.focus()

    # Card selector

    def fill_table(self):
        words = self.search.get().lower().replace("-", " ").split()
        only = self.sets.get(self.which.get())
        rows = []
        for code, card in self.ready.items():
            text = f"{code} {code[:3]} {code[3:]} {title(card)} {card['Type']} {card['Team']}".lower().replace("-", " ")
            if (not only or card["Set Code"] == only) and all(word in text for word in words):
                rows.append(code)
        self.table.delete(*self.table.get_children())
        for code in rows:
            card = self.ready[code]
            self.table.insert("", "end", iid=code, values=(code, title(card), card["Type"]))
        if rows:
            self.table.selection_set(rows[0])

    def selected(self):
        chosen = self.table.selection()
        return self.ready[chosen[0]] if chosen else None

    def show(self):
        if card := self.selected():
            code = card["Card Code"]
            file = build_sets.DEFAULT_OUT / f"{code[:3]}-images" / f"{code[:3]}-{code[3:]}.png"
            if file.is_file():
                self.show_picture(tk.PhotoImage(file=file).subsample(2))

    def show_picture(self, picture):
        self.preview["image"] = picture
        self.preview.picture = picture        # tkinter forgets pictures nothing else holds

    def change(self, by):
        if card := self.selected():
            self.set_list(change_copies(self.text(), card, by))

    # The list

    def text(self):
        return self.list.get("1.0", "end-1c")

    def set_list(self, text):
        self.list.replace("1.0", "end-1c", text)
        self.list.see("end")

    def add_lines(self, text):
        self.set_list("\n".join(part for part in (self.text().rstrip(), text.strip()) if part))

    def open_deck(self, file=None):
        file = file or filedialog.askopenfilename(
            parent=self, title="Open a deck list", initialdir=Path.home() / "Downloads",
            filetypes=[("Deck lists", "*.txt"), ("All files", "*.*")])
        if not file:
            return
        try:
            self.add_lines(Path(file).read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError):
            messagebox.showerror("Open deck", f"{Path(file).name} could not be read as a text file.", parent=self)
            return
        self.name.set(Path(file).stem)

    def paste(self):
        try:
            self.add_lines(self.clipboard_get())
        except tk.TclError:
            self.status["text"] = "There is no text to paste."

    def clear(self):
        self.set_list("")

    def edited(self, _=None):
        self.list.edit_modified(False)
        try:
            order, unknown = print_sheets.choose(self.text().splitlines(), self.cards)
        except ValueError as problem:
            self.count["text"] = f"Check the list: {problem}"
            return
        cards, pages = len(order), -(-len(order) // 9)
        self.count["text"] = f"{cards} card{'s' * (cards != 1)}, {pages} page{'s' * (pages != 1)}" + (
            f". Not found: {', '.join(unknown)}" if unknown else "")

    # The PDF

    def make_pdf(self):
        try:
            order, unknown = print_sheets.choose(self.text().splitlines(), self.cards)
        except ValueError as problem:
            messagebox.showerror("Check the list", sentence(problem), parent=self)
            return
        unfinished = print_sheets.without_art(order)
        order = [code for code in order if code not in set(unfinished)]
        left_out = "".join(f"\n\n{why}:\n{', '.join(codes)}" for why, codes in (
            ("Not a card we make", unknown), ("Not finished yet", unfinished)) if codes)
        if left_out and not order:
            messagebox.showerror("Nothing to print", "None of these cards can be printed." + left_out, parent=self)
            return
        if left_out and not messagebox.askokcancel(
                "Some cards will be left out", f"Make the PDF with the other {len(order)}?{left_out}", parent=self):
            return
        name = re.sub(r'[\\/:*?"<>|]', "", self.name.get()).strip(" .") or "mycards"
        self.make["state"] = "disabled"
        self.status["text"] = "Drawing the cards. A few take seconds, a whole set about a minute and a half..."
        result = {}

        def work():
            try:
                result["path"], result["pages"] = print_sheets.make_pdf(order, self.cards, name)
            except Exception as problem:   # shown to the user in finish()
                result["problem"] = problem

        worker = threading.Thread(target=work)      # not a daemon: it must put MSE's settings back
        worker.start()

        def finish():
            if worker.is_alive():
                self.after(200, finish)
                return
            self.make["state"] = "normal"
            if "problem" in result:
                self.status["text"] = "No PDF was made."
                messagebox.showerror("No PDF was made", sentence(result["problem"]), parent=self)
                return
            self.status["text"] = (f"Done: {result['path'].name}, {result['pages']} page(s), in {result['path'].parent}\n"
                                   'Print it at "Actual size" (100%).')
            self.opened(result["path"])
        finish()

    def opened(self, path):
        os.startfile(path)


def main():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)     # sharp text on zoomed displays
    except (AttributeError, OSError):
        pass
    try:
        window = Window()
    except Exception as problem:
        messagebox.showerror("Print Cards could not start", sentence(problem))
        raise
    window.mainloop()


if __name__ == "__main__":
    main()

"""An offline, keyboard-driven view of BIMO's notes in a second terminal."""

import curses
import time
from textwrap import wrap

from app.memory import MemoryStore, STORE_ERRORS


def review(store: MemoryStore):
    try:
        curses.wrapper(_panel, store)
    except KeyboardInterrupt:
        pass
    except curses.error:
        print("Bu terminalde panel açılamadı. Liste için --memories kullan.")


def _panel(screen, store):
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    screen.timeout(1200)
    accent = curses.A_BOLD
    if curses.has_colors():
        try:
            curses.use_default_colors()
            curses.init_pair(1, curses.COLOR_CYAN, -1)
            accent |= curses.color_pair(1)
        except curses.error:
            pass
    index = 0
    selected = pending = None
    message = ""
    until = 0
    while True:
        style, rows = store.read()
        rows.reverse()
        if selected is not None:
            index = next((i for i, row in enumerate(rows) if row.id == selected), index)
        index = max(0, min(index, len(rows) - 1))
        current = rows[index] if rows else None
        selected = current.id if current else None
        if pending and current != pending:
            pending = None
            message, until = "Kayıt değişti. Silme iptal edildi.", time.monotonic() + 4
        height, width = screen.getmaxyx()
        screen.erase()

        def line(y, text, attr=0):
            if 0 <= y < height and width > 4:
                try:
                    screen.addnstr(y, 2, text, width - 4, attr)
                except curses.error:
                    pass  # Terminal resized between layout and draw.

        if height < 16 or width < 50:
            line(0, "Pencereyi büyüt · Q çıkış")
            screen.refresh()
            if screen.getch() in (ord("q"), ord("Q"), 27):
                return
            continue

        line(1, f"BIMO   /   Hafıza                      {len(rows)} not", accent)
        line(2, "Yerel kayıtlar   ·   Liste otomatik yenilenir", curses.A_DIM)
        line(4, " No    Kaynak      Not", curses.A_BOLD)
        count = height - 14
        first = max(0, min(index - count // 2, len(rows) - count))
        for i, row in enumerate(rows[first:first + count], first):
            text = f" {row.id:<5} {row.source:<11} {row.text}"
            line(5 + i - first, text.ljust(width - 4), curses.A_REVERSE if i == index else 0)
        if current:
            for n, text in enumerate(wrap(current.text, width - 5)[:4]):
                line(height - 9 + n, text)
        else:
            line(5, "Henüz not yok. Yeni notlar yanıt bitince görünür.")
            line(6, "Tanı için BIMO'yu --memory-debug ile başlat.", curses.A_DIM)
        line(height - 5, f"Kısalık {style.brevity:+}    Samimiyet {style.casual:+}    Mizah {style.humor:+}",
             curses.A_DIM)
        if pending:
            line(height - 3, f"{pending.id} numaralı not silinsin mi?", accent)
            line(height - 2, "Enter  Sil     Esc  Vazgeç")
        else:
            if time.monotonic() < until:
                line(height - 3, message, accent)
            line(height - 2, "↑ ↓  Seç     D  Sil     Q  Çık", accent)
        screen.refresh()
        key = screen.getch()
        if key in (ord("q"), ord("Q")):
            return
        if pending:
            if key in (10, 13, curses.KEY_ENTER):
                try:
                    ok = store.forget(pending.id, expected=pending.text)
                    message = "Not silindi." if ok else "Not değişti veya zaten silinmiş."
                except STORE_ERRORS:
                    message = "Silinemedi. Tekrar dene."
                pending, until = None, time.monotonic() + 4
            elif key == 27:
                pending = None
        elif key in (ord("d"), ord("D")):
            pending = current
        elif key in (curses.KEY_UP, ord("k"), curses.KEY_DOWN, ord("j")):
            index += -1 if key in (curses.KEY_UP, ord("k")) else 1
            selected = None

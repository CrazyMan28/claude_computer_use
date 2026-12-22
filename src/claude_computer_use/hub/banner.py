"""The bar at the top of the screen while Grok can see or use it. Stop ends it."""

from __future__ import annotations

import os
import sys
import threading
import tkinter as tk

INK, RED = "#ffffff", "#b3261e"


def main() -> None:
    root = tk.Tk()
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    root.configure(bg=RED)
    tk.Label(root, text=sys.argv[1], bg=RED, fg=INK, font=("Segoe UI", 13, "bold"), padx=18, pady=8).pack(side="left")
    tk.Button(root, text="Stop", command=root.destroy, bg=INK, fg=RED, relief="flat", padx=16,
              font=("Segoe UI", 12, "bold")).pack(side="left", padx=(0, 10), pady=6)
    root.update_idletasks()
    root.geometry(f"+{(root.winfo_screenwidth() - root.winfo_width()) // 2}+0")

    def stay_on_top() -> None:
        root.deiconify()
        root.lift()
        root.attributes("-topmost", True)
        root.after(500, stay_on_top)

    def parent_gone() -> None:
        sys.stdin.read()
        os._exit(0)

    threading.Thread(target=parent_gone, daemon=True).start()
    root.update()
    stay_on_top()
    print("ready", flush=True)
    root.mainloop()


if __name__ == "__main__":
    main()

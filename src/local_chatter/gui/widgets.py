"""Per-peer panel widget. Phase 0 stub — slider/mute land in Phase 3."""
from __future__ import annotations

import customtkinter as ctk


class PeerPanel(ctk.CTkFrame):
    def __init__(self, master, peer_name: str = "") -> None:
        super().__init__(master)
        self._name_label = ctk.CTkLabel(self, text=peer_name or "(no peer)")
        self._name_label.pack(padx=12, pady=12)

    def set_peer_name(self, name: str) -> None:
        self._name_label.configure(text=name or "(no peer)")

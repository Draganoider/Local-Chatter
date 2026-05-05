"""Main CTk window. Two views: pre-call setup and in-call panel."""
from __future__ import annotations

import logging
import tkinter as tk
from tkinter import messagebox

import customtkinter as ctk

from local_chatter.config import AppConfig
from local_chatter.net.session import Session, State

logger = logging.getLogger(__name__)

POLL_MS = 200


class App(ctk.CTk):
    def __init__(
        self,
        *,
        session: Session,
        config: AppConfig,
        preselect_mode: str | None = None,
    ) -> None:
        super().__init__()
        self.title("Local Chatter")
        self.geometry("440x380")
        self.minsize(400, 340)

        self._session = session
        self._config = config

        self._mode_var = tk.StringVar(value=preselect_mode or "host")
        self._username_var = tk.StringVar(value=config.username)
        self._host_ip_var = tk.StringVar(value=config.last_host_ip)
        self._port_var = tk.StringVar(value=str(config.last_port))
        self._status_var = tk.StringVar(value="Ready")

        self._build_setup()
        self._build_call()
        self._show_setup()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(POLL_MS, self._poll_session)

    def _build_setup(self) -> None:
        f = ctk.CTkFrame(self)
        self._setup_frame = f

        ctk.CTkLabel(f, text="Local Chatter", font=("", 18, "bold")).pack(pady=(16, 8))

        mode_row = ctk.CTkFrame(f, fg_color="transparent")
        mode_row.pack(pady=4)
        ctk.CTkRadioButton(
            mode_row, text="Host", variable=self._mode_var, value="host",
            command=self._update_setup_enabled,
        ).pack(side="left", padx=8)
        ctk.CTkRadioButton(
            mode_row, text="Connect", variable=self._mode_var, value="client",
            command=self._update_setup_enabled,
        ).pack(side="left", padx=8)

        ctk.CTkLabel(f, text="Your name").pack(anchor="w", padx=24, pady=(8, 0))
        ctk.CTkEntry(f, textvariable=self._username_var).pack(fill="x", padx=24)

        self._ip_label = ctk.CTkLabel(f, text="Host IP")
        self._ip_label.pack(anchor="w", padx=24, pady=(8, 0))
        self._ip_entry = ctk.CTkEntry(
            f, textvariable=self._host_ip_var, placeholder_text="192.168.x.x"
        )
        self._ip_entry.pack(fill="x", padx=24)

        ctk.CTkLabel(f, text="Port").pack(anchor="w", padx=24, pady=(8, 0))
        ctk.CTkEntry(f, textvariable=self._port_var, width=80).pack(anchor="w", padx=24)

        self._start_btn = ctk.CTkButton(f, text="Start", command=self._on_start)
        self._start_btn.pack(pady=12)

        self._status_label = ctk.CTkLabel(f, textvariable=self._status_var, text_color="gray")
        self._status_label.pack()

        self._update_setup_enabled()

    def _update_setup_enabled(self) -> None:
        is_client = self._mode_var.get() == "client"
        self._ip_entry.configure(state="normal" if is_client else "disabled")
        self._ip_label.configure(
            text="Host IP" if is_client else "Host IP (unused — host mode)"
        )

    def _on_start(self) -> None:
        username = self._username_var.get().strip() or "Anonymous"
        try:
            port = int(self._port_var.get())
            if not (1 <= port <= 65535):
                raise ValueError
        except ValueError:
            messagebox.showerror("Invalid port", "Port must be a number between 1 and 65535.")
            return

        self._config.username = username
        self._config.last_port = port

        if self._mode_var.get() == "host":
            self._config.save()
            self._session.start_host(port=port, username=username)
        else:
            host_ip = self._host_ip_var.get().strip()
            if not host_ip:
                messagebox.showerror("Missing host IP", "Enter the host's LAN IP address.")
                return
            self._config.last_host_ip = host_ip
            self._config.save()
            self._session.start_client(host_ip=host_ip, port=port, username=username)

    def _build_call(self) -> None:
        f = ctk.CTkFrame(self)
        self._call_frame = f

        self._call_title = ctk.CTkLabel(f, text="Connecting…", font=("", 16, "bold"))
        self._call_title.pack(pady=(20, 8))

        self._call_status = ctk.CTkLabel(f, text="", text_color="gray")
        self._call_status.pack(pady=(0, 12))

        self._peer_label = ctk.CTkLabel(f, text="(no peer yet)", font=("", 13))
        self._peer_label.pack(pady=8)

        ctk.CTkButton(
            f, text="Disconnect", command=self._session.disconnect, fg_color="#a33"
        ).pack(pady=16)

    def _show_setup(self) -> None:
        self._call_frame.pack_forget()
        self._setup_frame.pack(fill="both", expand=True)

    def _show_call(self) -> None:
        self._setup_frame.pack_forget()
        self._call_frame.pack(fill="both", expand=True)

    def _poll_session(self) -> None:
        try:
            snap = self._session.snapshot()
            if snap.state in (State.CONNECTING, State.CONNECTED):
                self._show_call()
                self._call_title.configure(
                    text=snap.peer_name if snap.peer_name else "Connecting…"
                )
                self._call_status.configure(text=snap.info)
                self._peer_label.configure(
                    text=f"Peer: {snap.peer_name}"
                    if snap.peer_name
                    else "(waiting for peer)"
                )
            else:
                self._show_setup()
                if snap.state is State.ERROR:
                    self._status_var.set(snap.error or "Error")
                    self._status_label.configure(text_color="#c44")
                else:
                    self._status_var.set(snap.info or "Ready")
                    self._status_label.configure(text_color="gray")
        except Exception:
            logger.exception("poll failed")
        finally:
            self.after(POLL_MS, self._poll_session)

    def _on_close(self) -> None:
        try:
            self._session.disconnect()
        except Exception:
            pass
        self.destroy()

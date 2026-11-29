"""Launcher selection for installed native save-bridge builds."""
from pathlib import Path
import json
import os

try:
    from .mame_save_journey import FileSaveJourney
    from .save_journey import atomic, digest, safe_path
except ImportError:
    from mame_save_journey import FileSaveJourney
    from save_journey import atomic, digest, safe_path


BRIDGES = {
    "org.flycast.Flycast": ("Flycast", "flycast", "flycast-save-bridge", "Flycast-2.7-emuatlas-1"),
    "net.kuribo64.melonDS": ("MelonDS", "melonds", "melonDS-save-bridge", "melonDS-1.1-emuatlas-1"),
}


def installed_bridge(root, app_id):
    runtime, folder, executable, version = BRIDGES[app_id]
    directory = safe_path(root, f"emulator/linux/{folder}")
    receipt = safe_path(directory, "save-bridge.json")
    if not receipt.exists():
        return None
    if receipt.stat().st_size > 4096:
        raise ValueError("Manifesto do executável de saves excede o tamanho aceito.")
    payload = json.loads(receipt.read_text())
    binary = safe_path(directory, executable)
    if (not isinstance(payload, dict) or payload.get("protocol") != version or
            not binary.is_file() or not os.access(binary, os.X_OK) or payload.get("sha256") != digest(binary)):
        raise ValueError(f"O executável de histórico de {runtime} diverge do manifesto verificado.")
    return runtime, binary, version


class NativeSaveJourney(FileSaveJourney):
    def __init__(self, root, context, operation):
        self.media = safe_path(Path(root), context["content"])
        self.executable = safe_path(Path(root), context["executable"])
        self.protocol = context["protocol"]
        if not self.media.is_file() or any(ord(c) < 32 for c in str(self.media)):
            raise ValueError("A mídia ativa diverge do contexto do histórico nativo.")
        super().__init__(root, context, operation, context["runtime"], self.protocol)

    def prepare(self, command):
        if str(self.executable) not in command or str(self.media) not in command:
            raise ValueError("O comando do emulador diverge do contexto de saves.")
        self.bind_executable(self.executable)
        atomic(self.directory / "media", str(self.media).encode())
        self.launch_environment = {"EMUATLAS_SAVE_BRIDGE_DIR": str(self.directory)}
        return command

    def side_gutter(self, geometry):
        # Native screen arrangements do not identify a safe area for the controls panel.
        return 0

    def request(self, action, value=None):
        ready = self.directory / "ready"
        try:
            with ready.open("rb") as stream:
                confirmed = stream.read(65) == self.protocol.encode()
        except OSError:
            confirmed = False
        if not confirmed:
            self.message = f"{self.runtime} ainda não confirmou a mídia no histórico."
            return False
        return super().request(action, value)

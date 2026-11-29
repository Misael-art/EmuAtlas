"""SaveShelf backend for native emulators with a private session bridge."""
from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path
import queue
import re
import shutil
import sqlite3
import struct
import sys
import threading
import time
import uuid

try:
    from .save_journey import MIN_FREE, Store, atomic, digest, safe_path, signature
except ImportError:
    from save_journey import MIN_FREE, Store, atomic, digest, safe_path, signature


class FileSaveJourney:
    config = {}

    def __init__(self, root, context, operation, runtime, backend):
        self.root = Path(root)
        self.runtime = runtime
        self.rom = safe_path(self.root, context["rom"])
        if not self.rom.is_file():
            raise ValueError(f"O histórico de {runtime} exige um jogo identificado.")
        if any(ord(c) < 32 for c in str(operation) + str(self.rom)):
            raise ValueError("O caminho do histórico contém caracteres de controle.")
        self.store = Store(root, context["system_id"], self.rom, backend, runtime=runtime)
        self.operation = Path(operation)
        self.directory = self.operation / (runtime.lower() + "-save-bridge")
        self.message = ""
        self.revision = 0
        self.last_load_outcome = None
        self.actions = queue.Queue(maxsize=16)
        self.stopping = threading.Event()
        self.child = self.thread = None
        self.counter = 0
        self.last_heartbeat = 0
        self.lease = safe_path(self.store.directory, "monitor.lock").open("a+b")
        try:
            fcntl.flock(self.lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.directory.mkdir(mode=0o700)
        except BaseException:
            self.lease.close()
            raise

    def bind_executable(self, executable):
        self.runtime_path = Path(executable).resolve(strict=True)
        self.runtime_signature = signature(self.runtime_path)
        self.runtime_hash = None

    def attach(self, child):
        self.child = child
        self.thread = threading.Thread(target=self.work, daemon=True)
        self.thread.start()

    def side_gutter(self, geometry):
        return None

    def game_viewport(self, geometry):
        # A native window can contain multiple viewports or artwork.
        return None

    def heartbeat(self):
        now = time.monotonic()
        if now - self.last_heartbeat >= .5:
            atomic(self.directory / "heartbeat", str(int(time.time())).encode())
            self.last_heartbeat = now

    def request(self, action, value=None):
        if not self.thread or not self.thread.is_alive() or not (self.directory / "ready").is_file():
            self.message = f"{self.runtime} ainda não confirmou a sessão de saves deste jogo."
            return False
        previous = self.last_load_outcome
        if action == "load":
            self.last_load_outcome = "pending"
        try:
            self.actions.put_nowait((action, value))
        except queue.Full:
            if action == "load":
                self.last_load_outcome = previous
            self.message = "Aguarde a ação de save em andamento."
            return False
        return True

    def exchange(self, action, timeout=3):
        self.counter += 1
        sequence = str(self.counter)
        atomic(self.directory / "request", f"{sequence} {action}".encode())
        end = time.monotonic() + timeout
        while self.child.poll() is None and time.monotonic() < end and not self.stopping.is_set():
            self.heartbeat()
            try:
                number, status = (self.directory / "reply").read_text().split()
            except (OSError, ValueError):
                pass
            else:
                if number == sequence:
                    return status == "ok"
            self.stopping.wait(.012)
        raise OSError(f"{self.runtime} não confirmou a ação. A cópia preservada permanece disponível.")

    def capture(self):
        for name in ("capture", "preview", "preview.png"):
            (self.directory / name).unlink(missing_ok=True)
        if shutil.disk_usage(self.directory).free < MIN_FREE + 512*1024*1024:
            raise ValueError("Sem espaço para preservar o state com a reserva de 10 GiB.")
        if not self.exchange("save"):
            raise ValueError(f"{self.runtime} recusou a gravação em pausa.")
        image = self.directory / "preview"
        png = self.directory / "preview.png"
        if image.is_file() and image.stat().st_size <= 4*4194304+8:
            from PIL import Image
            raw = image.read_bytes()
            if len(raw) >= 8:
                width, height = struct.unpack_from("<II", raw)
                if 0 < width*height <= 4194304 and len(raw) == 8 + width*height*4:
                    mode = "BGRX" if sys.byteorder == "little" else "XRGB"
                    Image.frombytes("RGB", (width, height), raw[8:], "raw", mode).save(png)
        sequence = self.store.capture(self.directory / "capture", "state", self.identity(),
                                      png if png.is_file() else None)
        return sequence

    def identity(self):
        with (self.directory / "ready").open("rb") as stream:
            version = stream.read(64).decode("ascii")
        if signature(self.runtime_path) != self.runtime_signature:
            raise ValueError(f"O executável de {self.runtime} mudou durante a sessão.")
        if self.runtime_hash is None:
            runtime_hash = digest(self.runtime_path)
            if signature(self.runtime_path) != self.runtime_signature:
                raise ValueError(f"O executável de {self.runtime} mudou durante a verificação.")
            self.runtime_hash = runtime_hash
        return {"format": f"{self.runtime.lower()}_native_buffer", "runtime": self.runtime, "runtime_version": version,
                "runtime_sha256": self.runtime_hash, "content_signature": list(signature(self.rom)),
                "byteorder": sys.byteorder, "session_id": self.operation.name}

    def restore(self, sequence):
        row = self.store.get(sequence)
        for key, value in self.identity().items():
            if key != "session_id" and row["metadata"].get(key) != value:
                raise ValueError(f"O state foi criado com outra mídia ou versão de {self.runtime}.")
        payload = safe_path(self.store.directory, row["metadata"]["payload"])
        if digest(payload) != row["sha256"]:
            raise ValueError("O state histórico falhou na verificação de integridade.")
        self.capture()
        backup = self.directory / "backup"
        selected = self.directory / "selected"
        for path in (backup, selected):
            path.unlink(missing_ok=True)
        os.link(self.directory / "capture", backup)
        os.link(payload, selected)
        if self.exchange("load"):
            self.message = f"Gravação #{sequence} pronta para continuar"
            self.last_load_outcome = "loaded"
        elif self.exchange("recover"):
            self.message = "State recusado. O momento anterior foi recuperado."
            self.last_load_outcome = "recovered"
        else:
            raise ValueError(f"{self.runtime} recusou o state e a recuperação. O histórico preserva a cópia anterior.")

    def work(self):
        while self.child.poll() is None and not self.stopping.is_set():
            try:
                self.heartbeat()
                action, value = self.actions.get(timeout=.04)
            except queue.Empty:
                continue
            except OSError as exc:
                self.message = str(exc)
                break
            try:
                if action == "pause":
                    if not self.exchange("pause" if value else "release"):
                        self.message = f"{self.runtime} não confirmou a mudança de pausa solicitada."
                elif action == "resume":
                    if not self.exchange("resume"):
                        self.message = f"{self.runtime} não confirmou a continuação do jogo."
                elif action == "save":
                    sequence = self.capture()
                    self.message = f"Gravação #{sequence} preservada" if sequence else "State já preservado"
                elif action == "load":
                    self.restore(value)
                elif action == "favorite":
                    self.store.annotate(value, favorite=not self.store.get(value)["favorite"])
                elif action == "annotate":
                    self.store.annotate(**value)
                elif action == "export":
                    self.store.export_csv(self.operation / f"saves-{uuid.uuid4().hex[:8]}.csv")
                    self.message = "Planilha CSV exportada no histórico da sessão"
            except (OSError, ValueError, sqlite3.Error) as exc:
                self.message = str(exc)
                if action == "load":
                    self.last_load_outcome = "failed"
            self.revision += 1

    def close(self):
        self.stopping.set()
        if self.thread:
            self.thread.join()
        try:
            if not self.child or self.child.poll() is not None:
                shutil.rmtree(self.directory)
        finally:
            self.lease.close()


class MameJourney(FileSaveJourney):
    def __init__(self, root, context, operation):
        self.driver = context["driver"]
        if not re.fullmatch(r"[a-z0-9_]{1,64}", self.driver):
            raise ValueError("Driver MAME inválido para o histórico.")
        super().__init__(root, context, operation, "MAME", self.driver)
        self.media = str(self.rom) if context.get("mounted_image") else None

    def prepare(self, command):
        if len(command) < 2 or command[1] != self.driver or "-autoboot_script" in command:
            raise ValueError("O comando do MAME diverge do contexto de saves.")
        self.bind_executable(command[0])
        script = self.directory / "bridge.lua"
        bootstrap = (f"local directory = {json.dumps(str(self.directory), ensure_ascii=False)}\n"
                     f"local driver = {json.dumps(self.driver)}\n"
                     f"local media = {json.dumps(self.media, ensure_ascii=False) if self.media else 'nil'}\n")
        atomic(script, (bootstrap + Path(__file__).with_name("mame-save-journey.lua").read_text()).encode())
        return [*command, "-autoboot_script", str(script), "-autoboot_delay", "0"]

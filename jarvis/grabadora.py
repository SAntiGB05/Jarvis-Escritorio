"""
grabadora.py — la grabadora de notas de voz de Jarvis (ventana «Nota de voz»).

Graba, pausa, reproduce y guarda en la carpeta que elija el usuario (.m4a con
`afconvert`, o .wav si el nombre termina así). Todo en local, con sounddevice
(el mismo permiso de Micrófono que ya tiene Jarvis.app).

Mientras hay una grabación en curso existe `data/avisos/grabando`: el oído del
motor lo ve y deja de buscar la palabra de activación, para no tomar la nota
como una orden.
"""
from __future__ import annotations

import logging
import os
import re
import tempfile
import threading
import wave
from datetime import datetime
from pathlib import Path

import numpy as np

import comun
import rutas

log = logging.getLogger("jarvis.notas")

SR = 48000
BLOQUE = 1024
GRABANDO_AVISO = rutas.AVISOS / "grabando"
PICOS = 72                                   # barras de la forma de onda


class Grabadora:
    """Estados: vacio · grabando · pausado · listo · reproduciendo · repro_pausa."""

    def __init__(self):
        self._lock = threading.Lock()
        self._trozos: list[np.ndarray] = []
        self._audio: np.ndarray | None = None
        self._entrada = None
        self._salida = None
        self.estado = "vacio"
        self.nivel = 0.0
        self.pos = 0                              # muestra de reproducción
        self.guardado: str | None = None          # ruta donde se guardó la toma actual

    # ---- utilidades ----
    def _muestras(self) -> int:
        if self._audio is not None:
            return len(self._audio)
        return sum(len(t) for t in self._trozos)

    def _marcar_grabando(self, on: bool) -> None:
        try:
            if on:
                rutas.AVISOS.mkdir(parents=True, exist_ok=True)
                GRABANDO_AVISO.write_text(str(os.getpid()))
            else:
                GRABANDO_AVISO.unlink(missing_ok=True)
        except OSError as e:
            log.debug("aviso grabando: %s", e)

    def _cerrar_entrada(self) -> None:
        s, self._entrada = self._entrada, None
        if s is not None:
            try:
                s.stop(); s.close()
            except Exception:
                pass

    def _cerrar_salida(self) -> None:
        s, self._salida = self._salida, None
        if s is not None:
            try:
                s.stop(); s.close()
            except Exception:
                pass

    # ---- grabar ----
    def grabar(self) -> dict:
        """Empieza una toma nueva (descarta la anterior) o continúa si está en pausa."""
        import sounddevice as sd
        with self._lock:
            if self.estado == "grabando":
                return self.info()
            self._cerrar_salida()
            if self.estado != "pausado":
                self._trozos, self._audio, self.guardado, self.pos = [], None, None, 0

            def cb(indata, frames, t, status):
                if self.estado != "grabando":
                    return
                x = indata[:, 0].copy()
                self._trozos.append(x)
                self.nivel = min(1.0, float(np.sqrt(np.mean(x.astype(np.float32) ** 2))) / 6000.0)

            try:
                if self._entrada is None:
                    self._entrada = sd.InputStream(samplerate=SR, channels=1, dtype="int16",
                                                   blocksize=BLOQUE, callback=cb)
                    self._entrada.start()
            except Exception as e:
                log.warning("no pude abrir el micrófono: %s", e)
                self._entrada = None
                return {**self.info(), "error": "No pude abrir el micrófono. Revisa el permiso en Ajustes → Sistema."}
            self.estado = "grabando"
            self._marcar_grabando(True)
            return self.info()

    def pausar(self) -> dict:
        with self._lock:
            if self.estado == "grabando":
                self.estado = "pausado"
                self.nivel = 0.0
            elif self.estado == "reproduciendo":
                self._cerrar_salida()
                self.estado = "repro_pausa"
            return self.info()

    def detener(self) -> dict:
        """Termina la toma: queda lista para reproducir o guardar."""
        with self._lock:
            if self.estado in ("grabando", "pausado"):
                self._cerrar_entrada()
                self._audio = np.concatenate(self._trozos) if self._trozos else np.zeros(0, np.int16)
                self._trozos = []
                self.nivel = 0.0
                self.estado = "listo" if len(self._audio) else "vacio"
                self._marcar_grabando(False)
            elif self.estado in ("reproduciendo", "repro_pausa"):
                self._cerrar_salida()
                self.pos = 0
                self.estado = "listo"
            return self.info()

    def descartar(self) -> dict:
        with self._lock:
            self._cerrar_entrada()
            self._cerrar_salida()
            self._trozos, self._audio, self.guardado, self.pos, self.nivel = [], None, None, 0, 0.0
            self.estado = "vacio"
            self._marcar_grabando(False)
            return self.info()

    # ---- reproducir ----
    def reproducir(self) -> dict:
        import sounddevice as sd
        if self.estado in ("grabando", "pausado"):
            self.detener()
        with self._lock:
            if self._audio is None or not len(self._audio) or self.estado == "reproduciendo":
                return self.info()
            if self.pos >= len(self._audio):
                self.pos = 0
            audio = self._audio

            def cb(outdata, frames, t, status):
                fin = min(self.pos + frames, len(audio))
                n = fin - self.pos
                outdata[:n, 0] = audio[self.pos:fin]
                outdata[n:, 0] = 0
                if n:
                    seg = audio[self.pos:fin].astype(np.float32)
                    self.nivel = min(1.0, float(np.sqrt(np.mean(seg ** 2))) / 6000.0)
                self.pos = fin
                if fin >= len(audio):
                    raise sd.CallbackStop

            def al_terminar():
                if self.estado == "reproduciendo" and self.pos >= len(audio):
                    self.estado, self.pos, self.nivel = "listo", 0, 0.0

            try:
                self._salida = sd.OutputStream(samplerate=SR, channels=1, dtype="int16", blocksize=BLOQUE,
                                               callback=cb, finished_callback=al_terminar)
                self._salida.start()
            except Exception as e:
                log.warning("no pude reproducir: %s", e)
                self._salida = None
                return {**self.info(), "error": "No pude reproducir la grabación."}
            self.estado = "reproduciendo"
            return self.info()

    # ---- guardar ----
    def guardar(self, destino: str) -> dict:
        """Escribe la toma en `destino` (.m4a por defecto; .wav si se pide)."""
        if self.estado in ("grabando", "pausado"):
            self.detener()
        audio = self._audio
        if audio is None or not len(audio):
            return {**self.info(), "error": "No hay nada grabado."}
        dest = Path(destino).expanduser()
        if dest.suffix.lower() not in (".m4a", ".wav"):
            dest = dest.with_suffix(dest.suffix + ".m4a") if dest.suffix else dest.with_suffix(".m4a")
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.suffix.lower() == ".wav":
                self._escribir_wav(dest, audio)
            else:
                with tempfile.TemporaryDirectory() as tmp:
                    wav = Path(tmp) / "nota.wav"
                    self._escribir_wav(wav, audio)
                    r = comun.ejecutar(["/usr/bin/afconvert", "-f", "m4af", "-d", "aac", "-b", "128000",
                                        str(wav), str(dest)], cwd=tmp, timeout=120)
                    if r.returncode != 0 or not dest.exists():
                        raise OSError(r.stderr.strip() or "afconvert falló")
        except Exception as e:
            log.warning("no pude guardar %s: %s", dest, e)
            return {**self.info(), "error": f"No pude guardar la nota: {e}"}
        self.guardado = str(dest)
        cfg = comun.leer_json(rutas.NOTAS_CONFIG, {})
        cfg = cfg if isinstance(cfg, dict) else {}
        cfg["carpeta"] = str(dest.parent)
        comun.escribir_json(rutas.NOTAS_CONFIG, cfg)
        log.info("nota de voz guardada en %s", dest)
        return self.info()

    @staticmethod
    def _escribir_wav(path: Path, audio: np.ndarray) -> None:
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(audio.astype("<i2").tobytes())

    # ---- para la interfaz ----
    def forma(self) -> list[float]:
        """Picos normalizados (0–1) de la toma, para dibujar la forma de onda."""
        a = self._audio
        if a is None or not len(a):
            return []
        trozos = np.array_split(np.abs(a.astype(np.float32)), PICOS)
        picos = np.array([float(t.max()) if len(t) else 0.0 for t in trozos])
        tope = max(float(picos.max()), 1.0)
        return [round(float(p / tope), 3) for p in picos]

    def info(self) -> dict:
        total = self._muestras()
        return {
            "estado": self.estado,
            "duracion": total / SR,
            "posicion": (self.pos / SR) if self._audio is not None else total / SR,
            "nivel": round(self.nivel, 3),
            "guardado": self.guardado,
        }

    def cerrar(self) -> None:
        """Al esconder la ventana: pausa lo que esté en curso."""
        if self.estado == "grabando":
            self.pausar()
        elif self.estado == "reproduciendo":
            self.pausar()

    def apagar(self) -> None:
        self._cerrar_entrada()
        self._cerrar_salida()
        self._marcar_grabando(False)


def carpeta_inicial() -> str:
    cfg = comun.leer_json(rutas.NOTAS_CONFIG, {})
    c = cfg.get("carpeta") if isinstance(cfg, dict) else None
    if c and Path(c).is_dir():
        return c
    for p in (Path.home() / "Documents", Path.home()):
        if p.is_dir():
            return str(p)
    return str(Path.home())


def nombre_sugerido() -> str:
    return datetime.now().strftime("Nota de voz %Y-%m-%d %H.%M.m4a")


def nombre_seguro(nombre: str) -> str:
    n = re.sub(r"[/:\x00]", "-", nombre).strip() or nombre_sugerido()
    return n[:200]

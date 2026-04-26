"""DockerManager – Gestión del ciclo de vida del contenedor Squid proxy."""

from __future__ import annotations

import threading


class DockerManager:
    """Gestiona el contenedor Docker de Squid (crear, iniciar, verificar estado)."""

    _lock = threading.Lock()

    @classmethod
    def ensure_squid(cls, config: dict) -> tuple[bool, str]:
        """
        Asegura que el contenedor Squid esté corriendo.
        - Si no existe → lo crea con docker run.
        - Si existe pero está parado → lo arranca.
        - Si ya está corriendo → no hace nada.

        Devuelve (ok: bool, mensaje: str).
        """
        try:
            import docker  # type: ignore
        except ImportError:
            return False, "Paquete 'docker' no instalado"

        name  = config.get("name", "squid")
        image = config.get("image", "ubuntu/squid")
        port  = int(config.get("port", 3128))
        dns   = config.get("dns", "")

        try:
            client = docker.from_env()
        except Exception as exc:
            return False, f"No se puede conectar al Docker daemon: {exc}"

        with cls._lock:
            # ¿Existe ya el contenedor?
            try:
                container = client.containers.get(name)
                if container.status == "running":
                    return True, f"Squid ya está corriendo ({name})"
                container.start()
                container.reload()
                if container.status == "running":
                    return True, f"Squid iniciado ({name})"
                return False, f"Squid no arrancó (estado: {container.status})"
            except docker.errors.NotFound:
                pass
            except Exception as exc:
                return False, f"Error al gestionar squid: {exc}"

            # Crear el contenedor desde cero
            try:
                kwargs: dict = {
                    "detach": True,
                    "name": name,
                    "ports": {f"{port}/tcp": port},
                }
                if dns:
                    kwargs["dns"] = [dns]
                client.containers.run(image, **kwargs)
                return True, f"Squid creado e iniciado ({name})"
            except Exception as exc:
                return False, f"Error al crear squid: {exc}"

    @staticmethod
    def squid_status(name: str = "squid") -> str:
        """Devuelve el estado del contenedor: running / stopped / missing / error."""
        try:
            import docker  # type: ignore
            client = docker.from_env()
            container = client.containers.get(name)
            return container.status
        except Exception:
            return "missing"

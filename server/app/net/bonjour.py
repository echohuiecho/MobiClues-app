import socket

from zeroconf import ServiceInfo, Zeroconf

from app.config import Settings

SERVICE_TYPE = "_mobiclues._tcp.local."


def service_info(settings: Settings) -> ServiceInfo:
    return ServiceInfo(
        SERVICE_TYPE,
        f"mobiclues.{SERVICE_TYPE}",
        addresses=[socket.inet_aton("127.0.0.1")],
        port=settings.port,
        properties={"api_version": "1.0.0"},
    )


def advertise(settings: Settings) -> Zeroconf | None:
    if not settings.bonjour:
        return None
    zeroconf = Zeroconf()
    zeroconf.register_service(service_info(settings))
    return zeroconf

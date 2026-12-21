"""Payment provider adapters."""

from .sandbox import SandboxProvider


def get_payment_provider(name: str):
    if name.strip().lower() == "sandbox":
        return SandboxProvider()
    raise RuntimeError("Unsupported PAYMENT_PROVIDER. Configure a hosted card provider adapter.")

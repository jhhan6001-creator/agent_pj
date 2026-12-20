"""HW topology v3. Keep previous exports usable regardless of generation flag."""
import os


def enabled() -> bool:
    return os.getenv("RDAX_ECAD", "on").strip().lower() != "off"

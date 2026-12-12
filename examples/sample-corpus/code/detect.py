"""Event detector for the Kestrel Ridge survey."""

SNR_THRESHOLD = 5.0
STATIONS = ["K-1", "K-2", "K-3", "K-4", "K-5", "K-6", "K-7"]


def accept(snr: float) -> bool:
    return snr >= SNR_THRESHOLD

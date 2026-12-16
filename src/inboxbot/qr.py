"""QR-коды для ссылок, которые бот отдаёт в чат (например, вход в веб-версию)."""

import io

import segno


def qr_png(data: str, scale: int = 8) -> bytes:
    """PNG с QR-кодом для строки `data`."""
    buf = io.BytesIO()
    segno.make(data, error='m').save(buf, kind='png', scale=scale, border=2)
    return buf.getvalue()

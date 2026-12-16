import hashlib
import re
from pathlib import Path

MAX_UPLOAD = 20 * 1024 * 1024
# Расширения медиа: такие файлы, даже присланные как документ, остаются в Telegram.
MEDIA_SUFFIXES = {
    '.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp', '.svg', '.heic', '.avif', '.tif', '.tiff',
    '.mp4', '.m4v', '.mov', '.mkv', '.webm', '.avi', '.wmv', '.3gp',
    '.mp3', '.m4a', '.aac', '.ogg', '.oga', '.opus', '.wav', '.flac', '.wma',
}
_root = Path('data/files')


def set_root(path: Path) -> None:
    global _root
    _root = Path(path)
    _root.mkdir(parents=True, exist_ok=True)


def root() -> Path:
    _root.mkdir(parents=True, exist_ok=True)
    return _root


def keep_locally(mime_type: str | None, file_name: str | None) -> bool:
    """Документы, книги и архивы храним у себя; медиа остаётся в Telegram по file_id."""
    if (mime_type or '').lower().startswith(('image/', 'video/', 'audio/')):
        return False
    return Path(file_name or '').suffix.lower() not in MEDIA_SUFFIXES


def safe_name(name: str) -> str:
    cleaned = re.sub(r'[^\w.\-]+', '_', name).strip('_')[:120]
    return cleaned or 'file'


def save(data: bytes, filename: str) -> str:
    """Кладёт файл по хешу и возвращает относительный путь."""
    digest = hashlib.sha256(data).hexdigest()
    folder = digest[:2]
    ext = Path(safe_name(filename)).suffix
    rel = f'{folder}/{digest}{ext}'
    target = root() / rel
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return rel


def path(rel: str) -> Path:
    target = (root() / rel).resolve()
    if root().resolve() not in target.parents:
        raise ValueError('путь вне хранилища')
    return target


def read(rel: str) -> bytes:
    return path(rel).read_bytes()


def delete(rel: str | None) -> None:
    if not rel:
        return
    try:
        path(rel).unlink(missing_ok=True)
    except ValueError:
        pass

import os
from dataclasses import dataclass

from dedoc_future.datamodel.nodes.file import FileNode

_DOUBLE_DOT_EXTENSIONS = (".txt.gz", ".tar.gz", ".mht.gz", ".mhtml.gz", ".note.pickle")


def splitext_(path: str) -> tuple[str, str]:
    """Like :func:`os.path.splitext`, but keeps multi-dot extensions like ``.tar.gz`` together."""
    if not path.endswith(_DOUBLE_DOT_EXTENSIONS):
        return os.path.splitext(path)
    name, *ext_parts = path.rsplit(".", maxsplit=2)
    return name, f".{'.'.join(ext_parts)}"


@dataclass(frozen=True)
class FileFormat:
    name: str
    extensions: frozenset[str]
    mimes: frozenset[str]


#: File formats the system can parse.
FORMATS: dict[str, FileFormat] = {
    "pdf": FileFormat("pdf", frozenset({".pdf"}), frozenset({"application/pdf"})),
    "docx": FileFormat("docx", frozenset({".docx"}), frozenset({"application/vnd.openxmlformats-officedocument.wordprocessingml.document"})),
    "image": FileFormat("image", frozenset({".png", ".jpg", ".jpeg", ".tiff", ".tif"}), frozenset({"image/png", "image/jpeg", "image/tiff"})),
}

#: Formats that are processed page by page (rendered to page images).
PAGE_FORMATS = frozenset({"pdf", "image"})

#: mime type -> file extension (for the formats above)
MIME2EXTENSION = {
    "application/pdf": ".pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/tiff": ".tiff",
}


def format_of(extension: str | None, mime: str | None) -> str | None:
    """The :data:`FORMATS` format name matching the given extension and mime, if any."""
    if extension:
        extension = extension.lower()
        for name, fmt in FORMATS.items():
            if extension in fmt.extensions:
                return name
    if mime:
        for name, fmt in FORMATS.items():
            if mime in fmt.mimes:
                return name
    return None


def format_of_node(node: FileNode) -> str | None:
    """The :data:`FORMATS` format name of the file node, if any."""
    return format_of(node.metadata.extension, node.metadata.mime)

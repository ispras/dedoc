from tdm import TalismanDocument
from tdm.datamodel.nodes import TextNode
from typing_extensions import Self

from dedoc_future.abstract import AbstractProcessor, ConfigSpec, ContainerSpec, ImmutableBaseModel, ProcessorResult, ResourceProfile
from dedoc_future.datamodel.nodes.file import FileNode
from dedoc_future.helpers.formats import format_of_node


class DocxProcessor(AbstractProcessor[ImmutableBaseModel, ImmutableBaseModel]):
    """Extracts text from a docx file: one :class:`TextNode` per non-empty paragraph, attached to the file node."""

    @classmethod
    def is_available(cls, strict: bool) -> bool:
        try:
            import docx  # noqa F401
        except Exception:
            return False
        return True

    @classmethod
    def container_spec(cls) -> ContainerSpec:
        return ContainerSpec(nodes=frozenset({FileNode}))

    @classmethod
    def resource_profile(cls) -> ResourceProfile:
        return ResourceProfile()

    @classmethod
    def config_spec(cls) -> ConfigSpec:
        return ConfigSpec()

    @classmethod
    def from_config(cls, config: ImmutableBaseModel) -> Self:
        return cls()

    @classmethod
    def can_process(cls, data: TalismanDocument, config: ImmutableBaseModel) -> bool:
        return any(format_of_node(node) == "docx" for node in data.get_nodes(FileNode))

    def process(self, data: TalismanDocument, config: ImmutableBaseModel) -> ProcessorResult:
        from docx import Document

        new_nodes: list[TextNode] = []
        structure: dict[FileNode, list[TextNode]] = {}

        for node in data.get_nodes(FileNode):
            if format_of_node(node) != "docx":
                continue
            for paragraph in Document(node.content).paragraphs:
                text = paragraph.text
                if not text.strip():
                    continue
                text_node = TextNode(content=text)
                new_nodes.append(text_node)
                structure.setdefault(node, []).append(text_node)

        doc = data.with_nodes(new_nodes) if new_nodes else data
        if structure:
            doc = doc.with_structure(structure)
        return ProcessorResult(doc=doc)

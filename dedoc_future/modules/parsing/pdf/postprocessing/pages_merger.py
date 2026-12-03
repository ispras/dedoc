from tdm import DefaultDocumentFactory, TalismanDocument
from tdm.abstract.datamodel import AbstractNode, AbstractNodeLink

from dedoc_future.abstract import ImmutableBaseModel
from dedoc_future.abstract.modules import MergeModule


def _union_nodes(fragments: tuple[TalismanDocument, ...]) -> list[AbstractNode]:
    """The union of the fragment nodes (in fragment order)."""
    nodes: list[AbstractNode] = []
    seen: set = set()
    for fragment in fragments:
        for node in fragment.id2node.values():
            if node.id not in seen:
                seen.add(node.id)
                nodes.append(node)
    return nodes


def _union_links(fragments: tuple[TalismanDocument, ...]) -> list[AbstractNodeLink]:
    """The union of the fragment node links (in fragment order)."""
    links: list[AbstractNodeLink] = []
    seen: set = set()
    for fragment in fragments:
        for links_of_type in fragment.node_links.values():
            for link in links_of_type:
                if link.id not in seen:
                    seen.add(link.id)
                    links.append(link)
    return links


def _union_structure(fragments: tuple[TalismanDocument, ...]) -> dict:
    """The parent -> children edges of the fragments (children in the fragment order)."""
    structure: dict = {}
    for fragment in fragments:
        for node in fragment.id2node.values():
            for child in fragment.child_nodes(node):
                merged = structure.setdefault(node, [])
                if child not in merged:
                    merged.append(child)
    return structure


class PagesMerger(MergeModule):
    name = "pages_merger"
    description = "Merge the per-page subtask results back into the document (in subtask order)."

    def run(self, data: tuple[TalismanDocument, ...], params: ImmutableBaseModel) -> TalismanDocument:
        """Keep all the subtask results: the union of the sublane nodes and links, the sublane structure preserved."""
        nodes = _union_nodes(data)
        if not nodes:
            return DefaultDocumentFactory.create_document()

        doc = DefaultDocumentFactory.create_document().with_nodes(nodes)
        structure = _union_structure(data)
        if structure:
            doc = doc.with_structure(dict(structure))
        links = _union_links(data)
        if links:
            doc = doc.with_node_links(links)
        return doc

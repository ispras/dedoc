from dataclasses import dataclass

from tdm import DefaultDocumentFactory, TalismanDocument
from tdm.abstract.datamodel import AbstractNode, AbstractNodeLink

from dedoc_future.abstract.blob_ref import NodeId


@dataclass(frozen=True)
class ContainerSpec:
    """
    Declares the set of nodes that a module operates on.

    The engine uses the spec to build a fragment container (a separate :class:`TalismanDocument`)
    out of the current document state before a module runs, and back to merge the module result.

    Attributes
    ----------
    nodes:
        types of nodes to include (selected from the whole document).
    include_parents:
        include direct parents of selected nodes.
    include_children:
        include direct children of selected nodes.
    links:
        semantic link types to include together with their endpoint nodes.
    whole_document:
        operate on the whole document without fragmenting.
    """
    nodes: frozenset[type[AbstractNode]] = frozenset()
    include_parents: bool = False
    include_children: bool = False
    links: frozenset[type[AbstractNodeLink]] = frozenset()
    whole_document: bool = False

    def build(self, source: TalismanDocument) -> TalismanDocument:
        """
        Build a fragment container from the source document.

        :param source: the document to take nodes from.
        :return: a new document with the selected nodes; the top-level selected nodes (whose parent is outside the selection) become the container roots.
        """
        if self.whole_document:
            return source

        ids = self._selected_ids(source)
        links = self._selected_links(source, ids)

        # keep parent-child relations inside the selection (children in the source document order);
        # top-level selected nodes become the roots
        roots = [node_id for node_id in sorted(ids) if (parent := source.parent(node_id)) is None or parent.id not in ids]

        structure: dict[str, list[str]] = {}
        for parent_id in ids:
            children = [child.id for child in source.child_nodes(parent_id) if child.id in ids]
            if children:
                structure[parent_id] = children

        nodes = source.id2node  # bound once: every access re-materializes the whole map
        container = DefaultDocumentFactory.create_document().with_nodes([nodes[i] for i in sorted(ids)])
        if structure:
            container = container.with_structure(structure)
        if roots:
            container = container.with_roots(roots).with_main_root(roots[0])
        if links:
            container = container.with_node_links(links)

        return container

    def _selected_ids(self, source: TalismanDocument) -> set[NodeId]:
        ids: set[NodeId] = set()
        for node_type in self.nodes:
            ids |= {node.id for node in source.get_nodes(node_type)}

        if self.include_parents:
            ids |= {parent.id for parent in (source.parent(i) for i in ids) if parent is not None}
        if self.include_children:
            ids |= {child.id for i in ids for child in source.child_nodes(i)}
        return ids

    def _selected_links(self, source: TalismanDocument, ids: set[NodeId]) -> list[AbstractNodeLink]:
        links: list[AbstractNodeLink] = []
        for link_type in self.links:
            for link in source.get_node_links(link_type):
                if link.source.node.id in ids or link.target.node.id in ids:
                    ids |= {link.source.node.id, link.target.node.id}
                    links.append(link)
        return links

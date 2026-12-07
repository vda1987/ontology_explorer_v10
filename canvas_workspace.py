"""V10.1 transactional RDF integration and source-layer metadata.

A canvas is an RDF graph, not a reconstruction from the visible projection.
Named IRIs are shared by identity; blank nodes are scoped to each document.
Layer annotations are UI provenance, never OWL equivalence assertions.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from pathlib import PurePath
import hashlib

from rdflib import BNode, Graph, Literal, OWL, RDF, RDFS, SKOS, URIRef
from ontology_engine import SOURCE, VIS, IAO_DEFINITION, read_graph

LAYER = SOURCE.layer
NEW_LAYER = 'New contributions'
MAX_DOCUMENTS = 20
MAX_TRANSFER_BYTES = 64 * 1024 * 1024
LAYER_COLORS = {'foodon': '#77B255', 'agro': '#EAB308', 'envo': '#6495CF',
                NEW_LAYER.casefold(): '#DB2777'}
OTHER_COLORS = ['#6478BB', '#0F9D8F', '#CA8732', '#A178C6', '#DC806E',
                '#4388AF', '#8A9B68', '#B66AA0', '#667D8F', '#9A784F']


@dataclass(frozen=True)
class CanvasDocument:
    name: str
    data: bytes
    kind: str = 'local'

    @property
    def digest(self):
        return hashlib.sha256(self.data).hexdigest()

    @property
    def layer(self):
        # Distinguish files with identical names but different contents.
        if self.kind == 'module':
            return self.name
        return f'{PurePath(self.name.replace(chr(92), "/")).name} [{self.digest[:8]}]'


@dataclass
class IntegrationResult:
    graph: Graph
    documents: tuple[str, ...]
    input_triples: int
    base_triples: int
    warnings: tuple[str, ...]


def named_entities(g: Graph):
    """Match the named class/individual projection of OntologySource."""
    classes = {s for t in (OWL.Class, RDFS.Class) for s in g.subjects(RDF.type, t)
               if isinstance(s, URIRef)}
    for p in (RDFS.subClassOf, OWL.equivalentClass, OWL.disjointWith):
        for s, o in g.subject_objects(p):
            if isinstance(s, URIRef): classes.add(s)
            if isinstance(o, URIRef): classes.add(o)
    props = {s for t in (OWL.ObjectProperty, OWL.DatatypeProperty, OWL.AnnotationProperty)
             for s in g.subjects(RDF.type, t) if isinstance(s, URIRef)}
    individuals = {s for s in g.subjects(RDF.type, OWL.NamedIndividual)
                   if isinstance(s, URIRef)} - classes
    individuals.update(s for s, o in g.subject_objects(RDF.type)
                       if isinstance(s, URIRef) and o in classes and s not in classes and s not in props)
    return classes | individuals


def node_layers(g: Graph, uri, fallback='Working copy'):
    uri = URIRef(uri)
    values = {str(v) for v in g.objects(uri, LAYER) if isinstance(v, Literal) and str(v).strip()}
    if not values:
        values = {str(v) for v in g.objects(uri, SOURCE.file) if isinstance(v, Literal) and str(v).strip()}
    return sorted(values or {fallback}, key=lambda v: (v.casefold(), v))


def layer_color(name):
    return LAYER_COLORS.get(name.casefold(), OTHER_COLORS[int(hashlib.sha256(name.encode()).hexdigest()[:8], 16) % len(OTHER_COLORS)])


def copy_graph(g: Graph, apart=False):
    """Clone without mutating the input. Incoming blank nodes are standardized apart."""
    out = Graph()
    for prefix, namespace in g.namespaces():
        out.bind(prefix, namespace, override=False)
    mapping = {}
    def remap(term):
        if not apart or not isinstance(term, BNode):
            return term
        if term not in mapping:
            mapping[term] = BNode()
        return mapping[term]
    for s, p, o in g:
        out.add((remap(s), p, remap(o)))
    return out


def annotate_layers(g: Graph, fallback):
    """Retain explicit saved layers or V10.0 extraction provenance, otherwise tag the file."""
    g.bind('oe_source', SOURCE, override=False)
    g.add((LAYER, RDF.type, OWL.AnnotationProperty))
    for uri in named_entities(g):
        existing = [v for v in g.objects(uri, LAYER) if isinstance(v, Literal) and str(v).strip()]
        if not existing:
            for name in node_layers(g, uri, fallback):
                g.add((uri, LAYER, Literal(name)))
    return g


def validate_documents(documents):
    unique = []
    seen = set()
    for doc in documents:
        if not isinstance(doc, CanvasDocument):
            raise TypeError('Expected an ontology document.')
        if not doc.data:
            raise ValueError(f'{doc.name}: empty file.')
        if doc.digest not in seen:
            seen.add(doc.digest)
            unique.append(doc)
    if len(unique) > MAX_DOCUMENTS:
        raise ValueError(f'At most {MAX_DOCUMENTS} different files can be staged in one operation.')
    if sum(len(d.data) for d in unique) > MAX_TRANSFER_BYTES:
        raise ValueError('Staged files exceed 64 MiB combined. Import smaller files or use Explore sources.')
    return unique


def integrate_canvas(base: Graph | None, documents, max_triples=30000):
    """All-or-nothing RDF union. Preserve complete incoming documents, not just displayed edges.

    The base is the *edited checkpoint*, never the stale originally uploaded source.
    No remote imports or OWL inference are performed. Original ontology headers and
    import declarations are kept; this is a merged RDF graph, not a reasoner-verified ontology.
    """
    if max_triples < 1:
        raise ValueError('Triple limit must be positive.')
    docs = validate_documents(documents)
    if base is None and not docs:
        raise ValueError('There is no working ontology or file to integrate.')
    if base is not None and len(base) > max_triples:
        raise ValueError(f'Edited checkpoint exceeds the {max_triples:,}-triple limit.')
    out = copy_graph(base) if base is not None else Graph()
    base_triples = len(out)
    if base is not None:
        annotate_layers(out, 'Existing working copy')
    input_triples = 0
    warnings = []

    def check_cap():
        if len(out) > max_triples:
            raise ValueError(f'Integrated canvas exceeds {max_triples:,} RDF triples (including layer annotations). Nothing was imported. Reduce the input or increase the limit.')

    check_cap()
    for doc in docs:
        try:
            parsed = read_graph(doc.data, doc.name)
        except Exception as exc:
            raise ValueError(f'{doc.name}: {exc}') from exc
        input_triples += len(parsed)
        if len(parsed) > max_triples:
            raise ValueError(f'{doc.name} alone contains {len(parsed):,} triples; limit is {max_triples:,}. Extract a smaller fragment first.')
        incoming = copy_graph(parsed, apart=True)
        annotate_layers(incoming, doc.layer)
        for prefix, namespace in incoming.namespaces():
            out.bind(prefix, namespace, override=False)
        for t in incoming:
            out.add(t)
            if len(out) > max_triples:
                check_cap()
    # The union may make new named entities visible (e.g. a class declared in a
    # different file). Assign a fallback layer only if no source-layer metadata exists.
    annotate_layers(out, 'Working copy')
    check_cap()
    headers = set(out.subjects(RDF.type, OWL.Ontology))
    if len(headers) > 1:
        warnings.append(f'{len(headers)} original owl:Ontology headers are retained. The result is a merged RDF graph; a downstream OWL tool may require a single ontology header.')
    imports = set(out.objects(None, OWL.imports))
    if imports:
        warnings.append(f'{len(imports)} owl:imports targets are declared but were not fetched. A downstream reasoner may resolve them.')
    return IntegrationResult(out, tuple(d.name for d in docs), input_triples, base_triples, tuple(warnings))


def review_annotations(g: Graph, limit=50):
    """Possible review issues for shared IRIs; not a logical consistency check."""
    rows = []
    total = 0
    predicates = ((RDFS.label, 'Label'), (RDFS.comment, 'Comment'),
                  (IAO_DEFINITION, 'Definition'), (SKOS.definition, 'SKOS definition'),
                  (VIS.color, 'Color'), (VIS.shape, 'Shape'), (VIS.size, 'Size'))
    for uri in sorted(named_entities(g), key=str):
        layers = node_layers(g, uri)
        if len(layers) < 2:
            continue
        for p, label in predicates:
            grouped = defaultdict(set)
            for value in g.objects(uri, p):
                if isinstance(value, Literal):
                    grouped[value.language or 'untagged'].add(str(value))
            for lang, values in sorted(grouped.items()):
                if len(values) < 2:
                    continue
                total += 1
                if len(rows) < limit:
                    rows.append({'URI': str(uri), 'Field': label, 'Language': lang,
                                 'Values retained': ' | '.join(sorted(values)),
                                 'Layers': ' · '.join(layers)})
    return total, rows

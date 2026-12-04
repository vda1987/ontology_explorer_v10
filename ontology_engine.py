"""Bounded, asserted RDF/OWL graph exploration. No remote imports or inference.

The visual graph is a projection; extraction copies exact RDF roots and their
blank-node structures, not a reconstruction from labels. Source objects are read-only.
"""
from __future__ import annotations

from collections import defaultdict, deque, Counter
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
import gzip
import hashlib
import html
import re
import uuid

import networkx as nx
from rdflib import Graph, URIRef, BNode, Literal, Namespace, RDF, RDFS, OWL, SKOS

OBO = Namespace('http://www.geneontology.org/formats/oboInOwl#')
IAO_DEFINITION = URIRef('http://purl.obolibrary.org/obo/IAO_0000115')
SOURCE = Namespace('urn:ontology-explorer:source:')
VIS = Namespace('urn:ontology-explorer:visual:')
REF = Namespace('urn:ontology-explorer:reference:')
SYNONYM_PREDICATES = (OBO.hasExactSynonym, OBO.hasRelatedSynonym,
                      OBO.hasBroadSynonym, OBO.hasNarrowSynonym, SKOS.altLabel)
ANNOTATIONS = {RDFS.label, RDFS.comment, RDFS.seeAlso, RDFS.isDefinedBy,
               SKOS.prefLabel, SKOS.altLabel, SKOS.definition, SKOS.exactMatch,
               SKOS.closeMatch, SKOS.broadMatch, SKOS.narrowMatch, IAO_DEFINITION,
               OWL.deprecated, OWL.versionInfo, *SYNONYM_PREDICATES, OBO.hasDbXref,
               OBO.id, OBO.hasOBONamespace, OBO.hasAlternativeId, REF.term}
DECLARATIONS = {OWL.Class, RDFS.Class, OWL.NamedIndividual, OWL.ObjectProperty,
                OWL.DatatypeProperty, OWL.AnnotationProperty, RDF.Property}
KINDS = {
    'subclass': 'Class hierarchy (parent → child)',
    'restriction': 'OWL restrictions (named fillers)',
    'equivalent': 'Named equivalences',
    'disjoint': 'Named disjointness',
    'instance': 'Instance classification',
    'assertion': 'Asserted object-property links',
    'schema': 'Property domain/range (schema projection)',
}
DEFAULT_KINDS = ['subclass', 'restriction', 'equivalent', 'instance', 'assertion']
SOURCE_COLORS = {'foodon': '#77B255', 'agro': '#EAB308', 'envo': '#6495CF'}
COLORS = ['#7C8DB5', '#C084FC', '#DB8C74', '#3BA7A3', '#D6B656', '#8A9B68']
MAX_UNCOMPRESSED = 160 * 1024 * 1024
Triple = tuple


def compact(uri):
    value = str(uri)
    name = value.rsplit('#', 1)[-1].rsplit('/', 1)[-1]
    if name.startswith('urn:'):
        name = name.rsplit(':', 1)[-1]
    if re.fullmatch(r'[A-Za-z]+_\d+', name):
        return name.replace('_', ':', 1)
    return name or value


def pretty(uri):
    s = compact(uri)
    if re.fullmatch(r'[A-Za-z]+:\d+', s):
        return s
    return re.sub(r'(?<=[a-z0-9])(?=[A-Z])', ' ', s).replace('_', ' ')


def text_values(g, uri, predicates):
    return sorted({v for p in predicates for v in g.objects(uri, p) if isinstance(v, Literal)},
                  key=lambda v: (v.language not in ('en', 'en-us', 'en-gb'), bool(v.language), str(v).casefold()))


def label_of(g, uri):
    vals = text_values(g, uri, (RDFS.label, SKOS.prefLabel))
    return str(vals[0]) if vals else pretty(uri)


def normal(text):
    return ' '.join(str(text).casefold().replace('_', ' ').replace('-', ' ').split())


def split_terms(text):
    # Commas/semicolons/newlines separate terms. Spaces preserve phrases.
    return list(dict.fromkeys(t.strip() for t in re.split(r'[,;\n]+', text) if t.strip()))


def read_graph(data: bytes, filename: str) -> Graph:
    if filename.casefold().endswith('.gz') or data[:2] == b'\x1f\x8b':
        import io
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
            data = stream.read(MAX_UNCOMPRESSED + 1)
        filename = re.sub(r'\.gz$', '', filename, flags=re.I)
    if len(data) > MAX_UNCOMPRESSED:
        raise ValueError('Source exceeds the 160 MiB uncompressed safety limit.')
    lower = filename.casefold()
    prefix = data[:4096].lstrip(b'\xef\xbb\xbf \t\r\n')
    if lower.endswith(('.ttl', '.turtle')):
        formats = ['turtle']
    elif lower.endswith('.nt'):
        formats = ['nt']
    elif lower.endswith('.jsonld'):
        raise ValueError('JSON-LD is not supported in this offline prototype (external contexts may be fetched).')
    elif prefix.startswith(b'<?xml') or b'<rdf:RDF' in prefix:
        formats = ['xml']
    else:
        formats = ['turtle', 'xml']
    errors = []
    for fmt in formats:
        try:
            # Never resolve owl:imports. Disallow XML external-entity declarations.
            if fmt == 'xml' and re.search(br'<!(?:ENTITY|DOCTYPE)\s+[^>]*(?:SYSTEM|PUBLIC)\s', data, re.I):
                raise ValueError('External XML entities are not accepted.')
            return Graph().parse(data=data, format=fmt, publicID='https://ontology-explorer.invalid/local/'+hashlib.sha256(data).hexdigest()[:16]+'/')
        except Exception as exc:
            errors.append(f'{fmt}: {exc}')
    raise ValueError('Could not parse RDF/XML or Turtle. ' + ' | '.join(errors))


def triple_key(t):
    return ' '.join(v.n3() for v in t)


def blank_closure(g, roots, include_annotations=True, max_triples=100000):
    """Follow outgoing blank-node structures as intact units (never named-node flood)."""
    result = set(roots)
    seen = set()
    queue = deque(v for t in roots for v in (t[0], t[2]) if isinstance(v, BNode))
    if include_annotations:
        for s, p, o in roots:
            for ax in g.subjects(OWL.annotatedSource, s):
                if (ax, OWL.annotatedProperty, p) in g and (ax, OWL.annotatedTarget, o) in g:
                    if isinstance(ax, BNode):
                        queue.append(ax)
                    else:
                        for t in g.triples((ax, None, None)):
                            result.add(t)
                            if isinstance(t[2], BNode): queue.append(t[2])
    while queue:
        bn = queue.popleft()
        if bn in seen:
            continue
        seen.add(bn)
        for t in g.triples((bn, None, None)):
            result.add(t)
            if len(result) > max_triples:
                raise ValueError('A single axiom exceeds the triple safety limit; narrow the selection.')
            if isinstance(t[2], BNode) and t[2] not in seen:
                queue.append(t[2])
    return result


def deletion_triples(g, roots):
    """Delete exact roots and their orphaned anonymous structures/axiom annotations.

    Shared anonymous structures survive if still referenced by another statement.
    """
    roots = set(roots)
    if not roots:
        return set()
    full = blank_closure(g, roots)
    # Explicit reified axiom annotation records must go with a deleted root.
    axioms = set()
    for s, p, o in roots:
        for ax in g.subjects(OWL.annotatedSource, s):
            if (ax, OWL.annotatedProperty, p) in g and (ax, OWL.annotatedTarget, o) in g:
                axioms.add(ax)
    forced = roots | {t for ax in axioms for t in g.triples((ax, None, None))}
    candidates = {t[0] for t in full if isinstance(t[0], BNode)} - axioms
    # Fixed point: if any still-live incoming edge references a candidate, keep it.
    while True:
        keep = set()
        for bn in candidates:
            for t in g.triples((None, None, bn)):
                if t not in forced and t[0] not in candidates:
                    keep.add(bn)
                    break
        if not keep:
            break
        candidates -= keep
    return forced | {t for t in full if t[0] in candidates}


@dataclass(frozen=True)
class Edge:
    source: str
    a: URIRef
    b: URIRef
    kind: str
    predicate: URIRef
    label: str
    roots: tuple[Triple, ...]

    @cached_property
    def id(self):
        # Only used inside the current source index/session. URI labels never define identity.
        text = '|'.join((self.source,self.kind,str(self.a),str(self.b),str(self.predicate),self.label,*sorted(map(triple_key,self.roots))))
        return hashlib.sha256(text.encode()).hexdigest()[:24]


@dataclass(frozen=True)
class Match:
    term: str
    source: str
    uri: URIRef
    score: int
    matched: str


class OntologySource:
    def __init__(self, name, key, graph: Graph, native_prefix=''):
        self.name, self.key, self.g, self.native_prefix = name, key, graph, native_prefix
        self.ontology_ids = sorted({str(s) for s in graph.subjects(RDF.type, OWL.Ontology) if isinstance(s, URIRef)})
        self.versions = sorted({str(v) for s in graph.subjects(RDF.type, OWL.Ontology)
                                for p in (OWL.versionIRI, OWL.versionInfo) for v in graph.objects(s, p)})
        self.imports = sorted({str(v) for v in graph.objects(None, OWL.imports)})
        self.classes = {s for ty in (OWL.Class, RDFS.Class) for s in graph.subjects(RDF.type, ty) if isinstance(s, URIRef)}
        # Named subclass/equivalence/disjoint endpoints occupy OWL class positions.
        for p in (RDFS.subClassOf, OWL.equivalentClass, OWL.disjointWith):
            for s, o in graph.subject_objects(p):
                if isinstance(s, URIRef): self.classes.add(s)
                if isinstance(o, URIRef): self.classes.add(o)
        self.individuals = {s for s in graph.subjects(RDF.type, OWL.NamedIndividual) if isinstance(s, URIRef)} - self.classes
        self.object_properties = {p for p in graph.subjects(RDF.type, OWL.ObjectProperty) if isinstance(p, URIRef)}
        self.datatype_properties = {p for p in graph.subjects(RDF.type, OWL.DatatypeProperty) if isinstance(p, URIRef)}
        self.annotation_properties = {p for p in graph.subjects(RDF.type, OWL.AnnotationProperty) if isinstance(p, URIRef)}
        # RDF/OWL individuals need not have an explicit owl:NamedIndividual declaration.
        for s, o in graph.subject_objects(RDF.type):
            if isinstance(s, URIRef) and o in self.classes and s not in self.classes and s not in self.object_properties and s not in self.datatype_properties and s not in self.annotation_properties:
                self.individuals.add(s)
        self.entities = self.classes | self.individuals
        self.deprecated = {s for s, o in graph.subject_objects(OWL.deprecated) if str(o).lower() in ('true', '1')}
        self.labels = {s: label_of(graph, s) for s in self.entities | self.object_properties | self.datatype_properties}
        self.synonyms = {s: tuple(map(str, text_values(graph, s, SYNONYM_PREDICATES))) for s in self.entities}
        self.search_rows = [(s, normal(self.labels[s]), tuple(normal(v) for v in self.synonyms[s]),
                             normal(compact(s)), str(s).casefold()) for s in sorted(self.entities, key=str)]
        self.edges = []
        self.adj = defaultdict(list)
        self.omitted_complex = 0
        self.omitted_schema_pairs = 0
        self._build_projection()

    def label(self, uri):
        return self.labels.get(uri) or label_of(self.g, uri)

    def is_native(self, uri):
        return not self.native_prefix or str(uri).startswith(self.native_prefix)

    def definition(self, uri):
        return '\n'.join(map(str, text_values(self.g, uri, (IAO_DEFINITION, SKOS.definition, RDFS.comment))))

    def _add(self, a, b, kind, predicate, label, roots):
        if a not in self.entities or b not in self.entities:
            return
        self.edges.append(Edge(self.key, a, b, kind, predicate, label, tuple(roots)))

    def _build_projection(self):
        g = self.g
        for s, o in g.subject_objects(RDFS.subClassOf):
            if isinstance(s, URIRef) and isinstance(o, URIRef):
                self._add(o, s, 'subclass', RDFS.subClassOf, 'has subtype', [(s, RDFS.subClassOf, o)])
        for p, kind, title in ((OWL.equivalentClass, 'equivalent', 'equivalent class'), (OWL.disjointWith, 'disjoint', 'disjoint with')):
            for s, o in g.subject_objects(p):
                if isinstance(s, URIRef) and isinstance(o, URIRef):
                    self._add(s, o, kind, p, title, [(s, p, o)])
        for root_pred in (RDFS.subClassOf, OWL.equivalentClass):
            for s, restriction in g.subject_objects(root_pred):
                if s not in self.classes or not isinstance(restriction, BNode):
                    continue
                if (restriction, RDF.type, OWL.Restriction) not in g:
                    self.omitted_complex += 1
                    continue
                prop = g.value(restriction, OWL.onProperty)
                if not isinstance(prop, URIRef):
                    self.omitted_complex += 1
                    continue
                found = False
                for quant, symbol in ((OWL.someValuesFrom, 'some'), (OWL.allValuesFrom, 'only'), (OWL.hasValue, 'value')):
                    target = g.value(restriction, quant)
                    if isinstance(target, URIRef) and target in self.entities:
                        lbl = f'{self.label(prop)} [{symbol}]'
                        if root_pred == OWL.equivalentClass: lbl += ' (equivalent restriction)'
                        self._add(s, target, 'restriction', prop, lbl, [(s, root_pred, restriction)])
                        found = True
                for quant, symbol in ((OWL.qualifiedCardinality, '='), (OWL.minQualifiedCardinality, '≥'), (OWL.maxQualifiedCardinality, '≤')):
                    cardinal = g.value(restriction, quant)
                    target = g.value(restriction, OWL.onClass)
                    if cardinal is not None and isinstance(target, URIRef) and target in self.classes:
                        lbl = f'{self.label(prop)} [{symbol}{cardinal}]'
                        if root_pred == OWL.equivalentClass: lbl += ' (equivalent restriction)'
                        self._add(s, target, 'restriction', prop, lbl, [(s, root_pred, restriction)])
                        found = True
                if not found: self.omitted_complex += 1
        for s, o in g.subject_objects(RDF.type):
            if s in self.individuals and o in self.classes and str(o) not in {str(v) for v in g.objects(s, VIS.hideTypeLink)}:
                self._add(o, s, 'instance', RDF.type, 'has instance', [(s, RDF.type, o)])
        for p in self.object_properties:
            for s, o in g.subject_objects(p):
                if s in self.entities and o in self.entities:
                    self._add(s, o, 'assertion', p, self.label(p), [(s, p, o)])
            domains = sorted({d for d in g.objects(p, RDFS.domain) if d in self.classes}, key=str)
            ranges = sorted({r for r in g.objects(p, RDFS.range) if r in self.classes}, key=str)
            if len(domains) * len(ranges) > 10000:
                self.omitted_schema_pairs += len(domains) * len(ranges)
                continue
            for d in domains:
                for r in ranges:
                    self._add(d, r, 'schema', p, self.label(p) + ' [domain/range]', [(p, RDFS.domain, d), (p, RDFS.range, r)])
        self.edges = sorted(set(self.edges), key=lambda e: (e.kind, self.label(e.a).casefold(), self.label(e.b).casefold(), str(e.predicate), e.id))
        for edge in self.edges:
            self.adj[edge.a].append(edge)
            if edge.a != edge.b: self.adj[edge.b].append(edge)

    def find(self, term, limit=10, mode='Contains words or substring', native_only=False, include_deprecated=False, synonyms=True):
        q = normal(term)
        qid = term.strip().casefold().replace('_', ':')
        if not q: return [], 0
        results = []
        word = re.compile(r'(?<!\w)' + re.escape(q) + r'(?!\w)')
        for uri, label, aliases, identifier, full in self.search_rows:
            if (native_only and not self.is_native(uri)) or (not include_deprecated and uri in self.deprecated): continue
            if full == term.strip().casefold() or compact(uri).casefold() == qid:
                score, matched = 0, compact(uri)
            elif q == label:
                score, matched = 1, self.label(uri)
            elif synonyms and q in aliases:
                score, matched = 2, next((x for x in self.synonyms[uri] if normal(x) == q), q)
            elif mode != 'Exact label / synonym / ID' and word.search(label):
                score, matched = 3, self.label(uri)
            elif mode != 'Exact label / synonym / ID' and synonyms and any(word.search(a) for a in aliases):
                score, matched = 4, next((x for x in self.synonyms[uri] if word.search(normal(x))), q)
            elif mode == 'Contains words or substring' and q in label:
                score, matched = 5, self.label(uri)
            elif mode == 'Contains words or substring' and synonyms and any(q in a for a in aliases):
                score, matched = 6, next((x for x in self.synonyms[uri] if q in normal(x)), q)
            else:
                continue
            results.append(Match(term, self.key, uri, score, matched))
        results.sort(key=lambda m: (m.score, len(self.label(m.uri)), self.label(m.uri).casefold(), str(m.uri)))
        return results[:limit], len(results)


def source_from_bytes(name, data, filename, native_prefix=''):
    digest = hashlib.sha256(data).hexdigest()[:16]
    key = f'{name}:{digest}'
    return OntologySource(name, key, read_graph(data, filename), native_prefix)


@dataclass(frozen=True)
class Limits:
    depth: int = 2
    nodes: int = 100
    edges: int = 200
    fanout: int = 20
    hub_degree: int = 300
    direction: str = 'Both directions'
    kinds: tuple[str, ...] = tuple(DEFAULT_KINDS)
    native_only: bool = False
    include_deprecated: bool = False
    path_pairs: int = 30
    path_length: int = 6


@dataclass
class Preview:
    nodes: set[URIRef]
    edges: list[Edge]
    roots: set[URIRef]
    node_sources: dict[URIRef, set[str]]
    stats: dict
    terms: dict[str, set[URIRef]]
    mode: str

    def components(self):
        g = nx.Graph()
        g.add_nodes_from(sorted(self.nodes, key=str))
        g.add_edges_from((e.a, e.b) for e in self.edges)
        return sorted((set(c) for c in nx.connected_components(g)), key=lambda c: (-len(c), min(map(str, c))))


def explore(sources, matches, limits: Limits, mode='Union'):
    """Multi-source, multi-seed bounded neighbourhood; no lexical-only edges."""
    if not matches:
        raise ValueError('Select at least one matching seed concept.')
    by_key = {s.key: s for s in sources}
    matches = [m for m in matches if m.source in by_key]
    terms = defaultdict(set)
    for m in matches: terms[m.term].add(m.uri)
    roots = set().union(*terms.values()) if terms else set()
    if not roots: raise ValueError('No selected seed belongs to the loaded sources.')
    if len(roots) > limits.nodes: raise ValueError(f'{len(roots)} distinct seeds exceed the {limits.nodes}-node limit. Reduce the seed selection or raise the limit.')
    stats = Counter()
    kinds = set(limits.kinds)
    label_cache = {}
    def label(uri):
        if uri not in label_cache:
            label_cache[uri] = next((s.label(uri) for s in sources if uri in s.entities), pretty(uri))
        return label_cache[uri]
    def allowed(s, uri):
        return uri in s.entities and (not limits.native_only or s.is_native(uri)) and (limits.include_deprecated or uri not in s.deprecated)
    def incident(uri, directed=True):
        out = []
        for s in sources:
            if not allowed(s, uri): continue
            for e in s.adj.get(uri, ()):
                if e.kind not in kinds: continue
                other = e.b if e.a == uri else e.a
                if not allowed(s, other): continue
                if directed:
                    if limits.direction == 'Incoming only' and e.b != uri: continue
                    if limits.direction == 'Outgoing only' and e.a != uri: continue
                out.append((other, e))
        return out
    def order(item):
        other, e = item
        return (0 if other in roots else 1, 0 if e.kind == 'subclass' else 1,
                label(other).casefold(), str(other), e.source, e.kind, str(e.predicate), e.id)
    def expand(initial):
        visited = set(initial)
        # Breadth-first multi-seed queue: every seed gets a chance before deeper levels.
        q = deque((u, 0) for u in sorted(initial, key=lambda x: (label(x).casefold(), str(x))))
        discovered = []
        while q:
            u, depth = q.popleft()
            if depth >= limits.depth: continue
            candidates = incident(u)
            if limits.hub_degree and len(candidates) > limits.hub_degree:
                stats['hub expansions skipped'] += 1
                continue
            candidates.sort(key=order)
            if len(candidates) > limits.fanout:
                stats['relations beyond per-node limit'] += len(candidates) - limits.fanout
            for v, e in candidates[:limits.fanout]:
                if v in visited: continue
                if len(visited) >= limits.nodes:
                    stats['node-limit expansion stops'] += 1
                    continue
                visited.add(v)
                discovered.append(e)
                q.append((v, depth+1))
        return visited, discovered
    if mode == 'Intersection' and len(terms) > 1:
        sets = []
        discovery = []
        for group in terms.values():
            v, d = expand(group)
            sets.append(v); discovery.extend(d)
        selected = set.intersection(*sets)
    else:
        selected, discovery = expand(roots)
    # Include real edges between retained nodes; expansion direction is a traversal setting,
    # not a reason to erase other allowed assertions among those selected nodes.
    candidate_edges = {e for u in selected for v, e in incident(u, directed=False) if v in selected}
    if mode == 'Paths':
        # Work only in bounded neighbourhood; no claim of global shortest paths.
        undirected = nx.Graph()
        undirected.add_nodes_from(sorted(selected, key=str))
        for e in sorted(candidate_edges, key=lambda e: (str(e.a), str(e.b), e.id)):
            undirected.add_edge(e.a, e.b)
        pairs = []
        term_names = list(terms)
        seen_pairs = set()
        for i, t in enumerate(term_names):
            for other in term_names[i+1:]:
                for a in sorted(terms[t], key=str):
                    for b in sorted(terms[other], key=str):
                        if a == b: continue
                        pair = tuple(sorted((a, b), key=str))
                        if pair not in seen_pairs: pairs.append(pair); seen_pairs.add(pair)
        if len(pairs) > limits.path_pairs: stats['seed pairs beyond path limit'] = len(pairs)-limits.path_pairs
        kept = set(roots); path_links = set()
        for a,b in pairs[:limits.path_pairs]:
            try:
                path = nx.shortest_path(undirected, a,b)
                if len(path)-1 > limits.path_length: stats['paths beyond hop limit'] += 1; continue
                kept.update(path)
                path_links.update(frozenset((x,y)) for x,y in zip(path,path[1:]))
                stats['paths found'] += 1
            except (nx.NetworkXNoPath, nx.NodeNotFound): stats['pairs not connected within bounded graph'] += 1
        selected = kept
        candidate_edges = {e for e in candidate_edges if frozenset((e.a,e.b)) in path_links}
    # Prefer tree/discovery edges to retain as many visible paths as possible.
    priority = {e:i for i,e in enumerate(discovery)}
    ordered_edges = sorted(candidate_edges, key=lambda e:(0 if e in priority else 1, priority.get(e,0), e.kind, str(e.a), str(e.b),e.source,e.id))
    if len(ordered_edges) > limits.edges: stats['relations beyond total edge limit'] = len(ordered_edges)-limits.edges
    kept_edges = ordered_edges[:limits.edges]
    node_sources = {u:{s.key for s in sources if allowed(s,u)} for u in selected}
    stats['candidate relations among retained nodes'] = len(ordered_edges)
    return Preview(selected, kept_edges, roots, node_sources, dict(stats), dict(terms), mode)


def source_color(s):
    return SOURCE_COLORS.get(s.name.casefold(), COLORS[int(hashlib.sha256(s.name.encode()).hexdigest()[:8],16)%len(COLORS)])


def preferred_label(uri, source_keys, sources):
    for k in sorted(source_keys):
        if k in sources and uri in sources[k].entities: return sources[k].label(uri)
    return pretty(uri)


def visual_graph(node_sources, edges, sources, roots=(), terms=None):
    """Visual projection with source colours and exact semantic roots attached."""
    graph = nx.MultiDiGraph()
    roots = set(roots)
    terms = terms or {}
    for uri, keys in sorted(node_sources.items(), key=lambda item:str(item[0])):
        srcs = [sources[k] for k in sorted(keys) if k in sources]
        if not srcs: continue
        label = preferred_label(uri,keys,sources)
        is_class = any(uri in s.classes for s in srcs)
        definition = next((d for s in srcs if (d:=s.definition(uri))), '')
        synonyms = sorted(set(x for s in srcs for x in s.synonyms.get(uri,())))
        hits = [t for t, group in terms.items() if uri in group]
        color = source_color(srcs[0]) if len(srcs)==1 else '#8B5CF6'
        size = 38 if uri in roots else 22
        shape = 'dot' if is_class else 'diamond'
        title = '\n'.join(filter(None,[label, compact(uri), str(uri), 'Class' if is_class else 'Individual',
            'Sources: '+', '.join(s.name for s in srcs), 'Matched: '+', '.join(hits) if hits else '',
            'Definition: '+definition if definition else '', 'Synonyms: '+ '; '.join(synonyms[:12]) if synonyms else '']))
        graph.add_node(str(uri), label=label, node_type='class' if is_class else 'individual', category='concept' if is_class else 'individual',
                       visual_style={'color':color,'shape':shape,'size':size},title=html.escape(title), sources=[s.name for s in srcs])
    relation_type = {'assertion':'custom_relation','schema':'object_property'}
    for e in edges:
        if str(e.a) not in graph or str(e.b) not in graph: continue
        source_name = sources[e.source].name
        graph.add_edge(str(e.a),str(e.b),key=e.id, label=e.label, relation_type=relation_type.get(e.kind,e.kind),
                       title=html.escape(f'{source_name}\n{preferred_label(e.a,node_sources[e.a],sources)} → {preferred_label(e.b,node_sources[e.b],sources)}\n{e.label}\n{e.predicate}\nAsserted RDF/OWL axiom; no inferred link.'),
                       property_uri=str(e.predicate), root_triples=e.roots, source_name=source_name, edge_kind=e.kind)
    return graph


def entity_metadata(src, uri):
    g = src.g
    for s,p,o in g.triples((uri,None,None)):
        if p == RDF.type and o in DECLARATIONS:
            yield (s,p,o)
        elif isinstance(o,Literal) and p not in (OWL.versionIRI, OWL.imports):
            yield (s,p,o)
        elif p in ANNOTATIONS or p in src.annotation_properties or str(p).startswith((str(VIS),str(REF),str(SOURCE))):
            # Keep URI-valued references, not their complete target graph.
            if p != OWL.imports: yield (s,p,o)


def extract_module(sources, node_sources, edges, max_triples=30000, name='Working selection'):
    """Standalone lightweight module: selected entities/edges + exact blank structures.

    Does not claim logical module equivalence. Does not follow imports, unselected
    hierarchy, arbitrary URI objects, or unsupported complex class expressions.
    """
    if not node_sources: raise ValueError('The working selection is empty.')
    result = Graph()
    result.bind('oe_source', SOURCE)
    result.bind('owl', OWL)
    result.bind('rdfs', RDFS)
    module = URIRef('urn:ontology-explorer:v10:workspace:'+uuid.uuid4().hex)
    result.add((module,RDF.type,OWL.Ontology)); result.add((module,RDFS.label,Literal(name,lang='en')))
    for p in (SOURCE.ontology, SOURCE.version, SOURCE.file, SOURCE.extractionMethod): result.add((p,RDF.type,OWL.AnnotationProperty))
    result.add((module,SOURCE.extractionMethod,Literal('Selected asserted RDF/OWL axioms; lightweight extraction; no remote imports or inference.')))
    for k in sorted({k for keys in node_sources.values() for k in keys} | {e.source for e in edges}):
        src = sources[k]
        for prefix, namespace in src.g.namespaces(): result.bind(prefix,namespace,override=False)
        key_digest = hashlib.sha256(k.encode()).hexdigest()[:12]
        bnodes = {}
        def remap(v):
            if isinstance(v,BNode):
                if v not in bnodes: bnodes[v] = BNode('b'+key_digest+hashlib.sha256(str(v).encode()).hexdigest()[:24])
                return bnodes[v]
            return v
        def add(t):
            result.add(tuple(remap(x) for x in t))
            if len(result)>max_triples: raise ValueError(f'Extraction exceeds {max_triples:,} triples. Reduce the selection or increase the triple limit. No partial axiom was exported.')
        def provenance(u):
            add((u,SOURCE.file,Literal(src.name)))
            for x in src.ontology_ids: add((u,SOURCE.ontology,URIRef(x)))
            for x in src.versions: add((u,SOURCE.version,Literal(x)))
        provenance(module)
        named = {u for u, keys in node_sources.items() if k in keys}
        # Preserve only exact selected structural roots and full anonymous dependencies.
        roots = {t for e in edges if e.source==k and e.a in node_sources and e.b in node_sources for t in e.roots}
        axiom_triples = blank_closure(src.g, roots, max_triples=max_triples)
        used_properties = set()
        for t in sorted(axiom_triples,key=triple_key):
            add(t)
            s,p,o = t
            if p in (OWL.onProperty,OWL.annotatedProperty) and isinstance(o,URIRef): used_properties.add(o)
            if p in (RDFS.domain,RDFS.range) and isinstance(s,URIRef): used_properties.add(s)
            if p in src.object_properties or p in src.datatype_properties or p in src.annotation_properties: used_properties.add(p)
        for uri in sorted(named,key=str):
            metadata = tuple(entity_metadata(src,uri))
            for t in blank_closure(src.g,metadata,max_triples=max_triples):
                add(t)
                if t[1] in src.datatype_properties or t[1] in src.annotation_properties: used_properties.add(t[1])
            # Explicit editor-friendly declarations; class/individual roles come from source index.
            if uri in src.classes: add((uri,RDF.type,OWL.Class))
            elif uri in src.individuals: add((uri,RDF.type,OWL.NamedIndividual))
            provenance(uri)
        for prop in sorted(used_properties,key=str):
            for t in entity_metadata(src,prop):
                # Preserve property labels, annotation and declarations; don't pull all domains/ranges.
                for item in blank_closure(src.g,[t],max_triples=max_triples): add(item)
            if prop in src.object_properties: add((prop,RDF.type,OWL.ObjectProperty))
            elif prop in src.datatype_properties: add((prop,RDF.type,OWL.DatatypeProperty))
            elif prop in src.annotation_properties: add((prop,RDF.type,OWL.AnnotationProperty))
            provenance(prop)
    return result

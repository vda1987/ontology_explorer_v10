"""Ontology Explorer V10.2 — local multi-ontology research prototype."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path
import hashlib
import html
import tempfile
import uuid

import streamlit as st
import networkx as nx
from rdflib import Graph, URIRef, RDF, RDFS, OWL

from ontology_engine import (
    KINDS, DEFAULT_KINDS, Limits, Match, SOURCE, OntologySource,
    source_from_bytes, read_graph, split_terms, explore, visual_graph,
    preferred_label, compact, extract_module, source_color, label_of,
)
import legacy_editor as editor
from canvas_workspace import (
    CanvasDocument, integrate_canvas, validate_documents, node_layers, layer_color,
    review_annotations, MAX_TRANSFER_BYTES, NEW_LAYER,
)

st.set_page_config(page_title='Ontology Explorer V10.2', page_icon='🧩', layout='wide')
ROOT = Path(__file__).resolve().parent
BUILTINS = {
    'FoodOn': ('ontologies/foodon.owl.gz', 'http://purl.obolibrary.org/obo/FOODON_'),
    'AgrO': ('ontologies/agro.owl.gz', 'http://purl.obolibrary.org/obo/AGRO_'),
    'ENVO': ('ontologies/envo.owl.gz', 'http://purl.obolibrary.org/obo/ENVO_'),
    'LeGreNi demo': ('demo_food_system.ttl', ''),
}

@st.cache_resource(show_spinner=False, max_entries=8)
def load_builtin(name, path, mtime_ns, native_prefix):
    p = Path(path)
    return source_from_bytes(name, p.read_bytes(), p.name, native_prefix)

@st.cache_resource(show_spinner=False, max_entries=4)
def load_uploaded(name, data):
    return source_from_bytes(name, data, name)


def init_state():
    defaults = {
        'v10_page': 'explore', 'catalog': {}, 'active_keys': [], 'matches': [],
        'search_summary': [], 'search_revision': 0, 'preview': None,
        'preview_revision': 0, 'preview_settings': None,
        'workspace_nodes': {}, 'workspace_edges': set(), 'workspace_revision': 0,
        'module_data': None, 'editor_data': None, 'search_signature': None,
        'search_errors': [], 'flash': '', 'search_text_saved': 'apple, irrigation, soil',
        'pending_documents': [], 'pending_request_id': '', 'canvas_ack': '',
        'canvas_error': '', 'canvas_upload_revision': 0,
    }
    for key, value in defaults.items():
        if key not in st.session_state: st.session_state[key] = value


def navigate(page):
    st.session_state.v10_page = page


def flash(message):
    st.session_state.flash = message


def invalidate_module():
    st.session_state.workspace_revision += 1
    st.session_state.module_data = None


def show_header():
    st.title('Ontology Explorer V10.2')
    st.caption('Multi-Ontology Explorer, Extractor & Integration Canvas · LeGreNi research prototype · asserted OWL/RDF knowledge')
    nav = st.columns(3)
    for col, page, label in zip(nav, ['explore','workspace','editor'], ['1 · Explore sources','2 · Working selection','3 · Integration canvas & editor']):
        col.button(label, key='nav_'+page, on_click=navigate, args=(page,), type='primary' if st.session_state.v10_page==page else 'secondary', width='stretch')
    if st.session_state.flash:
        st.success(st.session_state.flash)
        st.session_state.flash=''
    st.divider()


def global_limits():
    with st.sidebar.expander('Working selection limits', expanded=False):
        wn = st.number_input('Maximum working nodes', min_value=10, max_value=1000, value=300, step=10, key='max_workspace_nodes')
        we = st.number_input('Maximum working relations', min_value=10, max_value=4000, value=800, step=50, key='max_workspace_edges')
        wt = st.number_input('Maximum working RDF triples', min_value=100, max_value=200000, value=30000, step=1000, key='max_module_triples')
        st.caption('Applies to extracted modules and the integration canvas. Imports beyond a limit are rejected atomically; nothing is silently truncated.')
    return int(wn), int(we), int(wt)


def source_controls():
    st.sidebar.header('Sources')
    available = [n for n,(p,_) in BUILTINS.items() if (ROOT/p).is_file()]
    selected = st.sidebar.multiselect('Built-in ontologies', available,
        default=[n for n in ('FoodOn','AgrO') if n in available], key='builtin_selection')
    uploaded = st.sidebar.file_uploader('Additional ontology sources (explore only)', type=['owl','rdf','xml','ttl','nt','gz'], accept_multiple_files=True,
        help='RDF/XML (.owl), Turtle and N-Triples, optionally gzip-compressed. Remote owl:imports are not fetched.')
    st.sidebar.caption('Sources are parsed only when you search, then cached. To import whole local files for editing, use the Integration canvas & editor page.')
    return selected, uploaded or []


def exploration_limits():
    st.sidebar.header('Semantic search & graph limits')
    with st.sidebar.expander('Search matching', expanded=True):
        match_mode=st.selectbox('Match strategy', ['Contains words or substring','Whole words / phrase','Exact label / synonym / ID'],key='match_mode')
        match_synonyms=st.checkbox('Search synonyms',value=True,key='match_synonyms')
        native_only=st.checkbox('Own namespace only (exclude imported concepts)',value=False,key='native_only',help='Applied to built-in sources; uploaded files have no configured namespace filter.')
        include_deprecated=st.checkbox('Include deprecated terms',value=False,key='include_deprecated')
        per_term=st.slider('Matches per keyword per source',1,40,8,key='match_cap')
        seed_cap=st.slider('Maximum selected seed matches',1,150,30,key='seed_cap')
    with st.sidebar.expander('Graph expansion',expanded=True):
        mode=st.selectbox('Combine keyword neighbourhoods', ['Union','Intersection','Paths'],key='combine_mode',help='Union: all bounded neighbourhoods. Intersection: shared nodes. Paths: shortest undirected paths inside the bounded neighbourhood, not a global reasoner.')
        depth=st.slider('Semantic depth (hops)',0,5,2,key='hop_depth')
        nodes=st.slider('Maximum preview nodes',10,600,100,10,key='node_cap')
        edges=st.slider('Maximum preview relations',10,2500,200,10,key='edge_cap')
        fanout=st.slider('Max relations examined per node',1,150,20,key='fanout')
        hub=st.number_input('Skip expansion of hubs above this degree (0 = off)',0,20000,300,50,key='hub_limit')
        direction=st.radio('Traversal direction', ['Both directions','Incoming only','Outgoing only'],key='traversal_dir',help='Hierarchy arrows run from parent to child. Other relations follow their displayed direction. All retained allowed edges between selected nodes may be displayed.')
        kinds=st.multiselect('Allowed relationship types', list(KINDS),default=DEFAULT_KINDS,format_func=KINDS.get,key='allowed_kinds')
        path_pairs=st.slider('Maximum seed pairs for Paths mode',1,100,30,key='path_pairs',disabled=mode!='Paths')
        path_length=st.slider('Maximum connecting path length',1,12,6,key='path_length',disabled=mode!='Paths')
    st.sidebar.caption('Limits are enforced before visualization. Paths and intersection are bounded by these same settings.')
    limits=Limits(depth=depth,nodes=nodes,edges=edges,fanout=fanout,hub_degree=int(hub),direction=direction,kinds=tuple(kinds),native_only=native_only,include_deprecated=include_deprecated,path_pairs=path_pairs,path_length=path_length)
    return match_mode,match_synonyms,per_term,seed_cap,mode,limits


def search_signature(selected,uploaded,terms,match_mode,synonyms,per_term,limits):
    return (tuple(selected),tuple((f.name,hashlib.sha256(f.getvalue()).hexdigest()) for f in uploaded),tuple(terms),match_mode,synonyms,per_term,limits.native_only,limits.include_deprecated)


def perform_search(selected,uploaded,terms,match_mode,synonyms,per_term,limits,signature):
    if not terms: st.error('Enter at least one search term.'); return
    if len(terms)>12: st.error('Use at most 12 search terms per search; accumulate additional queries in the working selection.'); return
    if not selected and not uploaded: st.error('Select or upload at least one ontology.'); return
    sources=[]; errors=[]
    with st.spinner('Loading and indexing selected RDF/OWL sources… First load of FoodOn may take a little time.'):
        for name in selected:
            path,native=BUILTINS[name]; p=ROOT/path
            try: sources.append(load_builtin(name,str(p),p.stat().st_mtime_ns,native))
            except Exception as exc: errors.append(f'{name}: {exc}')
        for f in uploaded:
            try: sources.append(load_uploaded(f.name,f.getvalue()))
            except Exception as exc: errors.append(f'{f.name}: {exc}')
        sources=list({s.key:s for s in sources}.values())
        groups=[]; summary=[]
        for term in terms:
            for src in sources:
                rows,total=src.find(term,limit=per_term,mode=match_mode,native_only=limits.native_only,include_deprecated=limits.include_deprecated,synonyms=synonyms)
                groups.append(rows)
                summary.append({'Keyword':term,'Source':src.name,'Matches found':total,'Available for selection':len(rows)})
        # Round-robin across query/source groups for the default seed selection.
        matches=[row[i] for i in range(max((len(row) for row in groups),default=0)) for row in groups if i<len(row)]
    st.session_state.catalog.update({s.key:s for s in sources})
    st.session_state.active_keys=[s.key for s in sources]
    st.session_state.matches=matches
    st.session_state.search_summary=summary
    st.session_state.search_revision+=1
    st.session_state.search_signature=signature
    st.session_state.search_errors=errors
    st.session_state.preview=None
    st.session_state.preview_settings=None


def match_label(m):
    s=st.session_state.catalog[m.source]
    return f'[{m.term} · {s.name}] {s.label(m.uri)} — {compact(m.uri)}'


def entity_label(uri, node_sources):
    keys=node_sources[uri]
    catalog=st.session_state.catalog
    source_names=', '.join(catalog[k].name for k in sorted(keys) if k in catalog)
    return f'{preferred_label(uri,keys,catalog)} · {compact(uri)} · {source_names}'


def relation_label(e, node_sources):
    return f'{preferred_label(e.a,node_sources[e.a],st.session_state.catalog)} → {e.label} → {preferred_label(e.b,node_sources[e.b],st.session_state.catalog)} [{st.session_state.catalog[e.source].name}]'


def legend(keys):
    sources=[st.session_state.catalog[k] for k in sorted(keys) if k in st.session_state.catalog]
    if sources: st.caption('Source colours: '+' · '.join(f'{s.name} ({source_color(s)})' for s in sources)+' · purple = URI present in multiple loaded sources; larger circles = search seeds. Hierarchy arrows point from parent to child.')


def render_projection(nodes,edges,roots=(),terms=None,height=650):
    projected=visual_graph(nodes,edges,st.session_state.catalog,roots,terms)
    if len(projected)==0:
        st.info('No nodes in this selection.');return
    legend({k for keys in nodes.values() for k in keys})
    editor.render_network(editor.build_pyvis(projected,height_px=height),component_height=height+20)


def make_preview(matches,mode,limits):
    srcs=[st.session_state.catalog[k] for k in st.session_state.active_keys]
    try:
        with st.spinner('Building bounded semantic neighbourhood…'):
            p=explore(srcs,matches,limits,mode)
        st.session_state.preview=p
        st.session_state.preview_settings=(mode,limits)
        st.session_state.preview_revision+=1
    except Exception as exc:
        st.error(f'Preview could not be built: {exc}')


def add_to_workspace(node_sources,edges,wn,we):
    existing={u:set(keys) for u,keys in st.session_state.workspace_nodes.items()}
    for u,keys in node_sources.items(): existing.setdefault(u,set()).update(keys)
    all_edges=set(st.session_state.workspace_edges)|set(edges)
    if len(existing)>wn or len(all_edges)>we:
        st.error(f'Combined selection would contain {len(existing):,} nodes and {len(all_edges):,} relations. Working limits: {wn:,}/{we:,}. Reduce the selection or increase the working limits. Nothing was added.')
        return
    st.session_state.workspace_nodes=existing
    st.session_state.workspace_edges=all_edges
    invalidate_module()
    st.success(f'Working selection now contains {len(existing):,} unique URIs and {len(all_edges):,} source relations.')


def show_sources_summary():
    if st.session_state.search_errors:
        for e in st.session_state.search_errors: st.error(f'Source not loaded: {e}')
    srcs=[st.session_state.catalog[k] for k in st.session_state.active_keys]
    if srcs:
        with st.expander('Loaded source inventory and projection coverage',expanded=False):
            st.dataframe([{'Source':s.name,'RDF triples':len(s.g),'Named classes':len(s.classes),'Individuals':len(s.individuals),'Projected relations':len(s.edges),'Complex/unsupported anonymous axioms':s.omitted_complex,'Schema pairs skipped at safety cap':s.omitted_schema_pairs,'Remote imports not resolved':len(s.imports),'Declared version':'; '.join(s.versions) or 'Not supplied'} for s in srcs],hide_index=True,width='stretch')
            st.caption('Counts refer to the supplied snapshots, including locally present imported terms. Complex intersections/unions, nested restrictions, datatype-only restrictions, property chains and other unprojected axioms are not expanded in V10.1.')


def explorer_view(wn,we,source_settings,limit_settings):
    st.header('Explore and select semantic neighbourhoods')
    selected,uploaded=source_settings
    match_mode,synonyms,per_term,seed_cap,mode,limits=limit_settings
    st.write('Enter one or more keywords or ontology identifiers. Each comma, semicolon or line break separates a search concept; phrases are preserved.')
    text=st.text_area('Search concepts',value=st.session_state.search_text_saved,height=82,key='search_text',placeholder='apple, irrigation, soil, FOODON:03301710')
    st.session_state.search_text_saved=text
    terms=split_terms(text)
    signature=search_signature(selected,uploaded,terms,match_mode,synonyms,per_term,limits)
    if st.button('Find matching concepts',type='primary',width='stretch'):
        perform_search(selected,uploaded,terms,match_mode,synonyms,per_term,limits,signature)
    if st.session_state.search_signature is not None and signature!=st.session_state.search_signature:
        st.warning('Search inputs or source selections have changed. Click Find matching concepts to refresh matches. The existing working selection is retained.')
    show_sources_summary()
    matches=st.session_state.matches
    if st.session_state.search_summary:
        st.dataframe(st.session_state.search_summary,hide_index=True,width='stretch')
        if any(row['Matches found']>row['Available for selection'] for row in st.session_state.search_summary):
            st.caption('Some matching concepts are outside the per-keyword/source limit. Increase the match limit and search again if needed.')
    if not matches:
        if st.session_state.search_signature is not None: st.info('No matching named concepts in the loaded sources with the chosen filters. Try another term, synonyms or a broader match strategy.')
        else: st.info('Start with FoodOn + AgrO and “apple, irrigation, soil”, or select any other source combination.')
        return
    st.subheader('1. Choose seed concepts')
    rev=st.session_state.search_revision
    seed_indices=st.multiselect('Seed matches (choose any combination)',list(range(len(matches))),default=list(range(min(seed_cap,len(matches)))),format_func=lambda i:match_label(matches[i]),key=f'seed_selection_{rev}')
    unique_seeds=len({matches[i].uri for i in seed_indices})
    st.caption(f'{len(seed_indices)} selected match records · {unique_seeds} unique URIs. The same URI may occur in multiple ontologies; equal labels alone do not merge nodes.')
    missing=sorted(set(row['Keyword'] for row in st.session_state.search_summary)-{matches[i].term for i in seed_indices})
    if missing: st.warning('No seed selected for: '+', '.join(missing)+'. Combination modes operate only on keywords with selected seeds.')
    if len(seed_indices)>seed_cap: st.warning(f'Seed match cap is {seed_cap}; deselect some matches or raise the cap.')
    if st.button('Build semantic graph',type='primary',disabled=not seed_indices or len(seed_indices)>seed_cap or unique_seeds>limits.nodes,width='stretch'):
        make_preview([matches[i] for i in seed_indices],mode,limits)
    if unique_seeds>limits.nodes: st.warning('The number of unique seeds exceeds the preview-node limit.')
    p=st.session_state.preview
    if p is None: return
    if st.session_state.preview_settings!=(mode,limits):
        st.info('Expansion settings changed. Click Build semantic graph to apply them; the previous preview is still shown.')
    st.subheader('2. Inspect the bounded graph')
    c=st.columns(4)
    comps=p.components()
    for col,lab,val in zip(c,['Nodes','Relations','Components','Visible seeds'],[len(p.nodes),len(p.edges),len(comps),len(p.nodes&p.roots)]): col.metric(lab,val)
    st.caption(f'Mode: {p.mode} · visual graph contains asserted links only. Multiple disconnected components are expected.')
    truncation={k:v for k,v in p.stats.items() if v and k not in ('candidate relations among retained nodes','paths found')}
    if truncation:
        st.warning('Exploration is bounded or incomplete: '+ '; '.join(f'{k}: {v:,}' for k,v in truncation.items())+'. This is not the complete set of all ontology relations.')
    if p.mode=='Paths': st.caption(f"Paths found within bounded graph: {p.stats.get('paths found',0)}. Absence of a path here does not prove that no path exists in the source ontology.")
    if not p.nodes: st.info('This bounded search produced no shared/retained nodes. Try Union or increase the limits.'); return
    show_graph=st.checkbox('Show interactive semantic graph',value=True,key='preview_graph_visible')
    if show_graph: render_projection(p.node_sources,p.edges,p.roots,p.terms)
    with st.expander('Inspect graph concepts and asserted relations'):
        st.dataframe([{'Concept':entity_label(u,p.node_sources),'URI':str(u),'Seed':u in p.roots} for u in sorted(p.nodes,key=lambda u:entity_label(u,p.node_sources).casefold())],hide_index=True,width='stretch')
        st.dataframe([{'Source':st.session_state.catalog[e.source].name,'From':preferred_label(e.a,p.node_sources[e.a],st.session_state.catalog),'Relation':e.label,'To':preferred_label(e.b,p.node_sources[e.b],st.session_state.catalog),'Property URI':str(e.predicate),'Type':KINDS[e.kind]} for e in p.edges],hide_index=True,width='stretch')
    pr=st.session_state.preview_revision
    st.subheader('3. Add selected fragments to the working selection')
    selected_components=st.multiselect('Connected components',list(range(len(comps))),default=list(range(len(comps))),format_func=lambda i:f'Component {i+1} · {len(comps[i])} nodes · {", ".join(preferred_label(u,p.node_sources[u],st.session_state.catalog) for u in sorted(comps[i],key=str)[:2])}',key=f'components_{pr}')
    candidate_nodes=set().union(*(comps[i] for i in selected_components)) if selected_components else set()
    all_nodes=st.checkbox('Include every node in selected components',value=True,key=f'all_nodes_{pr}')
    if all_nodes: picked_nodes=candidate_nodes
    else:
        picked_nodes=set(st.multiselect('Individual concepts to retain',sorted(candidate_nodes,key=lambda u:entity_label(u,p.node_sources).casefold()),default=[],format_func=lambda u:entity_label(u,p.node_sources),key=f'individuals_{pr}_'+hashlib.sha256(str(selected_components).encode()).hexdigest()[:10]))
    eligible=[e for e in p.edges if e.a in picked_nodes and e.b in picked_nodes]
    all_edges=st.checkbox('Retain all displayed relations between chosen nodes',value=True,key=f'all_edges_{pr}')
    if all_edges: picked_edges=eligible
    else:
        picked_edge_indices=st.multiselect('Exact relations to retain',list(range(len(eligible))),default=[],format_func=lambda i:relation_label(eligible[i],p.node_sources),key=f'edge_selection_{pr}_'+hashlib.sha256('|'.join(e.id for e in eligible).encode()).hexdigest()[:10])
        picked_edges=[eligible[i] for i in picked_edge_indices]
    st.write(f'Ready to add **{len(picked_nodes)} nodes and {len(picked_edges)} relations**. Existing working selection: {len(st.session_state.workspace_nodes)} nodes.')
    b=st.columns(2)
    if b[0].button('Add fragment to working selection',type='primary',disabled=not picked_nodes,width='stretch'):
        add_to_workspace({u:p.node_sources[u] for u in picked_nodes},picked_edges,wn,we)
    b[1].button('Open working selection',on_click=navigate,args=('workspace',),width='stretch')
    with st.expander('Explore further from a graph concept'):
        focus=st.selectbox('New focus concept',sorted(p.nodes,key=lambda u:entity_label(u,p.node_sources).casefold()),format_func=lambda u:entity_label(u,p.node_sources),key=f'focus_{pr}')
        st.caption('Build a new bounded preview centred on this concept. Add the current fragment to the working selection first if you want to keep it.')
        if st.button('Explore from this concept',key=f'focus_button_{pr}'):
            seeds=[Match(preferred_label(focus,p.node_sources[focus],st.session_state.catalog),k,focus,0,str(focus)) for k in sorted(p.node_sources[focus]) if k in st.session_state.active_keys]
            make_preview(seeds,'Union',limits);st.rerun()


def workspace_projection(nodes,edges):
    g=nx.Graph();g.add_nodes_from(sorted(nodes,key=str));g.add_edges_from((e.a,e.b) for e in edges)
    return sorted(nx.connected_components(g),key=lambda c:(-len(c),min(map(str,c))))


def stage_editor(graph, ttl_bytes, name, max_nodes, max_edges, max_triples,
                 preserve_namespace=False, warnings=()):
    """Build and validate a replacement editor state before publishing it."""
    if len(graph)>max_triples:
        raise ValueError(f'Integrated canvas has {len(graph):,} triples; current limit is {max_triples:,}. Nothing changed.')
    src=OntologySource('Working copy','editor:'+hashlib.sha256(ttl_bytes).hexdigest()[:16],graph)
    if len(src.entities)>max_nodes or len(src.edges)>max_edges:
        raise ValueError(f'Integrated canvas has {len(src.entities):,} nodes and {len(src.edges):,} relations; current limits are {max_nodes:,}/{max_edges:,}. No files were added. Extract a smaller fragment or raise those limits.')
    nodes={u:{src.key} for u in src.entities}
    projection=visual_graph(nodes,src.edges,{src.key:src})
    for u,data in projection.nodes(data=True):
        uri=URIRef(u)
        layers=node_layers(graph,uri)
        category=editor.class_category(graph,uri) if data.get('node_type')=='class' else 'individual'
        data['category']=category
        style=editor._editor_node_style(category,data.get('node_type','class'))
        style['color']='#8B5CF6' if len(layers)>1 else layer_color(layers[0])
        style.update(editor.saved_style(graph,uri))
        data['visual_style']=style
        data['layers']=layers
        data['title']+='\nCanvas layer(s): '+html.escape(', '.join(layers))
    # Verify a valid Turtle round-trip before replacing the old working copy.
    check=Graph().parse(data=ttl_bytes,format='turtle')
    if len(check)!=len(graph):
        raise ValueError('Serialization round-trip changed the triple count.')
    path=Path(tempfile.mkdtemp(prefix='ontology_v101_')) / (Path(name).stem + '.ttl')
    path.write_bytes(ttl_bytes)
    old=st.session_state.editor_data
    # New contributions must never be minted inside FoodOn/AgrO/ENVO's namespaces.
    user_namespace=(old.get('user_namespace') if preserve_namespace and old else None) or ('urn:ontology-explorer:v101:user:'+uuid.uuid4().hex+'/')
    conflicts=review_annotations(graph)
    new_data={'graph':graph,'path':path,'projection':projection,'source':src,'bytes':ttl_bytes,
              'session_id':uuid.uuid4().hex,'user_namespace':user_namespace,
              'warnings':list(warnings),'conflicts':conflicts}
    st.session_state.editor_data=new_data
    st.session_state.canvas_ack=''  # Acknowledgements are scoped to one editor incarnation.
    # Remove only our own obsolete temporary directory, not any user source file.
    if old and old.get('path')!=path:
        try:
            old_path=old['path']
            if old_path.parent.name.startswith('ontology_v101_'):
                old_path.unlink(missing_ok=True)
                old_path.parent.rmdir()
        except OSError:
            pass
    return new_data


def commit_canvas(base, documents, wn, we, wt, preserve_namespace=False):
    """Atomic integration of full local files into the actual edited base."""
    report=integrate_canvas(base,documents,max_triples=wt)
    graph=report.graph
    ttl=graph.serialize(format='turtle',encoding='utf-8')
    return stage_editor(graph,ttl,'LeGreNi_working_canvas.ttl',wn,we,wt,
                        preserve_namespace=preserve_namespace,warnings=report.warnings)


def clear_pending():
    st.session_state.pending_documents=[]
    st.session_state.pending_request_id=''
    st.session_state.canvas_error=''


def queue_documents(documents):
    combined=validate_documents([*st.session_state.pending_documents,*documents])
    st.session_state.pending_documents=combined
    st.session_state.pending_request_id=uuid.uuid4().hex
    st.session_state.canvas_error=''
    return combined


def add_documents_or_stage(documents, wn, we, wt):
    if st.session_state.editor_data is None:
        with st.spinner('Loading full RDF documents and checking canvas limits…'):
            data=commit_canvas(None,documents,wn,we,wt)
        clear_pending()
        flash(f"Canvas opened with {len(data['projection']):,} nodes and {len(data['graph']):,} RDF triples.")
    else:
        queued=queue_documents(documents)
        flash(f'{len(queued)} file(s) staged. Use Integrate staged files in the graph editor to include your live edits.')
    navigate('editor')


def process_canvas_event(value, data, wn, we, wt):
    """Accept only a fresh, explicit commit from the currently active browser editor."""
    if not isinstance(value,dict) or value.get('editor_id')!=data['session_id']:
        return
    event_id=value.get('event_id')
    if not isinstance(event_id,str) or not event_id or len(event_id)>200 or event_id==st.session_state.canvas_ack:
        return
    # A custom component value is replayed on later Streamlit reruns. Handle once.
    st.session_state.canvas_ack=event_id
    operation=value.get('operation')
    try:
        if operation not in ('checkpoint','integrate'):
            raise ValueError('Unknown canvas operation.')
        docs=[]
        if operation=='integrate':
            if not st.session_state.pending_documents or value.get('request_id')!=st.session_state.pending_request_id:
                raise ValueError('The staged import request changed. Please use the current Integrate staged files button.')
            docs=list(st.session_state.pending_documents)
        ttl=value.get('ttl')
        if not isinstance(ttl,str) or not ttl.strip():
            raise ValueError('No edited TTL was received. Export the complete merged TTL and use the manual fallback.')
        payload=ttl.encode('utf-8')
        if len(payload)>MAX_TRANSFER_BYTES:
            raise ValueError('Edited checkpoint exceeds 64 MiB. Use a smaller working canvas.')
        with st.spinner('Validating the edited checkpoint and integrating RDF documents…'):
            edited=read_graph(payload,'edited_checkpoint.ttl')
            new=commit_canvas(edited,docs,wn,we,wt,preserve_namespace=True)
        if operation=='integrate':
            clear_pending()
            flash(f"Integrated {len(docs)} file(s) with the edited canvas · {len(new['projection']):,} nodes · {len(new['graph']):,} RDF triples.")
        else:
            st.session_state.canvas_error=''
            flash(f"Canvas checkpoint saved in this Streamlit session · {len(new['graph']):,} RDF triples. Download the merged TTL for permanent storage.")
    except Exception as exc:
        st.session_state.canvas_error=f'Canvas operation rejected: {exc} Your current browser editor and staged files were kept.'
    st.rerun()


def workspace_view(wn,we,wt):
    st.header('Working selection — combine reusable fragments')
    st.write('This basket accumulates exact source relations across searches. Named entities with the same URI are shared; labels alone never merge concepts. Source files remain read-only.')
    nodes=st.session_state.workspace_nodes
    edges=sorted(st.session_state.workspace_edges,key=lambda e:(e.source,str(e.a),str(e.b),e.kind,e.id))
    if not nodes:
        st.info('No fragments selected. Use Explore sources, select components or nodes, and add them to the working selection.')
        st.button('Back to exploration',on_click=navigate,args=('explore',))
        return
    comps=workspace_projection(nodes,edges)
    cols=st.columns(3)
    for c,l,v in zip(cols,['Unique concepts','Source relations','Disconnected components'],[len(nodes),len(edges),len(comps)]):c.metric(l,v)
    if len(nodes)>wn or len(edges)>we:
        st.warning('The existing basket exceeds the current working limits. Reduce it or increase those limits before extracting.')
    if st.checkbox('Show working selection graph',value=True,key='show_workspace_graph'):
        if len(nodes)<=wn and len(edges)<=we: render_projection(nodes,edges)
        else: st.warning('Graph rendering skipped because the working selection exceeds the current limits.')
    rev=st.session_state.workspace_revision
    with st.expander('Remove concepts, components or exact relations'):
        components_to_remove=st.multiselect('Components to remove',list(range(len(comps))),format_func=lambda i:f'Component {i+1} · {len(comps[i])} nodes',key=f'remove_comps_{rev}')
        nodes_to_remove=st.multiselect('Individual concepts to remove',sorted(nodes,key=lambda u:entity_label(u,nodes).casefold()),format_func=lambda u:entity_label(u,nodes),key=f'remove_nodes_{rev}')
        edges_to_remove=st.multiselect('Relations to remove',list(range(len(edges))),format_func=lambda i:relation_label(edges[i],nodes),key=f'remove_edges_{rev}')
        if st.button('Apply removals',key=f'apply_remove_{rev}',disabled=not(components_to_remove or nodes_to_remove or edges_to_remove)):
            removed=set(nodes_to_remove)
            for i in components_to_remove: removed.update(comps[i])
            explicit={edges[i] for i in edges_to_remove}
            st.session_state.workspace_nodes={u:k for u,k in nodes.items() if u not in removed}
            st.session_state.workspace_edges={e for e in edges if e not in explicit and e.a not in removed and e.b not in removed}
            invalidate_module();flash('Working selection updated.');st.rerun()
        confirm=st.checkbox('Confirm emptying the whole working selection',key=f'confirm_clear_{rev}')
        if st.button('Clear working selection',disabled=not confirm,key=f'clear_workspace_{rev}'):
            st.session_state.workspace_nodes={};st.session_state.workspace_edges=set();invalidate_module();st.rerun()
    st.subheader('Prepare an editable ontology module')
    name=st.text_input('Working ontology name',value='LeGreNi working fragment',key='module_name')
    st.info('Lightweight extraction: selected source axioms, complete anonymous structures of those axioms, entity metadata, property declarations and provenance. Unselected relations and complex unprojected axioms are not included. No remote imports or logical reasoning.')
    if st.button('Build editable TTL module',type='primary',disabled=len(nodes)>wn or len(edges)>we,width='stretch'):
        try:
            with st.spinner('Extracting selected RDF roots and their complete anonymous structures…'):
                graph=extract_module(st.session_state.catalog,nodes,edges,max_triples=wt,name=name.strip() or 'Working selection')
                ttl=graph.serialize(format='turtle',encoding='utf-8')
                # Syntax round-trip is an extra safeguard, not a reasoner consistency check.
                check=Graph().parse(data=ttl,format='turtle')
                if len(check)!=len(graph): raise ValueError('Serialization round-trip changed the triple count.')
            st.session_state.module_data={'graph':graph,'ttl':ttl,'revision':rev,'limit':wt,'name':name}
        except Exception as exc: st.session_state.module_data=None;st.error(f'Module not generated: {exc}')
    module=st.session_state.module_data
    if module and module['revision']==rev:
        if name!=module['name']: st.caption('The module name has changed; rebuild to apply the new name.')
        if len(module['graph'])>wt:
            st.warning('The generated module exceeds the current triple cap. Rebuild under the new cap.');return
        st.success(f"Editable module ready · {len(module['graph']):,} RDF triples. Turtle syntax round-trip passed.")
        cols=st.columns(2)
        cols[0].download_button('Download extracted TTL',module['ttl'],file_name='LeGreNi_extracted_fragment.ttl',mime='text/turtle',width='stretch')
        action_label='Add module to current canvas' if st.session_state.editor_data is not None else 'Open in Interactive Graph Editor'
        if cols[1].button(action_label,type='primary',width='stretch'):
            try:
                add_documents_or_stage([CanvasDocument('LeGreNi_extracted_fragment.ttl',module['ttl'],'module')],wn,we,wt)
                st.rerun()
            except Exception as exc: st.error(f'Could not prepare the module: {exc}')
    st.button('Continue exploring sources',on_click=navigate,args=('explore',))


def editor_view(wn,we,wt):
    st.header('Ontology integration canvas')
    st.caption('Add several local TTL/OWL files or extracted modules to the same editable graph. Identical URIs are shared; identical names alone never merge nodes. No links are inferred.')
    data=st.session_state.editor_data
    if st.session_state.canvas_error:
        st.error(st.session_state.canvas_error)
    with st.expander('Import local ontology files into the canvas',expanded=data is None):
        files=st.file_uploader('Upload one or more complete ontology files',type=['ttl','owl','rdf','xml','nt','gz'],
            accept_multiple_files=True,key=f"canvas_upload_{st.session_state.canvas_upload_revision}",
            help='Full RDF documents are preserved, including unvisualized axioms. Use Explore sources for large ontologies.') or []
        mode=st.radio('Import action',['Add to current canvas','Replace current canvas'],horizontal=True,key='canvas_import_mode',disabled=data is None)
        confirmed=True
        if mode=='Replace current canvas' and data is not None:
            confirmed=st.checkbox('I have exported any edits I want to keep. Replace this canvas and discard any staged imports.',key='canvas_confirm_replace')
        if data is not None and mode=='Add to current canvas':
            st.info('First stage the files here. Then click **Integrate staged files** inside the graph editor. It sends the actual edited TTL back to Python before merging. Existing edits and deletions are retained unless the newly imported file explicitly contains the same axioms.')
        label='Open files in a new canvas' if data is None or mode=='Replace current canvas' else 'Stage files for integration'
        if st.button(label,type='primary',disabled=not files or not confirmed,key='canvas_stage_import'):
            try:
                docs=validate_documents([CanvasDocument(f.name,f.getvalue()) for f in files])
                if data is None or mode=='Replace current canvas':
                    with st.spinner('Opening ontology documents and checking limits…'):
                        new=commit_canvas(None,docs,wn,we,wt)
                    clear_pending()
                    flash(f"Opened {len(docs)} file(s) · {len(new['projection']):,} nodes · {len(new['graph']):,} RDF triples.")
                else:
                    queue_documents(docs)
                    flash('Files staged. Use Integrate staged files inside the editor to apply them without losing your edits.')
                st.session_state.canvas_upload_revision+=1
                st.rerun()
            except Exception as exc: st.error(f'Import not applied: {exc}')
        st.caption('Files stay read-only. Same-document duplicates in a staged batch are skipped by content hash. Re-importing an original file later can restore previously deleted axioms. No remote OWL imports are fetched.')

    pending=st.session_state.pending_documents
    if pending:
        st.warning(f'{len(pending)} file(s) staged for integration: '+', '.join(d.name for d in pending)+'. Click Integrate staged files in the editor below.')
        with st.expander('Staged files'):
            st.dataframe([{'File':d.name,'Kind':d.kind,'Size (KiB)':round(len(d.data)/1024,1),'SHA-256 (prefix)':d.digest[:12]} for d in pending],hide_index=True,width='stretch')
            if st.button('Cancel staged imports',key='cancel_canvas_pending'):
                clear_pending();st.rerun()

    if data is None:
        st.info('Start with local files here or open an extracted module from Working selection. You can add the other kind of knowledge later.')
        return
    g,proj,path=data['graph'],data['projection'],data['path']
    comps=nx.number_connected_components(proj.to_undirected()) if len(proj) else 0
    cols=st.columns(4)
    for col,label,val in zip(cols,['Checkpoint nodes','Checkpoint relations','Components','RDF triples'],[len(proj),proj.number_of_edges(),comps,len(g)]):
        col.metric(label,f'{val:,}')
    st.caption('These counts describe the last server checkpoint, not unsaved browser edits. The editor below includes its live edits until you checkpoint or integrate.')
    for warning in data['warnings']:
        st.warning(warning)
    total,conflicts=data['conflicts']
    if total:
        with st.expander(f'Review shared URI annotations — {total} differences',expanded=False):
            st.write('Different values are retained rather than resolved automatically. These are review suggestions, not a logical inconsistency verdict.')
            st.dataframe(conflicts,hide_index=True,width='stretch')
            if total>len(conflicts): st.caption(f'Showing the first {len(conflicts)} entries.')
    if data['source'].omitted_complex:
        st.warning(f"{data['source'].omitted_complex:,} anonymous or unsupported axioms are not visualized. They are retained unless affected by an explicit edit or deletion. The editor is not a complete OWL reasoner.")
    with st.expander('Checkpoint backup / manual integration fallback'):
        st.write('The preferred method is to click Save changes to working canvas or Integrate staged files inside the graph editor. If the browser-to-Python bridge does not respond, download **complete merged TTL** in the editor, upload that exact edited file below, and apply the staged imports.')
        st.download_button('Download last server checkpoint (not unsaved edits)',data['bytes'],file_name='LeGreNi_canvas_checkpoint.ttl',mime='text/turtle')
        checkpoint=st.file_uploader('Upload the complete edited merged TTL',type=['ttl'],key=f"canvas_checkpoint_{data['session_id']}")
        if st.button('Use uploaded edited TTL and apply staged files' if pending else 'Restore uploaded edited TTL',disabled=checkpoint is None,key='canvas_manual_apply'):
            try:
                if len(checkpoint.getvalue())>MAX_TRANSFER_BYTES: raise ValueError('Checkpoint exceeds the 64 MiB transfer limit.')
                with st.spinner('Validating the uploaded edited checkpoint…'):
                    edited=read_graph(checkpoint.getvalue(),checkpoint.name)
                    new=commit_canvas(edited,pending,wn,we,wt,preserve_namespace=True)
                clear_pending()
                flash(f"Checkpoint restored · {len(pending)} staged file(s) added · {len(new['graph']):,} RDF triples.")
                st.rerun()
            except Exception as exc: st.error(f'Checkpoint not applied: {exc}')
        st.caption('Changing renderer can remount the graph. Download complete merged TTL first if you have unsaved edits.')
        classic=st.checkbox('Use classic editor rendering (manual checkpoint workflow)',value=False,key='canvas_classic_renderer')
    if len(g)>wt or len(proj)>wn or proj.number_of_edges()>we:
        st.warning('Editor rendering is disabled because the last checkpoint exceeds current working limits. Increase the sidebar limits. No RDF has been removed. The checkpoint backup remains available above.')
        return
    st.info('Layers are source tags on named nodes. Toggle layers inside the editor to hide or show nodes without deleting RDF. Shared URI nodes remain visible when any of their layers is enabled; edges are visible if both endpoints are visible. Explicit node styles override layer colors. Download complete merged TTL for permanent storage.')
    editor.LABEL_OVERRIDES.clear()
    for subject in set(g.subjects(RDFS.label,None)):
        editor.LABEL_OVERRIDES[str(subject)]=label_of(g,subject)
    config={'editorId':data['session_id'],'bridgeEnabled':not classic,
            'requestId':st.session_state.pending_request_id,'pendingCount':len(pending),
            'pendingNames':[d.name for d in pending], 'ack':st.session_state.canvas_ack,
            'error':st.session_state.canvas_error,'maxNodes':wn,'maxEdges':we,
            'layerColors':{name:layer_color(name) for name in sorted({layer for _,n in proj.nodes(data=True) for layer in n.get('layers',[])}|{NEW_LAYER})},
            'userNamespace':data['user_namespace']}
    value=editor.render_direct_graph_editor(g,Graph(),g,path,path.with_name(path.stem+'_modifications.ttl'),editor_projection=proj,canvas_config=config)
    if not classic:
        process_canvas_event(value,data,wn,we,wt)


def main():
    init_state();show_header()
    st.sidebar.title('V10.2 controls')
    wn,we,wt=global_limits()
    st.sidebar.metric('Working selection nodes',len(st.session_state.workspace_nodes))
    st.sidebar.metric('Working selection relations',len(st.session_state.workspace_edges))
    if st.session_state.editor_data is not None:
        st.sidebar.metric('Saved canvas nodes',len(st.session_state.editor_data['projection']))
        st.sidebar.caption(f"Staged files: {len(st.session_state.pending_documents)}")
    # Keep controls mounted across pages so Streamlit does not discard widget values.
    source_settings=source_controls()
    limit_settings=exploration_limits()
    page=st.session_state.v10_page
    if page=='workspace': workspace_view(wn,we,wt)
    elif page=='editor': editor_view(wn,we,wt)
    else: explorer_view(wn,we,source_settings,limit_settings)
    st.sidebar.divider()
    st.sidebar.caption('Prototype: asserted source projection, lightweight extraction, editable copy. No logical completeness or consistency guarantee.')

if __name__=='__main__': main()

# Ontology Explorer V10.0 — Multi-Ontology Explorer, Extractor & Editor

**LeGreNi research prototype, independent of V9.4.** English interface. Runs locally without an API, model server or tunnel. The three supplied ontology snapshots and V9.4 glossary indexes are already included. Keep the whole project folder together.

## Run on Windows

Open Anaconda Prompt or a CMD with Conda available, then:

```cmd
conda activate ontology_qlora
cd /D "C:\path\to\ontology_explorer_v10"
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Replace the path with the actual extracted folder. The browser normally opens automatically at `http://localhost:8501`. If that port is in use, add `--server.port 8502` and open `http://localhost:8502`. Ctrl+C stops the process. You can also use `run_local.cmd` from an already activated environment. Python 3.11 or newer is recommended. If preferred, use a separate Conda environment (`conda create -n ontology_v10 python=3.11`, then `conda activate ontology_v10`).

## First test: three-source, multi-concept exploration

1. In **1 · Explore sources**, select FoodOn, AgrO and ENVO. The default is FoodOn + AgrO. Enter `apple, irrigation, soil` and click **Find matching concepts**. Initial parsing of the large snapshots may take some time; subsequent searches reuse cached read-only graphs. No Internet lookup or remote OWL imports are performed.
2. The match table shows the total matches per keyword/source and how many are available under the match cap. Choose actual concepts in **Seed matches**. The default selects a bounded, round-robin sample across keyword/source groups. The same URI is unified, not merely the same label. If one keyword has no selected seed, combination modes apply only to represented keywords.
3. Set **Union**, depth 2, maximum preview nodes 100, maximum preview relations 200, per-node relations 20 and hub threshold 300. Click **Build semantic graph**. Larger nodes identify seeds; green = FoodOn, gold = AgrO, blue = ENVO, purple = URI present in multiple loaded sources. Hover for labels, URI, definitions and source. Disconnected components are supported. Use zoom, pan, drag, Fit, Relax, Freeze, Fullscreen and Export 4K PNG. Hierarchy arrows point from parent to child and are labelled "has subtype". Other arrows follow their projected relation direction.
4. Under **Add selected fragments**, choose any components, or uncheck "Include every node" to select individual concepts. Optionally select exact relations. Click **Add fragment to working selection**. Search additional keywords or use **Explore further from a graph concept**. The working selection persists across searches. No automatic fusion of homonyms or inferred cross-ontology connections.
5. Open **2 · Working selection**. Review, remove components/nodes/relations, or add more fragments. Click **Build editable TTL module**. Download the extracted standalone module, or **Open in Interactive Graph Editor**.
6. In **3 · Interactive editor**, use the reused V9.4 mouse-driven editor: Select, Add node, Connect, Delete, create custom node type with parent/definition, edit label/comment/literal fields and node style, consult FoodOn/AgrO/ENVO glossaries, Relax/Freeze. Use the explicit hierarchy/classification selector for parent-child or rdf:type links. Creating an object-property connection between classes asserts an existential OWL restriction; mixed class/instance relations have different semantics and require confirmation. Prototype object properties do not infer global domains or ranges.
7. Download **complete merged TTL** in the editor. It applies deletions and additions to the extracted copy, leaving all source files untouched. Browser session state alone is not a permanent save. To verify the round-trip, upload the merged TTL in **Open an existing working ontology**. Imported relation label/style edits are visual-only; original semantic property names and identifiers are not automatically renamed. Explicit node shape, color and size are stored as annotation properties and restored on reload.

## User-adjustable limits

| Control | Default | Range |
|---|---:|---:|
| Matches per keyword per source | 8 | 1–40 |
| Maximum selected seed match records | 30 | 1–150 |
| Semantic depth | 2 | 0–5 |
| Preview nodes | 100 | 10–600 |
| Preview relations | 200 | 10–2500 |
| Relations examined per expanded node | 20 | 1–150 |
| Skip expansion above node degree | 300 | 0–20,000 (0 disables hub rule) |
| Working-selection nodes | 300 | 10–1000 |
| Working-selection relations | 800 | 10–4000 |
| Extracted RDF triples | 30,000 | 100–200,000 |
| Path pairs / length | 30 / 6 | 1–100 / 1–12 |

Additional controls: substring / whole-word / exact matching; synonyms; native namespace only; include deprecated; incoming / outgoing / both directions; relationship type filters; Union / Intersection / Paths. Limits are applied before drawing. There are also hard safety limits of 12 keywords per search and 160 MiB uncompressed per source. Repeated searches are not limited to 12 keywords in the accumulated selection. When a preview is capped, a warning shows the relevant counts. If the working selection or extraction exceeds its cap, the action is refused rather than silently exporting a partial axiom. Paths are shortest paths only within the bounded projection, not across the entire original ontology. Intersection is common nodes in individually bounded keyword neighbourhoods.

## Source files and glossary indexes

`ontologies/` contains the exact user-provided snapshots, gzip-compressed without changing the RDF content:

- `foodon.owl.gz` — `foodon.owl` from the supplied FoodOn ZIP.
- `agro.owl.gz` — the supplied `agro.owl`.
- `envo.owl.gz` — the supplied `envo.owl`.
- `*_index.json.gz`, `*_metadata.json` and license notices — the prior V9.4 external glossary files used by the interactive editor.

Source versions and ontology identifiers are read from the OWL RDF graph, not inferred from filenames. Source attribution and licenses are included. The uploaded originals retain their own license/attribution annotations. Search includes locally present imported classes by default; enable **Own namespace only** to restrict built-in sources to FOODON_, AGRO_ or ENVO_ identifiers. Additional local RDF/XML OWL, Turtle, N-Triples and gzip files can be uploaded using the source selector. Their remote `owl:imports` are not fetched. Relative IRIs without an explicit base resolve against a deterministic local placeholder base; use absolute identifiers or a declared base for interoperability. OWL Functional Syntax, Manchester Syntax, OWL/XML and JSON-LD are not supported by this prototype.

## What the semantic extraction actually does

The full source RDF graphs remain read-only and are **not drawn automatically**. V10 builds a named-class/individual projection of asserted hierarchy, simple named-filler OWL restrictions (`some`, `only`, `hasValue`, qualified cardinalities), named equivalences/disjointness, class membership, and named object-property assertions. Optional domain/range links represent property schema, not actual interaction between instances. The editor warns that deleting such a link removes domain/range axioms and can affect other uses of the property.

The lightweight module copies the selected exact RDF root triples, the complete outgoing blank-node structures belonging to those axioms and matching axiom annotations, selected entity declarations, annotations/literal values, and relevant property declarations/metadata. Source URIs and provenance (`urn:ontology-explorer:source:`) are retained. For class-position/individual-role entities, editor-friendly OWL declarations are added when needed. Identical RDF triples from different sources coalesce naturally in the merged RDF graph; source relation record counts in the preview can therefore be larger than editor edge counts. The new ontology has its own identifier; it does not import the full source ontologies. No new semantic relationship is invented by matching terms or merging equal URIs.

This is **not** a locality-based or logically complete module extraction algorithm. Complex intersections/unions, nested anonymous expressions, datatype-only restrictions, property chains, inverse-property axioms, anonymous-individual assertions, etc. are not comprehensively represented or extracted. The source inventory reports unsupported anonymous class axioms; this is not an exhaustive count of all omitted OWL constructs. Existing working TTLs retain unvisualized axioms unless affected by an edit/deletion. Use a reasoner and expert review for consistency and logical completeness before treating a prototype as a canonical ontology. Selection happens in the Streamlit component/node/edge controls below the graph, not by drawing a lasso on the PyVis canvas. The editor is a separate view of the same application rather than a new browser window. You can download the extracted TTL and reopen it in a second session if desired.

## Example and verification

- `demo_food_system.ttl`: small independent LeGreNi demo source.
- `example_extracted_module.ttl`: actual multi-source extraction from the supplied snapshots, using 3 matches per keyword/source for `apple, irrigation, soil`, Union depth 2, cap 100 nodes / 200 relations. Produced 100 selected nodes, 115 source relation records, 7 components and 1,920 RDF triples. Reopened editor projection consolidates identical triples (102 edges). Use this file in the editor to test immediately, without parsing all source OWLs.
- `test_engine.py`: six offline tests for multi-source search, graph bounds, intersections/paths, exact RDF extraction, restriction deletion with shared blank nodes, and relative IRIs. `python test_engine.py --real` additionally parses the bundled originals, runs the above multi-source extraction, verifies RDF graph isomorphism after TTL round-trip and tests exact restriction deletion. The real test regenerates `example_extracted_module.ttl` and expects the supplied snapshots.

Development checks: Python compiled, embedded JavaScript syntax checked, all six engine tests passed, the actual three-source test passed, and the reused editor's payload and line-oriented base export were tested against the actual sample (100 nodes, 102 edges, 1,920 triples, all edges mapped to deletion IDs, RDF-isomorphic export). The environment did not have Streamlit/PyVis installed and could not obtain them; full interactive Streamlit/PyVis browser integration was not executed. This is a local testing prototype, not a fully certified deployment. Keep V9.4 available and export your work regularly.

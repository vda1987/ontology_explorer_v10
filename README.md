# V10.2 — integration bridge hotfix

- The editor waits for the bridge configuration before enabling checkpoint and integration.
- Stale staging requests return an explicit error and refresh configuration rather than leaving the editor locked.
- The Streamlit component key is scoped to the current editor checkpoint; staging does not change it.
- The bridge reports when a request is forwarded; the existing backup and timeout recovery remain available.
- Browser end-to-end testing is still required (Streamlit and PyVis are unavailable in the test environment).

# Ontology Explorer V10.1 — Multi-Ontology Integration Workspace

**LeGreNi research prototype, developed from V10.0 as a separate project.** English interface. Runs locally without an API, model server or tunnel. The three supplied ontology snapshots and V9.4 glossary indexes are already included. Keep the whole project folder together.

## Run on Windows

Open Anaconda Prompt or a CMD with Conda available, then:

```cmd
conda activate ontology_v10
set PYTHONPATH=
set PYTHONHOME=
set PYTHONUSERBASE=
set PYTHONNOUSERSITE=1
cd /D "C:\path\to\ontology_explorer_v10_1"
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Replace the path with the actual extracted folder. The browser normally opens automatically at `http://localhost:8501`. If that port is in use, add `--server.port 8502` and open `http://localhost:8502`. Ctrl+C stops the process. You can also use `run_local.cmd` from an already activated environment. Python 3.11 and the separate `ontology_v10` environment are recommended. If it does not exist, run `conda create -n ontology_v10 python=3.11 -y` first. The requirement for Streamlit >= 1.51 enables the modern width API. Use `python -m streamlit` rather than a global `streamlit` executable.

## V10.1 quick test: local files on the same canvas

1. Open **3 · Integration canvas & editor**. Under **Import local ontology files into the canvas**, select `demo_integration_production.ttl` and `demo_integration_distribution.ttl` (both are fictional demo fragments). Click **Open files in a new canvas**. With default limits, these produce eight named nodes in two initially disconnected components.
2. In the interactive graph, use **Connect**, click the *Demo orchard* instance and then *Demo distribution centre*. Leave the structural-link selector set to **Use object property below**, enter `supplies to` as a new prototype relation and click **Create connection**. This creates an explicit RDF object-property assertion between the two fictional individuals.
3. Use the **Ontology layers** checkboxes to hide/show each source. This only changes the view; it does not delete RDF. Shared URI nodes remain visible when at least one of their layers is enabled. Edges remain visible when both endpoints are visible; this is node-layer filtering, not exact per-axiom source filtering. Saved node styles override layer colors. The spring layout may redistribute nodes when a new checkpoint is opened.
4. Click **Save changes to working canvas** inside the graph editor. This transfers the complete edited Turtle into the current Streamlit session. The source files are never overwritten. Download the complete merged TTL for permanent storage.
5. To add a third file without replacing the canvas, open the import panel again, choose `example_extracted_module.ttl`, keep **Add to current canvas**, and click **Stage files for integration**. Inside the graph editor, click **Integrate staged files** and confirm. The editor sends its actual current merged TTL, including applied edits and deletions, before the server combines the staged files. There is no need to manually download and re-upload between these steps if the bridge works. Applying staged files is atomic: a parsing error or exceeded limit rejects the whole operation.
6. Alternatively, search FoodOn/AgrO/ENVO as described below, build an editable module in **Working selection**, and click **Add module to current canvas**. Then apply the staged import inside the editor. The basket remains available for more searches; remove previously imported fragments from it before building an additional module if you do not want to reimport those axioms.
7. Use **Download complete merged TTL** in the graph editor. Reload it through the import panel to continue editing, keeping the previous source layers and saved node styles. The modifications-only export is relative to the most recent checkpoint, not a complete historical change log.

### Important integration semantics

- Local uploads are full RDF document imports, rather than lightweight extraction from the preview. All incoming triples, including unsupported/hidden axioms and original ontology headers, are retained unless edited or deleted. Existing `owl:imports` declarations remain but no remote files are fetched. A downstream OWL tool may need a single ontology header and may resolve imports; the result is a merged RDF graph, not a reasoner-verified OWL module.
- Same absolute URI = same RDF entity. Identical labels with different URIs stay separate. Blank nodes are standardized apart for independent documents. Exact duplicate files in one staged batch are skipped by content hash. Reimporting an original later can explicitly restore removed triples. No semantic links are inferred.
- Source layers use the `urn:ontology-explorer:source:layer` annotation property. Existing V10 extraction provenance is reused. New classes/instances receive the `New contributions` layer. Named entities with no projection may not appear in the graph even though their RDF is preserved. Shared URI annotation differences are reported for review; they are not automatically reconciled or proven inconsistencies.
- Adjust the existing working node/relation/triple limits before import; oversized files or merges are rejected, not partially imported. The default limits are 300 nodes, 800 projected relations, 30,000 RDF triples. A staged batch accepts at most 20 distinct files and 64 MiB total file bytes. The browser-to-Python edited checkpoint transfer has a 64 MiB safety cap. The existing per-source uncompressed safety limit still applies.
- The checkpoint and integration actions keep browser edits by sending the edited TTL rather than merging against the stale original file. Node/edge form edits must be applied before checkpointing. Edge relabeling and edge styling remain visual-only; applied semantic node edits and explicitly saved node styles persist. The visibility checkbox states are UI settings, not semantic deletions. The project is session-based, not a persistent multiuser database.

### Manual fallback and backup

If the new browser-to-Python bridge does not respond, download **complete merged TTL** (or the exact snapshot offered by the transfer overlay). In the page's **Checkpoint backup / manual integration fallback** expander, upload that edited TTL and click **Use uploaded edited TTL and apply staged files**. This bypasses the bridge while preserving your edits. If the bridge renderer does not load, enable **Use classic editor rendering (manual checkpoint workflow)**. Export before changing renderer or navigating away, especially if browser storage is blocked. The separate *Download last server checkpoint* button is a backup of the last synchronized base, not any unsaved browser edits.

### Streamlit Cloud / GitHub

Keep the entire extracted project together. Upload `app.py`, `ontology_engine.py`, `legacy_editor.py`, `canvas_workspace.py`, `requirements.txt`, all of `canvas_component/` (both `index.html` and `bridge.js`), all of `ontologies/`, and the demonstration TTLs to the repository. The entry point is `app.py` at the same level as `requirements.txt`. Keep V10.0 in a separate repository or branch until V10.1 has been exercised in your environment. No external API or frontend build step is required. Python 3.11 is recommended.

## First test: three-source, multi-concept exploration

1. In **1 · Explore sources**, select FoodOn, AgrO and ENVO. The default is FoodOn + AgrO. Enter `apple, irrigation, soil` and click **Find matching concepts**. Initial parsing of the large snapshots may take some time; subsequent searches reuse cached read-only graphs. No Internet lookup or remote OWL imports are performed.
2. The match table shows the total matches per keyword/source and how many are available under the match cap. Choose actual concepts in **Seed matches**. The default selects a bounded, round-robin sample across keyword/source groups. The same URI is unified, not merely the same label. If one keyword has no selected seed, combination modes apply only to represented keywords.
3. Set **Union**, depth 2, maximum preview nodes 100, maximum preview relations 200, per-node relations 20 and hub threshold 300. Click **Build semantic graph**. Larger nodes identify seeds; green = FoodOn, gold = AgrO, blue = ENVO, purple = URI present in multiple loaded sources. Hover for labels, URI, definitions and source. Disconnected components are supported. Use zoom, pan, drag, Fit, Relax, Freeze, Fullscreen and Export 4K PNG. Hierarchy arrows point from parent to child and are labelled "has subtype". Other arrows follow their projected relation direction.
4. Under **Add selected fragments**, choose any components, or uncheck "Include every node" to select individual concepts. Optionally select exact relations. Click **Add fragment to working selection**. Search additional keywords or use **Explore further from a graph concept**. The working selection persists across searches. No automatic fusion of homonyms or inferred cross-ontology connections.
5. Open **2 · Working selection**. Review, remove components/nodes/relations, or add more fragments. Click **Build editable TTL module**. Download the extracted standalone module, or **Open in Interactive Graph Editor**.
6. In **3 · Integration canvas & editor**, use the reused V9.4 mouse-driven editor: Select, Add node, Connect, Delete, create custom node type with parent/definition, edit label/comment/literal fields and node style, consult FoodOn/AgrO/ENVO glossaries, Relax/Freeze. Use the explicit hierarchy/classification selector for parent-child or rdf:type links. Creating an object-property connection between classes asserts an existential OWL restriction; mixed class/instance relations have different semantics and require confirmation. Prototype object properties do not infer global domains or ranges.
7. Download **complete merged TTL** in the editor. It applies deletions and additions to the extracted copy, leaving all source files untouched. Browser session state alone is not a permanent save. To verify the round-trip, upload the merged TTL in **Import local ontology files into the canvas**. Imported relation label/style edits are visual-only; original semantic property names and identifiers are not automatically renamed. Explicit node shape, color and size are stored as annotation properties and restored on reload.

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
| Working RDF triples | 30,000 | 100–200,000 |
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

## V10.1 verification

- `python test_engine.py`: six original engine tests passed again.
- `python test_canvas.py`: seven new tests of full-document union, URI identity, separate blank-node scopes, atomic failure, layer metadata, preservation of edited state, and integration of the real extracted example plus two local demo files.
- `python tests/test_canvas_event_mock.py` (optional; Node.js required): generated the actual editor payload with all three glossaries and ran its JavaScript with mock DOM/vis datasets and a mock Streamlit host. Verified a new class, comment and style changes, deleted assertion, source-layer visibility, integration of a new file, a cross-file assertion, checkpoint reload, duplicate event rejection, and invalid-import rollback. The bridge message protocol was tested with mock frame objects. This is not a real browser/Streamlit integration test.
- Python and JavaScript syntax checks passed. Streamlit and PyVis were unavailable in this development environment and installation was unsuccessful; an attempted browser smoke test could not complete. Please run the real local UI before deployment. Both the normal bridge path and manual fallback should be exercised. No logical completeness or consistency guarantee is claimed.


"""Offline V10.1 integration tests. Run: python test_canvas.py"""
from pathlib import Path
import unittest
import networkx as nx
from rdflib import Graph, BNode, URIRef, Literal, Namespace, RDF, RDFS, OWL
from rdflib.compare import isomorphic
from canvas_workspace import *
from ontology_engine import OntologySource

ROOT=Path(__file__).parent
EX=Namespace('https://example.test/')
PROD=Namespace('https://example.org/legre-demo/production#')
DIST=Namespace('https://example.org/legre-demo/distribution#')
HEADER='''@prefix : <https://example.test/> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
'''


def doc(name, text):
    return CanvasDocument(name,(HEADER+text).encode())


def strip_layers(g):
    out=copy_graph(g)
    out.remove((None,LAYER,None));out.remove((LAYER,RDF.type,OWL.AnnotationProperty))
    return out


class CanvasTests(unittest.TestCase):
    def test_disconnected_full_files(self):
        a=doc('production.ttl',':Farm a owl:Class . :Orchard a owl:Class ; rdfs:subClassOf :Farm . :Farm rdfs:comment "Full file metadata" .')
        b=doc('distribution.ttl',':Centre a owl:Class . :Depot a owl:Class ; rdfs:subClassOf :Centre .')
        result=integrate_canvas(None,[a,b])
        source=OntologySource('Canvas','canvas',result.graph)
        visual=nx.Graph();visual.add_nodes_from(source.entities);visual.add_edges_from((e.a,e.b) for e in source.edges)
        self.assertEqual(nx.number_connected_components(visual),2)
        expected=Graph().parse(data=a.data,format='turtle')+Graph().parse(data=b.data,format='turtle')
        self.assertTrue(isomorphic(strip_layers(result.graph),expected))
        self.assertEqual(node_layers(result.graph,EX.Farm),[a.layer])
        self.assertEqual(node_layers(result.graph,EX.Centre),[b.layer])

    def test_identity_conflicts_not_label_matching(self):
        a=doc('a.ttl',':X a owl:Class ; rdfs:label "Apple"@en . :SameName1 a owl:Class ; rdfs:label "Farm" .')
        b=doc('b.ttl',':X a owl:Class ; rdfs:label "Pear"@en . :SameName2 a owl:Class ; rdfs:label "Farm" .')
        g=integrate_canvas(None,[a,b]).graph
        self.assertEqual(named_entities(g),{EX.X,EX.SameName1,EX.SameName2})
        self.assertEqual(set(node_layers(g,EX.X)),{a.layer,b.layer})
        self.assertEqual(set(g.objects(EX.X,RDFS.label)),{Literal('Apple',lang='en'),Literal('Pear',lang='en')})
        total,rows=review_annotations(g)
        self.assertEqual(total,1);self.assertEqual(rows[0]['URI'],str(EX.X))

    def test_blank_nodes_are_scoped_per_document(self):
        a=doc('a.ttl',':A a owl:Class ; rdfs:subClassOf _:x . _:x a owl:Restriction ; owl:onProperty :p ; owl:someValuesFrom :C . :C a owl:Class . :p a owl:ObjectProperty .')
        b=doc('b.ttl',':B a owl:Class ; rdfs:subClassOf _:x . _:x a owl:Restriction ; owl:onProperty :q ; owl:someValuesFrom :D . :D a owl:Class . :q a owl:ObjectProperty .')
        g=integrate_canvas(None,[a,b]).graph
        x=g.value(EX.A,RDFS.subClassOf);y=g.value(EX.B,RDFS.subClassOf)
        self.assertIsInstance(x,BNode);self.assertIsInstance(y,BNode);self.assertNotEqual(x,y)
        self.assertEqual(g.value(x,OWL.onProperty),EX.p);self.assertEqual(g.value(y,OWL.onProperty),EX.q)
        self.assertTrue(isomorphic(g,Graph().parse(data=g.serialize(format='turtle'),format='turtle')))

    def test_edited_checkpoint_preserves_deletions_additions_styles(self):
        a=doc('a.ttl',':A a owl:Class . :B a owl:Class ; rdfs:subClassOf :A .')
        initial=integrate_canvas(None,[a]).graph
        edited=copy_graph(initial)
        edited.remove((EX.B,RDFS.subClassOf,EX.A))
        edited.add((EX.New,RDF.type,OWL.Class));edited.add((EX.New,LAYER,Literal(NEW_LAYER)))
        edited.add((EX.New,RDFS.comment,Literal('Researcher comment',lang='en')))
        edited.add((EX.New,VIS.color,Literal('#77B255')));edited.add((EX.New,VIS.shape,Literal('dot')))
        b=doc('b.ttl',':C a owl:Class .')
        out=integrate_canvas(edited,[b]).graph
        self.assertNotIn((EX.B,RDFS.subClassOf,EX.A),out)
        self.assertIn((EX.B,RDFS.subClassOf,EX.A),initial)
        self.assertTrue(set(edited).issubset(set(out)))
        self.assertEqual(node_layers(out,EX.New),[NEW_LAYER]);self.assertEqual(node_layers(out,EX.C),[b.layer])
        self.assertEqual(out.value(EX.New,VIS.color),Literal('#77B255'))
        self.assertTrue(isomorphic(out,Graph().parse(data=out.serialize(format='turtle'),format='turtle')))

    def test_invalid_or_over_limit_is_atomic(self):
        a=doc('a.ttl',':A a owl:Class .')
        base=integrate_canvas(None,[a]).graph
        original=set(base)
        with self.assertRaises(ValueError):
            integrate_canvas(base,[doc('good.ttl',':B a owl:Class .'),CanvasDocument('bad.ttl',b'not valid @ Turtle')])
        self.assertEqual(set(base),original)
        with self.assertRaises(ValueError):
            integrate_canvas(base,[doc('b.ttl',':B a owl:Class .')],max_triples=len(base))
        self.assertEqual(set(base),original)
        self.assertEqual(len(validate_documents([a,a])),1)

    def test_existing_layers_and_source_annotations(self):
        d=doc('existing.ttl',f':A a owl:Class ; <{SOURCE.file}> "FoodOn" ; <{SOURCE.file}> "AgrO" . :B a owl:Class ; <{LAYER}> "Prior layer" .')
        g=integrate_canvas(None,[d]).graph
        self.assertEqual(node_layers(g,EX.A),['AgrO','FoodOn'])
        self.assertEqual(node_layers(g,EX.B),['Prior layer'])
        self.assertEqual(set(g.objects(EX.A,SOURCE.file)),{Literal('FoodOn'),Literal('AgrO')})

    def test_actual_module_and_two_demo_files(self):
        m=CanvasDocument('example_extracted_module.ttl',(ROOT/'example_extracted_module.ttl').read_bytes(),'module')
        d1=CanvasDocument('demo_integration_production.ttl',(ROOT/'demo_integration_production.ttl').read_bytes())
        d2=CanvasDocument('demo_integration_distribution.ttl',(ROOT/'demo_integration_distribution.ttl').read_bytes())
        result=integrate_canvas(None,[m,d1,d2])
        g=result.graph
        source=OntologySource('Canvas','canvas',g)
        self.assertIn(PROD.OrchardDemo,source.individuals);self.assertIn(DIST.CentreDemo,source.individuals)
        self.assertEqual(len(source.entities),108)
        self.assertTrue(isomorphic(g,Graph().parse(data=g.serialize(format='turtle'),format='turtle')))
        # Explicit cross-fragment assertion, not a connection inferred from names.
        link=URIRef('urn:ontology-explorer:test:supplies')
        g.add((link,RDF.type,OWL.ObjectProperty));g.add((PROD.OrchardDemo,link,DIST.CentreDemo))
        reloaded=Graph().parse(data=g.serialize(format='turtle'),format='turtle')
        self.assertIn((PROD.OrchardDemo,link,DIST.CentreDemo),reloaded)
        self.assertTrue(any(e.a==PROD.OrchardDemo and e.b==DIST.CentreDemo and e.predicate==link for e in OntologySource('Canvas','check',reloaded).edges))
        print(f'Actual sample + 2 local files: {len(source.entities)} visual nodes, {len(source.edges)} projected relations, {len(result.graph)} triples after test link.')

if __name__=='__main__': unittest.main(verbosity=2)

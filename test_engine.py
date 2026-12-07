"""Offline regression tests. Run python test_engine.py or python test_engine.py --real."""
from pathlib import Path
import sys
import unittest
from rdflib import Graph, URIRef, BNode, Literal, RDF, RDFS, OWL, Namespace
from rdflib.compare import isomorphic
from ontology_engine import *

ROOT = Path(__file__).parent
EX = Namespace('https://example.test/')


def tiny_sources():
    g1 = Graph().parse(data='''
    @prefix : <https://example.test/> .
    @prefix owl: <http://www.w3.org/2002/07/owl#> .
    @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
    @prefix obo: <http://www.geneontology.org/formats/oboInOwl#> .
    :Food a owl:Class; rdfs:label "Food"@en .
    :Apple a owl:Class; rdfs:label "apple"@en, "Apfel"@de; obo:hasExactSynonym "raw apple"@en; rdfs:subClassOf :Food, [a owl:Restriction; owl:onProperty :contains; owl:someValuesFrom :Seed] .
    :Seed a owl:Class; rdfs:label "seed" .
    :contains a owl:ObjectProperty; rdfs:label "contains" .
    :apple1 a owl:NamedIndividual, :Apple; rdfs:label "apple sample"; :contains :seed1 .
    :seed1 a owl:NamedIndividual, :Seed; rdfs:label "seed sample" .
    :Unused a owl:Class; rdfs:label "unused" .
    ''',format='turtle')
    g2 = Graph().parse(data='''
    @prefix : <https://example.test/> .
    @prefix b: <https://example2.test/> .
    @prefix owl: <http://www.w3.org/2002/07/owl#> .
    @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
    :Food a owl:Class; rdfs:label "Food" .
    b:Crop a owl:Class; rdfs:label "crop"; rdfs:subClassOf :Food .
    b:Apple a owl:Class; rdfs:label "apple"; rdfs:subClassOf b:Crop .
    b:Soil a owl:Class; rdfs:label "soil" .
    b:Water a owl:Class; rdfs:label "water" .
    b:Irrigation a owl:Class; rdfs:label "irrigation"; rdfs:subClassOf [a owl:Restriction; owl:onProperty b:uses; owl:someValuesFrom b:Water] .
    b:uses a owl:ObjectProperty .
    ''',format='turtle')
    return [OntologySource('A','A',g1),OntologySource('B','B',g2)]


class EngineTests(unittest.TestCase):
    def setUp(self): self.srcs=tiny_sources(); self.by={s.key:s for s in self.srcs}
    def test_search_multi(self):
        a,b=self.srcs
        matches,n=a.find('raw apple'); self.assertEqual(matches[0].uri, EX.Apple)
        seeds=[a.find('apple',mode='Exact label / synonym / ID')[0][0],b.find('apple',mode='Exact label / synonym / ID')[0][0],b.find('irrigation')[0][0]]
        p=explore(self.srcs,seeds,Limits(depth=2,nodes=20,edges=30,fanout=20,hub_degree=0),'Union')
        self.assertIn(EX.Apple,p.nodes);self.assertIn(URIRef('https://example2.test/Apple'),p.nodes)
        self.assertGreaterEqual(len(p.components()),2)
        self.assertEqual(p.node_sources[EX.Food],{'A','B'})
        self.assertTrue(all(e.a in p.nodes and e.b in p.nodes for e in p.edges))
        self.assertTrue(all(all(t in self.by[e.source].g for t in e.roots) for e in p.edges))
    def test_limits(self):
        a=self.srcs[0]; seeds=a.find('apple',limit=1)[0]
        p=explore(self.srcs,seeds,Limits(depth=5,nodes=2,edges=1,fanout=1,hub_degree=0))
        self.assertLessEqual(len(p.nodes),2);self.assertLessEqual(len(p.edges),1)
        self.assertIn('relations beyond per-node limit',p.stats)
        with self.assertRaises(ValueError): explore(self.srcs,seeds,Limits(nodes=0))
    def test_intersection_paths(self):
        a,b=self.srcs
        seeds=[a.find('apple',mode='Exact label / synonym / ID')[0][0], b.find('crop')[0][0]]
        p=explore(self.srcs,seeds,Limits(depth=2,nodes=20,edges=30,hub_degree=0),'Intersection')
        self.assertIn(EX.Food,p.nodes)
        q=explore(self.srcs,seeds,Limits(depth=2,nodes=20,edges=30,hub_degree=0),'Paths')
        self.assertIn(EX.Food,q.nodes);self.assertGreater(q.stats.get('paths found',0),0)
    def test_exact_extraction(self):
        a=self.srcs[0]
        edge=next(e for e in a.edges if e.kind=='restriction')
        g=extract_module(self.by,{edge.a:{'A'},edge.b:{'A'}},[edge])
        self.assertNotIn((EX.Apple,RDFS.subClassOf,EX.Food),g)
        self.assertNotIn((EX.Unused,RDF.type,OWL.Class),g)
        self.assertIn((EX.Apple,RDFS.label,Literal('Apfel',lang='de')),g)
        root=next(o for o in g.objects(EX.Apple,RDFS.subClassOf) if isinstance(o,BNode))
        self.assertIn((root,OWL.onProperty,EX.contains),g);self.assertIn((root,OWL.someValuesFrom,EX.Seed),g)
        self.assertIn((EX.contains,RDF.type,OWL.ObjectProperty),g)
        self.assertIn((EX.Apple,SOURCE.file,Literal('A')),g)
        self.assertFalse(list(g.triples((None,OWL.imports,None))))
        self.assertTrue(isomorphic(g,Graph().parse(data=g.serialize(format='turtle'),format='turtle')))
        with self.assertRaises(ValueError): extract_module(self.by,{edge.a:{'A'},edge.b:{'A'}},[edge],max_triples=3)
        e2=next(e for e in OntologySource('X','X',g).edges if e.kind=='restriction')
        removed=deletion_triples(g,e2.roots)
        self.assertIn((root,OWL.onProperty,EX.contains),removed)
        for t in removed:g.remove(t)
        self.assertFalse(list(g.objects(EX.Apple,RDFS.subClassOf)))
        self.assertIn((EX.Apple,RDF.type,OWL.Class),g)
        self.assertIn((EX.Seed,RDF.type,OWL.Class),g)
    def test_shared_blank(self):
        g=self.srcs[0].g; root=next(o for o in g.objects(EX.Apple,RDFS.subClassOf) if isinstance(o,BNode))
        g.add((EX.Food,RDFS.subClassOf,root))
        removed=deletion_triples(g,[(EX.Apple,RDFS.subClassOf,root)])
        self.assertEqual(removed,{(EX.Apple,RDFS.subClassOf,root)})
    def test_relative_iri(self):
        g=read_graph(b'@prefix owl: <http://www.w3.org/2002/07/owl#> . <Apple> a owl:Class .','a.ttl')
        self.assertTrue(any(str(s).startswith('https://ontology-explorer.invalid/local/') for s in g.subjects(RDF.type,OWL.Class)))


def real_test():
    sources=[]
    for name in ('FoodOn','AgrO','ENVO'):
        f=ROOT/'ontologies'/(name.casefold()+'.owl.gz')
        src=source_from_bytes(name,f.read_bytes(),f.name,'http://purl.obolibrary.org/obo/'+name.upper()+'_')
        sources.append(src)
        print(f'{name}: {len(src.g):,} triples; {len(src.entities):,} named concepts; {len(src.edges):,} projected relations; {src.omitted_complex:,} unsupported anonymous class axioms',flush=True)
    food,agro,envo=sources
    match=food.find('FOODON:03301710',limit=1)[0][0]
    assert str(match.uri).endswith('FOODON_03301710')
    assert food.label(match.uri)=='apple (raw)'
    assert agro.find('apple')[1]==0
    seeds=[]
    for term in ('apple','irrigation','soil'):
        for src in sources:
            rows,total=src.find(term,limit=3)
            print(f'  {term} / {src.name}: {total} matches',flush=True)
            seeds.extend(rows)
    p=explore(sources,seeds,Limits(depth=2,nodes=100,edges=200,fanout=20,hub_degree=300),'Union')
    assert len(p.nodes)<=100 and len(p.edges)<=200
    assert all(all(t in next(s.g for s in sources if s.key==e.source) for t in e.roots) for e in p.edges)
    print(f'Preview: {len(p.nodes)} nodes, {len(p.edges)} relations, {len(p.components())} components; bounds: {p.stats}',flush=True)
    g=extract_module({s.key:s for s in sources},p.node_sources,p.edges,30000,'Multi-source test')
    ttl=g.serialize(format='turtle',encoding='utf-8'); reload=Graph().parse(data=ttl,format='turtle')
    assert len(g)==len(reload)
    assert isomorphic(g,reload)
    assert not list(g.triples((None,OWL.imports,None)))
    print(f'Extracted module: {len(g)} triples; exact RDF graph isomorphic after TTL round-trip',flush=True)
    # The user receives a real extracted sample for immediate editor testing.
    (ROOT/'example_extracted_module.ttl').write_bytes(ttl)
    work=OntologySource('Working copy','working',reload)
    restrictions=[e for e in work.edges if e.kind=='restriction']
    if restrictions:
        edge=restrictions[0];delete=deletion_triples(reload,edge.roots)
        assert all(t in delete for t in edge.roots)
        for t in delete:reload.remove(t)
        check=Graph().parse(data=reload.serialize(format='turtle'),format='turtle')
        assert len(check)==len(reload)
        print('Exact restriction-deletion test passed.',flush=True)
    return True

if __name__=='__main__':
    run_real='--real' in sys.argv
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(EngineTests)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():sys.exit(1)
    if run_real:real_test()

import unittest
from unittest.mock import Mock
from vietmusicgraph.bfs_v4 import BFSExpansion
from vietmusicgraph.catalog_rules import featured_names


def artist(aid,name):
    return {"id":"itunes:artist:"+str(aid),"type":"Artist","name":name,"source_url":"https://itunes.apple.com/a",
            "source_system":"itunes","validation_status":"first_result_identity_unreviewed"}


def song(tid,name):
    return {"id":"itunes:song:"+str(tid),"type":"Song","name":name,"source_url":"https://itunes.apple.com/s",
            "source_system":"itunes","validation_status":"catalog_candidate"}


class FakeAPI:
    def __init__(self):
        self.http=Mock();self.http.stats={"requests":0}
        self.searches={"dangrangto":[],"Marzuz":[{"artistId":303,"artistName":"Marzuz"}]}
        self.songs={101:[{"wrapperType":"track","kind":"song","trackId":201,"trackName":"Baby (feat. Marzuz)","artistId":101},
                         {"wrapperType":"track","kind":"song","trackId":202,"trackName":"Shared","artistId":101}],
                    303:[{"wrapperType":"track","kind":"song","trackId":202,"trackName":"Shared","artistId":303}]}
        self.albums={101:[],303:[]}
        self.song_limits=[]

    def search_artist(self,name):
        self.http.stats["requests"]+=1
        return self.searches.get(name,[])

    def lookup_artist_songs(self,aid,limit=None):
        self.song_limits.append(limit);self.http.stats["requests"]+=1
        return self.songs.get(int(aid),[])

    def lookup_artist_albums(self,aid,limit=None):
        self.http.stats["requests"]+=1
        return self.albums.get(int(aid),[])

    def lookup_album(self,cid,limit=None):
        self.http.stats["requests"]+=1
        return []


class BFSTests(unittest.TestCase):
    def test_featuring_word_and_multiple_artists(self):
        self.assertEqual(featured_names('Baby (featuring Marzuz & MCK); Other (ft. tlinh)'),['Marzuz','MCK','tlinh'])

    def test_seed_alias_matches_existing_artist_without_new_node(self):
        graph=self.base()
        graph.seeds=[{'name':'MCK','aliases':'RPT MCK'}]
        self.assertEqual([n['id'] for n in graph._artist_matches('RPT MCK')],['itunes:artist:101'])

    def test_round_robin_processes_each_artist_at_same_depth(self):
        graph=BFSExpansion([artist(101,'MCK'),artist(102,'tlinh')],[],[],max_nodes=20)
        api=FakeAPI();api.songs[102]=[]
        graph.seed_dangrangto_pending=False
        graph.step(api)
        graph.step(api)
        self.assertEqual(api.song_limits,[200,200])

    def test_lookup_does_not_add_uncredited_orphan_song(self):
        graph,api=self.base(),FakeAPI()
        graph.seed_dangrangto_pending=False
        graph.pending_names=[]
        api.songs[101]=[{'wrapperType':'track','kind':'song','trackId':999,
                         'trackName':'Other artist song','artistId':404}]
        graph.step(api)
        self.assertNotIn('itunes:song:999',graph.nodes)
        self.assertEqual(graph.rejected['track_artist_not_resolved'],1)

    def base(self):
        e={"source":"itunes:artist:101","target":"itunes:song:201","relation":"PERFORMED",
           "source_url":"https://itunes.apple.com/s","source_system":"itunes","evidence":"track artistId=101",
           "source_record":"trackId=201","validation_status":"catalog_candidate","storage_rights":"pending"}
        return BFSExpansion([artist(101,"MCK"),song(201,"Baby (feat. Marzuz)")],[e],[],max_nodes=20)

    def test_mck_baby_marzuz_and_existing_song_shared_by_two_artists(self):
        graph,api=self.base(),FakeAPI()
        for _ in range(15):
            if graph.step(api)=="frontier_exhausted":break
        self.assertIn("itunes:artist:303",graph.nodes)
        self.assertEqual(len([n for n in graph.nodes if n=="itunes:song:202"]),1)
        self.assertIn("itunes:artist:303|PERFORMED|itunes:song:202",graph.edges)
        self.assertIn("itunes:artist:101|PERFORMED|itunes:song:202",graph.edges)
        self.assertIn("itunes:artist:303|FEATURED_ON|itunes:song:201",graph.edges)
        self.assertEqual(graph.edges["itunes:artist:303|FEATURED_ON|itunes:song:201"]["validation_status"],"title_feat_candidate_needs_review")
        self.assertEqual(graph.visited,{"101","303"})
        self.assertEqual(api.song_limits,[200,200])
        self.assertEqual(len(graph.paths),1)

    def test_ambiguous_and_absent_artist_stay_in_review_queue(self):
        graph,api=self.base(),FakeAPI()
        api.searches["Marzuz"]=[{"artistId":303,"artistName":"Marzuz"},{"artistId":304,"artistName":"Marzuz"}]
        for _ in range(4):graph.step(api)
        self.assertNotIn("itunes:artist:303",graph.nodes)
        self.assertEqual(graph.review_queue[-1]["reason"],"ambiguous_itunes_name")
        graph.pending_names.append({"name":"Absent","song_id":"itunes:song:201","depth":1,"path":["itunes:artist:101","itunes:song:201"],"source_url":"https://itunes.apple.com/s"})
        graph.discover_name(graph.pending_names.pop(),api)
        self.assertEqual(graph.review_queue[-1]["reason"],"no_exact_itunes_match")

    def test_duplicate_name_resolves_only_when_track_id_context_is_unique(self):
        graph,api=self.base(),FakeAPI()
        api.searches['Marzuz']=[{'artistId':303,'artistName':'Marzuz'},{'artistId':304,'artistName':'Marzuz'}]
        api.songs[303]=[{'wrapperType':'track','kind':'song','trackId':201,'trackName':'Baby','artistId':303}]
        item={'name':'Marzuz','song_id':'itunes:song:201','depth':1,
              'path':['itunes:artist:101','itunes:song:201'],'source_url':'https://itunes.apple.com/s'}
        graph.discover_name(item,api)
        self.assertIn('itunes:artist:303',graph.nodes)
        self.assertNotIn('itunes:artist:304',graph.nodes)

    def test_budget_and_resume_keep_frontier_without_dangling_edges(self):
        graph,api=self.base(),FakeAPI();graph.max_nodes=3
        graph.step(api);graph.step(api)
        state=graph.snapshot()
        restored=BFSExpansion([],[],[],max_nodes=3,run_id="v4-preview-001",state=state)
        self.assertEqual(restored.nodes,graph.nodes)
        self.assertEqual(restored.frontier,graph.frontier)
        self.assertLessEqual(len(restored.nodes),3)
        self.assertTrue(all(e["source"] in restored.nodes and e["target"] in restored.nodes for e in restored.edges.values()))

    def test_short_catalogue_is_not_marked_truncated_and_repeated_artist_is_not_requeued(self):
        graph,api=self.base(),FakeAPI()
        graph.step(api);graph.step(api)
        graph.discover_name({"name":"Marzuz","song_id":"itunes:song:201","depth":1,
                             "path":["itunes:artist:101","itunes:song:201"],"source_url":"https://itunes.apple.com/s"},api)
        self.assertEqual(sum(f["artist_id"]=="303" for f in graph.frontier),1)
        self.assertEqual(graph.potentially_truncated,[])

    def test_single_collection_and_existing_edge_respect_budget(self):
        graph,api=self.base(),FakeAPI()
        graph.max_nodes=3
        graph.seed_dangrangto_pending=False
        graph.pending_names=[]
        api.albums[101]=[{"wrapperType":"collection","collectionId":401,"collectionName":"One","trackCount":1,"artistId":101}]
        graph.step(api);graph.step(api)
        self.assertNotIn("itunes:album:401",graph.nodes)
        self.assertLessEqual(len(graph.nodes),3)

    def test_resume_can_raise_budget_without_restarting_visited_artists(self):
        graph,api=self.base(),FakeAPI()
        graph.max_nodes=3
        graph.step(api);graph.step(api)
        state=graph.snapshot()
        resumed=BFSExpansion([],[],[],max_nodes=20,run_id='v4-preview-001',state=state)
        self.assertEqual(resumed.visited,graph.visited)
        self.assertEqual(resumed.queued_artist_ids,graph.queued_artist_ids)
        self.assertEqual(resumed.max_nodes,20)

    def test_v2_artist_placeholder_replaced_by_resolved_catalog_artist(self):
        graph,api=self.base(),FakeAPI()
        placeholder=artist(999,'Marzuz');placeholder['id']='vmg:artist:placeholder'
        graph.nodes[placeholder['id']]=placeholder
        graph.edges['vmg:artist:placeholder|FEATURED_ON|itunes:song:201']={
            'source':placeholder['id'],'target':'itunes:song:201','relation':'FEATURED_ON',
            'source_url':'https://itunes.apple.com/s','source_system':'itunes','evidence':'title feat',
            'source_record':'trackId=201','validation_status':'catalog_candidate','storage_rights':'pending'}
        graph.discover_name({'name':'Marzuz','song_id':'itunes:song:201','depth':1,
                             'path':['itunes:artist:101','itunes:song:201'],'source_url':'https://itunes.apple.com/s'},api)
        self.assertNotIn('vmg:artist:placeholder',graph.nodes)
        self.assertIn('itunes:artist:303|FEATURED_ON|itunes:song:201',graph.edges)

    def test_hit_200_marks_potential_truncation(self):
        graph,api=self.base(),FakeAPI()
        api.songs[101]=[{'wrapperType':'track','kind':'song','trackId':1000+i,'trackName':str(i),'artistId':101} for i in range(200)]
        graph.max_nodes=2200
        graph.seed_dangrangto_pending=False
        graph.pending_names=[]
        graph.step(api)
        self.assertEqual(graph.potentially_truncated[0]['result_count'],200)

    def test_interrupted_artist_request_keeps_frontier_for_resume(self):
        graph,api=self.base(),FakeAPI()
        graph.seed_dangrangto_pending=False
        graph.pending_names=[]
        original=api.lookup_artist_songs
        def fail_once(aid,limit=None):
            api.lookup_artist_songs=original
            raise RuntimeError('synthetic interruption')
        api.lookup_artist_songs=fail_once
        with self.assertRaisesRegex(RuntimeError,'interruption'):graph.step(api)
        self.assertEqual(graph.frontier[0]['artist_id'],'101')
        resumed=BFSExpansion([],[],[],max_nodes=20,run_id='v4-preview-001',state=graph.snapshot())
        resumed.step(api)
        self.assertIn('itunes:song:202',resumed.nodes)

    def test_budget_keeps_later_evidence_between_existing_nodes(self):
        graph,api=self.base(),FakeAPI()
        graph.add_node(song(202,'Existing'))
        graph.max_nodes=4
        graph.seed_dangrangto_pending=False
        graph.pending_names=[]
        api.songs[101]=[
            {'wrapperType':'track','kind':'song','trackId':203,'trackName':'New','artistId':101},
            {'wrapperType':'track','kind':'song','trackId':204,'trackName':'Over budget','artistId':101},
            {'wrapperType':'track','kind':'song','trackId':202,'trackName':'Existing','artistId':101}]
        self.assertEqual(graph.step(api),'node_budget_reached')
        self.assertNotIn('itunes:song:204',graph.nodes)
        self.assertIn('itunes:artist:101|PERFORMED|itunes:song:202',graph.edges)
        self.assertEqual(graph.frontier[0]['stage'],'songs')


if __name__=="__main__":unittest.main()

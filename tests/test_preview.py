"""Preview tests use synthetic records, never as live KG results."""
import hashlib
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from vietmusicgraph.itunes import ITunesAdapter
from vietmusicgraph.preview_server import build_preview, build_pilot_preview, PreviewUnavailable, write_temporary_snapshot
from vietmusicgraph.catalog_rules import release_kind, featured_names


class PreviewTests(unittest.TestCase):
    def test_release_type_and_feature_parser_boundaries(self):
        self.assertEqual(release_kind({'collectionId':1,'collectionType':'Single','trackCount':1}),'single')
        self.assertEqual(release_kind({'collectionId':1,'collectionType':'Single','trackCount':2}),'unknown')
        self.assertEqual(release_kind({'collectionId':1,'collectionType':'EP','trackCount':4}),'multi_track')
        self.assertEqual(featured_names('Song (feat. A & B) (ft. C)'),['A','B','C'])
        self.assertEqual(featured_names('Song feat. A'),[])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'config').mkdir()
        (self.root / 'config/source_rights.yaml').write_text('itunes:\n  catalog_memory: permitted\n  temporary_cache: permitted\n  kg_storage: pending\n  basis: https://example.invalid/synthetic-test-policy\n')
        self.mapping = self.root / 'config/identity_mappings.csv'
        self.mapping.write_text('entity_id,source_system,source_id,verification_status,reviewed_by,evidence_url\nvmg:artist:seed-a,itunes,101,verified,synthetic-reviewer,https://example.invalid/101\n')
        (self.root / 'config/artists.csv').write_text('local_id,entity_id,name,aliases\nseed-a,vmg:artist:seed-a,Synthetic Artist,\nseed-f,vmg:artist:seed-f,Featured Artist,Feature Alias\n')
        self.run = self.root / 'data/runs/synthetic'
        self.run.mkdir(parents=True)
        (self.run / 'run_manifest.json').write_text(json.dumps({'pipeline':'itunes_wikipedia_wikidata','mode':'live'}))
        self.cache = self.root / 'data/discovery/itunes'
        self.cache.mkdir(parents=True)
        self.checkpoint = {'tasks':{}}
        self.artist = {'wrapperType':'artist','artistId':101,'artistName':'Synthetic Artist'}
        self.album = {'wrapperType':'collection','collectionId':202,'artistId':101,'collectionName':'Synthetic Album','trackCount':2}
        self.song = {'wrapperType':'track','kind':'song','trackId':303,'collectionId':202,'trackName':'Synthetic Song','artistId':101}
        self.song2 = {'wrapperType':'track','kind':'song','trackId':304,'collectionId':202,'trackName':'Other Song','artistId':101}
        self.add('101',None,[self.artist])
        self.add('101','song',[self.artist,self.song])
        self.add('101','album',[self.artist,self.album])
        self.add('202','song',[self.album,self.song,self.song,self.song2])

    def add(self, source_id, entity, records, expiry=None):
        params={'country':'VN','limit':50,'id':source_id}
        if entity: params['entity']=entity
        key=hashlib.sha256(json.dumps(['/lookup',params],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        expiry=expiry if expiry is not None else time.time()+300
        (self.cache/(key+'.json')).write_text(json.dumps({'results':records,'expires_at':expiry}))
        self.checkpoint['tasks'][key]={'status':'completed','expires_at':expiry}
        (self.run/'checkpoint.json').write_text(json.dumps(self.checkpoint))

    def add_search(self, name, records):
        params={'country':'VN','limit':50,'term':name,'media':'music','entity':'musicArtist'}
        key=hashlib.sha256(json.dumps(['/search',params],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        expiry=time.time()+300
        (self.cache/(key+'.json')).write_text(json.dumps({'results':records,'expires_at':expiry}))
        self.checkpoint['tasks'][key]={'status':'completed','expires_at':expiry}
        (self.run/'checkpoint.json').write_text(json.dumps(self.checkpoint))

    def test_real_direction_dedup_and_no_inferred_roles(self):
        graph=build_preview(self.root,self.run,'101')
        self.assertEqual(graph['metrics']['total_nodes'],4)
        self.assertEqual(graph['metrics']['total_edges'],5)
        self.assertEqual({e['relation'] for e in graph['edges']},{'RELEASED','CONTAINS','PERFORMED'})
        self.assertTrue(all(e['evidence'] and e['source_url'] for e in graph['edges']))
        self.assertFalse(graph['kg_storage_permitted'])
        self.assertFalse(graph['metrics']['neo4j_imported'])
        self.assertEqual(graph['metrics']['live_api_calls'],0)

    def test_expired_cache_is_not_replayed(self):
        self.add('101',None,[self.artist],time.time()-1)
        with self.assertRaisesRegex(PreviewUnavailable,'expired'):
            build_preview(self.root,self.run,'101')

    def test_identity_and_tracklist_mismatch_fail_closed(self):
        self.add('101',None,[dict(self.artist,artistId=102)])
        with self.assertRaisesRegex(PreviewUnavailable,'source ID'):
            build_preview(self.root,self.run,'101')
        self.add('101',None,[self.artist])
        self.add('202','song',[dict(self.album,collectionId=203),self.song])
        with self.assertRaisesRegex(PreviewUnavailable,'parent'):
            build_preview(self.root,self.run,'101')

    def test_unreviewed_artist_refused(self):
        self.mapping.write_text('entity_id,source_system,source_id,verification_status,reviewed_by,evidence_url\n')
        with self.assertRaisesRegex(PreviewUnavailable,'reviewed'):
            build_preview(self.root,self.run,'101')

    def test_temporary_html_escapes_payload_and_is_purged(self):
        self.add('101',None,[dict(self.artist,artistName='</script><script>alert(1)</script>')])
        path,graph=write_temporary_snapshot(self.root,self.run,'101')
        html=path.read_text()
        self.assertNotIn('</script><script>alert(1)</script>',html)
        self.assertIn('snapshot-data',html)
        receipt=path.with_suffix('.json')
        record=json.loads(receipt.read_text())
        self.assertEqual(record['expires_at'],graph['expires_at'])
        record['expires_at']=time.time()-1
        receipt.write_text(json.dumps(record))
        ITunesAdapter(http=Mock(),cache_dir=self.cache)
        self.assertFalse(path.exists())
        self.assertFalse(receipt.exists())

    def test_uncompleted_lookup_cannot_be_replayed(self):
        (self.run/'checkpoint.json').write_text('{"tasks":{}}')
        with self.assertRaisesRegex(PreviewUnavailable,'not completed'):
            build_preview(self.root,self.run,'101')

    def test_single_is_song_without_album_node(self):
        single=dict(self.album,trackCount=1)
        self.add('101','album',[self.artist,single])
        self.add('202','song',[single,self.song])
        graph=build_preview(self.root,self.run,'101')
        self.assertEqual(graph['metrics']['nodes_by_type']['Album'],0)
        self.assertEqual({e['relation'] for e in graph['edges']},{'PERFORMED'})

    def test_explicit_feat_title_is_review_candidate_not_verified_credit(self):
        featured=dict(self.song,trackName='Synthetic Song (feat. Feature Alias & Unknown Artist)')
        self.add('101','song',[self.artist,featured])
        graph=build_preview(self.root,self.run,'101')
        self.assertEqual(graph['metrics']['edges_by_relation']['FEATURED_ON'],1)
        self.assertEqual(len(graph['feature_review_candidates']),2)
        feat=next(e for e in graph['edges'] if e['relation']=='FEATURED_ON')
        self.assertEqual(feat['source'],'vmg:artist:seed-f')
        self.assertEqual(feat['validation_status'],'catalog_candidate')

    def test_all_seed_preview_reuses_selected_artist_for_feature_candidate(self):
        (self.run/'run_manifest.json').write_text(json.dumps({'pipeline':'itunes_wikipedia_wikidata','mode':'live',
                                                              'selected_local_ids':['seed-a','seed-f']}))
        featured=dict(self.song,trackName='Synthetic Song (feat. Featured Artist)')
        self.add('101','song',[self.artist,featured])
        self.add_search('Featured Artist',[{'artistId':505,'artistName':'Featured Artist'}])
        self.add('505',None,[{'wrapperType':'artist','artistId':505,'artistName':'Featured Artist'}])
        self.add('505','song',[{'wrapperType':'artist','artistId':505}])
        self.add('505','album',[{'wrapperType':'artist','artistId':505}])
        graph=build_pilot_preview(self.root,self.run)
        self.assertEqual(graph['metrics']['completed_seed_profiles'],2)
        self.assertFalse(graph['metrics']['seed_failures'])
        self.assertEqual(next(e for e in graph['edges'] if e['relation']=='FEATURED_ON')['source'],'itunes:artist:505')
        self.assertNotIn('vmg:artist:seed-f',{n['id'] for n in graph['nodes']})
        self.assertEqual(next(n for n in graph['nodes'] if n['id']=='itunes:artist:505')['validation_status'],
                         'first_result_identity_unreviewed')


if __name__=='__main__':
    unittest.main()

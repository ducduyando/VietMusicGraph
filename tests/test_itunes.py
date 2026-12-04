import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import Mock, patch
import requests
from vietmusicgraph.graph import read_csv, write_csv
from vietmusicgraph.http import APIError, HTTPClient
from vietmusicgraph.itunes import ITunesAdapter, RateLimiter
from vietmusicgraph.itunes_graph import ingest_collection
from vietmusicgraph.itunes_pipeline import run_pilot, refresh_report, import_pilot
from vietmusicgraph.models import Graph
from vietmusicgraph.resolution import load_pilot_identities, rank_itunes_candidates, select_itunes_profiles
from vietmusicgraph.catalog_preview import CatalogPreview
from vietmusicgraph.usage import UsageBlocked, UsagePolicy

ROOT = Path(__file__).resolve().parents[1]


class ITunesTests(unittest.TestCase):
    def test_default_first_profile_enables_lookup_without_human_verification(self):
        ids,basis=select_itunes_profiles([{'artistId':101,'artistName':'Synthetic Other Name'},{'artistId':102,'artistName':'Synthetic Exact'}])
        self.assertEqual(ids,['101'])
        self.assertEqual(basis,'first_result_unreviewed')
        ids,basis=select_itunes_profiles([{'artistId':101},{'artistId':102}],reviewed_ids=['102'])
        self.assertEqual(ids,['102'])
        self.assertEqual(basis,'reviewed_mapping')

    def test_catalog_preview_counts_are_deduplicated_and_separate_from_kg(self):
        preview=CatalogPreview()
        records=[{'wrapperType':'collection','collectionId':202,'artistId':101,'trackCount':2},
                 {'wrapperType':'track','kind':'song','collectionId':202,'trackId':303,'artistId':101},
                 {'wrapperType':'track','kind':'song','collectionId':202,'trackId':304,'artistId':101}]
        preview.observe_artist('101',[{'wrapperType':'artist','artistId':101}])
        preview.observe_songs(records)
        preview.observe_tracklist('101','202',records)
        preview.observe_tracklist('101','202',records)
        counts=preview.counts()
        self.assertEqual(counts['total_catalog_resources'],4)
        self.assertEqual(counts['total_relation_candidates'],5)
        self.assertFalse(counts['included_in_verified_kg'])
        self.assertFalse(counts['ids_persisted'])

    def test_first_result_is_only_a_suggestion_and_context_can_change_rank(self):
        ranked = rank_itunes_candidates({"name":"Synthetic Artist","aliases":""},
            [{"artistId":101,"artistName":"Synthetic Artist Tribute"},{"artistId":102,"artistName":"Synthetic Artist"}],
            songs=[{"artistId":102}],albums=[{"artistId":102}])
        self.assertEqual(ranked[0]["artistId"],"102")
        self.assertEqual(ranked[0]["source_rank"],2)
        self.assertTrue(all(not r["auto_verified"] for r in ranked))

    def test_pinned_profile_survives_search_reordering_and_rejected_profile_is_last(self):
        ranked=rank_itunes_candidates({"name":"Synthetic Artist","aliases":""},
            [{"artistId":102,"artistName":"Synthetic Artist"},{"artistId":101,"artistName":"Synthetic Artist"}],
            verified_profile_ids=["101"],rejected_profile_ids=["102"])
        self.assertEqual(ranked[0]["artistId"],"101")
        self.assertEqual(ranked[0]["status"],"reviewed_profile")
        self.assertEqual(ranked[-1]["status"],"rejected_profile")

    def test_multiple_reviewed_profiles_preserved_without_extra_artists(self):
        with tempfile.TemporaryDirectory() as d:
            mapping=Path(d)/"mappings.csv"
            fields=list(read_csv(ROOT/"config/artists.csv")[0])
            seeds=read_csv(ROOT/"config/artists.csv")
            artist=next(r for r in seeds if r['name']=='Wxrdie')
            with (ROOT/"config/identity_mappings.csv").open() as f:
                import csv
                mapping_fields=next(csv.reader(f))
            rows=[]
            for value in ["101","102"]:
                row={key:"" for key in mapping_fields}
                row.update(entity_id=artist['entity_id'],node_type="Artist",name="Wxrdie",source_system="itunes",source_id=value,
                           verification_status="verified",reviewed_by="simulated-unit-test-reviewer",evidence_url="https://example.invalid/verified-profile/"+value)
                rows.append(row)
            write_csv(mapping,rows,mapping_fields)
            policy=UsagePolicy.load(ROOT/"config/source_rights.yaml")
            _, registry=load_pilot_identities(ROOT/"config/artists.csv",mapping,policy)
            self.assertEqual(registry.catalog_matches[artist['entity_id']],["101","102"])
            self.assertEqual(len(registry.nodes),len(seeds))
            self.assertNotIn('itunes',registry.nodes[artist['entity_id']].properties['source_ids'])

    def test_search_and_lookup_parameters_use_documented_entities(self):
        http = Mock()
        http.json.return_value = {"resultCount": 0, "results": []}
        adapter = ITunesAdapter(http=http)
        for method, value, entity in [(adapter.search_artist,"Synthetic","musicArtist"), (adapter.search_songs,"Synthetic","song"),
                                       (adapter.search_albums,"Synthetic","album"), (adapter.lookup_artist_songs,"101","song"),
                                       (adapter.lookup_artist_albums,"101","album"), (adapter.lookup_album,"202","song")]:
            method(value)
            call = http.json.call_args
            self.assertEqual(call.kwargs["params"]["country"], "VN")
            self.assertEqual(call.kwargs["params"]["entity"], entity)
            self.assertEqual(call.kwargs["params"]["limit"], 50)
            self.assertNotIn("Authorization", call.kwargs)
            if call.args[1].endswith("/lookup"):
                self.assertNotIn("media", call.kwargs["params"])
        adapter.lookup_artist("101")
        self.assertNotIn("entity", http.json.call_args.kwargs["params"])

    def test_cache_strips_assets_and_resume_avoids_repeat_http(self):
        policy = UsagePolicy.load(ROOT / "config/source_rights.yaml")
        http = Mock()
        http.json.return_value = {"resultCount": 1, "results": [{"wrapperType":"track","kind":"song","trackId":303,"trackName":"Synthetic",
            "previewUrl":"https://example.invalid/secret-audio","artworkUrl100":"https://example.invalid/secret-image"}]}
        with tempfile.TemporaryDirectory() as d:
            cache, checkpoint = Path(d)/"cache",Path(d)/"checkpoint.json"
            first = ITunesAdapter(http=http, cache_dir=cache, checkpoint=checkpoint, policy=policy)
            first.search_songs("Synthetic")
            second = ITunesAdapter(http=http, cache_dir=cache, checkpoint=checkpoint, policy=policy)
            records = second.search_songs("Synthetic")
            self.assertEqual(http.json.call_count, 1)
            self.assertTrue(second.last_receipt["resumed_from_cache"])
            self.assertNotIn("previewUrl", records[0])
            self.assertNotIn("secret-image", "".join(p.read_text() for p in cache.glob("*.json")))
            self.assertEqual(json.loads(checkpoint.read_text())["completed_tasks"], 1)

    def test_expired_cache_is_removed(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"old.json"
            path.write_text(json.dumps({"expires_at":0,"results":[{"trackName":"Synthetic"}]}))
            ITunesAdapter(http=Mock(), cache_dir=d)
            self.assertFalse(path.exists())

    def test_rate_limiter_is_shared_and_caps_all_attempts(self):
        moment = [100.0]
        def sleep(seconds):
            moment[0] += seconds
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"rate"
            first=RateLimiter(path,now=lambda:moment[0],sleep=sleep)
            first.acquire()
            second=RateLimiter(path,now=lambda:moment[0],sleep=sleep)
            starts=[]
            for i in range(16):
                second.acquire();starts.append(moment[0])
            self.assertGreater(starts[-1]-starts[0],60)
            with self.assertRaises(ValueError):RateLimiter(path,requests_per_minute=16)

    def test_retries_are_also_throttled_and_403_is_not_retried(self):
        session, limiter = Mock(),Mock()
        bad, good = Mock(),Mock()
        bad.status_code,bad.headers=429,{"Retry-After":"0"}
        bad.json.return_value={}
        good.status_code,good.headers=200,{}
        good.json.return_value={"resultCount":0,"results":[]}
        session.request.side_effect=[bad,good]
        http=HTTPClient(session=session,sleep=Mock(),before_request=limiter.acquire)
        ITunesAdapter(http=http).search_artist("Synthetic")
        self.assertEqual(limiter.acquire.call_count,2)
        bad.status_code=403
        session.request.side_effect=[bad]
        with self.assertRaises(APIError) as ctx:ITunesAdapter(http=http).search_artist("Synthetic")
        self.assertEqual(ctx.exception.category,"permission_error")
        self.assertEqual(session.request.call_count,3)

    def test_pending_rights_block_kg_but_allow_discovery(self):
        policy=UsagePolicy.load(ROOT/"config/source_rights.yaml")
        self.assertTrue(policy.permitted("itunes","catalog_memory"))
        self.assertFalse(policy.permitted("itunes","kg_storage"))
        with self.assertRaises(UsageBlocked):ingest_collection("202",[],Mock(),Graph(),policy)

    def test_lookup_collection_verification_never_uses_title_as_identity(self):
        policy=UsagePolicy({"itunes":{"kg_storage":"permitted","basis":"synthetic only","applicable_grant":{
            "reference":"synthetic","reviewed_by":"unit test","scope":"unit tests","purposes":["kg_storage"]}}})
        graph=Graph()
        records=[{"wrapperType":"collection","collectionId":202,"collectionName":"Synthetic","trackCount":2},
                 {"wrapperType":"track","kind":"song","collectionId":999,"trackId":303,"trackName":"Synthetic"},
                 {"wrapperType":"track","kind":"song","collectionId":202,"trackId":304,"trackName":"Synthetic"}]
        registry=Mock();registry.by_external.return_value=None
        ingest_collection("202",records,registry,graph,policy)
        self.assertEqual(len(graph.edges),1)
        self.assertEqual({e.relation for e in graph.edges.values()},{"CONTAINS"})
        self.assertEqual(sum(n.node_type=="Song" for n in graph.nodes.values()),1)

    def test_minimal_custom_seed_file_without_external_or_internal_id(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"seeds.csv"
            fields=["local_id","name","aliases","official_url","priority","identity_status"]
            write_csv(p,[dict(zip(fields,["local-1","Gió","","",1,"ambiguous"]))],fields)
            first,reg1=load_pilot_identities(p,ROOT/"config/identity_mappings.csv")
            second,reg2=load_pilot_identities(p,ROOT/"config/identity_mappings.csv")
            self.assertEqual(first[0]["entity_id"],second[0]["entity_id"])
            self.assertTrue(reg1.nodes[first[0]["entity_id"]].properties["ambiguous"])

    def test_current_resolver_rejects_apple_developer_namespace(self):
        fields=["entity_id","node_type","name","source_system","source_id","wikipedia_title","aliases","official_url","verification_status","reviewed_by","evidence_url"]
        with tempfile.TemporaryDirectory() as d:
            mapping=Path(d)/"mappings.csv"
            write_csv(mapping,[dict(zip(fields,["test","Artist","Synthetic","apple_music","101","","","","verified","test-reviewer","https://example.invalid/evidence"]))],fields)
            with self.assertRaisesRegex(ValueError,"excluded"):
                load_pilot_identities(ROOT/"config/artists.csv",mapping,allowed_sources={"custom","itunes","wikidata","wikipedia"})

    def test_seed_placeholder_cannot_enter_verified_kg(self):
        from vietmusicgraph.validation import validate_verified_kg
        policy=UsagePolicy.load(ROOT/"config/source_rights.yaml")
        seeds,registry=load_pilot_identities(ROOT/"config/artists.csv",ROOT/"config/identity_mappings.csv")
        graph=Graph();graph.add_node(registry.nodes[seeds[0]["entity_id"]])
        with self.assertRaisesRegex(ValueError,"Candidate identity"):
            validate_verified_kg(graph,policy)


class ITunesPilotTests(unittest.TestCase):
    def test_reviewed_multiple_profiles_are_looked_up_and_shared_albums_are_deduplicated(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);shutil.copytree(ROOT/"config",root/"config")
            import yaml,csv
            cfg=yaml.safe_load((root/"config/itunes_pilot.yaml").read_text());cfg['pilot_size']=1
            (root/"config/itunes_pilot.yaml").write_text(yaml.safe_dump(cfg))
            seed=next(r for r in read_csv(root/"config/artists.csv") if r['name']=='Wxrdie')
            with (root/"config/identity_mappings.csv").open() as f:fields=next(csv.reader(f))
            mappings=[]
            for value in ['101','102']:
                row={key:'' for key in fields}
                row.update(entity_id=seed['entity_id'],node_type='Artist',name='Wxrdie',source_system='itunes',source_id=value,
                           verification_status='verified',reviewed_by='synthetic-unit-test-reviewer',evidence_url='https://example.invalid/review/'+value)
                mappings.append(row)
            write_csv(root/"config/identity_mappings.csv",mappings,fields)
            api=Mock();api.http.stats={'requests':0,'rate_limits':0,'retries':0}
            api.last_receipt={'query_key':'synthetic','expires_at':1}
            api.search_artist.return_value=[{'artistId':101,'artistName':'Wxrdie'},{'artistId':102,'artistName':'Wxrdie'}]
            api.search_songs.return_value=[];api.search_albums.return_value=[]
            api.lookup_artist.side_effect=lambda value:[{'wrapperType':'artist','artistId':int(value)}]
            api.lookup_artist_songs.return_value=[]
            api.lookup_artist_albums.return_value=[{'wrapperType':'collection','collectionId':202,'trackCount':2}]
            api.lookup_album.return_value=[{'wrapperType':'track','kind':'song','collectionId':202,'trackId':303}]
            net={'observed_at':'synthetic-test','targets':{s:{'host':s,'dns':'passed','tls':'https_response_observed','http_status':200 if s=='itunes' else None,'status':'reachable' if s=='itunes' else 'connection_error'}
                                                       for s in ['itunes','wikipedia','wikidata','wikidata_query']}}
            with patch('vietmusicgraph.itunes_pipeline.diagnose',return_value=net),patch('vietmusicgraph.itunes_pipeline.ITunesAdapter',return_value=api):
                output,metrics=run_pilot(root)
            self.assertEqual([c.args[0] for c in api.lookup_artist.call_args_list],['101','102'])
            self.assertEqual(api.lookup_album.call_count,1)
            row=read_csv(output/'discovery_summary.csv')[0]
            self.assertEqual(row['verified_profiles_observed'],'2')
            self.assertEqual(metrics['total_nodes'],0)  # Catalog rights still pending, including test identities.

    def test_blocked_live_pilot_preserves_16_seeds_and_no_candidates_in_kg(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);shutil.copytree(ROOT/"config",root/"config")
            net={"observed_at":"test-only","targets":{s:{"host":s,"dns":"resolver_failed_in_runtime","tls":"not_established","http_status":None,"status":"connection_error"}
                                                       for s in ["itunes","wikipedia","wikidata","wikidata_query"]}}
            with patch("vietmusicgraph.itunes_pipeline.diagnose",return_value=net), patch("requests.sessions.Session.request",side_effect=AssertionError("Unexpected source request")):
                output,metrics=run_pilot(root)
                with self.assertRaises(FileExistsError):run_pilot(root)
            self.assertEqual(metrics["decision"],"STOP")
            self.assertEqual(metrics["pilot_seed_count"],16)
            names={r["name"] for r in read_csv(output/"discovery_summary.csv")}
            self.assertTrue({"Wxrdie","Cậu Phát","MCK","tlinh"}<=names)
            self.assertNotIn("Gió",names)
            self.assertEqual(metrics["total_nodes"],0)
            self.assertEqual(metrics["total_edges"],0)
            self.assertIsNone(metrics["artist_match_rate"])
            self.assertEqual(refresh_report(root,output)["decision"],"STOP")
            with self.assertRaisesRegex(ValueError,"Import blocked"):import_pilot(root,output)
            self.assertEqual(len(read_csv(output/"relationship_coverage.csv")),12)
            self.assertEqual(len(read_csv(root/"config/artists.csv")),19)

"""Runtime search tests using a temporary copy of the bundled SQLite schema.

No export tools or build dependencies are needed to run these API-layer tests.
"""
from pathlib import Path
import sqlite3
import hashlib
import json
import shutil
import zipfile
import tempfile
import unittest

from backend.destination_catalog import Catalog, DEFAULT_DATABASE, normalize


class DestinationCatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name)/'destinations.sqlite'
        destinations = [
            {'region_id':region,'city_name':city,'country_name':country,'source_trip_count':trips}
            for region,city,country,trips in [
                ('A','Springfield','United States',2),('B','Springfield','Canada',1),
                ('Q35765','Osaka','Japan',10),('D','Łódź','Poland',3),
                ('E','東京都','Japan',4),('F','กรุงเทพมหานคร','Thailand',5),
                ('Q9999',None,None,1),
            ]
        ]
        mapping = {'metro_map':{'Q34600':'Q35765','old':'A','outside':'X'},
                   'labels':{'Q34600':'Kyoto','old':'Old Springfield','outside':'Outside City'},
                   'build_log':{'metro_definitions':{'Q35765':'Osaka (Keihanshin)'}}}
        # Reuse the released schema, replace only data in a private test copy.
        # This fixture is independent of the deferred export/build scripts.
        shutil.copyfile(DEFAULT_DATABASE,self.path)
        db = sqlite3.connect(self.path)
        try:
            with db:
                db.execute('DELETE FROM destination_aliases')
                db.execute('DELETE FROM destinations')
                for item in destinations:
                    city = item['city_name'] or item['region_id']
                    country = item['country_name']
                    scope = mapping['build_log']['metro_definitions'].get(item['region_id'],city)
                    db.execute('INSERT INTO destinations VALUES (?,?,?,?,?,?,?)',
                               (item['region_id'],city,normalize(city),country,scope,int(item['city_name'] is None),item['source_trip_count']))
                    db.execute('INSERT INTO destination_aliases(region_id,name,normalized_name,country_name,normalized_country,is_canonical) VALUES (?,?,?,?,?,1)',
                               (item['region_id'],city,normalize(city),country,normalize(country or '')))
                for region,name,country in [('Q35765','Kyoto','Japan'),('A','Old Springfield','United States')]:
                    db.execute('INSERT INTO destination_aliases(region_id,name,normalized_name,country_name,normalized_country,is_canonical) VALUES (?,?,?,?,?,0)',
                               (region,name,normalize(name),country,normalize(country)))
                db.execute("INSERT INTO destination_search(destination_search) VALUES ('rebuild')")
        finally:
            db.close()
        self.catalog = Catalog(self.path)

    def tearDown(self):
        self.catalog.close()
        self.temp.cleanup()

    def test_kyoto_alias_reports_canonical_metro(self):
        result = self.catalog.search_destinations('Kyo')[0]
        self.assertEqual((result['region_id'],result['matched_alias'],result['canonical_metro_label']),
                         ('Q35765','Kyoto','Osaka (Keihanshin)'))

    def test_same_name_cities_and_country_context(self):
        result = self.catalog.search_destinations('Springfield')
        self.assertEqual({row['region_id'] for row in result},{'A','B'})
        self.assertEqual(self.catalog.search_destinations('Springfield Canada')[0]['region_id'],'B')
        self.assertEqual(self.catalog.search_destinations('Old Springfield')[0]['region_id'],'A')

    def test_exact_canonical_before_alias_and_no_duplicates(self):
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO destination_aliases(region_id,name,normalized_name,country_name,normalized_country,is_canonical) VALUES ('Q35765','Springfield','springfield','Japan','japan',0)")
            db.execute("INSERT INTO destination_search(destination_search) VALUES ('rebuild')")
        result = self.catalog.search_destinations('Springfield')
        self.assertEqual({row['region_id'] for row in result[:2]},{'A','B'})
        self.assertEqual(result[2]['region_id'],'Q35765')

    def test_latin_accents_and_non_decomposing_letters(self):
        self.assertEqual(normalize('Łódź'),'lodz')
        self.assertEqual(self.catalog.search_destinations('lodz')[0]['city_name'],'Łódź')
        self.assertEqual(normalize('São Paulo'),'sao paulo')
        self.assertEqual(normalize('Torbalı'),'torbali')

    def test_unicode_is_preserved_without_translating(self):
        self.assertEqual(self.catalog.search_destinations('東')[0]['city_name'],'東京都')
        self.assertEqual(self.catalog.search_destinations('กรุงเทพมหานคร')[0]['region_id'],'F')
        self.assertEqual(normalize('กรุงเทพมหานคร'),'กรุงเทพมหานคร')
        self.assertEqual(self.catalog.search_destinations('Tokyo'),[])

    def test_missing_label_and_low_activity_retained(self):
        row = self.catalog.search_destinations('Q9999')[0]
        self.assertTrue(row['label_missing'])
        self.assertEqual(row['source_trip_count'],1)
        self.assertNotIn('candidate_count',row)
        self.assertNotIn('coverage',row)

    def test_query_safety_and_limits(self):
        for query in ["'\"*():", 'a'*201, "' OR 1=1 --", 'NEAR(Springfield)', 'Springfield OR Osaka']:
            self.assertEqual(self.catalog.search_destinations(query),[])
        self.assertEqual(self.catalog.search_destinations('Springfield',0),[])
        self.assertEqual(len(self.catalog.search_destinations('Springfield',1)),1)
        with self.assertRaises(ValueError):
            self.catalog.search_destinations('Kyoto','10')

    def test_open_is_read_only_and_no_poi_scope(self):
        with self.assertRaises(sqlite3.OperationalError):
            self.catalog.connection.execute('DELETE FROM destinations')
        self.assertFalse(hasattr(self.catalog,'search_places'))
        self.assertFalse(hasattr(self.catalog,'get_destination_candidates'))


class ArtifactMetadataTests(unittest.TestCase):
    def test_release_metadata_and_upstream_archive_match_packaged_files(self):
        # The JSON is a checksum/review record; FastAPI does not load it.
        directory = DEFAULT_DATABASE.parent
        metadata = json.loads((directory/'tripworld_destinations.manifest.json').read_text())
        self.assertTrue(metadata['_purpose'])
        self.assertEqual(metadata['database']['sha256'],hashlib.sha256(DEFAULT_DATABASE.read_bytes()).hexdigest())
        self.assertEqual(metadata['database']['size_bytes'],DEFAULT_DATABASE.stat().st_size)
        archive = directory/metadata['provenance_archive']['file']
        self.assertEqual(metadata['provenance_archive']['sha256'],hashlib.sha256(archive.read_bytes()).hexdigest())
        with zipfile.ZipFile(archive) as contents:
            self.assertIsNone(contents.testzip())
            self.assertIn('README.md',contents.namelist())
            self.assertIn('_scripts/00_build_metro_map.py',contents.namelist())
            self.assertIn('ABOUT_THIS_ARCHIVE.txt',contents.namelist())
            self.assertEqual(len(contents.namelist())-1,metadata['provenance_archive']['upstream_files'])
            # This is the unmodified upstream inventory, not our annotated JSON.
            upstream = json.loads(contents.read('MANIFEST.json'))
            self.assertIn('files',upstream)
        with sqlite3.connect(DEFAULT_DATABASE.as_uri()+'?mode=ro',uri=True) as db:
            count = db.execute('SELECT count(*) FROM destinations').fetchone()[0]
        self.assertEqual(count,metadata['counts']['destinations'])


if __name__=='__main__':
    unittest.main()

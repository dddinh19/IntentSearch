"""Verify retrieval, evaluation, artifact and HTTP contracts on local fixtures."""
import io
import json
import tempfile
import unittest
from pathlib import Path

from lab_common import ndcg, recall, write_csv
from IntentSearch.data import generate_demo, load_esci, tokens
from IntentSearch.model import BM25, SearchIndex
from IntentSearch.pipeline import run
from server import Application, handler_class


class EvaluationContracts(unittest.TestCase):
    def test_recall_counts_each_match_once(self):
        self.assertEqual(recall([1, 1, 2], {1, 2, 3}, 3), 2/3)

    def test_ndcg_respects_grades(self):
        grades = {'a': 1., 'b': .1}
        self.assertEqual(ndcg(['a', 'b'], grades, 2), 1.)
        self.assertLess(ndcg(['b', 'a'], grades, 2), 1.)

    def test_bm25_preserves_model_number_tokens(self):
        engine = BM25([tokens('camera x123'), tokens('camera x124'), tokens('headphones')])
        scores = engine.score(tokens('x123'))
        self.assertGreater(scores[0], scores[1])
        self.assertEqual(scores[1], 0)

    def test_duplicate_locale_product_join_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'products.csv'
            write_csv(path, [{'product_id': 'A', 'product_locale': 'us', 'product_title': 'one'}] * 2)
            with self.assertRaisesRegex(ValueError, 'Duplicate product'):
                load_esci(path, Path(tmp) / 'unused.csv')


class SearchIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name)
        generate_demo(root)
        cls.products = root / 'products.csv'
        cls.examples = root / 'examples.csv'
        config = dict(data_kind='synthetic_demo', seed=42, epochs=2, k=10, dimensions=16, locale='us')
        run(cls.products, cls.examples, root / 'outputs', config)
        cls.app = Application(root / 'outputs')
        cls.index = cls.app.index

    def test_query_groups_are_disjoint(self):
        _, groups, _ = load_esci(self.products, self.examples)
        sets = [{tuple(tokens(g['query'])) for g in groups if g['split'] == split}
                for split in ('train', 'validation', 'test')]
        self.assertTrue(all(sets))
        self.assertEqual(len(set.union(*sets)), sum(map(len, sets)))

    def test_price_constraint_and_unique_candidates(self):
        result = self.index.search('headphones under $100', 10, 'rerank', 40)
        self.assertTrue(result['results'])
        self.assertTrue(all(r['price'] < 100 for r in result['results']))
        ids = result['candidate_ids']
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue({r['product_id'] for r in result['results']} <= set(ids))

    def test_unknown_price_excluded(self):
        item = self.index.products[0]
        old_price = item['price']
        try:
            item['price'] = None
            result = self.index.search('headphones', 10, budget=100, max_price=1000)
            self.assertNotIn(item['id'], result['candidate_ids'])
            self.assertEqual(result['constraint']['unknown_prices_excluded'], 1)
        finally:
            item['price'] = old_price

    def test_judged_only_search(self):
        allowed = {p['id'] for p in self.index.products[:12]}
        result = self.index.search('headphones', 10, allowed_ids=allowed)
        self.assertTrue({r['product_id'] for r in result['results']} <= allowed)

    def test_invalid_inference_arguments(self):
        for kwargs in [dict(query=''), dict(query='x', max_price=float('nan')),
                       dict(query='x', budget=1, k=10)]:
            with self.assertRaises(ValueError):
                self.index.search(**kwargs)

    def test_reload_preserves_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.index.save(tmp, self.index.metadata)
            model = SearchIndex.load(tmp)
            self.assertEqual(model.search('wireless headphones'), self.index.search('wireless headphones'))

    def test_corrupted_artifact_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.index.save(tmp, self.index.metadata)
            with (Path(tmp) / 'index.npz').open('ab') as stream:
                stream.write(b'corrupted')
            with self.assertRaisesRegex(ValueError, 'checksum'):
                SearchIndex.load(tmp)

    def test_api(self):
        self.assertEqual(self.app.route('/api/health')['status'], 'ok')
        self.assertEqual(self.app.route('/api/catalog')['products'], 96)
        self.assertEqual(self.app.route('/api/reports')['search']['data_kind'], 'synthetic_demo')
        self.assertEqual(len(self.app.route('/api/search?q=headphones&k=5')['results']), 5)

    def test_http_responses(self):
        class Connection:
            def __init__(self, path):
                self.input = io.BytesIO(f'GET {path} HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n'.encode())
                self.output = bytearray()

            def makefile(self, *args):
                return self.input

            def sendall(self, data):
                self.output.extend(data)

        for path, status in [('/', 200), ('/api/health', 200), ('/api/search?q=x&budget=0', 400),
                             ('/missing', 404)]:
            connection = Connection(path)
            handler_class(self.app)(connection, ('127.0.0.1', 12345), object())
            headers, body = bytes(connection.output).split(b'\r\n\r\n', 1)
            self.assertIn(f' {status} '.encode(), headers.split(b'\r\n')[0])
            self.assertIn(f'Content-Length: {len(body)}'.encode(), headers)
            if path == '/':
                self.assertIn(b'IntentSearch', body)
            else:
                self.assertIsInstance(json.loads(body), dict)


if __name__ == '__main__':
    unittest.main()

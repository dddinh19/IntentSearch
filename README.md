# IntentSearch

IntentSearch compares keyword search, dense retrieval and learned reranking on product queries. It includes a small offline demo for testing prices and a separate experiment on Amazon's [Shopping Queries dataset](https://github.com/amazon-science/esci-data).

## Results on 500 held-out US queries

The experiment covered 38,757 products from the judged queries. Hybrid retrieval recovered 85.08% of known exact matches in its top 200 candidates, compared with 79.99% for BM25. A cross-encoder then moved more of those matches into the first ten results.

| System | Judged NDCG@10 | Known Exact Recall@10 |
| --- | ---: | ---: |
| BM25 | 0.6953 | 0.4285 |
| Hybrid retrieval + linear reranking | 0.7211 | 0.4459 |
| Hybrid retrieval + linear and cross-encoder rank fusion | **0.7223** | **0.4911** |

The 95% paired interval for the fusion gain over the linear ranker was +0.0302 to +0.0600 for Recall@10 and −0.0074 to +0.0099 for judged NDCG@10. Fusion improved retrieval of known exact matches in the top ten. Its effect on judged ranking quality remains uncertain.

[Reproduce the Amazon ESCI experiment](IntentSearch/REAL_ESCI.md) for the split protocol, full results, model downloads and real-data search interface. The metrics apply to this offline sample. Unjudged products have unknown relevance.

## Run the synthetic demo

Use Python 3.11. Skip the first two commands if you are already in the repository root. The demo generates 96 products and 288 query groups. The tests train their own temporary model and can run immediately after installation.

```sh
git clone https://github.com/dddinh19/IntentSearch.git
cd IntentSearch
python3.11 -m venv .venv-ml
.venv-ml/bin/python -m pip install -r requirements.txt
./run.sh test
./run.sh demo --quick
./run.sh search 'wireless headphones under $150'
./run.sh search "camera X63" --method bm25
./run.sh search "comfortable running shoes" --method dense
./run.sh serve
```

Open [the local search interface](http://127.0.0.1:8765) to compare ranking methods or inspect the evaluation table. Press Ctrl+C to stop the server. The demo uses 10 training epochs with `--quick` and 30 by default. Generated artifacts are in `IntentSearch/outputs/demo/`, including `REPORT.md`, per-query metrics and the saved index. For an existing Python environment, set `NEW_DIRECTION_PYTHON` to its interpreter path.

## How the demo ranks products

The query and document encoders average learned token embeddings and normalize the result. Training contrasts Exact examples (or Substitute as a fallback) with Complement and Irrelevant negatives.

BM25 uses inverted postings. Dense retrieval scores each document vector. Hybrid search combines up to 200 results from each method by reciprocal-rank fusion with constant 60. Zero-score lexical nonmatches get no lexical votes.

A pairwise linear model learns from BM25 scores, dense similarity, fusion scores, token overlap and model-number agreement. Its RankNet loss weights each pair by differences in relevance gain and ideal-rank discount. Validation picks the smallest reranking budget retaining at least 95% of the best known-Exact candidate recall. Evaluation uses held-out query groups.

## Evaluate your own catalog

The demo pipeline also accepts two CSV files. Install PyArrow to use Parquet. The [full ESCI benchmark](IntentSearch/REAL_ESCI.md) has separate dependencies and training steps.

```sh
./run.sh run \
  --products IntentSearch/data/raw/esci/products.csv \
  --examples IntentSearch/data/raw/esci/examples.csv \
  --locale us --max-queries 500 --epochs 30 \
  --output IntentSearch/outputs/esci_first_run
./run.sh serve --search IntentSearch/outputs/esci_first_run
```

Products require `product_id,product_locale,product_title`. Optional fields include description, bullet points, brand, color and numeric price. Examples require `query_id,query,product_id,product_locale,esci_label,split`.

The loader restricts joins to one locale, rejects duplicate products and conflicting judgments, and removes normalized query overlap from earlier splits. If a validation split is missing, the loader reserves training query groups by a deterministic hash. The `--max-queries` option limits each split to whole query groups and the catalog to the union of their judged products. Omit it to use the supplied locale catalog if memory permits.

A query such as “under $150” applies a strict ceiling and excludes products without a price. The Amazon dataset has no prices, so the price demonstration uses synthetic values. After changing the catalog or judgments, train into a fresh output directory. Saved models include the vocabulary, learned embeddings, ranker weights, schema metadata and a checksum.

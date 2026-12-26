# CI&T Deskdrop

The ranking model of For you ([ADR-0021](../adr/0021-ranking-model-and-training-data.md))
was trained on this dataset. This notice accompanies its weights in
`backend/recommendation/data/ranking_model.json`.

| | |
| --- | --- |
| Name | Articles sharing and reading from CI&T Deskdrop |
| Source | <https://www.kaggle.com/datasets/gspmoreira/articles-sharing-reading-from-cit-deskdrop> |
| Published by | `gspmoreira` on Kaggle |
| Contents licence | Database Contents License (DbCL) 1.0, <https://opendatacommons.org/licenses/dbcl/1-0/> |
| Database licence | Open Database License (ODbL) 1.0, <https://opendatacommons.org/licenses/odbl/1-0/> |
| Checked | 2026-12-23, on the Kaggle page |

**What Pulso made from it.** Two general weights, and the comparison published in
[Recommendation](../architecture/recommendation.md#ranking-model-139). The
method, as ODbL 4.6 asks, is the public command
`backend/recommendation/training/deskdrop_model.py`.

**What this repository does not contain.** The dataset files, article texts,
titles, URLs, vectors or reader IDs. The sample used by the tests is fictional.

**Files used.** `shared_articles.csv`, SHA-256
`5d006115986794aa16b29d77e025c1b456c9ed74f8b897da48bb3d2335f16e3a`, and
`users_interactions.csv`, SHA-256
`41e39ec53570c18aad1eb347eb3225237d58665811b5d23fa3d24cc81ea7862f`.

The licences do not mention trained models. By caution the weights are treated
as a work produced from the database. The dataset gives no guarantee about the
rights of third parties in the article texts, so they are used only on the
machine that trains. This is a technical reading, not legal advice.

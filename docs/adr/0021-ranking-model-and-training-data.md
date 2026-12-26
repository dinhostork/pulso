# ADR 0021: The ranking model learns general weights from licensed public data

## Context
Pulso has no usage data. The product decision is to rank with a trained model
in v0.7.0, even if it does not beat the deterministic rule. Pulso may become a
commercial product, so data limited to non-commercial use cannot train it.

CI&T Deskdrop records 72,312 interactions of 1,895 readers with 3,047 articles
shared inside one company in 2016 and 2017. 47,041 of the interactions are with
English articles. It has views, likes, bookmarks, comments and follows. It has
no impressions, reading time, source opens or dismissals.

## Decision
**Model:** a small linear pairwise model over the same general features used
when serving: affinity to strong signals and affinity to reading signals. It
receives no reader, Story, text, area or language, so it cannot
memorize a subject or a person. It learns demonstrated interest: a bookmark,
comment, like or follow outweighs a view.

**Recency is a control in training, not part of the score (changed with #139).**
The first version of this ADR listed recency as a feature. Deskdrop does not
record what was on screen, and a prototype that scored recency filled the
affinity places with the newest Stories. Articles are therefore compared with
others of a similar age, and the 4 recent places of the mix (ADR-0020) cover
recency.

**Data:** English interactions of Deskdrop only. Portuguese is reported apart,
as information. Its
[Kaggle page](https://www.kaggle.com/datasets/gspmoreira/articles-sharing-reading-from-cit-deskdrop)
states the Database Contents License (DbCL) 1.0, which also requires the Open
Database License (ODbL) 1.0. Both allow commercial use.

**Obligations we accept:** a notice with the origin and licences accompanies
the weights, the documentation and the app. The preparation and training
command is public, which is the method ODbL 4.6 asks for. The licences do not
mention trained models; we treat the weights, by caution, as a work produced
from the database.

**What stays out of the repository, the app and the logs:** the dataset files,
article text, titles, URLs, vectors and reader IDs. Only the weights, their
version, file hashes, the seed and the notice are committed. CI uses a small
fictional sample in the same format.

**Weights without evidence** (areas, source opens, reading time, dismissals and
repeated exposure) come from the rule and are marked as set by hand.

**Evaluation:** data is split by time and by reader, and the held-out part is
used once, for the report. The comparison with the rule, recency and random is
published whatever the result. Losing to the rule does not block the release.
Failing an invariant does: position independence, equal Story facts, the fixed
mix, erasure, and no signals giving Latest.

**No data from Pulso readers trains anything in v0.7.0.** Training runs locally
on a CPU, so that it can be reproduced.

## Alternatives
- **Rule only:** needs no external data and was the technical recommendation. It
  remains as the baseline and the fallback.
- **Larger or Portuguese news datasets (Adressa, NeMig, xMIND, the NPR dataset
  from Globo):** as far as we could check, published for non-commercial use.
  MIND is offered for research.
- **Training on Pulso readers:** no data exists, and it needs its own decision on
  consent and on what happens to a model after an account is deleted.
- **A neural or per-item model:** would memorize Deskdrop's technology subjects and
  could not explain a card.

## Consequences
The model learns how to weigh a few factors from one company's readers in
another decade. Its results do not show that Pulso readers are satisfied.
The published comparison is a tie with the rule: without recency, the model
learns one number, close to the rule's. Switching to the rule is a setting. This ADR records a technical reading of the
licences, not legal advice.

## Revisit when
- Pulso becomes commercial, or a licence is found to differ from what is recorded
  here;
- enough consented Pulso data exists to evaluate or train on;
- the published comparison shows that the model is worse than the rule;
- the embedding model or the feature set changes, or Portuguese is supported.

See the [Recommendation design](../architecture/recommendation.md).

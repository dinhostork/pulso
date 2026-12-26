"""The training pipeline on a fictional sample (#139): parser, replay, split, fit, command."""

import json
from dataclasses import fields, replace

import numpy as np
import pytest

from recommendation.domain.affinity import AffinityParameters, affinities
from recommendation.domain.profiles import ProfileEntryKind
from recommendation.domain.signals import Candidate, ReaderSignals, StorySignal
from recommendation.training import deskdrop, deskdrop_model, pairwise, situations
from recommendation.training.deskdrop import (
    ARTICLES,
    INTERACTIONS,
    DatasetError,
    Deskdrop,
    Interaction,
    SharedArticle,
    file_hashes,
    read_deskdrop,
)
from recommendation.training.pairwise import FitParameters, Weights, fit, linear, measure
from recommendation.training.situations import (
    HELD_OUT_FROM,
    HOURS,
    READ,
    STRONG,
    Situation,
    development_part,
    held_out_part,
    held_out_reader,
    replay,
)
from semantic.deterministic_embeddings import DeterministicEmbeddingProvider
from tests.recommendation.deskdrop_sample import (
    HOUR,
    PRIVATE,
    START,
    article_row,
    interaction_row,
    write_csv,
    write_sample,
)

PROVIDER = DeterministicEmbeddingProvider()


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    directory = tmp_path_factory.mktemp("deskdrop")
    return directory, write_sample(directory)


@pytest.fixture(scope="module")
def cache(tmp_path_factory):
    return tmp_path_factory.mktemp("cache")


@pytest.fixture(scope="module")
def english(sample, cache):
    data = read_deskdrop(sample[0], "en", expected=sample[1])
    return data, deskdrop_model.article_vectors(data.articles, PROVIDER, cache)


@pytest.fixture(scope="module")
def model(sample, cache):
    return deskdrop_model.train(sample[0], PROVIDER, cache, expected=sample[1], processes=1)


# --- parser --------------------------------------------------------------------------


def test_the_parser_keeps_only_the_needed_fields(english):
    data, _ = english
    assert [f.name for f in fields(SharedArticle)] == ["article_id", "shared_at", "title", "text"]
    assert [f.name for f in fields(Interaction)] == ["reader_id", "article_id", "event", "at"]
    content = repr(data)
    assert not any(secret in content for secret in (*PRIVATE, "AUTHOR-PRIVATE", "example.test"))


def test_removed_content_and_other_languages_are_left_out(english):
    data, _ = english
    articles = {article.article_id for article in data.articles}
    assert "en-0" not in articles and "en-1" in articles
    assert all(article_id.startswith("en-") for article_id in articles)
    assert {item.article_id for item in data.interactions} <= articles


def test_a_changed_file_is_refused(sample):
    directory, hashes = sample
    with pytest.raises(DatasetError, match="SHA-256"):
        read_deskdrop(directory, "en")
    with pytest.raises(DatasetError, match="SHA-256"):
        read_deskdrop(directory, "en", expected=hashes | {INTERACTIONS: "0" * 64})


@pytest.mark.parametrize(
    ("name", "text", "message"),
    [
        (ARTICLES, "a,b\n1,2\n", "documented columns"),
        (ARTICLES, "", "documented columns"),
        (INTERACTIONS, ",".join(deskdrop.COLUMNS[INTERACTIONS]) + "\n1,VIEW\n", "line 2: wrong"),
        (
            INTERACTIONS,
            ",".join(deskdrop.COLUMNS[INTERACTIONS]) + "\nSECRET,VIEW,a,r,,,,\n",
            "line 2: invalid timestamp",
        ),
        (
            INTERACTIONS,
            ",".join(deskdrop.COLUMNS[INTERACTIONS]) + "\n5,SECRET,a,r,,,,\n",
            "line 2: unknown event",
        ),
        (INTERACTIONS, b"\xff\xfe\x00", "valid UTF-8"),
        (
            INTERACTIONS,
            ",".join(deskdrop.COLUMNS[INTERACTIONS]) + "\n5,VIEW,a," + "r" * 1_000_001 + ",,,,\n",
            "not a valid",
        ),
    ],
)
def test_malformed_files_fail_without_showing_their_content(tmp_path, name, text, message):
    write_csv(tmp_path, ARTICLES, [article_row("a", 1)])
    write_csv(tmp_path, INTERACTIONS, [interaction_row("r", "a", 2)])
    (tmp_path / name).write_bytes(text if isinstance(text, bytes) else text.encode())
    with pytest.raises(DatasetError, match=message) as error:
        read_deskdrop(tmp_path, "en", expected=file_hashes(tmp_path))
    assert "SECRET" not in str(error.value) and "rrr" not in str(error.value)


def test_missing_and_oversized_files_fail(tmp_path, monkeypatch):
    with pytest.raises(DatasetError, match="not found"):
        file_hashes(tmp_path)
    write_csv(tmp_path, ARTICLES, [article_row("a", 1)])
    monkeypatch.setattr(deskdrop, "MAX_FILE_BYTES", 10)
    with pytest.raises(DatasetError, match="larger"):
        file_hashes(tmp_path)


# --- split ---------------------------------------------------------------------------


def test_the_two_parts_share_no_reader_and_no_time(english):
    data, vectors = english
    development, held_out = development_part(data), held_out_part(data)
    readers = [{item.reader_id for item in part.interactions} for part in (development, held_out)]
    assert readers[0] and readers[1] and not readers[0] & readers[1]
    assert all(held_out_reader(reader) for reader in readers[1])
    assert max(item.at for item in development.interactions) < HELD_OUT_FROM
    reported = replay(held_out, vectors, since=HELD_OUT_FROM, processes=1).situations
    assert reported and min(item.at for item in reported) >= HELD_OUT_FROM


def test_the_held_out_part_cannot_change_the_model(sample, cache, model, monkeypatch):
    """Training after deleting the held-out part gives the same document."""

    read = deskdrop_model.read_deskdrop
    monkeypatch.setattr(
        deskdrop_model, "read_deskdrop", lambda *a, **k: development_part(read(*a, **k))
    )
    again = deskdrop_model.train(sample[0], PROVIDER, cache, expected=sample[1], processes=1)
    assert again == model


# --- replay --------------------------------------------------------------------------


def make_dataset(events, count=40):
    """`count` articles, one an hour, and one reader's `events`: (hour, article number, kind)."""

    vectors = np.random.default_rng(1).normal(size=(count, 12))
    articles = tuple(SharedArticle(f"a{n}", START + n * HOUR, "", "") for n in range(count))
    interactions = tuple(
        Interaction("reader", f"a{number}", event, int(START + hour * HOUR))
        for hour, number, event in sorted(events)
    )
    return Deskdrop(articles, interactions), vectors


def test_the_candidates_are_the_unseen_articles_of_that_moment():
    data, vectors = make_dataset([(35.5, 3, "LIKE"), (36.5, 30, "VIEW"), (37.5, 5, "VIEW")])
    result = replay(data, vectors, processes=1)
    first, second = result.situations
    # The first interaction has no earlier signal, so nothing could be ranked.
    assert result.skipped == 1
    # 37 articles were out, one of them seen.
    assert len(first.features) == 36
    assert first.features[0, HOURS] == 0.5
    assert first.features[first.chosen, HOURS] == 6.5
    assert len(second.features) == 38 - 2


def test_no_later_interaction_changes_a_situation():
    events = [(35.5, 3, "LIKE"), (36.5, 30, "VIEW"), (37.5, 5, "VIEW")]
    data, vectors = make_dataset(events)
    later, _ = make_dataset([*events, (38.5, 7, "BOOKMARK"), (38.6, 9, "COMMENT CREATED")])
    before = replay(data, vectors, processes=1).situations
    after = replay(later, vectors, processes=1).situations[: len(before)]
    for left, right in zip(before, after, strict=True):
        assert np.array_equal(left.features, right.features) and left.chosen == right.chosen


def test_an_interaction_at_the_same_second_is_not_a_signal():
    data, vectors = make_dataset([(35.5, 3, "LIKE"), (35.5, 4, "LIKE")])
    assert replay(data, vectors, processes=1).situations == ()


def test_features_are_the_affinities_of_serving():
    data, vectors = make_dataset(
        [(33.5, 2, "VIEW"), (34.5, 3, "BOOKMARK"), (35.5, 4, "COMMENT CREATED"), (36.5, 30, "LIKE")]
    )
    situation = replay(data, vectors, processes=1).situations[-1]
    now = situations.datetime.fromtimestamp(situation.at, situations.UTC)

    def moment(hour):
        return situations.datetime.fromtimestamp(START + hour * HOUR, situations.UTC)

    kinds = ProfileEntryKind
    signals = tuple(
        StorySignal(kind, number + 1, weight, moment(hour), vectors[number])
        for kind, number, weight, hour in (
            (kinds.READ, 2, 0.35, 33.5),
            (kinds.SAVED, 3, 1.0, 34.5),
            (kinds.DISCUSSED, 4, 1.0, 35.5),
        )
    )
    places = [n for n in range(36, -1, -1) if n not in (2, 3, 4)]
    candidates = [Candidate(n + 1, moment(n), moment(n), (1,), vectors[n]) for n in places]
    found = affinities(
        candidates,
        ReaderSignals(stories=signals),
        None,
        now=now,
        parameters=AffinityParameters(),
    ).by_kind.clip(min=0)
    assert np.allclose(situation.features[:, STRONG], found[:, 1] + found[:, 2])
    assert np.allclose(situation.features[:, READ], found[:, 3])
    assert situation.demonstrated and places[situation.chosen] == 30


def test_old_signals_leave_their_windows():
    day = 24
    count = 100 * day
    articles = tuple(SharedArticle(f"a{n}", START + n * HOUR, "", "") for n in range(count))
    vectors = np.random.default_rng(1).normal(size=(count, 8))

    def situations_after(event, days):
        events = (
            Interaction("reader", "a1", event, START + 2 * HOUR),
            Interaction("reader", f"a{days * day}", "VIEW", START + (days * day + 2) * HOUR),
        )
        return len(replay(Deskdrop(articles, events), vectors, processes=1).situations)

    assert [situations_after("VIEW", days) for days in (30, 31)] == [1, 0]
    assert [situations_after("BOOKMARK", days) for days in (90, 91)] == [1, 0]


def test_the_number_of_processes_changes_nothing(english):
    data, vectors = english
    one, two = (replay(data, vectors, processes=count) for count in (1, 2))
    assert one.skipped == two.skipped and len(one.situations) == len(two.situations) > 100
    for left, right in zip(one.situations, two.situations, strict=True):
        assert (left.reader_id, left.at, left.chosen) == (right.reader_id, right.at, right.chosen)
        # NumPy may round the last digit differently with another number of threads.
        assert np.allclose(left.features, right.features, rtol=0, atol=1e-12)


# --- fit and measures ----------------------------------------------------------------


def made_up(weights, count=1500, seed=5):
    """Situations of readers who choose by known weights."""

    source = np.random.default_rng(seed)
    result = []
    for number in range(count):
        features = np.stack(
            [source.random(30), source.random(30), source.uniform(1, 200, 30)], axis=1
        )
        situation = Situation(f"r{number % 50}", number, True, features, 0)
        scores = linear(weights)(situation) + source.gumbel(size=30)
        result.append(replace(situation, chosen=int(scores.argmax())))
    return result


def test_the_fit_finds_known_weights():
    found = fit(made_up(Weights(4.0, 2.0, 3.0)))
    assert found.read / found.strong == pytest.approx(0.5, abs=0.08)
    assert found.recency / found.strong == pytest.approx(0.75, abs=0.25)


def test_a_weight_never_goes_below_zero():
    found = fit(made_up(Weights(4.0, -3.0, 0.0)))
    assert found.strong > 0 and found.read == 0


def test_comparing_similar_ages_keeps_recency_out_of_the_affinities():
    """New articles are chosen whatever the interest, as when only new ones are on screen."""

    learned = made_up(Weights(4.0, 2.0, 40.0), count=3000)
    found = fit(learned)
    assert found.read / found.strong == pytest.approx(0.5, abs=0.12)


def test_measures_on_a_known_order():
    features = np.zeros((20, 3))
    features[:, HOURS] = 10
    features[:, STRONG] = np.arange(20)
    situation = Situation("r", 1, True, features, chosen=17)
    ((near, everyone, hit, reciprocal),) = measure([situation], linear(Weights(1, 0, 0)))
    assert near == everyone == pytest.approx(17 / 19)
    assert (hit, reciprocal) == (1, pytest.approx(1 / 3))
    tied = measure([situation], linear(Weights(0, 0, 0)))
    assert tied[0, 1] == 0.5
    features = features.copy()
    features[:17, HOURS] = 1000
    alone = measure([replace(situation, features=features)], linear(Weights(1, 0, 0)))
    assert np.isnan(alone[0, 0]) and np.isfinite(alone[0, 1])


def test_intervals_resample_whole_readers():
    table = np.array([[1.0], [1.0], [1.0], [1.0], [0.0], [np.nan]])
    (many,) = pairwise.reader_intervals(table, list("aaaabc"), seed=1)
    (each,) = pairwise.reader_intervals(table, list("abcdef"), seed=1)
    assert many.value == each.value == 0.8
    assert (many.low, many.high) == (0.0, 1.0)
    assert each.low > 0


# --- the whole pipeline --------------------------------------------------------------


def test_two_runs_give_the_same_document(sample, tmp_path, model):
    again = deskdrop_model.train(sample[0], PROVIDER, tmp_path, expected=sample[1], processes=2)
    assert json.dumps(again) == json.dumps(model)
    assert model["training"]["situations"] > 100


def test_nothing_from_the_files_reaches_the_documents(sample, cache, model, capfd):
    capfd.readouterr()
    result = deskdrop_model.report(
        model, sample[0], PROVIDER, cache, expected=sample[1], processes=1
    )
    output = json.dumps([model, result]) + "".join(capfd.readouterr())
    for secret in (*PRIVATE, "reader-", "example.test", "en-1", "compost", "regata", "keel"):
        assert secret not in output
    assert set(result["en"]["orders"]) == {
        "model",
        "rule",
        "recency",
        "random",
        "model_with_recency",
    }
    for language in ("en", "pt"):
        assert result[language]["situations"] > 20 and result[language]["readers"] > 1
        best, chance = (
            result[language]["orders"][name]["similar_age_auc"]["value"]
            for name in ("model", "random")
        )
        assert best > chance


def test_a_model_for_other_vectors_is_not_compared(sample, cache, model):
    with pytest.raises(DatasetError, match="other vectors"):
        deskdrop_model.report(
            model | {"model_key": "another"}, sample[0], PROVIDER, cache, expected=sample[1]
        )


@pytest.fixture
def command(sample, tmp_path, monkeypatch):
    monkeypatch.setattr(deskdrop_model, "LocalEmbeddingProvider", lambda: PROVIDER)
    monkeypatch.setattr(situations.os, "cpu_count", lambda: 1)
    monkeypatch.setattr(deskdrop_model, "MODEL_PATH", tmp_path / "model.json")
    monkeypatch.setattr(deskdrop_model, "REPORT_PATH", tmp_path / "report.json")
    read = deskdrop_model.read_deskdrop
    monkeypatch.setattr(
        deskdrop_model,
        "read_deskdrop",
        lambda directory, language, **_: read(directory, language, expected=sample[1]),
    )

    def run(step, data=sample[0]):
        deskdrop_model.main([step, "--data", str(data), "--cache", str(tmp_path / "vectors")])

    return run


def test_the_report_is_written_once(command, tmp_path):
    command("fit")
    command("report")
    first = (tmp_path / "report.json").read_text()
    assert json.loads(first)["en"]["situations"] > 0
    with pytest.raises(SystemExit, match="already used"):
        command("report")
    assert (tmp_path / "report.json").read_text() == first


def test_the_command_refuses_directories_inside_the_repository(command, capsys):
    with pytest.raises(SystemExit):
        command("fit", data=deskdrop_model.REPOSITORY / "backend")
    assert "outside the repository" in capsys.readouterr().err


def test_the_command_reports_a_wrong_file_in_one_line(command, tmp_path):
    with pytest.raises(SystemExit, match="^error: shared_articles.csv was not found"):
        command("fit", data=tmp_path)
    assert not (tmp_path / "model.json").exists()


def test_the_default_parameters_are_the_documented_ones():
    assert deskdrop_model.PARAMETERS == FitParameters()

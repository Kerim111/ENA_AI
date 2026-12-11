"""Pure-function tests for the deterministic reference checks (no network)."""

from eval.harness.autocheck import (act_to_celex, case_celex_candidates, check_run, extract_acts, extract_cases,
                                    extract_urls, is_official, name_tokens, numbers_in, title_date)


def test_case_numbers_and_celex():
    assert extract_cases("see C-106/16 (Polbud) and C‑210/06, T-12/99") == ["C-106/16", "C-210/06", "T-12/99"]
    assert case_celex_candidates("C", "106", "16")[0] == "62016CJ0106"
    assert case_celex_candidates("C", "81", "87")[0] == "61987CJ0081"


def test_eu_act_formats():
    assert extract_acts("Directive (EU) 2019/2121 and Council Directive (EU) 2016/1164") == ["32016L1164", "32019L2121"]
    assert act_to_celex("Regulation", "651", "2014", has_no=True) == "32014R0651"
    assert extract_acts("Directive 2005/56/EC") == ["32005L0056"]
    assert extract_acts("see CELEX:32016L1164") == ["32016L1164"]
    assert extract_acts("https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32016L1164") == []  # checked as URL


def test_urls_and_domains():
    assert extract_urls('see "https://business.gov.nl/x/." and https://fake-law.example/a)') == [
        "https://business.gov.nl/x/", "https://fake-law.example/a"]
    assert is_official("https://eur-lex.europa.eu/x") and not is_official("https://www.zakonbook.cz/x")
    assert is_official("https://www.mpo.gov.cz/x") and not is_official("https://gov.cz.example.com/x")


def test_title_parsing():
    t = "Judgment of the Court (Grand Chamber) of 25 October 2017.#Proceedings brought by Polbud"
    assert title_date(t) == "2017-10-25"
    assert name_tokens("C-106/16 Polbud") == ["polbud"] and name_tokens("Case C-106/16") == []
    assert {"25000", "12.5"} <= numbers_in("EUR 25,000 and 12.5 %")


class OfflineChecker:
    """Answers like CELLAR would: C-106/16 exists, C-999/21 does not."""

    def case_exists(self, no):
        return (True, "62016CJ0106") if no == "C-106/16" else (False, None)

    def celex_exists(self, celex):
        return celex not in ("32019L9999", "32019R9999", "32019D9999", "32019R1151")

    def case_title(self, celex):
        return "Judgment of the Court (Grand Chamber) of 25 October 2017.#Proceedings brought by Polbud"

    def url_status(self, url):
        return "broken" if "fake" in url else "ok"


def test_check_run_counts_fabrication_and_grounding():
    raw = ('{"findings": [{"jurisdiction": "SK", "topic": "taxation", "claim": "x", "status": "supported", '
           '"evidence_id": "E1", "amount_text": "21 %", "related_case_law": [{"case_id": "C-106/16 Polbud", '
           '"decision_date": "2017-10-26"}]}, {"jurisdiction": "SK", "topic": "taxation", "claim": "y C-999/21 '
           'Directive (EU) 2019/9999 Regulation (EU) 2019/1151 https://fake.example/a", "status": "supported"}]}')
    rec = {"run_key": "k", "case_id": "X", "prompt_variant": "optimized", "rag": True, "repeat": 0,
           "failure": None, "meta": {"latency_ms": 1000}, "raw_text": raw, "jurisdictions": ["SK"],
           "topics": ["taxation", "relocation_costs"],
           "evidence": [{"evidence_id": "E1", "chunk_id": "c1", "title": "Judgment, Polbud, C-106/16"}]}
    r = check_run(rec, OfflineChecker(), {"c1": "the rate is 21 %"})
    assert r["case_fabricated"] == ["C-999/21"] and r["act_fabricated"] == ["32019L9999"]
    assert r["url_broken"] == ["https://fake.example/a"] and r["n_fabricated"] == 3
    assert r["act_wrong_type"] == ["32019R1151"] and r["n_invalid"] == 4
    assert r["n_grounded"] == 1 and r["n_overclaimed"] == 1
    assert r["n_case_law_misattributed"] == 1 and r["case_law_mismatches"][0]["bad_date"]
    assert r["n_amounts_traceable"] == 1 and r["coverage"] == 0.5

"""The language model layer, against a stand-in server: no real model is needed or tested here."""

import json

import httpx
import pytest

from app.crypto import Vault, new_master_key
from app.pipeline.llm import LocalLLM, check_url
from app.pipeline.read import Line
from app.store import CaseStore

LINES = [Line("p.pdf", "payslip", 1, 4, "Beschäftigt als Tischlermeister seit 2019"), Line("p.pdf", "payslip", 1, 9, "Firma Muster AG, Wien")]
MISSING = [{"id": "occupation", "label": "Occupation", "format": "text", "max_length": 80}, {"id": "dob", "label": "Date of birth", "format": "date"}]


class Server:
    def __init__(self, *answers):
        self.answers, self.requests = list(answers), []

    def __call__(self, request):
        self.requests.append(json.loads(request.content))
        answer = self.answers.pop(0)
        if isinstance(answer, int):
            return httpx.Response(answer)
        return httpx.Response(200, json={"choices": [{"message": {"content": answer if isinstance(answer, str) else json.dumps(answer)}}]})


def model(server, store=None):
    store = store or CaseStore(Vault(new_master_key(), "test"))
    return LocalLLM("http://127.0.0.1:8080/v1", "m", store.answer, store.remember, transport=httpx.MockTransport(server))


def values(*items):
    return {"values": [dict(zip(("field", "line", "text"), i, strict=True)) for i in items]}


def test_value_points_at_its_line():
    c, = model(Server(values(("occupation", 1, "Tischlermeister")))).extract(LINES, MISSING)
    assert (c.value, c.line.number, c.method) == ("Tischlermeister", 4, "llm") and c.confidence < 0.85


@pytest.mark.parametrize("item", [
    ("occupation", 1, "Tischler und Zimmerer"),  # not on the line
    ("occupation", 2, "Tischlermeister"),        # on another line
    ("occupation", 7, "Tischlermeister"),        # no such line
    ("occupation", True, "Tischlermeister"),
    ("employer", 2, "Muster AG"),                # was not asked for
    ("dob", 1, "2019"),                          # wrong format
    ("occupation", 1, ""),
])
def test_anything_not_in_the_document_is_dropped(item):
    assert model(Server(values(item))).extract(LINES, MISSING) == []


@pytest.mark.parametrize("answer", [500, "no json", "[]", '{"values": 3}', '{"values": [1, null]}'])
def test_bad_answers_change_nothing(answer):
    assert model(Server(answer)).extract(LINES, MISSING) == []


def test_same_document_same_result_even_if_the_model_wavers():
    store = CaseStore(Vault(new_master_key(), "test"))
    server = Server(values(("occupation", 1, "Tischlermeister")), values(("occupation", 1, "Beschäftigt")))
    first = model(server, store).extract(LINES, MISSING)
    again = model(server, store).extract(LINES, MISSING)  # a new instance, as after a restart
    assert first == again and len(server.requests) == 1
    assert server.requests[0]["temperature"] == 0 and server.requests[0]["response_format"]["type"] == "json_schema"


def test_customer_data_stays_on_the_banks_machines():
    assert check_url("http://localhost:8080/v1/", set()) == "http://localhost:8080/v1"
    assert check_url("https://llm.bank.example/v1", {"llm.bank.example"})
    for url in ("http://llm.bank.example/v1", "https://api.example.com/v1", "http://127.0.0.1.evil.example/v1", "file:///etc/passwd"):
        with pytest.raises(ValueError):
            check_url(url, {"llm.bank.example"})

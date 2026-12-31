"""Read frozen editions in one snapshot and keep the stored bytes unchanged."""
from contextlib import closing
import json
import sqlite3

import pytest

from dynamis_science import data_root, researchstore
from dynamis_science.lab.response import Refusal
from dynamis_science.lab.studio.archive import reports


def test_historical_versions_and_changed_revisions(tmp_path,monkeypatch):
    monkeypatch.setattr(data_root,"data_root",lambda:tmp_path)
    folder = tmp_path/"research"
    folder.mkdir()
    archive = folder/"research.db"
    with closing(sqlite3.connect(archive)) as db:
        db.execute("CREATE TABLE report_versions(entity_id TEXT, version INTEGER, status TEXT, content_hash TEXT, document TEXT, created_at TEXT)")
        for version, title in enumerate(("Initial draft","Revised draft"),1):
            frozen = dict(study_id="s",title=title, data_revision=2**58+version)
            if version==2:
                frozen["note"] = None
            sha = researchstore._digest(frozen)
            doc = json.dumps(dict(version=version,entity_id="s",status="FROZEN",content_hash=sha,frozen_content=frozen))
            db.execute("INSERT INTO report_versions VALUES ('s',?,'FROZEN',?,?,'2026-01-01')",(version,sha,doc))
        db.commit()
    before = archive.read_bytes()
    second,first = reports({})["items"]
    shown = reports(dict(identity=second))
    assert shown["document"]==doc
    option, = shown["alternatives"]
    assert option["content_hash"]==first["content_hash"]
    rows = reports(dict(identity=second,compare=option))["changes"]
    assert rows == [dict(field="data_revision",selected=str(2**58+2),compared=str(2**58+1)),
                    dict(field="note",selected="null",compared=None),
                    dict(field="title",selected='"Revised draft"',compared='"Initial draft"')]
    for wrong in (second,None,first|dict(version=True),first|dict(entity_id="elsewhere"),first|dict(content_hash="wrong")):
        with pytest.raises(Refusal):
            reports(dict(identity=second,compare=wrong))
    assert archive.read_bytes()==before
    with closing(sqlite3.connect(archive)) as db:
        db.execute("UPDATE report_versions SET document=replace(document,'Initial draft','Different') WHERE version=1")
        db.commit()
    with pytest.raises(Refusal,match="verified"):
        reports(dict(identity=second,compare=first))

import pytest

from dynamis_science.lab.store import Workspace


def test_integrity_progress_and_cancellation_during_blob_read(tmp_path):
    workspace = Workspace(tmp_path/"audit")
    digest = workspace.put_blob(b"a"*(3*1024**2))
    workspace.put("sheet", {"tables":{"data":digest}})
    receipts = []
    def stop(progress):
        receipts.append(progress)
        if receipts.count(.5)==3:
            raise InterruptedError
    with pytest.raises(InterruptedError):
        workspace.verify(stop)
    assert 1. not in receipts
    receipts.clear()
    result = workspace.verify(receipts.append)
    assert receipts == sorted(receipts) and receipts[-1]==1.
    assert result == dict(sqlite="ok",objects=1,files=1,damaged=[],missing=[])
    path = workspace.folder/"blobs"/digest
    path.write_bytes(b"bad")
    assert workspace.verify()["damaged"]==[digest]
    path.unlink()
    assert workspace.verify()["missing"]==[digest]

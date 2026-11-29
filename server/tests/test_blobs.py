from app.storage.blobs import age_file, blob_path, purge_orphans, read_blob, write_blob


def test_images_are_stored_by_hash(tmp_path) -> None:  # type: ignore[no-untyped-def]
    sha = write_blob(tmp_path, b"jpeg-bytes")
    assert write_blob(tmp_path, b"jpeg-bytes") == sha
    assert read_blob(tmp_path, sha) == b"jpeg-bytes"
    assert blob_path(tmp_path, sha).is_file()


def test_old_unreferenced_blobs_are_removed(tmp_path) -> None:  # type: ignore[no-untyped-def]
    keep = write_blob(tmp_path, b"keep")
    drop = write_blob(tmp_path, b"drop")
    age_file(blob_path(tmp_path, drop), seconds=7200)
    age_file(blob_path(tmp_path, keep), seconds=7200)
    assert purge_orphans(tmp_path, {keep}) == 1
    assert blob_path(tmp_path, keep).is_file()
    assert not blob_path(tmp_path, drop).exists()

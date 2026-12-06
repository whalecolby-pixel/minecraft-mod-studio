from modstudio.core.git_snapshots import Snapshots


def test_checkpoint_and_revert(tmp_path):
    (tmp_path / "a.txt").write_text("one")
    snaps = Snapshots(tmp_path)
    assert snaps.save_checkpoint("first")
    assert snaps.save_checkpoint() is None  # nothing changed

    (tmp_path / "a.txt").write_text("two")
    (tmp_path / "new.txt").write_text("scratch")
    snaps.revert_to_last_checkpoint()
    assert (tmp_path / "a.txt").read_text() == "one"
    assert not (tmp_path / "new.txt").exists()


def test_revert_to_working_keeps_history(tmp_path):
    (tmp_path / "a.txt").write_text("good")
    snaps = Snapshots(tmp_path)
    snaps.save_checkpoint("start")
    working = snaps.mark_working()

    (tmp_path / "a.txt").write_text("broken")
    (tmp_path / "extra.txt").write_text("added later")
    snaps.save_checkpoint("experiment")

    assert snaps.revert_to_last_working() == working
    assert (tmp_path / "a.txt").read_text() == "good"
    assert not (tmp_path / "extra.txt").exists()
    messages = [c.message for c in snaps.history()]
    assert "experiment" in messages  # later checkpoint still in history
    assert messages[0].startswith("Revert to working build")

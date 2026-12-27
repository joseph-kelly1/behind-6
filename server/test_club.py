from pathlib import Path

from server.club import ClubHub
from server.store import Store
from server.vision_bridge import process_sample_dir


def make_hub(tmp_path: Path) -> ClubHub:
    data = tmp_path / "data"
    store = Store(data, sample_dir=process_sample_dir())
    return ClubHub(data, store, sample_dir=process_sample_dir())


def test_first_setup_keeps_local_project_and_isolates_later_clubs(tmp_path: Path):
    hub = make_hub(tmp_path)
    local = hub.local_store.get_project()
    local_name = local["name"]
    local_revision = local["revision"]
    video_id = local["sets"][0]["videoId"]
    club, owner = hub.setup_first_club("Harbor", "Alex", "password1")
    assert hub.mode() == "club"
    adopted = hub.store_for_club(club["id"]).get_project()
    assert adopted["name"] == local_name
    assert adopted["revision"] == local_revision
    assert adopted["sets"][0]["videoId"] == video_id
    playback = hub.store_for_club(club["id"]).playback_path(video_id)
    assert playback is not None and playback.is_file()
    other, _other_owner = hub.create_isolated_club("Lakeside", "Blair", "password2")
    other_project = hub.store_for_club(other["id"]).get_project()
    other_project["name"] = "Lakeside only"
    saved = hub.store_for_club(other["id"]).put_project(other_project)
    harbor = hub.store_for_club(club["id"]).get_project()
    assert harbor["name"] == local_name
    assert saved["name"] == "Lakeside only"
    harbor_video = harbor["sets"][0]["videoId"]
    lakeside_video = saved["sets"][0]["videoId"]
    assert harbor_video != lakeside_video
    assert hub.store_for_club(club["id"]).playback_path(lakeside_video) is None
    assert hub.store_for_club(other["id"]).playback_path(harbor_video) is None
    assert owner["role"] == "admin"


def test_club_mode_and_isolated_stores_survive_restart(tmp_path: Path):
    hub = make_hub(tmp_path)
    club, _owner = hub.setup_first_club("Harbor", "Alex", "password1")
    project = hub.store_for_club(club["id"]).get_project()
    project["name"] = "Harbor edited"
    saved = hub.store_for_club(club["id"]).put_project(project)
    restarted_local = Store(tmp_path / "data", sample_dir=process_sample_dir(), seed_sample=False)
    restarted = ClubHub(tmp_path / "data", restarted_local, sample_dir=process_sample_dir())
    assert restarted.mode() == "club"
    again = restarted.store_for_club(club["id"]).get_project()
    assert again["name"] == "Harbor edited"
    assert again["revision"] == saved["revision"]
    history = restarted.store_for_club(club["id"]).list_history()
    assert history[0]["revision"] == saved["revision"]

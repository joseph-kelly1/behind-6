from server.policy import (
    DEFAULT_CLUB_POLICY,
    LOCAL_POLICY,
    allow_suggestions,
    can_edit,
    can_export,
    can_upload,
    merge_policy,
)


def test_local_policy_keeps_every_switch_on():
    assert LOCAL_POLICY["ballDetection"] is True
    assert LOCAL_POLICY["playerExport"] is True
    assert can_edit(None, local=True)
    assert can_upload("player", DEFAULT_CLUB_POLICY, local=True)


def test_player_upload_and_export_follow_policy():
    policy = dict(DEFAULT_CLUB_POLICY)
    assert not can_upload("player", policy)
    assert not can_export("player", policy)
    assert can_upload("coach", policy)
    assert can_export("admin", policy)
    policy["playerUpload"] = True
    policy["playerExport"] = True
    assert can_upload("player", policy)
    assert can_export("player", policy)
    assert not can_edit("player")


def test_detection_and_suggestions_are_independent():
    both_on = dict(DEFAULT_CLUB_POLICY)
    assert allow_suggestions(both_on, has_file=False)
    assert allow_suggestions(both_on, has_file=True)
    detect_off = dict(DEFAULT_CLUB_POLICY)
    detect_off["ballDetection"] = False
    assert not allow_suggestions(detect_off, has_file=False)
    assert allow_suggestions(detect_off, has_file=True)
    suggest_off = dict(DEFAULT_CLUB_POLICY)
    suggest_off["rallySuggestions"] = False
    assert not allow_suggestions(suggest_off, has_file=False)
    assert not allow_suggestions(suggest_off, has_file=True)
    both_off = dict(DEFAULT_CLUB_POLICY)
    both_off["ballDetection"] = False
    both_off["rallySuggestions"] = False
    assert not allow_suggestions(both_off, has_file=False)


def test_merge_policy_rejects_unknown_or_non_boolean_fields():
    merged = merge_policy(DEFAULT_CLUB_POLICY, {"ballDetection": False})
    assert merged["ballDetection"] is False
    assert merged["rallySuggestions"] is True
    try:
        merge_policy(DEFAULT_CLUB_POLICY, {"ballDetection": "no"})
        raise AssertionError("non boolean should fail")
    except ValueError:
        pass
    try:
        merge_policy(DEFAULT_CLUB_POLICY, {"paidModels": True})
        raise AssertionError("unknown field should fail")
    except ValueError:
        pass

from src.account_deletion import DeletionRequest, WorkOrder, decide_deletion


def test_deletion_is_ready_after_remote_controls_and_work_orders_are_recorded() -> None:
    request = DeletionRequest(
        user_id="tech-7",
        account_key_id="key-7",
        work_orders=(WorkOrder("wo-7", "dispatched", "follow-up pending", ()),),
    )

    result = decide_deletion(request, revoked_sessions=2)

    assert result.ready_for_local_erasure is True
    assert result.sessions_revoked == 2
    assert result.account_key_revoked is True
    assert result.work_orders_archived == 1

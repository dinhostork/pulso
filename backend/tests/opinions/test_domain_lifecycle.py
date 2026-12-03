from opinions.domain.lifecycle import (
    CONTENT_TRANSITIONS,
    POSITION_TRANSITIONS,
    ContentState,
    PositionState,
)


def test_content_lifecycle_does_not_restore_erased_text():
    assert CONTENT_TRANSITIONS == {
        ContentState.PUBLISHED: {ContentState.REMOVED, ContentState.DELETED},
        ContentState.REMOVED: {ContentState.PUBLISHED, ContentState.DELETED},
        ContentState.DELETED: set(),
    }


def test_position_lifecycle_can_reinstate_or_redeclare():
    assert POSITION_TRANSITIONS == {
        PositionState.ACTIVE: {PositionState.SUSPENDED, PositionState.WITHDRAWN},
        PositionState.SUSPENDED: {PositionState.ACTIVE, PositionState.WITHDRAWN},
        PositionState.WITHDRAWN: {PositionState.ACTIVE},
    }

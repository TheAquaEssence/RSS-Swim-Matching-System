"""Payload checks shared by live solver reads and restart recovery."""


def is_successful_result(result: object) -> bool:
    return (
        isinstance(result, dict)
        and result.get("ok") is True
        and isinstance(result.get("result_files"), dict)
        and isinstance(result.get("matches"), list)
        and isinstance(result.get("unassigned"), list)
    )

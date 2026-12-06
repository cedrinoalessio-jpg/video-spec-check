import sys
from asyncio import proactor_events

import pytest

from video_spec_check import proactor_fix


def test_apply_is_limited_to_windows_python_312():
    active = proactor_fix.apply()
    assert active is (sys.platform == "win32" and sys.version_info[:2] == (3, 12))


@pytest.mark.skipif(sys.platform != "win32" or sys.version_info[:2] != (3, 12), reason="Windows + Python 3.12 only")
def test_apply_replaces_the_method_once():
    transport = proactor_events._ProactorBasePipeTransport
    try:
        assert proactor_fix.apply() and proactor_fix.apply()
        assert transport._call_connection_lost is proactor_fix._call_connection_lost
    finally:
        transport._call_connection_lost = proactor_fix.ORIGINAL

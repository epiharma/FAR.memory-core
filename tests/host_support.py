from far_clock import AgentClock, ClockSnapshot, ClockState, ManualTimeSource


def restore_memory(memory, owner, data, **kwargs):
    """Test host only. Caller must quiesce consumers; never used by Memory."""
    if owner.state is not ClockState.PAUSED:
        raise RuntimeError("pause the authoritative clock before host restoration")
    previous = owner.snapshot()
    from far_memory_core.snapshot import decode

    staged = decode(data)
    try:
        owner.restore(ClockSnapshot(1, staged.timeline_id, staged.clock))
        memory.restore_snapshot(data, **kwargs)
    except BaseException:
        owner.restore(previous)
        raise


def fresh_memory(config, data):
    from far_memory_core import Memory
    from far_memory_core.snapshot import decode

    owner = AgentClock(ManualTimeSource())
    staged = decode(data)
    owner.restore(ClockSnapshot(1, staged.timeline_id, staged.clock))
    memory = Memory(config, owner.view)
    memory.restore_snapshot(data)
    return memory

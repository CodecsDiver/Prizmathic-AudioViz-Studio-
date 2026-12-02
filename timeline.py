"""Looks and the timeline: named snapshots of settings, placed at moments of the song.

A look is {"name": "Drop", "values": {"RING_1_HUE": 40, "SPEED": 2.5, ...}} (only live settings).
A marker is {"time": 32.0, "look": "Drop", "transition": "fade" | "cut" | "flash", "length": 0.5}.
At any moment the timeline answers: which values does the current section's look set, and how
far through its transition are we? The same answer live and in export, because it only depends on time.
"""

TRANSITIONS = ("cut", "fade", "flash")
DEFAULT_TRANSITION_LENGTH = 0.5   # seconds


def sorted_markers(markers):
    """Markers in time order (the stored list may be in any order)."""
    return sorted(markers, key=lambda marker: marker["time"])


def blend_values(from_values, to_values, progress):
    """Settings part-way from one look to another (settings only in one look snap to it)."""
    blended = dict(from_values)
    for name, target in to_values.items():
        start = from_values.get(name, target)
        blended[name] = start + (target - start) * progress
    return blended


def timeline_state(seconds, markers, looks, base_values):
    """(values the timeline sets right now, flash amount 0-1, current marker index or -1).

    Before the first marker nothing is overridden. A "fade" glides from the previous section's values,
    a "flash" cuts under a white flash that fades over the marker's length, a "cut" switches instantly.
    """
    looks_by_name = {look["name"]: look.get("values", {}) for look in looks}
    ordered = sorted_markers(markers)
    current_index = -1
    for marker_index, marker in enumerate(ordered):
        if marker["time"] <= seconds:
            current_index = marker_index
    if current_index == -1:
        return {}, 0.0, -1
    marker = ordered[current_index]
    target_values = looks_by_name.get(marker.get("look", ""), {})
    length = max(0.01, float(marker.get("length", DEFAULT_TRANSITION_LENGTH)))
    progress = min(1.0, (seconds - marker["time"]) / length)
    transition = marker.get("transition", "fade")
    if transition == "fade" and progress < 1.0:
        # Where the previous section was: its look over the plain slider values
        previous_values = dict(base_values)
        if current_index > 0:
            previous_values.update(looks_by_name.get(ordered[current_index - 1].get("look", ""), {}))
        names = set(target_values)
        return blend_values({name: previous_values.get(name, target_values[name]) for name in names}, target_values, progress), 0.0, current_index
    flash = (1.0 - progress) if transition == "flash" else 0.0
    return dict(target_values), flash, current_index

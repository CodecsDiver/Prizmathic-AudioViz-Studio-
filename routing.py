"""Audio routing: connects frequency slices from the wheel to a visualizer's live settings.

A slice is a named frequency range (for example "Kick", 35-120 Hz).
A route says: "this slice pushes that setting by this amount, with this much smoothing".
Each route listens in one of two modes:
- "hits":  fires on sudden rises (kicks, snares, hats) and fades fast; ignores held sounds like 808 tails
- "level": follows how loud the slice is right now (good for slow swells and color drift)
- "steps": jumps to the next of N values on every hit (color swaps on the beat, cycling shapes)
A route can also count: "every": 2 or 4 makes a hits route fire only on every 2nd or 4th hit.
Besides wheel slices, routes can listen to the beat grid: "Beat", "Every 2 beats", "Bar".
"""

DEFAULT_SLICES = [
    {"name": "Kick", "low": 35.0, "high": 120.0, "color": "#ff8a65"},
    {"name": "Bass", "low": 120.0, "high": 300.0, "color": "#ffc46b"},
    {"name": "Mids", "low": 300.0, "high": 2500.0, "color": "#7fe0b8"},
    {"name": "Highs", "low": 2500.0, "high": 12000.0, "color": "#8fb6ff"},
]

# Colors handed to new slices, in order
SLICE_COLOR_CYCLE = ["#ff8a65", "#ffc46b", "#7fe0b8", "#8fb6ff", "#d59cff", "#ff9ccf", "#9cf2ff", "#f2f29c"]

ROUTE_MODES = ("hits", "level", "steps")
BEAT_SOURCES = ("Beat", "Every 2 beats", "Bar")   # from the song's beat grid
STEP_CHOICES = (2, 3, 4, 6, 8)                    # how many values a steps route cycles through
EVERY_CHOICES = (1, 2, 4)                         # hits routes: react to every hit, every 2nd, or every 4th
DEFAULT_ROUTE_MODE = "hits"


def clamp(value, minimum, maximum):
    """Keep value inside minimum..maximum."""
    return max(minimum, min(maximum, value))


class Router:
    """Turns slice signals into setting changes, smoothing each route over time."""

    def __init__(self):
        self.smoothed_levels = {}  # route index -> smoothed signal
        self.route_levels = []     # the latest smoothed signal of every route (for the meters)

    def reset(self):
        """Forget smoothing history (new visualizer, new routes, or a seek)."""
        self.smoothed_levels = {}
        self.route_levels = []

    @staticmethod
    def push_target(final_values, ranges, live_names, route, signal):
        """Add this route's share to its target setting (signal 0-1 times amount times the setting's range)."""
        target = route.get("target", "")
        if target not in live_names or target not in final_values:
            return  # only live settings can follow the music
        minimum, maximum = ranges[target]
        final_values[target] += route.get("amount", 0.5) * signal * (maximum - minimum)

    def modulate(self, base_values, ranges, integer_names, live_names, routes, slice_signals):
        """Return the final value for every setting: the slider value plus whatever the audio adds.

        slice_signals = {"Kick": {"level": 0.4, "hits": 0.9}, ...}
        """
        final_values = dict(base_values)
        self.route_levels = []
        for route_index, route in enumerate(routes):
            mode = route.get("mode", DEFAULT_ROUTE_MODE)
            source = slice_signals.get(route.get("slice", ""), {})
            hit_count = source.get("count", 0)
            if mode == "steps":
                # Step N of the cycle (0, 1/N, 2/N, ...): snaps on every hit, no smoothing
                step_total = max(2, int(route.get("steps", 4)))
                signal = (hit_count % step_total) / step_total if hit_count > 0 else 0.0
                self.smoothed_levels[route_index] = signal
                self.route_levels.append(round(signal, 3))
                self.push_target(final_values, ranges, live_names, route, signal)
                continue
            raw_signal = source.get(mode, 0.0)
            every = max(1, int(route.get("every", 1)))
            if mode == "hits" and every > 1 and (hit_count <= 0 or (hit_count - 1) % every != 0):
                raw_signal = 0.0  # this hit isn't the 1st of its group of `every`
            previous_signal = self.smoothed_levels.get(route_index, 0.0)
            # Smoothing 0 = follow instantly, 1 = very slow.
            follow_rate = 1.0 - 0.95 * clamp(route.get("smoothing", 0.3), 0.0, 1.0)
            if raw_signal > previous_signal:
                # Hits land instantly (that's the point of a hit); levels rise twice as fast as they fall
                follow_rate = 1.0 if mode == "hits" else min(1.0, follow_rate * 2)
            signal = previous_signal + (raw_signal - previous_signal) * follow_rate
            self.smoothed_levels[route_index] = signal
            self.route_levels.append(round(signal, 3))

            self.push_target(final_values, ranges, live_names, route, signal)

        for name in final_values:
            if name in ranges:
                minimum, maximum = ranges[name]
                final_values[name] = clamp(final_values[name], min(minimum, maximum), max(minimum, maximum))
            if name in integer_names:
                final_values[name] = int(round(final_values[name]))
        return final_values

"""Pillow adapter: runs ONE Pillow (PIL) visualizer in its own hidden process and streams its frames.

Prizmathic starts this file like:  python pillow_runner.py <visualizer.py> <frame_file> <overrides_json>

Pillow has no window of its own, so a Pillow visualizer "shows" a frame in one of these ways:
1. image.show()                                  -> that image is sent to Prizmathic
2. image.save(...) for each frame                -> that image is sent (nothing is written to disk while hosted)
3. image.save(..., save_all=True, append_images) -> an animated GIF/WebP: its frames play on a loop
When the code finishes, the last picture stays on screen.
"""

from PIL import Image

from runner_common import (
    MAX_FRAME_HEIGHT, MAX_FRAME_WIDTH, FrameController, install_time_hooks,
    read_arguments, real_perf_counter, real_sleep, run_visualizer_code, virtual_clock,
)

FASTEST_FRAME_SECONDS = 1 / 60       # a loop with no sleep of its own is capped at 60 frames a second
STILL_PICTURE_REFRESH_SECONDS = 0.1  # how often a finished picture is re-sent
DEFAULT_GIF_FRAME_SECONDS = 0.1      # animated saves with no duration

last_sent = {"image": None, "time": 0.0}


def image_bytes(image):
    """The image as RGBA bytes, shrunk to fit Prizmathic's frame size if needed."""
    picture = image.convert("RGBA")
    if picture.width > MAX_FRAME_WIDTH or picture.height > MAX_FRAME_HEIGHT:
        scale = min(MAX_FRAME_WIDTH / picture.width, MAX_FRAME_HEIGHT / picture.height)
        picture = picture.resize((max(1, int(picture.width * scale)), max(1, int(picture.height * scale))))
    return picture.width, picture.height, picture.tobytes()


def send_image(controller, image):
    """Hand one picture to Prizmathic, keeping loops with no sleep of their own to 60 frames a second."""
    width, height, pixel_bytes = image_bytes(image)
    if not virtual_clock.export_mode:
        time_left = FASTEST_FRAME_SECONDS / max(virtual_clock.speed, 0.01) - (real_perf_counter() - last_sent["time"])
        if time_left > 0:
            real_sleep(time_left)
    last_sent["image"] = image.copy()
    last_sent["time"] = real_perf_counter()
    controller.on_frame_finished(width, height, pixel_bytes)


def play_animation(controller, frames, durations):
    """Loop an animated save's frames forever at their own timing (never returns; Prizmathic stops the process)."""
    while True:
        for frame, seconds in zip(frames, durations):
            shown_at = virtual_clock.now()
            send_image(controller, frame)
            if virtual_clock.export_mode:
                # Export: repeat this frame until the video's clock has moved on by its duration
                while virtual_clock.now() < shown_at + seconds - 1e-6:
                    send_image(controller, frame)
            else:
                virtual_clock.sleep(seconds)


def hold_last_picture(controller):
    """Keep showing the last picture after the code finishes (never returns)."""
    while True:
        width, height, pixel_bytes = image_bytes(last_sent["image"])
        controller.on_frame_finished(width, height, pixel_bytes)
        if not virtual_clock.export_mode:
            real_sleep(STILL_PICTURE_REFRESH_SECONDS)


def install_pillow_hooks(controller):
    """Swap Image.show() and Image.save() so pictures reach Prizmathic instead of a viewer or the disk."""

    def hooked_show(image, *arguments, **keyword_arguments):
        send_image(controller, image)

    def hooked_save(image, file_target, *arguments, **keyword_arguments):
        if keyword_arguments.get("save_all") and keyword_arguments.get("append_images"):
            # An animated file: every frame, each shown for its own duration (milliseconds in Pillow)
            frames = [image] + list(keyword_arguments["append_images"])
            duration = keyword_arguments.get("duration", DEFAULT_GIF_FRAME_SECONDS * 1000)
            durations = list(duration) if isinstance(duration, (list, tuple)) else [duration] * len(frames)
            play_animation(controller, frames, [max(0.01, milliseconds / 1000) for milliseconds in durations])
        send_image(controller, image)

    Image.Image.show = hooked_show
    Image.Image.save = hooked_save


if __name__ == "__main__":
    visualizer_path, frame_file_path, overrides = read_arguments()
    frame_controller = FrameController(frame_file_path)
    install_time_hooks()
    install_pillow_hooks(frame_controller)
    frame_controller.start_listening()
    run_visualizer_code(visualizer_path, overrides, frame_controller)
    if last_sent["image"] is not None:
        hold_last_picture(frame_controller)

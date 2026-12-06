"""Bir yol boyunca kamera kareleri alir: tunelin basini/sonunu gozle dogrulamak icin."""
import queue
import time
from pathlib import Path

import carla

from carla_utils import connect, load_town03

ROAD_ID, LANE_ID = 65, -1
S_VALUES = [0, 5, 10, 15, 20, 25, 175, 182, 188, 195]
OUT = Path("data/tunnel")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    world = load_town03(connect())
    carla_map = world.get_map()

    bp = world.get_blueprint_library().find("sensor.camera.rgb")
    bp.set_attribute("image_size_x", "640")
    bp.set_attribute("image_size_y", "360")
    cam = world.spawn_actor(bp, carla.Transform(carla.Location(z=50.0)))
    frames = queue.Queue()
    cam.listen(frames.put)

    try:
        for s in S_VALUES:
            wp = carla_map.get_waypoint_xodr(ROAD_ID, LANE_ID, float(s))
            if wp is None:
                print(f"s={s}: waypoint yok")
                continue
            tf = wp.transform
            tf.location.z += 1.6
            tf.rotation.pitch = 25.0
            cam.set_transform(tf)
            time.sleep(1.5)                 # kamera yerlessin, pozlama otursun
            while not frames.empty():       # eski kareleri at
                frames.get()
            image = frames.get(timeout=30.0)
            path = OUT / f"up_s{s:03d}.png"
            image.save_to_disk(str(path))
            loc = tf.location
            print(f"s={s:3d}  x={loc.x:7.1f} y={loc.y:7.1f}  ->  {path}")
    finally:
        cam.stop()
        cam.destroy()


if __name__ == "__main__":
    main()

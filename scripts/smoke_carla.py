"""CARLA'ya baglanir, Town03'u katmanli yukler, bir kamera karesi kaydeder."""
import queue
import time

import carla

KATMANLAR = [
    carla.MapLayer.Ground, carla.MapLayer.Walls, carla.MapLayer.Buildings,
    carla.MapLayer.Decals, carla.MapLayer.StreetLights, carla.MapLayer.Props,
    carla.MapLayer.Foliage,
]

client = carla.Client("localhost", 2000)
client.set_timeout(120.0)
print("Sunucu:", client.get_server_version())

world = client.load_world("Town03_Opt", map_layers=carla.MapLayer.NONE)
for katman in KATMANLAR:
    world.load_map_layer(katman)
    time.sleep(2.0)
print("Harita:", world.get_map().name)

bp = world.get_blueprint_library().find("sensor.camera.rgb")
bp.set_attribute("image_size_x", "1280")
bp.set_attribute("image_size_y", "720")
nokta = world.get_map().get_spawn_points()[0]
nokta.location.z += 2.0
kamera = world.spawn_actor(bp, nokta)

kareler = queue.Queue()
kamera.listen(kareler.put)
try:
    kare = kareler.get(timeout=30.0)
    kare.save_to_disk("data/duman_kare.png")
    print("Kare kaydedildi: data/duman_kare.png")
finally:
    kamera.destroy()

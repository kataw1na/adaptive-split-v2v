"""Tunel senaryosunu kaydeder: ego + relay arac, RGB + instance segmentation, konumlar."""
import argparse
import csv
import json
import math
import queue
import random
import time
from datetime import datetime
from pathlib import Path

import carla

from carla_utils import connect, load_town03

TUNNEL_ROAD, TUNNEL_LANE = 65, -1
TUNNEL_S0, TUNNEL_S1 = 28.0, 190.0
FPS = 20
IMG_W, IMG_H, FOV = 1280, 720, 90
CAM_TF = carla.Transform(carla.Location(x=1.5, z=1.7))
TM_PORT = 8000
STEP_M = 2.0


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--speed", type=float, default=30.0, help="km/s")
    p.add_argument("--relay-gap", type=float, default=100.0, help="m")
    p.add_argument("--vehicles", type=int, default=30)
    p.add_argument("--walkers", type=int, default=20)
    p.add_argument("--before", type=float, default=170.0, help="tunelden once, m")
    p.add_argument("--after", type=float, default=80.0, help="tunelden sonra, m")
    p.add_argument("--max-frames", type=int, default=2400)
    p.add_argument("--force", action="store_true", help="var olan kaydin ustune yaz")
    return p.parse_args()


def yaw_diff(a, b):
    return abs((a - b + 180.0) % 360.0 - 180.0)


def pick_straight(cands, ref):
    return min(cands, key=lambda w: yaw_diff(w.transform.rotation.yaw,
                                             ref.transform.rotation.yaw))


def build_route(cmap, before_m, after_m):
    entry = cmap.get_waypoint_xodr(TUNNEL_ROAD, TUNNEL_LANE, TUNNEL_S0)
    if entry is None:
        raise RuntimeError("Tunel giris waypoint'i bulunamadi")
    back = [entry]
    for _ in range(int(before_m / STEP_M)):
        prev = back[-1].previous(STEP_M)
        if not prev:
            break
        back.append(pick_straight(prev, back[-1]))
    back.reverse()
    fwd = [entry]
    for _ in range(int((TUNNEL_S1 - TUNNEL_S0 + after_m) / STEP_M)):
        nxt = fwd[-1].next(STEP_M)
        if not nxt:
            break
        fwd.append(pick_straight(nxt, fwd[-1]))
    return back + fwd[1:]


def tunnel_state(cmap, loc):
    wp = cmap.get_waypoint(loc)
    inside = wp.road_id == TUNNEL_ROAD and TUNNEL_S0 <= wp.s <= TUNNEL_S1
    return inside, wp


def speed_kmh(actor):
    v = actor.get_velocity()
    return 3.6 * math.sqrt(v.x ** 2 + v.y ** 2 + v.z ** 2)


def clear_actors(client, world):
    prefixes = ("vehicle.", "walker.", "sensor.", "controller.")
    ids = [a.id for a in world.get_actors() if a.type_id.startswith(prefixes)]
    if ids:
        client.apply_batch_sync([carla.command.DestroyActor(i) for i in ids])
        print(f"Onceki calismadan kalan {len(ids)} aktor silindi")


def set_route_lights(world, route):
    """Rotanin gectigi yollardaki isiklari yesil, digerlerini kirmizi dondurur."""
    route_roads = {w.road_id for w in route}
    green = 0
    for tl in world.get_actors().filter("traffic.traffic_light"):
        on_route = any(w.road_id in route_roads for w in tl.get_affected_lane_waypoints())
        if on_route:
            tl.set_state(carla.TrafficLightState.Green)
            green += 1
        else:
            tl.set_state(carla.TrafficLightState.Red)
    world.freeze_all_traffic_lights(True)
    return green


def find_bp(lib, names):
    for n in names:
        found = lib.filter(n)
        if len(found) > 0:
            return found[0]
    raise RuntimeError(f"Blueprint bulunamadi: {names}")


def spawn_on(world, bp, wp):
    tf = wp.transform
    tf.location.z += 0.5
    actor = world.try_spawn_actor(bp, tf)
    if actor is None:
        raise RuntimeError(f"Spawn basarisiz: {tf.location}")
    return actor


def spawn_vehicles(world, cmap, n, route, rng, keep_clear):
    bps = list(world.get_blueprint_library().filter("vehicle.*"))
    samples = [w.transform.location for w in route[::10]]
    pts = [p for p in cmap.get_spawn_points()
           if all(p.location.distance(k) > 15.0 for k in keep_clear)]
    pts.sort(key=lambda p: min(p.location.distance(s) for s in samples))
    pts = pts[:n * 2]
    rng.shuffle(pts)    
    vehicles = []
    for p in pts:
        if len(vehicles) >= n:
            break
        bp = rng.choice(bps)
        if bp.has_attribute("color"):
            bp.set_attribute("color", rng.choice(bp.get_attribute("color").recommended_values))
        bp.set_attribute("role_name", "autopilot")
        v = world.try_spawn_actor(bp, p)
        if v is not None:
            v.set_autopilot(True, TM_PORT)
            vehicles.append(v)
    return vehicles


def spawn_walkers(world, n, route, rng, radius=60.0):
    lib = world.get_blueprint_library()
    bps = list(lib.filter("walker.pedestrian.*"))
    ctrl_bp = lib.find("controller.ai.walker")
    samples = [w.transform.location for w in route[::10]]
    walkers, tries = [], 0
    while len(walkers) < n and tries < n * 50:
        tries += 1
        loc = world.get_random_location_from_navigation()
        if loc is None or min(loc.distance(s) for s in samples) > radius:
            continue
        bp = rng.choice(bps)
        if bp.has_attribute("is_invincible"):
            bp.set_attribute("is_invincible", "false")
        w = world.try_spawn_actor(bp, carla.Transform(loc + carla.Location(z=1.0)))
        if w is not None:
            walkers.append(w)
    world.tick()
    controllers = [world.spawn_actor(ctrl_bp, carla.Transform(), attach_to=w) for w in walkers]
    world.tick()
    for c in controllers:
        c.start()
        c.go_to_location(world.get_random_location_from_navigation())
        c.set_max_speed(1.0 + rng.random())
    return walkers, controllers


def make_camera(world, kind, parent):
    bp = world.get_blueprint_library().find(kind)
    bp.set_attribute("image_size_x", str(IMG_W))
    bp.set_attribute("image_size_y", str(IMG_H))
    bp.set_attribute("fov", str(FOV))
    cam = world.spawn_actor(bp, CAM_TF, attach_to=parent)
    q = queue.Queue()
    cam.listen(q.put)
    return cam, q


def get_frame(q, frame, timeout=10.0):
    while True:
        img = q.get(timeout=timeout)
        if img.frame == frame:
            return img


def main():
    args = parse_args()
    out = Path(f"data/recordings/tunnel_s{args.seed}")
    if out.exists() and any(out.iterdir()) and not args.force:
        raise SystemExit(f"{out} zaten var. Ustune yazmak icin --force")
    (out / "ego/rgb").mkdir(parents=True, exist_ok=True)
    (out / "ego/inst").mkdir(parents=True, exist_ok=True)

    rng = random.Random(args.seed)
    client = connect()
    world = load_town03(client)
    cmap = world.get_map()
    clear_actors(client, world)

    tm = client.get_trafficmanager(TM_PORT)
    original = world.get_settings()
    settings = world.get_settings()
    settings.synchronous_mode = True
    settings.fixed_delta_seconds = 1.0 / FPS
    world.apply_settings(settings)
    tm.set_synchronous_mode(True)
    tm.set_random_device_seed(args.seed)
    world.set_pedestrians_seed(args.seed)

    actors, controllers, sensors = [], [], []
    try:
        route = build_route(cmap, args.before, args.after)
        relay_idx = min(int(args.relay_gap / STEP_M), len(route) - 20)
        end_loc = route[-1].transform.location
        print(f"Rota: {len(route) * STEP_M:.0f} m, {len(route)} nokta")
        n_green = set_route_lights(world, route)
        print(f"Isiklar: rotada {n_green} yesil, digerleri kirmizi (donduruldu)")

        lib = world.get_blueprint_library()
        car = find_bp(lib, ["vehicle.lincoln.mkz_2020", "vehicle.tesla.model3"])
        car.set_attribute("role_name", "ego")
        ego = spawn_on(world, car, route[0])
        car.set_attribute("role_name", "relay")
        relay = spawn_on(world, car, route[relay_idx])
        actors += [ego, relay]

        keep = [route[0].transform.location, route[relay_idx].transform.location]
        vehicles = spawn_vehicles(world, cmap, args.vehicles, route, rng, keep)
        walkers, controllers = spawn_walkers(world, args.walkers, route, rng)
        actors += vehicles + walkers
        print(f"Trafik: {len(vehicles)} arac, {len(walkers)} yaya")

        for _ in range(40):
            world.tick()

        for actor, path in ((ego, route), (relay, route[relay_idx:])):
            actor.set_autopilot(True, TM_PORT)
            tm.set_path(actor, [w.transform.location for w in path[::3]])
            tm.set_desired_speed(actor, args.speed)
            tm.ignore_lights_percentage(actor, 100)
            tm.auto_lane_change(actor, False)

        rgb_cam, q_rgb = make_camera(world, "sensor.camera.rgb", ego)
        inst_cam, q_inst = make_camera(world, "sensor.camera.instance_segmentation", ego)
        sensors += [rgb_cam, inst_cam]

        meta = {
            "created": datetime.now().isoformat(timespec="seconds"),
            "carla_version": client.get_server_version(),
            "map": cmap.name, "fps": FPS, "width": IMG_W, "height": IMG_H, "fov": FOV,
            "camera": {"x": 1.5, "y": 0.0, "z": 1.7},
            "seed": args.seed, "speed_kmh": args.speed, "relay_gap_m": args.relay_gap,
            "vehicles": len(vehicles), "walkers": len(walkers),
            "traffic_lights": "route green, others red, frozen",
            "tunnel": {"road_id": TUNNEL_ROAD, "lane_id": TUNNEL_LANE,
                       "s0": TUNNEL_S0, "s1": TUNNEL_S1},
            "route_m": len(route) * STEP_M,
        }

        f = open(out / "poses.csv", "w", newline="")
        w = csv.writer(f)
        w.writerow(["frame", "sim_time",
                    "ego_x", "ego_y", "ego_z", "ego_yaw", "ego_kmh",
                    "ego_road", "ego_lane", "ego_s", "ego_in_tunnel",
                    "relay_x", "relay_y", "relay_z", "relay_yaw", "relay_kmh",
                    "relay_in_tunnel", "gap_m"])

        entry_f = exit_f = None
        stuck, t0, n = 0, time.time(), 0
        for i in range(args.max_frames):
            frame = world.tick()
            rgb = get_frame(q_rgb, frame)
            inst = get_frame(q_inst, frame)
            rgb.save_to_disk(str(out / f"ego/rgb/{i:06d}.png"))
            inst.save_to_disk(str(out / f"ego/inst/{i:06d}.png"))

            et, rt = ego.get_transform(), relay.get_transform()
            e_in, e_wp = tunnel_state(cmap, et.location)
            r_in, _ = tunnel_state(cmap, rt.location)
            e_v, r_v = speed_kmh(ego), speed_kmh(relay)
            if e_in and entry_f is None:
                entry_f = i
            if entry_f is not None and not e_in and exit_f is None:
                exit_f = i
            w.writerow([i, round(rgb.timestamp, 3),
                        round(et.location.x, 2), round(et.location.y, 2),
                        round(et.location.z, 2), round(et.rotation.yaw, 1), round(e_v, 1),
                        e_wp.road_id, e_wp.lane_id, round(e_wp.s, 1), int(e_in),
                        round(rt.location.x, 2), round(rt.location.y, 2),
                        round(rt.location.z, 2), round(rt.rotation.yaw, 1), round(r_v, 1),
                        int(r_in), round(et.location.distance(rt.location), 1)])
            n = i + 1

            if i % 100 == 0:
                print(f"kare {i:5d}  ego {e_v:4.1f} km/s  tunel={int(e_in)}  "
                      f"relay tunel={int(r_in)}  aralik {et.location.distance(rt.location):5.1f} m")
            stuck = stuck + 1 if e_v < 1.0 else 0
            if stuck > 200:
                print("UYARI: ego 10 s'dir duruyor, kayit kesildi")
                break
            if et.location.distance(end_loc) < 5.0:
                break
        f.close()

        meta.update({"frames": n, "tunnel_entry_frame": entry_f, "tunnel_exit_frame": exit_f})
        (out / "meta.json").write_text(json.dumps(meta, indent=2))
        size_gb = sum(p.stat().st_size for p in out.rglob("*") if p.is_file()) / 1e9
        print(f"\nBitti: {n} kare, {time.time() - t0:.0f} s gercek sure, {size_gb:.2f} GB")
        print(f"Tunel giris karesi: {entry_f}, cikis karesi: {exit_f}")
        print(f"Kayit: {out}")
    finally:
        for s in sensors:
            s.stop()
        for c in controllers:
            c.stop()
        ids = [a.id for a in sensors + controllers + actors]
        if ids:
            client.apply_batch_sync([carla.command.DestroyActor(i) for i in ids])
        world.freeze_all_traffic_lights(False)
        world.reset_all_traffic_lights()
        tm.set_synchronous_mode(False)
        world.apply_settings(original)


if __name__ == "__main__":
    main()

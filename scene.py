"""Procedural instant camera, film geometry, lighting and continuous print animation."""

import math
import os
from pathlib import Path

import moderngl as gl
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from native import IS_MAC

ASSETS = Path(__file__).resolve().parent / "assets"
WIDTH, HEIGHT = 1080, 1920


FIRST_PRINT = 1.38
PRINT_INTERVAL = 3.2


def make_renderer(ctx, count, load_photo, motion):
    sample = min(4, ctx.max_samples)
    color = ctx.renderbuffer((WIDTH, HEIGHT), components=4, samples=sample)
    fbo = ctx.framebuffer(
        [color], ctx.depth_renderbuffer((WIDTH, HEIGHT), samples=sample)
    )
    read = ctx.simple_framebuffer((WIDTH, HEIGHT), components=4)
    vs = (ASSETS / "scene.vert").read_text(encoding="utf-8")
    fs = (ASSETS / "scene.frag").read_text(encoding="utf-8")
    prog = ctx.program(vertex_shader=vs, fragment_shader=fs)
    bvs = (ASSETS / "studio.vert").read_text(encoding="utf-8")
    bfs = (ASSETS / "studio.frag").read_text(encoding="utf-8")
    bg = ctx.program(vertex_shader=bvs, fragment_shader=bfs)
    bgvao = ctx.vertex_array(
        bg,
        [
            (
                ctx.buffer(np.array([[-1, -1], [3, -1], [-1, 3]], "f4").tobytes()),
                "2f",
                "p",
            )
        ],
    )

    def tex(im):
        t = ctx.texture(im.size, len(im.getbands()), im.tobytes())
        t.build_mipmaps()
        t.filter = (gl.LINEAR_MIPMAP_LINEAR, gl.LINEAR)
        t.repeat_x = t.repeat_y = False
        return t

    prog["depthMap"].value = 3
    prog["photo"].value = 0
    prog["letters"].value = 1

    def label(total, lines):
        im = Image.new("RGBA", total, (0, 0, 0, 0))
        draw = ImageDraw.Draw(im)
        for word, point, px, ink, bold in lines:
            try:
                if IS_MAC:
                    font_file = Path("/System/Library/Fonts/Supplemental") / (
                        "Arial Bold.ttf" if bold else "Courier New.ttf"
                    )
                else:
                    font_file = (
                        Path(os.environ.get("WINDIR", "C:/Windows"))
                        / "Fonts"
                        / ("arialbd.ttf" if bold else "consola.ttf")
                    )
                font = ImageFont.truetype(str(font_file), px)
            except OSError:
                font = ImageFont.load_default(size=px)
            draw.text(point, word, font=font, fill=ink, anchor="lm")
        return tex(im)

    brand = label(
        (720, 200),
        [
            ("FORMA", (6, 67), 114, (42, 39, 43, 255), True),
            ("I N S T A N T   S Y S T E M", (10, 166), 32, (58, 52, 54, 255), False),
        ],
    )
    filmInk = label(
        (960, 80),
        [
            ("FORMA", (0, 41), 54, (213, 206, 190, 255), True),
            ("INSTANT COLOR FILM", (287, 44), 37, (213, 206, 190, 255), False),
            ("01", (891, 43), 44, (235, 226, 209, 255), True),
        ],
    )
    filmInk.use(2)
    prog["filmInk"].value = 2
    focuslabel = label(
        (560, 115), [("F  /  8", (1, 56), 59, (225, 215, 205, 255), False)]
    )

    def I():
        return np.eye(4, dtype="f4")

    def trans(x=0, y=0, z=0):
        o = I()
        o[:3, 3] = [x, y, z]
        return o

    def scale(x):
        return np.diag([x, x, x, 1]).astype("f4")

    def rot(a, axis):
        a = math.radians(a)
        v = math.cos(a)
        s = math.sin(a)
        o = I()
        i, j = {"x": (1, 2), "y": (2, 0), "z": (0, 1)}[axis]
        o[i, i] = o[j, j] = v
        o[j, i] = s
        o[i, j] = -s
        return o

    def orient(x=0, y=0, z=0):
        return rot(z, "z") @ rot(y, "y") @ rot(x, "x")

    def vao(vertices, indices):
        v = ctx.buffer(np.asarray(vertices, "f4").tobytes())
        i = ctx.buffer(np.asarray(indices, "i4").tobytes())
        return ctx.vertex_array(prog, [(v, "3f 3f", "p", "n")], index_buffer=i)

    cache = {}

    def box(w, h, d, r):
        key = ("b", w, h, d, r)
        if key in cache:
            return cache[key]
        hs = np.array([w, h, d]) / 2
        rr = min(r, *hs)
        core = hs - rr
        v = []
        inds = []
        for axis, i, j in [(2, 0, 1), (0, 1, 2), (1, 2, 0)]:
            for sign in [-1, 1]:

                def grid(k):
                    if rr == 0:
                        return [-hs[k], hs[k]]
                    return np.unique(
                        np.r_[
                            np.linspace(-hs[k], -core[k], 7),
                            np.linspace(core[k], hs[k], 7),
                        ]
                    )

                AA, BB = grid(i), grid(j)
                start = len(v)
                for b in BB:
                    for a in AA:
                        p = np.zeros(3)
                        p[axis] = hs[axis] * sign
                        p[i] = a
                        p[j] = b
                        if rr:
                            c = np.clip(p, -core, core)
                            n = p - c
                            n = n / np.linalg.norm(n)
                            p = c + rr * n
                        else:
                            n = np.zeros(3)
                            n[axis] = sign
                        v.append([*p, *n])
                for y in range(len(BB) - 1):
                    for x in range(len(AA) - 1):
                        a = start + y * len(AA) + x
                        b = a + 1
                        d = a + len(AA)
                        c = d + 1
                        inds.extend([a, b, c, a, c, d])
        cache[key] = vao(v, inds)
        return cache[key]

    def cylinder(radius, depth, bevel=0.02, ridges=0):
        key = ("c", radius, depth, bevel, ridges)
        if key in cache:
            return cache[key]
        bz = min(bevel, depth * 0.47, radius * 0.2)
        v = []
        inds = []
        count = max(96, ridges * 4)
        profile = [
            (0.00001, -depth / 2, 0, -1),
            (radius - bz, -depth / 2, 0, -1),
            (radius, -depth / 2 + bz, 1, -0.18),
            (radius, depth / 2 - bz, 1, 0.14),
            (radius - bz * 0.3, depth / 2 - bz * 0.25, 0.71, 0.71),
            (radius - bz, depth / 2, 0, 1),
            (0.00001, depth / 2, 0, 1),
        ]
        for r, z, nr, nz in profile:
            for j in range(count + 1):
                a = 2 * math.pi * j / count
                ca = math.cos(a)
                sa = math.sin(a)
                rr = r - (
                    0.006 * (1 + math.cos(a * ridges)) if ridges and nr > 0.7 else 0
                )
                v.append((ca * rr, sa * rr, z, nr * ca, nr * sa, nz))
        for k in range(len(profile) - 1):
            for j in range(count):
                a = k * (count + 1) + j
                inds.extend([a, a + 1, a + count + 2, a, a + count + 2, a + count + 1])
        cache[key] = vao(v, inds)
        return cache[key]

    cam = []

    def B(x, y, z, w, h, d, r, color, mat=0, ang=None):
        cam.append(
            (
                box(w, h, d, r),
                trans(x, y, z) @ (ang if ang is not None else I()),
                color,
                mat,
                (w, h),
                None,
            )
        )

    def C(x, y, z, r, d, color, mat=0, bevel=0.02, ridges=0, ang=None):
        cam.append(
            (
                cylinder(r, d, bevel, ridges),
                trans(x, y, z) @ (ang if ang is not None else I()),
                color,
                mat,
                (r, r),
                None,
            )
        )

    def label_obj(x, y, z, w, h, texture):
        cam.append(
            (box(w, h, 0.0002, 0), trans(x, y, z), (1, 1, 1), 4, (w, h), texture)
        )

    silver = (0.81, 0.805, 0.78)
    black = (0.090, 0.085, 0.096)
    warm = (0.91, 0.856, 0.765)
    # A metal body spanning a single continuous film gate, with separate front skins.
    B(0, 0, 0, 3.36, 2.03, 0.94, 0.19, silver, 1)
    B(0, 0.02, 0.01, 3.385, 1.44, 0.974, 0.115, black, 2)
    B(0, 0.73, 0.045, 3.33, 0.56, 0.934, 0.115, warm, 1)
    B(0, -0.82, 0.035, 3.30, 0.27, 0.93, 0.084, silver, 1)
    B(0, 1.001, -0.02, 2.81, 0.053, 0.205, 0.02, (0.22, 0.21, 0.22), 1)
    B(0, 1.030, -0.016, 2.70, 0.025, 0.098, 0.011, (0.032, 0.028, 0.04), 2)
    for zz in [-0.108, 0.081]:
        B(0, 1.027, zz, 2.82, 0.04, 0.033, 0.014, silver, 1)
    # Viewfinder, flash diffuser, camera branding, release button.
    B(-1.13, 0.738, 0.533, 0.54, 0.319, 0.11, 0.059, (0.33, 0.32, 0.33), 1)
    B(-1.13, 0.738, 0.595, 0.416, 0.224, 0.028, 0.04, (0.045, 0.06, 0.071), 0)
    B(-1.14, 0.747, 0.613, 0.321, 0.154, 0.012, 0.032, (0.13, 0.22, 0.23), 1)
    B(
        -1.166,
        0.77,
        0.621,
        0.226,
        0.029,
        0.01,
        0.009,
        (0.58, 0.72, 0.70),
        0,
        orient(z=8),
    )
    B(0.992, 0.738, 0.537, 0.80, 0.34, 0.103, 0.067, (0.54, 0.51, 0.50), 1)
    B(0.992, 0.738, 0.596, 0.698, 0.245, 0.043, 0.042, (0.9, 0.89, 0.80), 6)
    for i in range(9):
        B(
            0.710 + i * 0.070,
            0.738,
            0.620,
            0.012,
            0.205,
            0.008,
            0.004,
            (0.78, 0.77, 0.70),
            1,
        )
    label_obj(-0.09, 0.748, 0.529, 0.93, 0.265, brand)
    C(-1.05, 0.24, 0.545, 0.215, 0.105, (0.67, 0.58, 0.56), 1)
    C(-1.05, 0.24, 0.617, 0.167, 0.065, (0.76, 0.221, 0.235), 0)
    C(-1.05, 0.24, 0.654, 0.143, 0.028, (0.87, 0.295, 0.306), 0)
    C(1.18, 0.26, 0.51, 0.065, 0.04, (0.39, 0.37, 0.36), 1)
    C(1.18, 0.26, 0.54, 0.039, 0.027, (0.54, 0.71, 0.52), 0)
    for i in range(4):
        B(
            0.88 + 0.072 * i,
            -0.42,
            0.506,
            0.032,
            0.35,
            0.027,
            0.013,
            (0.16, 0.145, 0.151),
            2,
        )
    label_obj(-1.03, -0.48, 0.509, 0.54, 0.112, focuslabel)
    # Stepped, ridged lens barrel and optically coated glass.
    for z, rad, barrel_depth, col, mat, bv, rd in [
        (0.51, 0.723, 0.13, (0.56, 0.55, 0.54), 1, 0.03, 0),
        (0.615, 0.671, 0.166, black, 2, 0.03, 0),
        (0.724, 0.608, 0.164, (0.54, 0.53, 0.52), 1, 0.02, 68),
        (0.828, 0.577, 0.154, (0.17, 0.162, 0.17), 1, 0.021, 72),
        (0.922, 0.525, 0.095, (0.67, 0.66, 0.62), 1, 0.012, 0),
        (0.970, 0.486, 0.073, (0.13, 0.12, 0.126), 2, 0.012, 0),
        (1.002, 0.411, 0.067, (0.25, 0.25, 0.25), 1, 0.012, 0),
        (1.039, 0.380, 0.051, (0.11, 0.13, 0.14), 0, 0.011, 0),
        (1.060, 0.329, 0.049, (0.13, 0.15, 0.15), 3, 0.013, 0),
    ]:
        C(0.075, -0.118, z, rad, barrel_depth, col, mat, bv, rd)
    for i in range(20):
        a = math.radians(i * 7 - 68)
        rr = 0.487
        B(
            0.075 + math.sin(a) * rr,
            -0.118 + math.cos(a) * rr,
            1.010,
            0.009,
            0.030,
            0.005,
            0.002,
            (0.72, 0.69, 0.66),
            1,
            orient(z=-i * 7 + 68),
        )
    # One sheet mesh serves all image shapes; its Y scale is set per print.
    paper_width, mesh_height = 2.52, 3.0
    paper = box(paper_width, mesh_height, 0.041, 0.018)
    prints = {}

    def upload(index):
        image, depth = load_photo(index)
        aspect = image.width / image.height
        height = min(3.38, max(1.70, (paper_width - 0.20) / aspect + 0.40))
        width_on_sheet = min(paper_width - 0.20, (height - 0.40) * aspect)
        height_on_sheet = width_on_sheet / aspect
        aperture = (
            (paper_width - width_on_sheet) / (2 * paper_width),
            (0.11 + (height - 0.40 - height_on_sheet) / 2) / height,
            width_on_sheet / paper_width,
            height_on_sheet / height,
        )
        return tex(image), tex(depth), height, aperture

    def smooth(start, end, value):
        u = max(0.0, min(1.0, (value - start) / (end - start)))
        return u * u * (3.0 - 2.0 * u)

    def mix(a, b, fraction):
        return a + (b - a) * fraction

    def draw(obj, matrix, color, material, size):
        prog["model"].write(matrix.T.astype("f4").tobytes())
        prog["baseColor"].value = color
        prog["mat"].value = material
        prog["size"].value = size
        obj.render()

    strength = 1.0 if motion == "lively" else 0.44
    last_start = FIRST_PRINT + (count - 1) * PRINT_INTERVAL

    def draw_print(index, time, camera, camera_angles, camera_scale):
        photo, depth, height, aperture = prints[index]
        age = time - (FIRST_PRINT + index * PRINT_INTERVAL)
        side = 1 if index % 2 == 0 else -1
        feed = smooth(0, 1.17, age)
        turn = smooth(1.17, 2.01, age)
        fly = smooth(1.17, 2.15, age)
        # A sheet rides in the actual gate until its bottom edge clears the camera.
        anchor = camera @ np.array(
            [0, 1.05 - height / 2 + feed * (height + 0.10), -0.015, 1]
        )
        active = max(0.0, age - 1.47)
        phase = active * 2.14 + 0.47 * (index % 3)
        orbit = math.sin(phase)
        vertical = math.sin(active * 1.57 + 0.72)
        landing = max(0.0, age - 1.82)
        spring = math.exp(-landing * 3.55) * math.sin(landing * 11.2)
        forward = smooth(1.45, 2.64, age)
        push = smooth(1.7, 3.04, age)
        x = mix(anchor[0], side * (0.078 * orbit + 0.037 * spring) * strength, fly)
        y = mix(anchor[1], 0.18 + 0.077 * vertical * strength, fly)
        z = mix(anchor[2], 0.54, fly) + 0.69 * math.sin(math.pi * turn)
        pitch, yaw, roll = camera_angles
        pitch = mix(pitch, 3.0 + (6.4 * vertical + 3.0 * spring) * strength, fly)
        yaw = mix(yaw, side * (11.4 * orbit + 5.3 * spring) * strength, fly)
        roll = mix(
            roll,
            side * (2.0 + (2.7 * math.sin(phase * 0.82) + 4.5 * spring) * strength),
            fly,
        )
        roll += side * 6.5 * math.sin(math.pi * turn) * strength
        zoom = mix(
            camera_scale,
            1.02 + 0.052 * push + 0.022 * math.sin(phase * 0.83) * strength,
            fly,
        )
        # Only real following photos can push this sheet into the stack.
        park = smooth(0, 1.15, age - PRINT_INTERVAL) if index + 1 < count else 0.0
        deeper = smooth(0, 1.15, age - 2 * PRINT_INTERVAL) if index + 2 < count else 0.0
        exit_stack = (
            smooth(0, 0.82, age - 3 * PRINT_INTERVAL) if index + 3 < count else 0.0
        )
        x = mix(x, -side * (0.21 + 0.045 * deeper), park) - exit_stack * side * 0.24
        y = mix(y, 1.71 - 0.43 * height + 0.14 * deeper, park) - exit_stack * 6.0
        z = mix(z, -0.95 - 0.85 * deeper, park) - exit_stack * 0.75
        pitch = mix(pitch, -2.0, park)
        yaw = mix(yaw, 1.8 * side, park)
        roll = mix(roll, side * (9.0 + 3.5 * deeper), park)
        zoom = mix(zoom, 0.96, park)
        model = (
            trans(x, y, z)
            @ orient(pitch, yaw, roll)
            @ rot(side * 180 * (1 - turn), "y")
            @ scale(zoom)
        )
        model = model @ np.diag([1.0, height / mesh_height, 1.0, 1.0])
        photo.use(0)
        depth.use(3)
        prog["aperture"].value = aperture
        prog["gate"].value = (
            (height / 2 - feed * (height + 0.107)) * mesh_height / height
        )
        amount = forward * strength * (1.0 - park)
        prog["viewShift"].value = (
            side * 0.045 * orbit * amount,
            0.015 * vertical * amount,
        )
        prog["pushIn"].value = (0.048 + 0.028 * math.sin(phase * 0.81)) * amount
        prog["sheen"].value = mix(-1.0, 2.0, smooth(1.49, 2.57, age))
        draw(paper, model, (1, 1, 1), 5, (paper_width, mesh_height))

    def render(t):
        fbo.use()
        ctx.viewport = (0, 0, WIDTH, HEIGHT)
        fbo.clear(1, 0.96, 0.92, 1, depth=1)
        ctx.disable(gl.DEPTH_TEST | gl.CULL_FACE | gl.BLEND)
        age = t - FIRST_PRINT
        approach = smooth(0, 1.16, t)
        feed = smooth(0, 1.17, age)
        dock = smooth(1.17, 2.38, age)
        leave = smooth(1.17, 2.80, t - last_start)
        next_shot = min(count - 1, max(0, math.floor((age + 0.18) / PRINT_INTERVAL)))
        beat = t - (FIRST_PRINT - 0.12 + next_shot * PRINT_INTERVAL)
        kick = math.exp(-beat * 12) * math.sin(beat * 30) if beat > 0 else 0.0
        cs = mix(1.01, 0.91, feed)
        cx = mix(-0.12, 0, approach)
        cy = mix(-0.19, -1.61, feed) - 1.70 * dock - 1.55 * leave
        pitch = mix(12.5, 21.0, approach) + 2.4 * kick
        yaw = mix(-31.0, 8.5, approach)
        roll = mix(-5.0, -1.9, approach)
        camera = trans(cx, cy, 0) @ orient(pitch, yaw, roll) @ scale(cs)
        view = 3.39 - 0.31 * dock
        bg["camShadow"].value = (
            0.025 + cx * 0.18,
            (cy - 1.30) / view,
            0.52 * (1 - dock),
        )
        bg["lift"].value = dock * 0.60
        bg["flash"].value = math.exp(-((beat / 0.043) ** 2)) * (
            1 if next_shot == 0 else 0.28
        )
        bgvao.render()
        ctx.enable(gl.DEPTH_TEST)
        ctx.depth_func = "<="
        prog["vsize"].value = (view * WIDTH / HEIGHT, view)
        prog["gate"].value = -9.0
        filmInk.use(2)
        if leave < 1:
            for obj, local, col, mat, sz, texture in cam:
                if texture:
                    texture.use(1)
                draw(obj, camera @ local, col, mat, sz)
        if age >= 0:
            newest = min(count - 1, int(age / PRINT_INTERVAL))
            oldest = max(0, newest - 3)
            for index in tuple(prints):
                if index < oldest:
                    photo, depth, _, _ = prints.pop(index)
                    photo.release()
                    depth.release()
            for index in range(oldest, newest + 1):
                if index not in prints:
                    prints[index] = upload(index)
                draw_print(index, t, camera, (pitch, yaw, roll), cs)
        ctx.copy_framebuffer(read, fbo)
        return read.read(components=3, alignment=1)

    return render

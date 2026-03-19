import sys
import random
import math
from pathlib import Path
from dataclasses import dataclass

import pygame


WIDTH = 1820
HEIGHT = 1024
FPS = 60

MARGIN_X = int(WIDTH * 0.05)
MARGIN_Y = int(HEIGHT * 0.05)
SAFE_PAD = 6

TARGET_X = MARGIN_X + 90
TARGET_LINE_HEIGHT = 300
TARGET_LINE_THICKNESS = 14
TARGET_GLOW_THICKNESS = 30
CENTER_MARKER_SIZE = 10
TARGET_CENTER_X = TARGET_X + CENTER_MARKER_SIZE

DOT_RADIUS = 10
TAIL_LENGTH = 34
TAIL_THICKNESS = 4
TIP_LENGTH = 14
TIP_WIDTH = 12
ALIGN_RANGE_X = 260

BLACK = (0, 0, 0)
GREEN = (0, 255, 140)
GREEN_DARK = (0, 140, 90)
RED = (230, 80, 70)
TEXT = (235, 235, 235)
SUBTEXT = (170, 170, 170)
BLUE = (80, 140, 240)
PURPLE = (128, 0, 128)


@dataclass
class MotionConfig:
    level: int
    base_speed: float
    speed_jitter: float
    accel_jitter: float
    reversal_chance: float
    change_interval: float
    max_speed: float
    min_speed: float
    bias: float
    max_time: float


LEVEL_TUNING = {
    1: {"speed_jitter_mult": 0.0, "accel_jitter_mult": 0.0, "reversal_mult": 0.0},
    2: {"speed_jitter_mult": 0.40, "accel_jitter_mult": 0.0, "reversal_mult": 0.0},
    3: {"speed_jitter_mult": 0.85, "accel_jitter_mult": 0.35, "reversal_mult": 0.0},
    4: {"speed_jitter_mult": 1.25, "accel_jitter_mult": 1.8, "reversal_mult": 1.7},
    5: {"speed_jitter_mult": 1.80, "accel_jitter_mult": 3.0, "reversal_mult": 3.2},
}


def build_motion_config(level: int) -> MotionConfig:
    speed_scale = 1.0
    if level == 2:
        speed_scale = 1.5
    if level == 3:
        speed_scale = 2.3
    if level == 4:
        speed_scale = 7.0
    if level == 5:
        speed_scale = 14.0

    base_speed = 280 * (1.0 + (level - 1) * 0.07)
    if level == 4:
        base_speed *= 1.18
    if level == 5:
        base_speed *= 1.30
    base_speed *= speed_scale
    speed_jitter = 110 * LEVEL_TUNING[level]["speed_jitter_mult"] * speed_scale
    accel_jitter = 200 * LEVEL_TUNING[level]["accel_jitter_mult"] * speed_scale
    reversal_chance = 0.10 * LEVEL_TUNING[level]["reversal_mult"]
    if level >= 4:
        reversal_chance = 0.0
    change_interval = max(0.14, 0.62 - (level - 1) * 0.06)
    if level == 4:
        change_interval = max(0.12, change_interval * 0.85)
    if level == 5:
        change_interval = max(0.10, change_interval * 0.75)
    max_speed = base_speed * (1.7 + level * 0.1)
    min_speed = base_speed * 0.35
    bias = (55 + level * 18) * speed_scale
    max_time = 6.6 - (level - 1) * 0.25
    if level == 4:
        max_time = random.uniform(4.5, 9.0)
    if level == 5:
        max_time = random.uniform(9.0, 15.0)
    return MotionConfig(
        level=level,
        base_speed=base_speed,
        speed_jitter=speed_jitter,
        accel_jitter=accel_jitter,
        reversal_chance=reversal_chance,
        change_interval=change_interval,
        max_speed=max_speed,
        min_speed=min_speed,
        bias=bias,
        max_time=max_time,
    )


def triangle_wave(t: float, period: float, phase: float) -> float:
    if period <= 0.0:
        return 0.0
    x = ((t / period) + (phase / math.tau)) % 1.0
    if x < 0.25:
        return x * 4.0
    if x < 0.75:
        return 2.0 - x * 4.0
    return x * 4.0 - 4.0


class MotionController:
    _level2_pattern_cycle = []

    @classmethod
    def next_level2_pattern(cls):
        if not cls._level2_pattern_cycle:
            cls._level2_pattern_cycle = list(range(5))
            random.shuffle(cls._level2_pattern_cycle)
        return cls._level2_pattern_cycle.pop(0)

    def __init__(self, config: MotionConfig, start_x: float, base_y: float, screen_width: int, screen_height: int):
        self.config = config
        self.x = start_x
        self.y = base_y
        self.base_y = base_y
        self.phase_a = random.uniform(0.0, math.tau)
        self.phase_b = random.uniform(0.0, math.tau)
        self.phase_c = random.uniform(0.0, math.tau)
        self.y_phase = random.uniform(0.0, math.tau)
        self.pattern_noise = 0.0
        self.pattern_noise_y = 0.0
        self.level3_mode = "pattern"
        self.level3_mode_timer = 0.0
        self.level3_mode_duration = random.uniform(1.6, 3.0)
        self.level3_reverse = 1.0
        self.change_timer = 0.0
        self.y_timer = 0.0
        self.v = -config.base_speed
        self.accel = 0.0
        self.y_velocity = 0.0
        self.frozen = False
        self.noise_scale = 1.025 if config.level == 5 else 1.0
        self.pattern_scale = 1.6 if config.level == 2 else 1.0
        self.pattern_id = 0
        if config.level == 2:
            self.pattern_id = MotionController.next_level2_pattern()
        elif config.level == 3:
            self.pattern_id = random.randint(0, 4)

        min_x_safe = MARGIN_X + DOT_RADIUS + TIP_LENGTH + SAFE_PAD
        min_x_target = TARGET_CENTER_X + DOT_RADIUS + TIP_LENGTH
        self.min_x = max(min_x_safe, min_x_target)
        self.max_x = screen_width - MARGIN_X - DOT_RADIUS - TAIL_LENGTH - SAFE_PAD

        vert_extent = max(DOT_RADIUS, TIP_WIDTH)
        self.min_y = MARGIN_Y + vert_extent + SAFE_PAD
        self.max_y = screen_height - MARGIN_Y - vert_extent - SAFE_PAD
        self.center_x = (self.min_x + self.max_x) * 0.5
        self.center_y = (self.min_y + self.max_y) * 0.5
        center_factor = 0.0 if config.level >= 4 else 0.08
        self.center_avoid = min(self.max_x - self.min_x, self.max_y - self.min_y) * center_factor
        self.edge_band_x = (self.max_x - self.min_x) * 0.18
        self.edge_band_y = (self.max_y - self.min_y) * 0.18
        self.center_band_x = (self.max_x - self.min_x) * 0.22
        self.center_band_y = (self.max_y - self.min_y) * 0.22
        self.region_cycle = ["center", "left", "right", "top", "bottom", "tl", "tr", "bl", "br"]
        random.shuffle(self.region_cycle)
        self.region_index = 0
        self.wander_timer = 0.0
        self.mirror_timer = 0.0
        self.mirror_interval = 0.4
        self.wander_x = random.uniform(self.min_x, self.max_x)
        self.wander_y = random.uniform(self.min_y, self.max_y)
        self.linger_anchor_x = self.x
        self.linger_anchor_y = self.y
        self.linger_timer = 0.0
        self.force_line_active = False
        self.pull_speed = 0.0
        self.erratic_offset_y = 0.0

    def apply_random_change(self):
        jitter_scale = self.noise_scale
        self.accel = random.uniform(-self.config.accel_jitter, self.config.accel_jitter) * jitter_scale
        self.v += random.uniform(-self.config.speed_jitter, self.config.speed_jitter) * jitter_scale
        if self.config.level >= 4 and self.config.reversal_chance > 0.0 and random.random() < self.config.reversal_chance:
            self.v *= -1.0

    def mirror_point(self, x: float, y: float):
        mid_x = (self.min_x + self.max_x) * 0.5
        mid_y = (self.min_y + self.max_y) * 0.5
        mirror_x = mid_x - (x - mid_x)
        mirror_y = mid_y - (y - mid_y)
        mirror_x = max(self.min_x, min(self.max_x, mirror_x))
        mirror_y = max(self.min_y, min(self.max_y, mirror_y))
        return mirror_x, mirror_y

    def pattern_wave_x(self, elapsed: float) -> float:
        if self.pattern_id == 0:
            return math.sin(2 * math.pi * elapsed / 2.4 + self.phase_a)
        if self.pattern_id == 1:
            return triangle_wave(elapsed, 2.2, self.phase_b)
        if self.pattern_id == 2:
            wave_a = math.sin(2 * math.pi * elapsed / 2.8 + self.phase_a)
            wave_b = math.sin(2 * math.pi * elapsed / 1.4 + self.phase_b)
            return 0.6 * wave_a + 0.4 * wave_b
        if self.pattern_id == 3:
            wave_a = math.sin(2 * math.pi * elapsed / 2.0 + self.phase_a)
            wave_b = triangle_wave(elapsed, 1.6, self.phase_b)
            return 0.55 * wave_a + 0.45 * wave_b
        wave_a = triangle_wave(elapsed, 2.6, self.phase_a)
        wave_b = math.sin(2 * math.pi * elapsed / 1.2 + self.phase_b)
        return 0.55 * wave_a + 0.45 * wave_b

    def pattern_wave_y(self, elapsed: float) -> float:
        if self.pattern_id == 0:
            return math.sin(2 * math.pi * elapsed / 2.2 + self.y_phase)
        if self.pattern_id == 1:
            return triangle_wave(elapsed, 2.0, self.y_phase)
        if self.pattern_id == 2:
            wave_a = math.sin(2 * math.pi * elapsed / 2.6 + self.y_phase)
            wave_b = math.sin(2 * math.pi * elapsed / 1.3 + self.phase_b)
            return 0.6 * wave_a + 0.4 * wave_b
        if self.pattern_id == 3:
            wave_a = math.sin(2 * math.pi * elapsed / 2.1 + self.y_phase)
            wave_b = triangle_wave(elapsed, 1.5, self.phase_b)
            return 0.55 * wave_a + 0.45 * wave_b
        wave_a = triangle_wave(elapsed, 2.5, self.y_phase)
        wave_b = math.sin(2 * math.pi * elapsed / 1.1 + self.phase_b)
        return 0.55 * wave_a + 0.45 * wave_b

    def pick_wander_target(self, min_dist: float):
        attempts = 16 if self.config.level >= 4 else 8
        region = None
        if self.config.level >= 4:
            region = self.region_cycle[self.region_index]
            self.region_index = (self.region_index + 1) % len(self.region_cycle)
            if self.region_index == 0:
                random.shuffle(self.region_cycle)

        left_max = max(self.min_x, self.center_x - self.center_avoid)
        right_min = min(self.max_x, self.center_x + self.center_avoid)
        top_max = max(self.min_y, self.center_y - self.center_avoid)
        bottom_min = min(self.max_y, self.center_y + self.center_avoid)

        for _ in range(attempts):
            if region is None:
                target_x = random.uniform(self.min_x, self.max_x)
                target_y = random.uniform(self.min_y, self.max_y)
            else:
                if region == "center":
                    cx0 = max(self.min_x, self.center_x - self.center_band_x * 0.5)
                    cx1 = min(self.max_x, self.center_x + self.center_band_x * 0.5)
                    cy0 = max(self.min_y, self.center_y - self.center_band_y * 0.5)
                    cy1 = min(self.max_y, self.center_y + self.center_band_y * 0.5)
                    target_x = random.uniform(cx0, cx1)
                    target_y = random.uniform(cy0, cy1)
                elif region == "left":
                    target_x = random.uniform(self.min_x, min(self.max_x, self.min_x + self.edge_band_x))
                    target_y = random.uniform(self.min_y, self.max_y)
                elif region == "right":
                    target_x = random.uniform(max(self.min_x, self.max_x - self.edge_band_x), self.max_x)
                    target_y = random.uniform(self.min_y, self.max_y)
                elif region == "top":
                    target_x = random.uniform(self.min_x, self.max_x)
                    target_y = random.uniform(self.min_y, min(self.max_y, self.min_y + self.edge_band_y))
                elif region == "bottom":
                    target_x = random.uniform(self.min_x, self.max_x)
                    target_y = random.uniform(max(self.min_y, self.max_y - self.edge_band_y), self.max_y)
                elif region == "tl":
                    target_x = random.uniform(self.min_x, min(self.max_x, self.min_x + self.edge_band_x))
                    target_y = random.uniform(self.min_y, min(self.max_y, self.min_y + self.edge_band_y))
                elif region == "tr":
                    target_x = random.uniform(max(self.min_x, self.max_x - self.edge_band_x), self.max_x)
                    target_y = random.uniform(self.min_y, min(self.max_y, self.min_y + self.edge_band_y))
                elif region == "bl":
                    target_x = random.uniform(self.min_x, min(self.max_x, self.min_x + self.edge_band_x))
                    target_y = random.uniform(max(self.min_y, self.max_y - self.edge_band_y), self.max_y)
                else:  # "br"
                    target_x = random.uniform(max(self.min_x, self.max_x - self.edge_band_x), self.max_x)
                    target_y = random.uniform(max(self.min_y, self.max_y - self.edge_band_y), self.max_y)

            if self.config.level >= 4:
                if math.hypot(target_x - self.center_x, target_y - self.center_y) < self.center_avoid:
                    continue
            if math.hypot(target_x - self.x, target_y - self.y) >= min_dist:
                self.wander_x = target_x
                self.wander_y = target_y
                return

        self.wander_x = random.uniform(self.min_x, self.max_x)
        self.wander_y = random.uniform(self.min_y, self.max_y)

    def update(self, dt: float, elapsed: float, time_left: float):
        if self.frozen:
            return self.x, self.y
        tip_x = self.x - DOT_RADIUS - TIP_LENGTH

        if self.config.level >= 4:
            noise_scale = self.noise_scale
            pull_start = self.config.max_time * 0.7
            wander_min_dist = 140.0 if self.config.level == 4 else 200.0
            tip_x = self.x - DOT_RADIUS - TIP_LENGTH
            dist_to_center = math.hypot(tip_x - TARGET_CENTER_X, self.y - self.base_y)
            approach_center = elapsed >= pull_start and tip_x > TARGET_CENTER_X and dist_to_center > 300.0
            force_line = elapsed >= pull_start and tip_x > TARGET_CENTER_X and dist_to_center <= 300.0
            if force_line and not self.force_line_active:
                self.force_line_active = True
                current_speed = math.hypot(self.v, self.y_velocity)
                time_left = max(self.config.max_time - elapsed, 0.08)
                dist = math.hypot((TARGET_CENTER_X + DOT_RADIUS + TIP_LENGTH) - self.x, self.base_y - self.y)
                required_speed = dist / time_left
                base_speed = max(self.config.min_speed, current_speed)
                self.pull_speed = max(base_speed, required_speed)
            if not force_line and self.force_line_active:
                self.force_line_active = False

            if force_line:
                target_x = TARGET_CENTER_X + DOT_RADIUS + TIP_LENGTH
                target_y = self.base_y
                dx = target_x - self.x
                dy = target_y - self.y
                dist = math.hypot(dx, dy)
                if dist > 1e-3:
                    speed = self.pull_speed if self.pull_speed > 0.0 else self.config.min_speed
                    self.v = (dx / dist) * speed
                    self.y_velocity = (dy / dist) * speed
                self.accel = 0.0
            else:
                self.change_timer += dt
                if self.change_timer >= self.config.change_interval:
                    self.change_timer = 0.0
                    self.pick_wander_target(wander_min_dist)
                self.wander_timer += dt
                switch_mult = 0.95 if self.config.level == 4 else 0.85
                if self.wander_timer >= self.config.change_interval * switch_mult:
                    self.wander_timer = 0.0
                    self.pick_wander_target(wander_min_dist)
                self.mirror_timer += dt
                if self.mirror_timer >= self.mirror_interval:
                    self.mirror_timer -= self.mirror_interval
                    mirror_chance = 0.25 if self.config.level == 4 else 0.50
                    if approach_center:
                        mirror_chance = 0.0
                    if random.random() < mirror_chance:
                        self.wander_x, self.wander_y = self.mirror_point(self.x, self.y)
                        self.wander_timer = 0.0
                self.linger_timer += dt
                if self.linger_timer >= 0.3:
                    self.linger_timer = 0.0
                    linger_radius = 200.0 if self.config.level == 4 else 400.0
                    if math.hypot(self.x - self.linger_anchor_x, self.y - self.linger_anchor_y) <= linger_radius:
                        self.pick_wander_target(wander_min_dist)
                        self.wander_timer = 0.0
                    self.linger_anchor_x = self.x
                    self.linger_anchor_y = self.y
                if math.hypot(self.wander_x - self.x, self.wander_y - self.y) <= (70.0 if self.config.level == 4 else 90.0):
                    self.pick_wander_target(wander_min_dist)
                if approach_center:
                    target_x = TARGET_CENTER_X + DOT_RADIUS + TIP_LENGTH
                    self.wander_x += (target_x - self.wander_x) * 0.20
                    self.wander_y += (self.base_y - self.wander_y) * 0.20

                dx = self.wander_x - self.x
                dy = self.wander_y - self.y
                dist = math.hypot(dx, dy)
                if dist > 1e-3:
                    speed_factor = 1.8 if self.config.level == 4 else 2.1
                    desired_speed = max(self.config.min_speed, min(self.config.max_speed, dist * speed_factor))
                    desired_vx = (dx / dist) * desired_speed
                    desired_vy = (dy / dist) * desired_speed
                    jitter = self.config.speed_jitter * 0.25 * noise_scale
                    desired_vx += random.uniform(-jitter, jitter)
                    desired_vy += random.uniform(-jitter, jitter)
                    steer = 7.5 if self.config.level == 4 else 9.0
                    self.v += (desired_vx - self.v) * steer * dt
                    self.y_velocity += (desired_vy - self.y_velocity) * steer * dt
                    kick = self.config.accel_jitter * 0.08 * noise_scale
                    self.v += random.uniform(-kick, kick) * dt
                    self.y_velocity += random.uniform(-kick, kick) * dt

        if self.config.level == 1:
            self.v = -self.config.base_speed
            self.accel = 0.0
        elif self.config.level == 2:
            wave = self.pattern_wave_x(elapsed) * self.pattern_scale
            speed = self.config.base_speed + wave * self.config.speed_jitter
            self.v = -max(speed, self.config.min_speed)
            self.accel = 0.0
        elif self.config.level == 3:
            self.change_timer += dt
            if self.change_timer >= self.config.change_interval:
                self.change_timer = 0.0
                self.pick_wander_target(120.0)
            self.wander_timer += dt
            if self.wander_timer >= self.config.change_interval * 1.2:
                self.wander_timer = 0.0
                self.pick_wander_target(120.0)
            if math.hypot(self.wander_x - self.x, self.wander_y - self.y) <= 90.0:
                self.pick_wander_target(120.0)

            wave = self.pattern_wave_x(elapsed)
            speed = self.config.base_speed + wave * self.config.speed_jitter
            desired_v = -max(speed, self.config.min_speed)
            erratic_pull = 0.85
            erratic_cap = self.config.base_speed * 1.4
            erratic_x = max(-erratic_cap, min(erratic_cap, (self.wander_x - self.x) * erratic_pull))
            desired_v += erratic_x
            self.v += (desired_v - self.v) * min(1.0, 7.0 * dt)
            noise_kick = self.config.accel_jitter * 0.25
            self.v += random.uniform(-noise_kick, noise_kick) * dt
            if self.v > self.config.max_speed:
                self.v = self.config.max_speed
            if self.v < -self.config.max_speed:
                self.v = -self.config.max_speed
            self.accel = 0.0
        else:
            self.v += self.accel * dt

        if self.config.level < 4 and tip_x > TARGET_CENTER_X + 2:
            self.v -= self.config.bias * dt

        if self.config.level < 4:
            self.v = -abs(self.v)
            if abs(self.v) < self.config.min_speed:
                self.v = -self.config.min_speed

        if self.v > self.config.max_speed:
            self.v = self.config.max_speed
        if self.v < -self.config.max_speed:
            self.v = -self.config.max_speed
        if self.config.level >= 4 and abs(self.v) < self.config.min_speed * 0.6 and not force_line:
            if self.v == 0.0:
                self.v = (self.config.min_speed * 0.6) * (-1.0 if random.random() < 0.5 else 1.0)
            else:
                self.v = math.copysign(self.config.min_speed * 0.6, self.v)

        if time_left < 1.0 and tip_x > TARGET_CENTER_X and self.config.level < 4:
            self.v = -max(abs(self.v), self.config.base_speed * 1.8)
            self.accel = -abs(self.config.accel_jitter)

        if self.v > self.config.max_speed:
            self.v = self.config.max_speed
        if self.v < -self.config.max_speed:
            self.v = -self.config.max_speed

        if dt > 0.0 and self.v < 0.0:
            dist_to_line = tip_x - TARGET_CENTER_X
            if dist_to_line > 0.0:
                max_step = dist_to_line
                if abs(self.v) * dt > max_step:
                    self.v = -max_step / dt

        self.x += self.v * dt

        if self.x < self.min_x:
            self.x = self.min_x
            if self.config.level >= 4:
                self.v = abs(self.v) * 0.6
        if self.x > self.max_x:
            self.x = self.max_x
            self.v = -abs(self.v) * 0.6

        if self.config.level == 1:
            self.y = self.base_y
        elif self.config.level == 2:
            amp = min(self.base_y - self.min_y, self.max_y - self.base_y, 45 + self.config.speed_jitter * 0.4)
            wave = self.pattern_wave_y(elapsed) * self.pattern_scale
            self.y = self.base_y + wave * amp
        elif self.config.level == 3:
            amp = min(self.base_y - self.min_y, self.max_y - self.base_y, 55 + self.config.speed_jitter * 0.35)
            self.pattern_noise_y += random.uniform(-1.0, 1.0) * dt * 0.6
            self.pattern_noise_y = max(-1.0, min(1.0, self.pattern_noise_y))
            wave = self.pattern_wave_y(elapsed)
            target_offset = (self.wander_y - self.base_y) * 0.85
            self.erratic_offset_y += (target_offset - self.erratic_offset_y) * min(1.0, 4.8 * dt)
            max_offset = (self.max_y - self.min_y) * 0.40
            if self.erratic_offset_y > max_offset:
                self.erratic_offset_y = max_offset
            if self.erratic_offset_y < -max_offset:
                self.erratic_offset_y = -max_offset
            noise_boost = self.pattern_noise_y * amp * 0.60
            self.y = self.base_y + wave * amp + self.erratic_offset_y + noise_boost
        else:
            self.y += self.y_velocity * dt

        if self.y < self.min_y:
            self.y = self.min_y
            self.y_velocity = abs(self.y_velocity) * 0.6
        if self.y > self.max_y:
            self.y = self.max_y
            self.y_velocity = -abs(self.y_velocity) * 0.6

        if self.config.level >= 4:
            min_move = self.config.min_speed * (0.7 if self.config.level == 4 else 0.85)
            speed_mag = math.hypot(self.v, self.y_velocity)
            if speed_mag < min_move:
                dx = self.wander_x - self.x
                dy = self.wander_y - self.y
                dist = math.hypot(dx, dy)
                if dist > 1e-3:
                    self.v = (dx / dist) * min_move
                    self.y_velocity = (dy / dist) * min_move

        tip_x = self.x - DOT_RADIUS - TIP_LENGTH
        if self.config.level < 4 and tip_x <= TARGET_CENTER_X + ALIGN_RANGE_X:
            t = 1.0 - max(0.0, (tip_x - TARGET_CENTER_X) / ALIGN_RANGE_X)
            self.y = self.y + (self.base_y - self.y) * t
            self.y_velocity = 0.0
        if self.config.level >= 4 and force_line and tip_x <= TARGET_CENTER_X + ALIGN_RANGE_X:
            t = 1.0 - max(0.0, (tip_x - TARGET_CENTER_X) / ALIGN_RANGE_X)
            self.y = self.y + (self.base_y - self.y) * t
            self.y_velocity *= 0.2

        return self.x, self.y
def load_font(size: int):
    try:
        font_path = Path(__file__).with_name("font.otf")
        return pygame.font.Font(str(font_path), size)
    except FileNotFoundError:
        return pygame.font.SysFont(None, size)


def draw_text_center(surface, text, font, color, y):
    render = font.render(text, True, color)
    rect = render.get_rect(center=(WIDTH // 2, y))
    surface.blit(render, rect)


def draw_text_left(surface, text, font, color, x, y):
    render = font.render(text, True, color)
    surface.blit(render, (x, y))


def format_error(error_ms: float):
    if error_ms == 0:
        return "0 ms (perfect)", BLUE
    if error_ms < 0:
        return f"{int(error_ms)} ms (early)", BLUE
    return f"+{int(error_ms)} ms (late)", RED


def average_absolute(errors):
    if not errors:
        return 0.0
    return sum(abs(error) for error in errors) / len(errors)


def format_error_avg(error_ms: float):
    value = abs(error_ms)
    if value == 0:
        return "0 ms avg", BLUE
    return f"{int(value)} ms avg", BLUE


def main_menu(screen, clock):
    title_font = load_font(40)
    option_font = load_font(22)
    hint_font = load_font(18)

    while True:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                sys.exit(0)
            if event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_RETURN, pygame.K_SPACE):
                    return
                if event.key in (pygame.K_ESCAPE, pygame.K_q):
                    pygame.quit()
                    sys.exit(0)

        screen.fill(BLACK)
        draw_text_center(screen, "Reaction Timing Game", title_font, TEXT, 140)
        draw_text_center(screen, "Press Enter to choose a level", option_font, SUBTEXT, 220)
        draw_text_center(screen, "Space to time the cone tip to the center marker", option_font, SUBTEXT, 255)
        draw_text_center(screen, "Esc to quit", hint_font, SUBTEXT, 420)
        pygame.display.flip()
        clock.tick(FPS)


def level_menu(screen, clock):
    title_font = load_font(32)
    option_font = load_font(22)
    hint_font = load_font(18)
    repeats = {1: 1, 2: 1, 3: 1, 4: 1, 5: 1}
    options = [
        ("All Levels (1-5)", None),
        ("Level 1 - Straight", 1),
        ("Level 2 - Pattern", 2),
        ("Level 3 - Mixed Pattern", 3),
        ("Level 4 - Erratic", 4),
        ("Level 5 - Very Erratic", 5),
    ]
    selection = 0

    while True:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                sys.exit(0)
            if event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_UP, pygame.K_w):
                    selection = (selection - 1) % len(options)
                if event.key in (pygame.K_DOWN, pygame.K_s):
                    selection = (selection + 1) % len(options)
                if event.key in (pygame.K_LEFT, pygame.K_a):
                    level = options[selection][1]
                    if level is not None:
                        repeats[level] = max(1, repeats[level] - 1)
                if event.key in (pygame.K_RIGHT, pygame.K_d):
                    level = options[selection][1]
                    if level is not None:
                        repeats[level] = min(9, repeats[level] + 1)
                if event.key in (pygame.K_RETURN, pygame.K_SPACE):
                    return options[selection][1], repeats
                if event.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                    return "back", repeats

        screen.fill(BLACK)
        draw_text_center(screen, "Select Level", title_font, TEXT, 120)
        draw_text_center(screen, "Choose a single level or all levels", option_font, SUBTEXT, 165)
        draw_text_center(screen, "Left/Right to set runs (1-9)", hint_font, SUBTEXT, 192)

        start_y = 230
        for idx, (label, _) in enumerate(options):
            color = TEXT if idx == selection else SUBTEXT
            level = options[idx][1]
            if level is None:
                draw_text_center(screen, label, option_font, color, start_y + idx * 30)
            else:
                draw_text_center(screen, f"{label}  [{repeats[level]}]", option_font, color, start_y + idx * 30)

        draw_text_center(screen, "Enter to start, Esc to main menu", hint_font, SUBTEXT, 460)
        pygame.display.flip()
        clock.tick(FPS)


def all_levels_menu(screen, clock, repeats):
    title_font = load_font(30)
    option_font = load_font(22)
    hint_font = load_font(18)
    selection = 0
    levels = [1, 2, 3, 4, 5]

    while True:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                sys.exit(0)
            if event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_UP, pygame.K_w):
                    selection = (selection - 1) % len(levels)
                if event.key in (pygame.K_DOWN, pygame.K_s):
                    selection = (selection + 1) % len(levels)
                if event.key in (pygame.K_LEFT, pygame.K_a):
                    level = levels[selection]
                    repeats[level] = max(1, repeats.get(level, 1) - 1)
                if event.key in (pygame.K_RIGHT, pygame.K_d):
                    level = levels[selection]
                    repeats[level] = min(9, repeats.get(level, 1) + 1)
                if event.key in (pygame.K_RETURN, pygame.K_SPACE):
                    return repeats
                if event.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                    return None

        screen.fill(BLACK)
        draw_text_center(screen, "All Levels Runs", title_font, TEXT, 110)
        draw_text_center(screen, "Set runs per level (1-9)", option_font, SUBTEXT, 150)
        draw_text_center(screen, "Left/Right to change, Enter to start", hint_font, SUBTEXT, 185)

        start_y = 240
        for idx, level in enumerate(levels):
            color = TEXT if idx == selection else SUBTEXT
            draw_text_center(
                screen,
                f"Level {level}  [{repeats.get(level, 1)}]",
                option_font,
                color,
                start_y + idx * 32,
            )

        draw_text_center(screen, "Esc to go back", hint_font, SUBTEXT, 470)
        pygame.display.flip()
        clock.tick(FPS)


def repeat_menu(screen, clock):
    title_font = load_font(30)
    option_font = load_font(22)
    hint_font = load_font(18)
    value = ""

    while True:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                sys.exit(0)
            if event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE) and not value:
                    return None
                if event.key == pygame.K_BACKSPACE and value:
                    value = value[:-1]
                elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    if value:
                        repeats = max(1, min(9, int(value)))
                        return repeats
                elif event.unicode and event.unicode.isdigit():
                    if len(value) < 2:
                        value += event.unicode

        screen.fill(BLACK)
        draw_text_center(screen, "How Many Times?", title_font, TEXT, 140)
        draw_text_center(screen, "Enter 1-9 runs for each level", option_font, SUBTEXT, 190)
        draw_text_center(screen, value or "_", title_font, TEXT, 250)
        draw_text_center(screen, "Enter to start, Backspace to go back", hint_font, SUBTEXT, 360)
        pygame.display.flip()
        clock.tick(FPS)


def run_level(screen, clock, level: int):
    config = build_motion_config(level)
    base_y = HEIGHT // 2
    start_x = WIDTH - MARGIN_X - DOT_RADIUS - TAIL_LENGTH - SAFE_PAD
    motion = MotionController(config, start_x=start_x, base_y=base_y, screen_width=WIDTH, screen_height=HEIGHT)

    info_font = load_font(22)
    label_font = load_font(18)

    level_start_ms = None
    prev_time_ms = None
    prev_x = motion.x
    prev_y = motion.y
    prev_tip_x = prev_x - (DOT_RADIUS + TIP_LENGTH)

    cross_time = None
    press_time = None
    timeout_reached = False

    while True:
        now_ms = pygame.time.get_ticks()
        if level_start_ms is None:
            level_start_ms = now_ms
            prev_time_ms = now_ms
        elapsed = (now_ms - level_start_ms) / 1000.0
        time_left = max(config.max_time - elapsed, 0.0)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                sys.exit(0)
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    pygame.quit()
                    sys.exit(0)
                if event.key == pygame.K_SPACE and press_time is None:
                    press_time = now_ms

        dt = clock.tick(FPS) / 1000.0
        if not motion.frozen:
            motion.update(dt, elapsed, time_left)
        tip_x = motion.x - (DOT_RADIUS + TIP_LENGTH)

        if cross_time is None:
            if level >= 4:
                contact_radius = 8.0
                dist_prev = math.hypot(prev_tip_x - TARGET_CENTER_X, prev_y - base_y)
                dist_now = math.hypot(tip_x - TARGET_CENTER_X, motion.y - base_y)
                if dist_now <= contact_radius and dist_prev > contact_radius:
                    if dist_prev != dist_now:
                        fraction = (dist_prev - contact_radius) / (dist_prev - dist_now)
                    else:
                        fraction = 0.0
                    cross_time = prev_time_ms + fraction * (now_ms - prev_time_ms)
                    motion.frozen = True
                    motion.v = 0.0
                    motion.accel = 0.0
                    motion.y_velocity = 0.0
            else:
                if prev_tip_x > TARGET_CENTER_X and tip_x <= TARGET_CENTER_X:
                    if prev_tip_x != tip_x:
                        fraction = (prev_tip_x - TARGET_CENTER_X) / (prev_tip_x - tip_x)
                    else:
                        fraction = 0.0
                    cross_time = prev_time_ms + fraction * (now_ms - prev_time_ms)
                    motion.frozen = True
                    motion.v = 0.0
                    motion.accel = 0.0
                    motion.y_velocity = 0.0

        prev_x = motion.x
        prev_y = motion.y
        prev_tip_x = tip_x
        prev_time_ms = now_ms

        if elapsed >= config.max_time and not timeout_reached:
            timeout_reached = True
            if cross_time is None:
                cross_time = now_ms
            motion.frozen = True
            motion.v = 0.0
            motion.accel = 0.0
            motion.y_velocity = 0.0

        screen.fill(BLACK)

        glow_rect = pygame.Rect(
            TARGET_X - TARGET_GLOW_THICKNESS // 2,
            base_y - TARGET_LINE_HEIGHT // 2,
            TARGET_GLOW_THICKNESS,
            TARGET_LINE_HEIGHT,
        )
        pygame.draw.rect(screen, GREEN_DARK, glow_rect)
        line_rect = pygame.Rect(
            TARGET_X - TARGET_LINE_THICKNESS // 2,
            base_y - TARGET_LINE_HEIGHT // 2,
            TARGET_LINE_THICKNESS,
            TARGET_LINE_HEIGHT,
        )
        pygame.draw.rect(screen, GREEN, line_rect)
        marker_points = [
            (TARGET_X, base_y - CENTER_MARKER_SIZE),
            (TARGET_X, base_y + CENTER_MARKER_SIZE),
            (TARGET_CENTER_X, base_y),
        ]
        pygame.draw.polygon(screen, GREEN, marker_points)

        draw_y = int(motion.y)
        draw_x = int(motion.x)
        tail_start = (draw_x + DOT_RADIUS, draw_y)
        tail_end = (draw_x + DOT_RADIUS + TAIL_LENGTH, draw_y)
        pygame.draw.line(screen, RED, tail_start, tail_end, TAIL_THICKNESS)
        cone_base_x = draw_x - DOT_RADIUS
        cone_tip_x = cone_base_x - TIP_LENGTH
        cone_points = [
            (cone_tip_x, draw_y),
            (cone_base_x, draw_y - TIP_WIDTH),
            (cone_base_x, draw_y + TIP_WIDTH),
        ]
        pygame.draw.polygon(screen, RED, cone_points)
        pygame.draw.circle(screen, RED, (draw_x, draw_y), DOT_RADIUS)

        draw_text_center(screen, f"Level {level} of 5", info_font, TEXT, 36)
        draw_text_center(screen, "Press SPACE when the cone tip hits the center marker", label_font, SUBTEXT, 62)

        pygame.display.flip()

        if cross_time is not None and press_time is not None:
            error_ms = press_time - cross_time
            return error_ms


def flash_average(screen, clock, level: int, errors):
    if not errors:
        return
    avg = average_absolute(errors)
    big_font = load_font(48)
    small_font = load_font(20)
    text, color = format_error_avg(avg)

    while True:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                sys.exit(0)
            if event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_SPACE, pygame.K_RETURN):
                    return
                if event.key in (pygame.K_ESCAPE, pygame.K_q):
                    pygame.quit()
                    sys.exit(0)

        screen.fill(BLACK)
        draw_text_center(screen, f"Level {level} Average ({len(errors)} runs)", small_font, SUBTEXT, HEIGHT // 2 - 60)
        draw_text_center(screen, text, big_font, color, HEIGHT // 2)
        draw_text_center(screen, "Press SPACE to continue", small_font, SUBTEXT, HEIGHT // 2 + 60)
        pygame.display.flip()
        clock.tick(FPS)


def flash_result(screen, clock, level: int, error_ms: float):
    big_font = load_font(54)
    small_font = load_font(22)
    text, color = format_error(error_ms)

    while True:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                sys.exit(0)
            if event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_SPACE, pygame.K_RETURN):
                    return None
                if event.key == pygame.K_g:
                    return "G"
                if event.key == pygame.K_r:
                    return "R"
                if event.key in (pygame.K_ESCAPE, pygame.K_q):
                    pygame.quit()
                    sys.exit(0)

        screen.fill(BLACK)
        draw_text_center(screen, f"Level {level}", small_font, SUBTEXT, HEIGHT // 2 - 60)
        draw_text_center(screen, text, big_font, color, HEIGHT // 2)
        draw_text_center(screen, "Press SPACE to continue", small_font, SUBTEXT, HEIGHT // 2 + 60)
        draw_text_center(screen, "Press R to tag red (won't count)", small_font, SUBTEXT, HEIGHT // 2 + 90)
        draw_text_center(screen, "Press G to tag green (won't count)", small_font, SUBTEXT, HEIGHT // 2 + 120)
        pygame.display.flip()
        clock.tick(FPS)


def flash_summary(screen, clock, results_by_level, repeats_by_level, rows_by_level=None):
    title_font = load_font(32)
    text_font = load_font(20)
    hint_font = load_font(18)
    line_height = 24

    rows_by_level = rows_by_level or {}
    lines = []
    lines.append({"type": "header", "level": "Level", "trial": "Trial", "result": "Result", "tag": "Tag"})
    lines.append({"type": "blank"})
    for level in range(1, 6):
        errors = results_by_level.get(level, [])
        rows = rows_by_level.get(level)
        if rows:
            for row in rows:
                if row["kind"] == "result":
                    result_text, result_color = format_error(row["error"])
                    tag = row.get("tag") or ""
                    tag_color = GREEN if tag == "G" else SUBTEXT
                    lines.append(
                        {
                            "type": "data",
                            "level": str(level),
                            "trial": str(row["trial"]),
                            "result": result_text,
                            "result_color": result_color,
                            "tag": tag,
                            "tag_color": tag_color,
                            "row_color": None,
                        }
                    )
                else:
                    tag = row.get("tag") or ""
                    row_color = GREEN if tag == "G" else PURPLE
                    result_text, _ = format_error(row["error"])
                    lines.append(
                        {
                            "type": "data",
                            "level": str(level),
                            "trial": "Tag",
                            "result": result_text,
                            "result_color": row_color,
                            "tag": tag,
                            "tag_color": row_color,
                            "row_color": row_color,
                        }
                    )
        else:
            for idx, error in enumerate(errors, 1):
                result_text, result_color = format_error(error)
                lines.append(
                    {
                        "type": "data",
                        "level": str(level),
                        "trial": str(idx),
                        "result": result_text,
                        "result_color": result_color,
                        "tag": "",
                        "tag_color": SUBTEXT,
                        "row_color": None,
                    }
                )
        if repeats_by_level.get(level, 1) > 1 and errors:
            avg = average_absolute(errors)
            result_text, result_color = format_error_avg(avg)
            lines.append(
                {
                    "type": "data",
                    "level": str(level),
                    "trial": "Avg",
                    "result": result_text,
                    "result_color": result_color,
                    "tag": "",
                    "tag_color": SUBTEXT,
                    "row_color": None,
                }
            )
        lines.append({"type": "blank"})

    lines_per_page = max(1, int((HEIGHT - 160) / line_height))
    total_pages = max(1, math.ceil(len(lines) / lines_per_page))
    page = 0

    while True:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                sys.exit(0)
            if event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_SPACE, pygame.K_RETURN):
                    if page + 1 >= total_pages:
                        return
                    page += 1
                if event.key in (pygame.K_ESCAPE, pygame.K_q):
                    pygame.quit()
                    sys.exit(0)

        screen.fill(BLACK)
        draw_text_center(screen, "All Levels Summary", title_font, TEXT, 60)

        start = page * lines_per_page
        end = min(len(lines), start + lines_per_page)
        y = 100
        x_level = 100
        x_trial = 200
        x_result = 320
        x_tag = 520
        for row in lines[start:end]:
            if row.get("type") == "blank":
                y += line_height
                continue
            if row.get("type") == "header":
                draw_text_left(screen, row["level"], text_font, TEXT, x_level, y)
                draw_text_left(screen, row["trial"], text_font, TEXT, x_trial, y)
                draw_text_left(screen, row["result"], text_font, TEXT, x_result, y)
                draw_text_left(screen, row["tag"], text_font, TEXT, x_tag, y)
            else:
                row_color = row.get("row_color")
                level_color = row_color or SUBTEXT
                trial_color = row_color or SUBTEXT
                draw_text_left(screen, row["level"], text_font, level_color, x_level, y)
                draw_text_left(screen, row["trial"], text_font, trial_color, x_trial, y)
                draw_text_left(screen, row["result"], text_font, row["result_color"], x_result, y)
                if row["tag"]:
                    draw_text_left(screen, row["tag"], text_font, row["tag_color"], x_tag, y)
            y += line_height

        draw_text_center(
            screen,
            f"Page {page + 1}/{total_pages} - Press SPACE to continue",
            hint_font,
            SUBTEXT,
            HEIGHT - 36,
        )
        pygame.display.flip()
        clock.tick(FPS)


def main():
    pygame.init()
    pygame.display.set_caption("Reaction Timing Game")
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.mouse.set_visible(False)
    clock = pygame.time.Clock()

    while True:
        main_menu(screen, clock)
        level_choice, repeats = level_menu(screen, clock)
        if level_choice == "back":
            continue

        if level_choice is None:
            repeats = all_levels_menu(screen, clock, repeats)
            if repeats is None:
                continue
            levels = list(range(1, 6))
        else:
            levels = [level_choice]

        if level_choice is None:
            results_by_level = {}
            rows_by_level = {}
            for level in levels:
                errors = []
                rows = []
                target_repeats = repeats.get(level, 1)
                trial = 0
                while trial < target_repeats:
                    error_ms = run_level(screen, clock, level)
                    tag = flash_result(screen, clock, level, error_ms)
                    if tag in ("R", "G"):
                        rows.append(
                            {
                                "kind": "tag",
                                "error": error_ms,
                                "tag": tag,
                            }
                        )
                        continue
                    errors.append(error_ms)
                    trial += 1
                    rows.append(
                        {
                            "kind": "result",
                            "trial": trial,
                            "error": error_ms,
                            "tag": None,
                        }
                    )
                results_by_level[level] = errors
                rows_by_level[level] = rows
                if repeats.get(level, 1) > 1:
                    flash_average(screen, clock, level, errors)
            flash_summary(screen, clock, results_by_level, repeats, rows_by_level)
        else:
            for level in levels:
                errors = []
                target_repeats = repeats.get(level, 1)
                trial = 0
                while trial < target_repeats:
                    error_ms = run_level(screen, clock, level)
                    tag = flash_result(screen, clock, level, error_ms)
                    if tag in ("R", "G"):
                        continue
                    errors.append(error_ms)
                    trial += 1
                if repeats.get(level, 1) > 1:
                    flash_average(screen, clock, level, errors)

    pygame.quit()


if __name__ == "__main__":
    main()



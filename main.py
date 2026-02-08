from __future__ import annotations

import argparse
import array
import math
import os
import random
import sys
from collections import deque
from dataclasses import dataclass
from pathlib import Path

import pygame
from PIL import Image


SCREEN_W = 1280
SCREEN_H = 720
FPS = 60
GRAVITY = 2300.0
AUDIO_RATE = 44100
AUDIO_BUFFER = 512
ICE_FORM_DURATION = 5.0


PENGUIN_SHEET = "36D4C2BE-D51E-4D95-B450-4FD4E16407C3.png"
ITEM_SHEET = "7B3AB01D-2F20-42B3-A2B9-9ED936FD963C.png"
TERRAIN_SHEET = "ACCBE598-7414-4428-B203-3756FA92ED1C.png"
ENEMY_SHEET = "8904A2CF-143F-403C-B278-3DFC7B8165CD_4_5005_c.jpeg"

# Inclusive coordinates (x0, y0, x1, y1)
TERRAIN_BOXES = {
    "ground": (86, 236, 975, 450),
    "platform_a": (118, 539, 617, 679),
    "platform_b": (1064, 243, 1444, 458),
    "platform_c": (647, 532, 807, 657),
    "crystal_a": (107, 778, 518, 965),
    "crystal_b": (524, 782, 937, 965),
    "crystal_c": (975, 820, 1420, 961),
}

ITEM_BOXES = {
    "star": (312, 634, 388, 701),
    "coin": (979, 782, 1067, 857),
    "heart": (971, 619, 1074, 700),
    "enemy": (975, 335, 1231, 529),
    "goal": (1064, 641, 1496, 962),
}

PENGUIN_ANIMS = {
    # row 1: calm walk-like poses -> idle loop
    "idle": [0, 1, 2, 1],
    # row 2: clear stepping cycle
    "walk": [5, 6, 7, 8, 9, 8, 7, 6],
    # row 4: energetic action poses for high-speed run
    "run": [15, 16, 17, 18, 17, 16],
    # row 3: readable airborne poses
    "jump_up": [12],
    "jump_mid": [13],
    "jump_down": [14],
    # row 5: victory/emote loop
    "celebrate": [20, 21, 22, 23, 24, 23, 22, 21],
    # row 6: ice special poses
    "ice_form": [28, 29, 28, 27],
    "ice_attack": [27, 29, 27, 28],
}

PENGUIN_ANIM_RATES = {
    "idle": 2.8,
    "walk": 8.6,
    "run": 13.2,
    "jump_up": 1.0,
    "jump_mid": 1.0,
    "jump_down": 1.0,
    "celebrate": 7.8,
    "ice_form": 5.8,
    "ice_attack": 16.0,
}

DIFFICULTY_OPTIONS = ["easy", "normal", "hard"]
DIFFICULTY_SETTINGS = {
    "easy": {
        "label": "Easy",
        "description": "More lives, fewer enemies",
        "start_lives": 5,
        "max_lives": 6,
        "enemy_speed": 0.82,
        "enemy_positions": [980, 2280, 4020, 5940, 7920],
        "enemy_mix": ["walker", "blob", "walker", "bat"],
        "heart_drop_chance": 0.35,
    },
    "normal": {
        "label": "Normal",
        "description": "Standard balance",
        "start_lives": 3,
        "max_lives": 5,
        "enemy_speed": 1.00,
        "enemy_positions": [980, 2080, 3450, 5390, 7030, 7920, 8820],
        "enemy_mix": ["walker", "skater", "blob", "bat"],
        "heart_drop_chance": 0.2,
    },
    "hard": {
        "label": "Hard",
        "description": "Fewer lives, more enemies",
        "start_lives": 2,
        "max_lives": 4,
        "enemy_speed": 1.22,
        "enemy_positions": [860, 1780, 2400, 3520, 4300, 5220, 6100, 7000, 7900, 8800],
        "enemy_mix": ["walker", "skater", "blob", "bat", "skater", "bat"],
        "heart_drop_chance": 0.12,
    },
}


NOTE_TO_INDEX = {
    "C": 0,
    "C#": 1,
    "D": 2,
    "D#": 3,
    "E": 4,
    "F": 5,
    "F#": 6,
    "G": 7,
    "G#": 8,
    "A": 9,
    "A#": 10,
    "B": 11,
}


def note_to_freq(note: str | None) -> float:
    if not note or note == "R":
        return 0.0
    if len(note) == 2:
        key = note[0]
        octave = int(note[1])
    else:
        key = note[:2]
        octave = int(note[2])
    midi = (octave + 1) * 12 + NOTE_TO_INDEX[key]
    return 440.0 * (2.0 ** ((midi - 69) / 12.0))


def make_silence(duration: float) -> array.array:
    count = max(1, int(AUDIO_RATE * max(0.0, duration)))
    return array.array("h", [0]) * count


def synth_wave(
    duration: float,
    frequency: float,
    *,
    volume: float = 0.4,
    wave: str = "sine",
    frequency_end: float | None = None,
    attack: float = 0.01,
    release: float = 0.06,
    vibrato_hz: float = 0.0,
    vibrato_depth: float = 0.0,
    noise_mix: float = 0.0,
) -> array.array:
    count = max(1, int(AUDIO_RATE * max(0.0, duration)))
    out = array.array("h")
    phase = 0.0
    two_pi = math.tau
    start = max(1.0, frequency)
    end = max(1.0, frequency_end if frequency_end is not None else frequency)
    attack_n = max(1, int(attack * AUDIO_RATE))
    release_n = max(1, int(release * AUDIO_RATE))

    for i in range(count):
        t = i / AUDIO_RATE
        lerp = i / max(1, count - 1)
        current = start + (end - start) * lerp
        if vibrato_hz > 0.0 and vibrato_depth > 0.0:
            current *= 1.0 + math.sin(two_pi * vibrato_hz * t) * vibrato_depth
        phase += two_pi * current / AUDIO_RATE

        if wave == "square":
            value = 1.0 if math.sin(phase) >= 0.0 else -1.0
        elif wave == "triangle":
            value = (2.0 / math.pi) * math.asin(math.sin(phase))
        elif wave == "saw":
            p = (phase / two_pi) % 1.0
            value = 2.0 * p - 1.0
        else:
            value = math.sin(phase)

        if noise_mix > 0.0:
            value = value * (1.0 - noise_mix) + random.uniform(-1.0, 1.0) * noise_mix

        env = 1.0
        if i < attack_n:
            env *= i / attack_n
        if i > count - release_n:
            env *= max(0.0, (count - i) / release_n)

        sample = max(-1.0, min(1.0, value * env * volume))
        out.append(int(sample * 32767))
    return out


def append_note_sequence(
    track: array.array,
    events: list[tuple[str, float]],
    *,
    bpm: float,
    wave: str = "sine",
    volume: float = 0.4,
    staccato: float = 0.9,
    transpose: int = 0,
) -> None:
    beat_sec = 60.0 / bpm
    ratio = max(0.05, min(1.0, staccato))
    for note, beats in events:
        dur = max(0.02, beats * beat_sec)
        if note == "R":
            track.extend(make_silence(dur))
            continue
        freq = note_to_freq(note) * (2.0 ** (transpose / 12.0))
        tone_dur = dur * ratio
        rest_dur = max(0.0, dur - tone_dur)
        track.extend(synth_wave(tone_dur, freq, volume=volume, wave=wave))
        if rest_dur > 0.0:
            track.extend(make_silence(rest_dur))


def mix_tracks(tracks: list[array.array], volume: float = 0.85) -> bytes:
    if not tracks:
        return b""
    max_len = max(len(track) for track in tracks)
    mixed = array.array("h", [0]) * max_len
    gain = volume / max(1, len(tracks))

    for track in tracks:
        for i, sample in enumerate(track):
            value = mixed[i] + int(sample * gain)
            if value > 32767:
                value = 32767
            elif value < -32768:
                value = -32768
            mixed[i] = value
    return mixed.tobytes()


@dataclass
class Platform:
    rect: pygame.Rect
    surface: pygame.Surface


@dataclass
class Decoration:
    x: float
    y: float
    surface: pygame.Surface
    parallax: float


@dataclass
class Collectible:
    rect: pygame.Rect
    surface: pygame.Surface
    kind: str
    counts_for_goal: bool = True
    dynamic: bool = False
    picked: bool = False
    phase: float = 0.0

    @property
    def value(self) -> int:
        if self.kind == "coin":
            return 20
        if self.kind == "heart":
            return 0
        return 10


@dataclass
class EnemyVariant:
    key: str
    frames: list[pygame.Surface]
    behavior: str
    base_speed: float
    size: tuple[int, int]


class Player:
    def __init__(self, x: float, y: float, frames: list[pygame.Surface]) -> None:
        self.frames = frames
        self.rect = pygame.Rect(int(x), int(y), 64, 74)
        self.pos = pygame.Vector2(self.rect.x, self.rect.y)
        self.vx = 0.0
        self.vy = 0.0
        self.facing = 1
        self.on_ground = False
        self.anim_timer = 0.0
        self.jump_queued = False
        self.invincible = 0.0
        self.double_jump_unlocked = False
        self.jumps_used = 0
        self.ice_form_timer = 0.0
        self.ice_attack_timer = 0.0
        self.ice_cooldown = 0.0

    def queue_jump(self) -> None:
        self.jump_queued = True

    def hurt(self) -> None:
        self.invincible = 1.2

    def reset(self, x: float, y: float) -> None:
        self.pos.update(x, y)
        self.rect.topleft = (int(x), int(y))
        self.vx = 0.0
        self.vy = 0.0
        self.on_ground = False
        self.invincible = 0.5
        self.jumps_used = 0
        self.ice_form_timer = 0.0
        self.ice_attack_timer = 0.0
        self.ice_cooldown = 0.0

    def unlock_double_jump(self) -> None:
        self.double_jump_unlocked = True

    def toggle_ice_form(self) -> bool:
        if self.ice_form_timer > 0.0:
            self.ice_form_timer = 0.0
            return False
        self.ice_form_timer = ICE_FORM_DURATION
        return True

    def try_ice_attack(self) -> bool:
        if self.ice_cooldown > 0.0 or self.ice_attack_timer > 0.0:
            return False
        self.ice_form_timer = max(self.ice_form_timer, 1.1)
        self.ice_attack_timer = 0.28
        self.ice_cooldown = 1.5
        # short dash to make attack feel active
        self.vx += self.facing * 180.0
        self.vx = max(-520.0, min(520.0, self.vx))
        return True

    def ice_attack_rect(self) -> pygame.Rect | None:
        if self.ice_attack_timer <= 0.0:
            return None
        width = 112
        height = 84
        cx = self.rect.centerx + self.facing * 58
        cy = self.rect.centery - 6
        return pygame.Rect(int(cx - width / 2), int(cy - height / 2), width, height)

    def update(
        self,
        dt: float,
        moving: float,
        platforms: list[Platform],
    ) -> bool:
        move_speed = 390.0
        if self.ice_form_timer > 0.0:
            move_speed = 435.0
        accel = 2800.0 if self.on_ground else 1800.0
        decel = 3300.0 if self.on_ground else 1100.0

        if moving != 0.0:
            target = moving * move_speed
            if self.vx < target:
                self.vx = min(target, self.vx + accel * dt)
            else:
                self.vx = max(target, self.vx - accel * dt)
            self.facing = 1 if moving > 0 else -1
        elif self.vx > 0.0:
            self.vx = max(0.0, self.vx - decel * dt)
        else:
            self.vx = min(0.0, self.vx + decel * dt)

        jumped = False
        if self.jump_queued:
            if self.on_ground:
                self.vy = -860.0
                self.on_ground = False
                self.jumps_used = 1
                jumped = True
            elif self.double_jump_unlocked and self.jumps_used < 2:
                self.vy = -740.0
                self.jumps_used += 1
                jumped = True
        self.jump_queued = False

        self.vy = min(self.vy + GRAVITY * dt, 980.0)

        self.pos.x += self.vx * dt
        self.rect.x = int(round(self.pos.x))
        for platform in platforms:
            if not self.rect.colliderect(platform.rect):
                continue
            if self.vx > 0:
                self.rect.right = platform.rect.left
            elif self.vx < 0:
                self.rect.left = platform.rect.right
            self.pos.x = self.rect.x
            self.vx = 0.0

        self.pos.y += self.vy * dt
        self.rect.y = int(round(self.pos.y))
        self.on_ground = False
        for platform in platforms:
            if not self.rect.colliderect(platform.rect):
                continue
            if self.vy > 0:
                self.rect.bottom = platform.rect.top
                self.on_ground = True
            elif self.vy < 0:
                self.rect.top = platform.rect.bottom
            self.pos.y = self.rect.y
            self.vy = 0.0

        if self.on_ground:
            self.jumps_used = 0

        self.anim_timer += dt
        self.invincible = max(0.0, self.invincible - dt)
        self.ice_form_timer = max(0.0, self.ice_form_timer - dt)
        self.ice_attack_timer = max(0.0, self.ice_attack_timer - dt)
        self.ice_cooldown = max(0.0, self.ice_cooldown - dt)
        return jumped

    def current_frame(self, celebrate: bool = False) -> pygame.Surface:
        # curated animation sets for cleaner motion
        if celebrate:
            anim = "celebrate"
        elif self.ice_attack_timer > 0.0:
            anim = "ice_attack"
        elif self.ice_form_timer > 0.0:
            anim = "ice_form"
        elif not self.on_ground:
            if self.vy < -220:
                anim = "jump_up"
            elif self.vy > 260:
                anim = "jump_down"
            else:
                anim = "jump_mid"
        else:
            speed = abs(self.vx)
            if speed < 35:
                anim = "idle"
            elif speed < 210:
                anim = "walk"
            else:
                anim = "run"

        frames = PENGUIN_ANIMS[anim]
        rate = PENGUIN_ANIM_RATES[anim]
        if len(frames) == 1:
            index = frames[0]
        else:
            index = frames[int(self.anim_timer * rate) % len(frames)]

        image = self.frames[index]
        if self.facing > 0:
            image = pygame.transform.flip(image, True, False)
        return image


class Enemy:
    def __init__(self, x: float, y: float, variant: EnemyVariant, speed_scale: float = 1.0) -> None:
        self.variant = variant
        self.rect = pygame.Rect(int(x), int(y), variant.size[0], variant.size[1])
        self.pos = pygame.Vector2(self.rect.x, self.rect.y)
        self.speed_scale = speed_scale
        self.base_speed = variant.base_speed
        self.vx = random.choice([-self.base_speed, self.base_speed]) * self.speed_scale
        self.vy = 0.0
        self.frames = variant.frames
        self.anim_timer = random.random() * 10.0
        self.behavior = variant.behavior
        self.base_y = float(y)
        self.float_amp = random.uniform(14.0, 24.0)
        self.float_phase = random.random() * math.tau
        self.alive = True

    def update(self, dt: float, platforms: list[Platform], world_width: int) -> None:
        if not self.alive:
            return

        self.anim_timer += dt
        if self.behavior == "flyer":
            self.pos.x += self.vx * dt
            if self.pos.x < 40:
                self.pos.x = 40
                self.vx = abs(self.vx)
            elif self.pos.x + self.rect.width > world_width - 40:
                self.pos.x = world_width - 40 - self.rect.width
                self.vx = -abs(self.vx)

            float_y = self.base_y + math.sin(self.anim_timer * 3.1 + self.float_phase) * self.float_amp
            self.pos.y = float_y
            self.rect.x = int(round(self.pos.x))
            self.rect.y = int(round(self.pos.y))
            return

        self.vy = min(self.vy + GRAVITY * dt, 900.0)

        self.pos.x += self.vx * dt
        self.rect.x = int(round(self.pos.x))
        hit_wall = False
        for platform in platforms:
            if not self.rect.colliderect(platform.rect):
                continue
            hit_wall = True
            if self.vx > 0:
                self.rect.right = platform.rect.left
            else:
                self.rect.left = platform.rect.right
            self.pos.x = self.rect.x
            break
        if hit_wall:
            self.vx *= -1

        self.pos.y += self.vy * dt
        self.rect.y = int(round(self.pos.y))
        on_ground = False
        for platform in platforms:
            if not self.rect.colliderect(platform.rect):
                continue
            if self.vy > 0:
                self.rect.bottom = platform.rect.top
                on_ground = True
            elif self.vy < 0:
                self.rect.top = platform.rect.bottom
            self.pos.y = self.rect.y
            self.vy = 0.0

        if on_ground:
            ahead_x = self.rect.centerx + (self.rect.width // 2 + 12 if self.vx > 0 else -(self.rect.width // 2 + 12))
            foot_y = self.rect.bottom + 3
            supported = any(p.rect.collidepoint(ahead_x, foot_y) for p in platforms)
            if not supported:
                self.vx *= -1

    def current_frame(self) -> pygame.Surface:
        if not self.frames:
            raise RuntimeError("Enemy frames are not loaded.")
        if self.behavior == "flyer":
            speed = 11.0
        elif self.variant.key == "skater":
            speed = 10.0
        elif self.variant.key == "blob":
            speed = 6.8
        else:
            speed = 8.8
        return self.frames[int(self.anim_timer * speed) % len(self.frames)]


class IcePenguinGame:
    def __init__(self, asset_dir: Path, headless: bool = False) -> None:
        self.asset_dir = asset_dir
        self.headless = headless

        pygame.init()
        self.screen = pygame.display.set_mode((SCREEN_W, SCREEN_H))
        pygame.display.set_caption("Ice Kingdom Penguin")
        self.clock = pygame.time.Clock()
        self.font = self._load_ui_font(32)
        self.font_small = self._load_ui_font(24)
        self.font_title = self._load_ui_font(56, bold=True)
        self.font_mode = self._load_ui_font(30, bold=True)
        self.font_mode_desc = self._load_ui_font(22)
        self._setup_audio()

        self.difficulty_key = "normal"
        self.difficulty = DIFFICULTY_SETTINGS[self.difficulty_key]
        self.mode_menu_index = DIFFICULTY_OPTIONS.index(self.difficulty_key)
        self.game_state = "playing" if self.headless else "mode_select"

        self.heart_surface: pygame.Surface | None = None
        self.heart_drop_chance = 0.0

        self.assets = self._load_assets()
        self._build_world()

    def _load_ui_font(self, size: int, *, bold: bool = False) -> pygame.font.Font:
        # Prefer JP-capable fonts to avoid garbled text on different OS.
        preferred_names = [
            "Hiragino Sans",
            "Hiragino Kaku Gothic ProN",
            "Yu Gothic UI",
            "Yu Gothic",
            "Meiryo",
            "Noto Sans CJK JP",
            "Noto Sans JP",
            "Source Han Sans JP",
            "IPAexGothic",
            "TakaoGothic",
            "MS Gothic",
        ]
        for name in preferred_names:
            path = pygame.font.match_font(name, bold=bold)
            if path:
                try:
                    return pygame.font.Font(path, size)
                except Exception:
                    continue
        return pygame.font.Font(None, size)

    def _setup_audio(self) -> None:
        self.audio_enabled = False
        self.audio_muted = False
        self.sfx: dict[str, pygame.mixer.Sound] = {}
        self.sfx_volume: dict[str, float] = {}
        self.bgm_channel: pygame.mixer.Channel | None = None

        if self.headless:
            return

        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=AUDIO_RATE, size=-16, channels=1, buffer=AUDIO_BUFFER)
            pygame.mixer.set_num_channels(12)
            pygame.mixer.set_reserved(1)
        except pygame.error:
            return

        self.audio_enabled = True
        self.sfx, self.sfx_volume = self._build_sound_bank()

        bgm = self._build_bgm_sound()
        self.bgm_channel = pygame.mixer.Channel(0)
        self.bgm_channel.set_volume(0.38)
        self.bgm_channel.play(bgm, loops=-1)

    def _build_bgm_sound(self) -> pygame.mixer.Sound:
        bpm = 136.0
        lead = array.array("h")
        counter = array.array("h")
        pad = array.array("h")
        bass = array.array("h")
        arp = array.array("h")
        sparkle = array.array("h")
        rhythm = array.array("h")

        layout = ["I", "A", "B", "A", "C", "A", "B", "D", "C", "E", "A", "F", "C", "G", "B", "H"]

        def render_layout(
            track: array.array,
            motifs: dict[str, list[tuple[str, float]]],
            *,
            wave: str,
            volume: float,
            staccato: float,
            transpose: int = 0,
        ) -> None:
            for key in layout:
                append_note_sequence(
                    track,
                    motifs[key],
                    bpm=bpm,
                    wave=wave,
                    volume=volume,
                    staccato=staccato,
                    transpose=transpose,
                )

        lead_motifs = {
            "I": [("R", 2.0), ("E5", 0.5), ("G5", 0.5), ("A5", 1.0), ("B5", 1.0), ("A5", 1.0), ("G5", 1.0), ("E5", 1.0)],
            "A": [("E5", 0.5), ("G5", 0.5), ("A5", 1.0), ("G5", 0.5), ("E5", 0.5), ("D5", 1.0), ("C5", 0.5), ("D5", 0.5), ("E5", 1.0), ("G5", 0.5), ("A5", 0.5), ("B5", 1.0)],
            "B": [("E5", 0.5), ("G5", 0.5), ("A5", 1.0), ("B5", 0.5), ("C6", 0.5), ("B5", 1.0), ("A5", 0.5), ("G5", 0.5), ("E5", 1.0), ("D5", 0.5), ("E5", 0.5), ("G5", 1.0)],
            "C": [("D5", 0.5), ("F5", 0.5), ("A5", 1.0), ("G5", 1.0), ("E5", 0.5), ("D5", 0.5), ("C5", 1.0), ("D5", 0.5), ("E5", 0.5), ("D5", 1.0), ("C5", 1.0)],
            "D": [("A5", 0.5), ("B5", 0.5), ("C6", 1.0), ("E6", 0.5), ("D6", 0.5), ("C6", 1.0), ("A5", 0.5), ("B5", 0.5), ("C6", 1.0), ("B5", 0.5), ("A5", 0.5), ("G5", 1.0)],
            "E": [("R", 1.0), ("E5", 0.5), ("G5", 0.5), ("A5", 1.0), ("R", 0.5), ("A5", 0.5), ("G5", 1.0), ("E5", 0.5), ("D5", 0.5), ("C5", 1.0), ("D5", 1.0)],
            "F": [("E5", 0.5), ("G5", 0.5), ("A5", 1.0), ("B5", 0.5), ("C6", 0.5), ("D6", 1.0), ("C6", 0.5), ("B5", 0.5), ("A5", 1.0), ("G5", 0.5), ("E5", 0.5), ("D5", 1.0)],
            "G": [("A5", 0.5), ("B5", 0.5), ("C6", 1.0), ("B5", 0.5), ("A5", 0.5), ("G5", 1.0), ("E5", 0.5), ("G5", 0.5), ("A5", 1.0), ("G5", 0.5), ("E5", 0.5), ("D5", 1.0)],
            "H": [("E5", 0.5), ("G5", 0.5), ("A5", 1.0), ("B5", 0.5), ("A5", 0.5), ("G5", 1.0), ("E5", 0.5), ("D5", 0.5), ("C5", 1.0), ("D5", 0.5), ("E5", 0.5), ("C5", 1.0)],
        }
        counter_motifs = {
            "I": [("R", 8.0)],
            "A": [("R", 2.0), ("C5", 1.0), ("B4", 1.0), ("A4", 1.0), ("G4", 1.0), ("A4", 1.0), ("R", 1.0)],
            "B": [("R", 2.0), ("D5", 1.0), ("C5", 1.0), ("B4", 1.0), ("A4", 1.0), ("G4", 1.0), ("R", 1.0)],
            "C": [("R", 2.0), ("A4", 1.0), ("G4", 1.0), ("F4", 1.0), ("E4", 1.0), ("F4", 1.0), ("R", 1.0)],
            "D": [("R", 1.0), ("E5", 1.0), ("G5", 1.0), ("A5", 1.0), ("G5", 1.0), ("E5", 1.0), ("D5", 1.0), ("R", 1.0)],
            "E": [("R", 4.0), ("C5", 1.0), ("D5", 1.0), ("E5", 1.0), ("R", 1.0)],
            "F": [("R", 1.0), ("G5", 1.0), ("A5", 1.0), ("B5", 1.0), ("A5", 1.0), ("G5", 1.0), ("E5", 1.0), ("R", 1.0)],
            "G": [("R", 2.0), ("C5", 1.0), ("D5", 1.0), ("E5", 1.0), ("G5", 1.0), ("R", 2.0)],
            "H": [("R", 2.0), ("B4", 1.0), ("A4", 1.0), ("G4", 1.0), ("E4", 1.0), ("R", 2.0)],
        }
        pad_motifs = {
            "I": [("A3", 2.0), ("C4", 2.0), ("E4", 2.0), ("D4", 2.0)],
            "A": [("A3", 2.0), ("C4", 2.0), ("E4", 2.0), ("G4", 2.0)],
            "B": [("E3", 2.0), ("G3", 2.0), ("B3", 2.0), ("D4", 2.0)],
            "C": [("F3", 2.0), ("A3", 2.0), ("C4", 2.0), ("E4", 2.0)],
            "D": [("D3", 2.0), ("F3", 2.0), ("A3", 2.0), ("C4", 2.0)],
            "E": [("A3", 2.0), ("E4", 2.0), ("C4", 2.0), ("E4", 2.0)],
            "F": [("G3", 2.0), ("B3", 2.0), ("D4", 2.0), ("E4", 2.0)],
            "G": [("F3", 2.0), ("A3", 2.0), ("C4", 2.0), ("D4", 2.0)],
            "H": [("C4", 2.0), ("G3", 2.0), ("E3", 2.0), ("C4", 2.0)],
        }
        bass_motifs = {
            "I": [("A2", 1.0), ("A2", 1.0), ("E2", 1.0), ("E2", 1.0), ("F2", 1.0), ("F2", 1.0), ("C2", 1.0), ("C2", 1.0)],
            "A": [("A2", 1.0), ("A2", 1.0), ("E2", 1.0), ("E2", 1.0), ("F2", 1.0), ("F2", 1.0), ("C2", 1.0), ("C2", 1.0)],
            "B": [("E2", 1.0), ("E2", 1.0), ("B1", 1.0), ("B1", 1.0), ("D2", 1.0), ("D2", 1.0), ("A1", 1.0), ("A1", 1.0)],
            "C": [("F2", 1.0), ("F2", 1.0), ("C2", 1.0), ("C2", 1.0), ("D2", 1.0), ("D2", 1.0), ("A1", 1.0), ("A1", 1.0)],
            "D": [("D2", 1.0), ("D2", 1.0), ("A1", 1.0), ("A1", 1.0), ("E2", 1.0), ("E2", 1.0), ("B1", 1.0), ("B1", 1.0)],
            "E": [("A1", 1.0), ("R", 1.0), ("E2", 1.0), ("R", 1.0), ("F2", 1.0), ("R", 1.0), ("E2", 1.0), ("R", 1.0)],
            "F": [("G2", 1.0), ("G2", 1.0), ("D2", 1.0), ("D2", 1.0), ("E2", 1.0), ("E2", 1.0), ("A1", 1.0), ("A1", 1.0)],
            "G": [("F2", 1.0), ("F2", 1.0), ("C2", 1.0), ("C2", 1.0), ("D2", 1.0), ("D2", 1.0), ("A1", 1.0), ("A1", 1.0)],
            "H": [("C2", 1.0), ("C2", 1.0), ("G1", 1.0), ("G1", 1.0), ("A1", 1.0), ("A1", 1.0), ("E2", 1.0), ("E2", 1.0)],
        }
        arp_motifs = {
            "I": [("A4", 0.5), ("C5", 0.5), ("E5", 0.5), ("C5", 0.5), ("E5", 0.5), ("A5", 0.5), ("E5", 0.5), ("C5", 0.5), ("F4", 0.5), ("A4", 0.5), ("C5", 0.5), ("A4", 0.5), ("C5", 0.5), ("F5", 0.5), ("C5", 0.5), ("A4", 0.5)],
            "A": [("A4", 0.5), ("C5", 0.5), ("E5", 0.5), ("C5", 0.5), ("E5", 0.5), ("A5", 0.5), ("E5", 0.5), ("C5", 0.5), ("A4", 0.5), ("C5", 0.5), ("E5", 0.5), ("C5", 0.5), ("G4", 0.5), ("B4", 0.5), ("D5", 0.5), ("B4", 0.5)],
            "B": [("E4", 0.5), ("G4", 0.5), ("B4", 0.5), ("G4", 0.5), ("B4", 0.5), ("E5", 0.5), ("B4", 0.5), ("G4", 0.5), ("D4", 0.5), ("F4", 0.5), ("A4", 0.5), ("F4", 0.5), ("A4", 0.5), ("D5", 0.5), ("A4", 0.5), ("F4", 0.5)],
            "C": [("F4", 0.5), ("A4", 0.5), ("C5", 0.5), ("A4", 0.5), ("C5", 0.5), ("F5", 0.5), ("C5", 0.5), ("A4", 0.5), ("D4", 0.5), ("F4", 0.5), ("A4", 0.5), ("F4", 0.5), ("A4", 0.5), ("D5", 0.5), ("A4", 0.5), ("F4", 0.5)],
            "D": [("D4", 0.5), ("F4", 0.5), ("A4", 0.5), ("F4", 0.5), ("A4", 0.5), ("D5", 0.5), ("A4", 0.5), ("F4", 0.5), ("E4", 0.5), ("G4", 0.5), ("B4", 0.5), ("G4", 0.5), ("B4", 0.5), ("E5", 0.5), ("B4", 0.5), ("G4", 0.5)],
            "E": [("A4", 0.5), ("E5", 0.5), ("C5", 0.5), ("E5", 0.5), ("A5", 0.5), ("E5", 0.5), ("C5", 0.5), ("E5", 0.5), ("F4", 0.5), ("C5", 0.5), ("A4", 0.5), ("C5", 0.5), ("E5", 0.5), ("C5", 0.5), ("A4", 0.5), ("C5", 0.5)],
            "F": [("G4", 0.5), ("B4", 0.5), ("D5", 0.5), ("B4", 0.5), ("D5", 0.5), ("G5", 0.5), ("D5", 0.5), ("B4", 0.5), ("E4", 0.5), ("G4", 0.5), ("B4", 0.5), ("G4", 0.5), ("B4", 0.5), ("E5", 0.5), ("B4", 0.5), ("G4", 0.5)],
            "G": [("F4", 0.5), ("A4", 0.5), ("C5", 0.5), ("A4", 0.5), ("C5", 0.5), ("F5", 0.5), ("C5", 0.5), ("A4", 0.5), ("D4", 0.5), ("F4", 0.5), ("A4", 0.5), ("F4", 0.5), ("A4", 0.5), ("D5", 0.5), ("A4", 0.5), ("F4", 0.5)],
            "H": [("C4", 0.5), ("E4", 0.5), ("G4", 0.5), ("E4", 0.5), ("G4", 0.5), ("C5", 0.5), ("G4", 0.5), ("E4", 0.5), ("A3", 0.5), ("C4", 0.5), ("E4", 0.5), ("C4", 0.5), ("E4", 0.5), ("A4", 0.5), ("E4", 0.5), ("C4", 0.5)],
        }
        sparkle_motifs = {
            "I": [("R", 8.0)],
            "A": [("E6", 0.5), ("R", 0.5), ("G6", 0.5), ("R", 0.5), ("A6", 0.5), ("R", 0.5), ("G6", 0.5), ("R", 0.5),
                  ("E6", 0.5), ("R", 0.5), ("D6", 0.5), ("R", 0.5), ("C6", 0.5), ("R", 0.5), ("D6", 0.5), ("R", 0.5)],
            "B": [("G6", 0.5), ("R", 0.5), ("E6", 0.5), ("R", 0.5), ("D6", 0.5), ("R", 0.5), ("C6", 0.5), ("R", 0.5),
                  ("E6", 0.5), ("R", 0.5), ("G6", 0.5), ("R", 0.5), ("A6", 0.5), ("R", 0.5), ("G6", 0.5), ("R", 0.5)],
            "C": [("F6", 0.5), ("R", 0.5), ("A6", 0.5), ("R", 0.5), ("G6", 0.5), ("R", 0.5), ("E6", 0.5), ("R", 0.5),
                  ("D6", 0.5), ("R", 0.5), ("C6", 0.5), ("R", 0.5), ("D6", 0.5), ("R", 0.5), ("E6", 0.5), ("R", 0.5)],
            "D": [("A6", 0.5), ("R", 0.5), ("B6", 0.5), ("R", 0.5), ("C7", 0.5), ("R", 0.5), ("B6", 0.5), ("R", 0.5),
                  ("A6", 0.5), ("R", 0.5), ("G6", 0.5), ("R", 0.5), ("E6", 0.5), ("R", 0.5), ("D6", 0.5), ("R", 0.5)],
            "E": [("R", 4.0), ("E6", 0.5), ("R", 0.5), ("G6", 0.5), ("R", 0.5), ("A6", 0.5), ("R", 0.5), ("G6", 0.5), ("R", 0.5)],
            "F": [("G6", 0.5), ("R", 0.5), ("B6", 0.5), ("R", 0.5), ("A6", 0.5), ("R", 0.5), ("G6", 0.5), ("R", 0.5),
                  ("E6", 0.5), ("R", 0.5), ("D6", 0.5), ("R", 0.5), ("C6", 0.5), ("R", 0.5), ("E6", 0.5), ("R", 0.5)],
            "G": [("F6", 0.5), ("R", 0.5), ("A6", 0.5), ("R", 0.5), ("C7", 0.5), ("R", 0.5), ("A6", 0.5), ("R", 0.5),
                  ("G6", 0.5), ("R", 0.5), ("E6", 0.5), ("R", 0.5), ("D6", 0.5), ("R", 0.5), ("C6", 0.5), ("R", 0.5)],
            "H": [("C6", 0.5), ("R", 0.5), ("E6", 0.5), ("R", 0.5), ("G6", 0.5), ("R", 0.5), ("E6", 0.5), ("R", 0.5),
                  ("A6", 0.5), ("R", 0.5), ("G6", 0.5), ("R", 0.5), ("E6", 0.5), ("R", 0.5), ("C6", 0.5), ("R", 0.5)],
        }

        render_layout(lead, lead_motifs, wave="triangle", volume=0.40, staccato=0.87)
        render_layout(counter, counter_motifs, wave="sine", volume=0.24, staccato=0.92)
        render_layout(pad, pad_motifs, wave="sine", volume=0.18, staccato=0.98)
        render_layout(bass, bass_motifs, wave="square", volume=0.34, staccato=0.90)
        render_layout(arp, arp_motifs, wave="triangle", volume=0.20, staccato=0.78)
        render_layout(sparkle, sparkle_motifs, wave="triangle", volume=0.14, staccato=0.62)

        rhythm_events: list[tuple[str, float]] = []
        bars = len(layout) * 2
        for bar in range(bars):
            if bar % 4 in (0, 2):
                rhythm_events.extend([("C6", 0.25), ("R", 0.25), ("C6", 0.25), ("R", 0.25)])
                rhythm_events.extend([("C6", 0.25), ("R", 0.25), ("C6", 0.25), ("R", 0.25)])
                rhythm_events.extend([("C6", 0.25), ("R", 0.25), ("C6", 0.25), ("R", 0.25)])
                rhythm_events.extend([("C6", 0.25), ("R", 0.25), ("C6", 0.25), ("R", 0.25)])
            else:
                rhythm_events.extend([("R", 0.25), ("C6", 0.25), ("R", 0.25), ("C6", 0.25)])
                rhythm_events.extend([("R", 0.25), ("C6", 0.25), ("R", 0.25), ("C6", 0.25)])
                rhythm_events.extend([("R", 0.25), ("C6", 0.25), ("R", 0.25), ("C6", 0.25)])
                rhythm_events.extend([("R", 0.25), ("C6", 0.25), ("R", 0.25), ("C6", 0.25)])
        append_note_sequence(rhythm, rhythm_events, bpm=bpm, wave="square", volume=0.08, staccato=0.20, transpose=12)

        lead.extend(make_silence(0.03))
        counter.extend(make_silence(0.03))
        pad.extend(make_silence(0.03))
        bass.extend(make_silence(0.03))
        arp.extend(make_silence(0.03))
        sparkle.extend(make_silence(0.03))
        rhythm.extend(make_silence(0.03))
        data = mix_tracks([lead, counter, pad, bass, arp, sparkle, rhythm], volume=0.90)
        return pygame.mixer.Sound(buffer=data)

    def _build_sound_bank(self) -> tuple[dict[str, pygame.mixer.Sound], dict[str, float]]:
        sounds: dict[str, pygame.mixer.Sound] = {}
        volumes: dict[str, float] = {}

        jump = array.array("h")
        jump.extend(
            synth_wave(
                0.12,
                440.0,
                wave="square",
                frequency_end=820.0,
                volume=0.55,
                attack=0.004,
                release=0.05,
            )
        )
        jump.extend(synth_wave(0.05, 980.0, wave="triangle", volume=0.16, attack=0.0, release=0.04))
        sounds["jump"] = pygame.mixer.Sound(buffer=jump.tobytes())
        volumes["jump"] = 0.60

        pickup = array.array("h")
        append_note_sequence(
            pickup,
            [("E6", 0.25), ("A6", 0.25), ("C7", 0.25)],
            bpm=190.0,
            wave="triangle",
            volume=0.55,
            staccato=0.82,
        )
        sounds["pickup"] = pygame.mixer.Sound(buffer=pickup.tobytes())
        volumes["pickup"] = 0.65

        heart = array.array("h")
        append_note_sequence(
            heart,
            [("C6", 0.3), ("E6", 0.3), ("A6", 0.45)],
            bpm=180.0,
            wave="sine",
            volume=0.58,
            staccato=0.90,
        )
        sounds["heart"] = pygame.mixer.Sound(buffer=heart.tobytes())
        volumes["heart"] = 0.68

        stomp = synth_wave(
            0.14,
            180.0,
            wave="triangle",
            frequency_end=110.0,
            volume=0.72,
            attack=0.0,
            release=0.09,
        )
        sounds["stomp"] = pygame.mixer.Sound(buffer=stomp.tobytes())
        volumes["stomp"] = 0.60

        hurt = synth_wave(
            0.22,
            360.0,
            wave="saw",
            frequency_end=120.0,
            volume=0.70,
            attack=0.0,
            release=0.12,
            noise_mix=0.18,
        )
        sounds["hurt"] = pygame.mixer.Sound(buffer=hurt.tobytes())
        volumes["hurt"] = 0.68

        restart = array.array("h")
        append_note_sequence(
            restart,
            [("G5", 0.35), ("D5", 0.35), ("B4", 0.45)],
            bpm=200.0,
            wave="triangle",
            volume=0.50,
            staccato=0.85,
        )
        sounds["restart"] = pygame.mixer.Sound(buffer=restart.tobytes())
        volumes["restart"] = 0.62

        clear = array.array("h")
        append_note_sequence(
            clear,
            [("C5", 0.4), ("E5", 0.4), ("G5", 0.4), ("C6", 0.8), ("E6", 0.8)],
            bpm=190.0,
            wave="triangle",
            volume=0.56,
            staccato=0.87,
        )
        sounds["clear"] = pygame.mixer.Sound(buffer=clear.tobytes())
        volumes["clear"] = 0.72

        ice_cast = array.array("h")
        append_note_sequence(
            ice_cast,
            [("A5", 0.2), ("C6", 0.2), ("E6", 0.3)],
            bpm=210.0,
            wave="triangle",
            volume=0.56,
            staccato=0.9,
        )
        sounds["ice_cast"] = pygame.mixer.Sound(buffer=ice_cast.tobytes())
        volumes["ice_cast"] = 0.72

        ice_hit = synth_wave(
            0.20,
            920.0,
            wave="triangle",
            frequency_end=280.0,
            volume=0.68,
            attack=0.0,
            release=0.1,
            noise_mix=0.06,
        )
        sounds["ice_hit"] = pygame.mixer.Sound(buffer=ice_hit.tobytes())
        volumes["ice_hit"] = 0.74

        return sounds, volumes

    def _play_sfx(self, name: str) -> None:
        if not self.audio_enabled or self.audio_muted:
            return
        sound = self.sfx.get(name)
        if sound is None:
            return
        channel = pygame.mixer.find_channel(True)
        if channel is None:
            return
        channel.set_volume(self.sfx_volume.get(name, 0.6))
        channel.play(sound)

    def _toggle_mute(self) -> None:
        if not self.audio_enabled:
            return
        self.audio_muted = not self.audio_muted
        volume = 0.0 if self.audio_muted else 0.38
        if self.bgm_channel is not None:
            self.bgm_channel.set_volume(volume)
        self.message_text = "Audio OFF" if self.audio_muted else "Audio ON"
        self.message_timer = 1.0

    def _set_difficulty(self, difficulty_key: str) -> None:
        if difficulty_key not in DIFFICULTY_SETTINGS:
            return
        self.difficulty_key = difficulty_key
        self.difficulty = DIFFICULTY_SETTINGS[difficulty_key]

    def _pil_crop(self, image: Image.Image, box: tuple[int, int, int, int], pad: int = 0) -> Image.Image:
        x0, y0, x1, y1 = box
        x0 = max(0, x0 - pad)
        y0 = max(0, y0 - pad)
        x1 = min(image.width - 1, x1 + pad)
        y1 = min(image.height - 1, y1 + pad)
        return image.crop((x0, y0, x1 + 1, y1 + 1))

    def _pil_to_surface(self, image: Image.Image) -> pygame.Surface:
        rgba = image.convert("RGBA")
        surface = pygame.image.fromstring(rgba.tobytes(), rgba.size, "RGBA")
        return surface.convert_alpha()

    def _strip_checker_bg(self, image: Image.Image) -> Image.Image:
        rgba = image.convert("RGBA")
        px = rgba.load()
        w, h = rgba.size

        def is_bg(color: tuple[int, int, int, int]) -> bool:
            r, g, b, _ = color
            bright = (r + g + b) / 3
            sat = max(r, g, b) - min(r, g, b)
            return bright > 220 and sat < 24

        q: deque[tuple[int, int]] = deque()
        seen = [[False] * w for _ in range(h)]

        for x in range(w):
            q.append((x, 0))
            q.append((x, h - 1))
        for y in range(h):
            q.append((0, y))
            q.append((w - 1, y))

        while q:
            x, y = q.popleft()
            if not (0 <= x < w and 0 <= y < h):
                continue
            if seen[y][x]:
                continue
            seen[y][x] = True
            if not is_bg(px[x, y]):
                continue

            r, g, b, _ = px[x, y]
            px[x, y] = (r, g, b, 0)
            q.append((x + 1, y))
            q.append((x - 1, y))
            q.append((x, y + 1))
            q.append((x, y - 1))

        return rgba

    def _strip_light_bg(self, image: Image.Image) -> Image.Image:
        rgba = image.convert("RGBA")
        px = rgba.load()
        w, h = rgba.size

        def is_bg(color: tuple[int, int, int, int]) -> bool:
            r, g, b, _ = color
            bright = (r + g + b) / 3
            sat = max(r, g, b) - min(r, g, b)
            return bright > 210 and sat < 35

        q: deque[tuple[int, int]] = deque()
        seen = [[False] * w for _ in range(h)]

        for x in range(w):
            q.append((x, 0))
            q.append((x, h - 1))
        for y in range(h):
            q.append((0, y))
            q.append((w - 1, y))

        while q:
            x, y = q.popleft()
            if not (0 <= x < w and 0 <= y < h):
                continue
            if seen[y][x]:
                continue
            seen[y][x] = True
            if not is_bg(px[x, y]):
                continue

            r, g, b, _ = px[x, y]
            px[x, y] = (r, g, b, 0)
            q.append((x + 1, y))
            q.append((x - 1, y))
            q.append((x, y + 1))
            q.append((x, y - 1))

        return rgba

    def _extract_alpha_components(self, image: Image.Image, min_pixels: int = 300) -> list[tuple[int, int, int, int]]:
        alpha = image.convert("RGBA").getchannel("A")
        px = alpha.load()
        w, h = image.size
        seen = [[False] * w for _ in range(h)]
        boxes: list[tuple[int, int, int, int, int]] = []

        for y in range(h):
            for x in range(w):
                if seen[y][x] or px[x, y] < 15:
                    continue
                q: deque[tuple[int, int]] = deque([(x, y)])
                seen[y][x] = True
                min_x = max_x = x
                min_y = max_y = y
                count = 0
                while q:
                    cx, cy = q.popleft()
                    count += 1
                    min_x = min(min_x, cx)
                    max_x = max(max_x, cx)
                    min_y = min(min_y, cy)
                    max_y = max(max_y, cy)
                    for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                        if not (0 <= nx < w and 0 <= ny < h):
                            continue
                        if seen[ny][nx] or px[nx, ny] < 15:
                            continue
                        seen[ny][nx] = True
                        q.append((nx, ny))

                if count >= min_pixels:
                    boxes.append((min_y, min_x, max_y, max_x, count))

        boxes.sort()
        return [(x0, y0, x1, y1) for y0, x0, y1, x1, _ in boxes]

    def _group_boxes_by_rows(
        self,
        boxes: list[tuple[int, int, int, int]],
        row_gap: float,
        min_per_row: int = 1,
    ) -> list[list[tuple[int, int, int, int]]]:
        grouped: list[tuple[float, list[tuple[int, int, int, int]]]] = []
        for box in sorted(boxes, key=lambda b: (b[1], b[0])):
            center_y = (box[1] + box[3]) * 0.5
            if not grouped or abs(center_y - grouped[-1][0]) > row_gap:
                grouped.append((center_y, [box]))
            else:
                mean, row = grouped[-1]
                row.append(box)
                next_mean = (mean * (len(row) - 1) + center_y) / len(row)
                grouped[-1] = (next_mean, row)
        rows = [sorted(row, key=lambda b: b[0]) for _, row in grouped if len(row) >= min_per_row]
        return rows

    def _build_uniform_frames(
        self,
        source: Image.Image,
        boxes: list[tuple[int, int, int, int]],
        out_size: tuple[int, int],
        *,
        limit: int,
        pingpong: bool = False,
    ) -> list[pygame.Surface]:
        selected = sorted(boxes, key=lambda b: b[0])[:limit]
        crops = [self._pil_crop(source, box, pad=2) for box in selected]
        if not crops:
            return []

        max_w = max(c.width for c in crops)
        max_h = max(c.height for c in crops)
        frames: list[pygame.Surface] = []
        for crop in crops:
            canvas = Image.new("RGBA", (max_w, max_h), (0, 0, 0, 0))
            x = (max_w - crop.width) // 2
            y = max_h - crop.height
            canvas.alpha_composite(crop, (x, y))
            frames.append(self._scaled(self._pil_to_surface(canvas), out_size[0], out_size[1]))

        if pingpong and len(frames) >= 3:
            frames = frames + frames[-2:0:-1]
        return frames

    def _load_assets(self) -> dict[str, object]:
        penguin_image = Image.open(self.asset_dir / PENGUIN_SHEET).convert("RGBA")
        penguin_boxes = self._extract_alpha_components(penguin_image, min_pixels=300)
        penguin_boxes = [
            box
            for box in penguin_boxes
            if 120 <= (box[2] - box[0] + 1) <= 230 and 150 <= (box[3] - box[1] + 1) <= 230
        ]
        penguin_rows = self._group_boxes_by_rows(penguin_boxes, row_gap=120.0, min_per_row=4)
        penguin_sequence = [box for row in penguin_rows for box in row[:5]]
        penguin_frames = self._build_uniform_frames(penguin_image, penguin_sequence, (92, 92), limit=len(penguin_sequence))

        required = max(idx for seq in PENGUIN_ANIMS.values() for idx in seq) + 1
        if len(penguin_frames) < required:
            raise RuntimeError("Penguin animation frames could not be extracted from sprite sheet.")

        terrain_image = self._strip_checker_bg(Image.open(self.asset_dir / TERRAIN_SHEET))
        terrain_surfaces: dict[str, pygame.Surface] = {}
        for key, box in TERRAIN_BOXES.items():
            crop = self._pil_crop(terrain_image, box, pad=2)
            terrain_surfaces[key] = self._pil_to_surface(crop)

        item_image = self._strip_checker_bg(Image.open(self.asset_dir / ITEM_SHEET))
        item_surfaces: dict[str, pygame.Surface] = {}
        for key, box in ITEM_BOXES.items():
            crop = self._pil_crop(item_image, box, pad=2)
            item_surfaces[key] = self._pil_to_surface(crop)

        enemy_image = self._strip_light_bg(Image.open(self.asset_dir / ENEMY_SHEET))
        enemy_boxes = [
            box
            for box in self._extract_alpha_components(enemy_image, min_pixels=420)
            if 55 <= (box[2] - box[0] + 1) <= 150 and 40 <= (box[3] - box[1] + 1) <= 120
        ]
        if not enemy_boxes:
            raise RuntimeError("Enemy frames could not be extracted from enemy sprite sheet.")

        enemy_rows = self._group_boxes_by_rows(enemy_boxes, row_gap=44.0, min_per_row=3)
        if len(enemy_rows) < 4:
            enemy_rows = [enemy_boxes[:6], enemy_boxes[:6], enemy_boxes[6:12], enemy_boxes[-6:]]

        walker_boxes = enemy_rows[0]
        skater_boxes = enemy_rows[1]
        blob_boxes = enemy_rows[2]
        bat_boxes = enemy_rows[-1][:4]

        enemy_variants = {
            "walker": EnemyVariant(
                key="walker",
                frames=self._build_uniform_frames(enemy_image, walker_boxes, (76, 64), limit=6, pingpong=True),
                behavior="ground",
                base_speed=116.0,
                size=(60, 54),
            ),
            "skater": EnemyVariant(
                key="skater",
                frames=self._build_uniform_frames(enemy_image, skater_boxes, (78, 64), limit=6, pingpong=True),
                behavior="ground",
                base_speed=132.0,
                size=(60, 52),
            ),
            "blob": EnemyVariant(
                key="blob",
                frames=self._build_uniform_frames(enemy_image, blob_boxes, (84, 62), limit=4, pingpong=True),
                behavior="ground",
                base_speed=94.0,
                size=(66, 50),
            ),
            "bat": EnemyVariant(
                key="bat",
                frames=self._build_uniform_frames(enemy_image, bat_boxes, (84, 56), limit=4, pingpong=True),
                behavior="flyer",
                base_speed=140.0,
                size=(62, 42),
            ),
        }
        walker_fallback = enemy_variants["walker"].frames
        if not walker_fallback:
            raise RuntimeError("Enemy base animation frames could not be extracted.")
        for key, variant in enemy_variants.items():
            if not variant.frames:
                enemy_variants[key] = EnemyVariant(
                    key=variant.key,
                    frames=walker_fallback,
                    behavior=variant.behavior,
                    base_speed=variant.base_speed,
                    size=variant.size,
                )

        return {
            "penguin_frames": penguin_frames,
            "terrain": terrain_surfaces,
            "items": item_surfaces,
            "enemy_variants": enemy_variants,
        }

    def _scaled(self, surf: pygame.Surface, width: int, height: int) -> pygame.Surface:
        return pygame.transform.smoothscale(surf, (width, height))

    def _build_world(self) -> None:
        terrain = self.assets["terrain"]
        items = self.assets["items"]
        settings = self.difficulty

        self.world_width = 9300
        self.ground_y = 610

        self.platforms: list[Platform] = []

        sections = [
            (0, 1500),
            (1660, 1500),
            (3320, 1500),
            (4980, 1500),
            (6640, 2560),
        ]

        ground_textures = [
            terrain["ground"],
            terrain["platform_a"],
            terrain["platform_b"],
        ]
        for section_start, section_width in sections:
            x = section_start
            while x < section_start + section_width:
                width = min(420, section_start + section_width - x)
                tex = random.choice(ground_textures)
                tile = self._scaled(tex, width, 122)
                self.platforms.append(Platform(pygame.Rect(x, self.ground_y, width, 122), tile))
                x += width

        floating_layout = [
            (440, 490, 290, 72),
            (830, 410, 250, 72),
            (1840, 510, 260, 72),
            (2280, 430, 250, 72),
            (3560, 460, 270, 72),
            (4020, 380, 280, 72),
            (5480, 505, 260, 72),
            (5940, 415, 250, 72),
            (7140, 470, 260, 72),
            (7600, 390, 240, 72),
            (8180, 510, 260, 72),
            (8600, 430, 270, 72),
        ]

        floating_textures = [terrain["platform_a"], terrain["platform_b"], terrain["platform_c"]]
        for x, y, w, h in floating_layout:
            tex = random.choice(floating_textures)
            tile = self._scaled(tex, w, h)
            self.platforms.append(Platform(pygame.Rect(x, y, w, h), tile))

        star_surface = self._scaled(items["star"], 46, 46)
        coin_surface = self._scaled(items["coin"], 48, 42)
        heart_surface = self._scaled(items["heart"], 46, 42)
        self.heart_surface = heart_surface
        self.heart_drop_chance = float(settings["heart_drop_chance"])

        self.collectibles: list[Collectible] = []
        collectible_points = [
            (520, 430, "star"),
            (900, 350, "coin"),
            (1890, 450, "star"),
            (2320, 365, "coin"),
            (3420, 545, "star"),
            (3640, 400, "coin"),
            (4080, 320, "star"),
            (5150, 545, "coin"),
            (5660, 442, "star"),
            (6120, 350, "coin"),
            (7260, 410, "star"),
            (7740, 330, "coin"),
            (8240, 450, "star"),
            (8700, 350, "coin"),
            (9040, 500, "heart"),
        ]

        for x, y, kind in collectible_points:
            surface = star_surface
            if kind == "coin":
                surface = coin_surface
            elif kind == "heart":
                surface = heart_surface
            rect = pygame.Rect(x, y, surface.get_width(), surface.get_height())
            counts_for_goal = kind in ("star", "coin")
            self.collectibles.append(
                Collectible(
                    rect=rect,
                    surface=surface,
                    kind=kind,
                    counts_for_goal=counts_for_goal,
                    dynamic=False,
                    phase=random.random() * math.tau,
                )
            )

        enemy_variants = self.assets["enemy_variants"]
        self.enemy_speed_scale = float(settings["enemy_speed"])
        enemy_positions = list(settings["enemy_positions"])
        enemy_mix = list(settings["enemy_mix"])
        self.enemies: list[Enemy] = []
        for i, x in enumerate(enemy_positions):
            kind = enemy_mix[i % len(enemy_mix)] if enemy_mix else "walker"
            variant = enemy_variants.get(kind, enemy_variants["walker"])
            floor_y = self._floor_y_at(x)
            spawn_y = floor_y - variant.size[1]
            if variant.behavior == "flyer":
                spawn_y = max(250, floor_y - 190)
            self.enemies.append(Enemy(x, spawn_y, variant, speed_scale=self.enemy_speed_scale))

        self.goal_surface = self._scaled(items["goal"], 230, 170)
        self.goal_rect = pygame.Rect(self.world_width - 280, self.ground_y - 170, 230, 170)

        crystal_a = self._scaled(terrain["crystal_a"], 250, 110)
        crystal_b = self._scaled(terrain["crystal_b"], 260, 105)
        crystal_c = self._scaled(terrain["crystal_c"], 270, 108)
        self.decorations: list[Decoration] = [
            Decoration(250, 560, crystal_a, 0.85),
            Decoration(1480, 570, crystal_b, 0.85),
            Decoration(2960, 565, crystal_c, 0.83),
            Decoration(4640, 560, crystal_a, 0.84),
            Decoration(6400, 570, crystal_b, 0.84),
            Decoration(8080, 560, crystal_c, 0.82),
        ]

        self.player = Player(120, 450, self.assets["penguin_frames"])
        self.camera_x = 0.0

        self.checkpoints = [120, 1800, 3600, 5600, 7600]
        self.current_checkpoint = 120

        self.start_lives = int(settings["start_lives"])
        self.max_lives = int(settings["max_lives"])
        self.lives = self.start_lives
        self.score = 0
        self.total_collectibles = sum(1 for item in self.collectibles if item.counts_for_goal)
        self.win = False
        self.message_timer = 0.0
        self.message_text = ""

    def _floor_y_at(self, x: int) -> int:
        candidates = [platform.rect.top for platform in self.platforms if platform.rect.left <= x <= platform.rect.right]
        if not candidates:
            return self.ground_y
        return min(candidates)

    def _respawn(self) -> None:
        spawn_x = self.current_checkpoint
        spawn_y = 460
        self.player.reset(spawn_x, spawn_y)

    def _update_checkpoint(self) -> None:
        for point in self.checkpoints:
            if self.player.rect.x >= point:
                self.current_checkpoint = point

    def _spawn_heart_drop(self, x: float) -> None:
        if self.lives >= self.max_lives:
            return
        if self.heart_surface is None:
            return
        active_hearts = sum(1 for item in self.collectibles if item.kind == "heart" and not item.picked and item.dynamic)
        if active_hearts >= 2:
            return
        floor_y = self._floor_y_at(int(x))
        y = floor_y - self.heart_surface.get_height() - 8
        rect = pygame.Rect(
            int(x - self.heart_surface.get_width() / 2),
            int(y),
            self.heart_surface.get_width(),
            self.heart_surface.get_height(),
        )
        self.collectibles.append(
            Collectible(
                rect=rect,
                surface=self.heart_surface,
                kind="heart",
                counts_for_goal=False,
                dynamic=True,
                phase=random.random() * math.tau,
            )
        )

    def _trigger_ice_attack(self) -> None:
        if self.player.try_ice_attack():
            self._play_sfx("ice_cast")
        else:
            self.message_text = "Ice attack recharging..."
            self.message_timer = 0.6

    def _trigger_ice_form(self) -> None:
        if self.player.toggle_ice_form():
            self.message_text = "Ice form activated!"
            self.message_timer = 1.0
            self._play_sfx("ice_cast")
        else:
            self.message_text = "Ice form ended"
            self.message_timer = 0.8

    def _collect_items(self) -> None:
        for item in self.collectibles:
            if item.picked:
                continue
            if not self.player.rect.colliderect(item.rect):
                continue
            item.picked = True
            if item.kind == "heart":
                self.lives = min(self.max_lives, self.lives + 1)
                self.message_text = "Life +1!"
                self.message_timer = 1.3
                self._play_sfx("heart")
            else:
                self.score += item.value
                self._play_sfx("pickup")
                if item.kind in ("star", "coin") and not self.player.double_jump_unlocked:
                    self.player.unlock_double_jump()
                    self.message_text = "Double jump unlocked!"
                    self.message_timer = 1.4

    def _update_enemies(self, dt: float) -> None:
        attack_rect = self.player.ice_attack_rect()
        for enemy in self.enemies:
            enemy.update(dt, self.platforms, self.world_width)
            if not enemy.alive:
                continue

            if attack_rect is not None and attack_rect.colliderect(enemy.rect):
                enemy.alive = False
                self.score += 55
                self._play_sfx("ice_hit")
                if random.random() < self.heart_drop_chance * 0.5:
                    self._spawn_heart_drop(enemy.rect.centerx)
                continue

            if not self.player.rect.colliderect(enemy.rect):
                continue

            stomp = self.player.vy > 120 and self.player.rect.bottom - enemy.rect.top < 26
            if stomp:
                enemy.alive = False
                self.player.vy = -520
                self.score += 40
                self._play_sfx("stomp")
                if random.random() < self.heart_drop_chance:
                    self._spawn_heart_drop(enemy.rect.centerx)
            elif self.player.invincible <= 0.0:
                self.lives -= 1
                self.player.hurt()
                self.message_text = "Ouch!"
                self.message_timer = 1.0
                self._play_sfx("hurt")
                if self.lives <= 0:
                    self._restart_stage()
                else:
                    self._respawn()

    def _restart_stage(self) -> None:
        self.lives = self.start_lives
        self.score = 0
        self.collectibles = [item for item in self.collectibles if not item.dynamic]
        for collectible in self.collectibles:
            collectible.picked = False
        for enemy in self.enemies:
            enemy.alive = True
            enemy.vx = random.choice([-enemy.base_speed, enemy.base_speed]) * self.enemy_speed_scale
            if enemy.behavior == "flyer":
                enemy.pos.y = enemy.base_y
        self.current_checkpoint = 120
        self.win = False
        self.message_text = "Restarted from beginning"
        self.message_timer = 1.8
        self._respawn()
        self._play_sfx("restart")

    def _update_goal(self) -> None:
        if not self.player.rect.colliderect(self.goal_rect):
            return

        collected = sum(1 for item in self.collectibles if item.picked and item.counts_for_goal)
        if collected >= self.total_collectibles:
            self.win = True
            self.message_text = "Clear! Collected all stars in Ice Kingdom!"
            self.message_timer = 999.0
            self._play_sfx("clear")
        else:
            remain = self.total_collectibles - collected
            self.message_text = f"Collect {remain} more to clear!"
            self.message_timer = 1.0

    def _update_camera(self, dt: float) -> None:
        target = self.player.rect.centerx - SCREEN_W * 0.37
        target = max(0.0, min(target, self.world_width - SCREEN_W))
        self.camera_x += (target - self.camera_x) * min(1.0, dt * 8.0)

    def _draw_background(self) -> None:
        top = pygame.Color(173, 234, 255)
        mid = pygame.Color(130, 210, 248)
        bottom = pygame.Color(197, 242, 255)

        for y in range(SCREEN_H):
            t = y / SCREEN_H
            if t < 0.55:
                u = t / 0.55
                r = int(top.r * (1 - u) + mid.r * u)
                g = int(top.g * (1 - u) + mid.g * u)
                b = int(top.b * (1 - u) + mid.b * u)
            else:
                u = (t - 0.55) / 0.45
                r = int(mid.r * (1 - u) + bottom.r * u)
                g = int(mid.g * (1 - u) + bottom.g * u)
                b = int(mid.b * (1 - u) + bottom.b * u)
            pygame.draw.line(self.screen, (r, g, b), (0, y), (SCREEN_W, y))

        parallax = self.camera_x * 0.25
        for i in range(10):
            base_x = i * 250 - (parallax % 250)
            peak = 260 + (i % 3) * 38
            points = [(base_x - 120, SCREEN_H), (base_x + 90, peak), (base_x + 320, SCREEN_H)]
            color = (196 - i % 2 * 16, 236 - i % 2 * 10, 251)
            pygame.draw.polygon(self.screen, color, points)

        # Aurora ribbons
        t = pygame.time.get_ticks() * 0.0012
        for row in range(3):
            y = 100 + row * 52
            points = []
            for x in range(0, SCREEN_W + 40, 32):
                wave = math.sin(x * 0.008 + t + row) * (12 + row * 3)
                points.append((x, y + wave))
            color = (190, 255 - row * 15, 245)
            pygame.draw.lines(self.screen, color, False, points, 3)

    def _draw_world(self) -> None:
        self._draw_background()

        for deco in self.decorations:
            screen_x = deco.x - self.camera_x * deco.parallax
            if screen_x + deco.surface.get_width() < -40 or screen_x > SCREEN_W + 40:
                continue
            self.screen.blit(deco.surface, (screen_x, deco.y))

        for platform in self.platforms:
            x = platform.rect.x - self.camera_x
            if x + platform.rect.width < -20 or x > SCREEN_W + 20:
                continue
            self.screen.blit(platform.surface, (x, platform.rect.y))

        goal_x = self.goal_rect.x - self.camera_x
        self.screen.blit(self.goal_surface, (goal_x, self.goal_rect.y))

        elapsed = pygame.time.get_ticks() * 0.001
        for item in self.collectibles:
            if item.picked:
                continue
            bob = math.sin(elapsed * 3.0 + item.phase) * 5.5
            self.screen.blit(item.surface, (item.rect.x - self.camera_x, item.rect.y + bob))

        for enemy in self.enemies:
            if not enemy.alive:
                continue
            image = enemy.current_frame()
            if enemy.vx < 0:
                image = pygame.transform.flip(image, True, False)
            self.screen.blit(image, (enemy.rect.x - self.camera_x, enemy.rect.y - 6))

        blink = self.player.invincible > 0 and int(pygame.time.get_ticks() * 0.02) % 2 == 0
        if not blink:
            image = self.player.current_frame(celebrate=self.win)
            self.screen.blit(image, (self.player.rect.x - self.camera_x - 12, self.player.rect.y - 14))

        # Ice form aura and attack flash
        if self.player.ice_form_timer > 0.0:
            aura_r = 28 + int(abs(math.sin(pygame.time.get_ticks() * 0.012)) * 6)
            aura = pygame.Surface((aura_r * 2 + 10, aura_r * 2 + 10), pygame.SRCALPHA)
            pygame.draw.circle(aura, (150, 235, 255, 80), (aura_r + 5, aura_r + 5), aura_r)
            self.screen.blit(
                aura,
                (
                    self.player.rect.centerx - self.camera_x - aura_r - 5,
                    self.player.rect.centery - aura_r - 12,
                ),
            )

        attack_rect = self.player.ice_attack_rect()
        if attack_rect is not None:
            fx = pygame.Surface((attack_rect.width, attack_rect.height), pygame.SRCALPHA)
            pygame.draw.ellipse(fx, (180, 245, 255, 105), fx.get_rect(), 0)
            pygame.draw.ellipse(fx, (80, 220, 250, 170), fx.get_rect(), 3)
            self.screen.blit(fx, (attack_rect.x - self.camera_x, attack_rect.y))

    def _draw_ui(self) -> None:
        collected = sum(1 for item in self.collectibles if item.picked and item.counts_for_goal)
        hud_text = f"SCORE {self.score:04d}   STARS {collected}/{self.total_collectibles}"
        self.screen.blit(self.font.render(hud_text, True, (20, 59, 89)), (24, 22))
        mode_text = f"MODE {self.difficulty['label']}"
        self.screen.blit(self.font_small.render(mode_text, True, (20, 59, 89)), (24, 56))
        if self.player.double_jump_unlocked:
            self.screen.blit(self.font_small.render("DOUBLE JUMP", True, (20, 59, 89)), (24, 82))
        ice_text = "ICE ATTACK READY [X]"
        ice_color = (17, 108, 148)
        if self.player.ice_cooldown > 0.0:
            ice_text = f"ICE ATTACK {self.player.ice_cooldown:0.1f}s"
            ice_color = (80, 126, 150)
        self.screen.blit(self.font_small.render(ice_text, True, ice_color), (24, 108))
        form_text = "ICE FORM [I]"
        form_color = (17, 108, 148)
        if self.player.ice_form_timer > 0.0:
            form_text = f"ICE FORM {self.player.ice_form_timer:0.1f}s"
            form_color = (60, 160, 192)
        self.screen.blit(self.font_small.render(form_text, True, form_color), (24, 132))

        for i in range(self.lives):
            x = 24 + i * 46
            pygame.draw.circle(self.screen, (255, 91, 125), (x + 20, 74), 16)
            pygame.draw.circle(self.screen, (255, 128, 156), (x + 13, 67), 9)
            pygame.draw.circle(self.screen, (255, 128, 156), (x + 27, 67), 9)

        if self.message_timer > 0.0:
            msg = self.font_small.render(self.message_text, True, (18, 71, 116))
            bg = pygame.Surface((msg.get_width() + 26, msg.get_height() + 14), pygame.SRCALPHA)
            bg.fill((235, 251, 255, 190))
            x = (SCREEN_W - bg.get_width()) // 2
            y = 90
            self.screen.blit(bg, (x, y))
            self.screen.blit(msg, (x + 13, y + 7))

        if self.win:
            text = self.font.render("CLEAR! Congratulations!", True, (16, 90, 125))
            sub = self.font_small.render("Press R to retry", True, (16, 90, 125))
            panel = pygame.Surface((text.get_width() + 80, 140), pygame.SRCALPHA)
            panel.fill((235, 252, 255, 218))
            px = (SCREEN_W - panel.get_width()) // 2
            py = 220
            self.screen.blit(panel, (px, py))
            self.screen.blit(text, (px + 40, py + 35))
            self.screen.blit(sub, (px + 40, py + 82))

    def _draw_mode_select(self) -> None:
        self._draw_background()
        overlay = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        overlay.fill((225, 245, 255, 120))
        self.screen.blit(overlay, (0, 0))

        title = self.font_title.render("Choose Your Mode", True, (16, 90, 125))
        self.screen.blit(title, ((SCREEN_W - title.get_width()) // 2, 92))

        box_w = 340
        box_h = 140
        gap = 34
        total_w = box_w * 3 + gap * 2
        start_x = (SCREEN_W - total_w) // 2
        y = 240

        for i, key in enumerate(DIFFICULTY_OPTIONS):
            setting = DIFFICULTY_SETTINGS[key]
            x = start_x + i * (box_w + gap)
            selected = i == self.mode_menu_index
            card = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
            card.fill((239, 252, 255, 238 if selected else 198))
            border_color = (41, 153, 196) if selected else (111, 180, 209)
            self.screen.blit(card, (x, y))
            pygame.draw.rect(self.screen, border_color, (x, y, box_w, box_h), 4 if selected else 2, border_radius=16)

            label = self.font_mode.render(setting["label"], True, (17, 100, 138))
            desc = self.font_mode_desc.render(setting["description"], True, (26, 104, 137))
            lives = self.font_mode_desc.render(f"Starting Lives {setting['start_lives']}", True, (26, 104, 137))
            self.screen.blit(label, (x + 18, y + 20))
            self.screen.blit(desc, (x + 18, y + 62))
            self.screen.blit(lives, (x + 18, y + 94))

        info = self.font_small.render("Use Left/Right to choose, Enter to start", True, (19, 88, 120))
        sound_hint = self.font_small.render("M: Audio ON/OFF", True, (19, 88, 120))
        self.screen.blit(info, ((SCREEN_W - info.get_width()) // 2, 460))
        self.screen.blit(sound_hint, ((SCREEN_W - sound_hint.get_width()) // 2, 492))
        pygame.display.flip()

    def update(self, dt: float, keys: pygame.key.ScancodeWrapper) -> None:
        if self.win:
            return

        moving = 0.0
        if keys[pygame.K_LEFT] or keys[pygame.K_a]:
            moving -= 1.0
        if keys[pygame.K_RIGHT] or keys[pygame.K_d]:
            moving += 1.0

        jumped = self.player.update(dt, moving, self.platforms)
        if jumped:
            self._play_sfx("jump")
        self._update_checkpoint()

        if self.player.rect.top > SCREEN_H + 260:
            self.lives -= 1
            self._play_sfx("hurt")
            if self.lives <= 0:
                self._restart_stage()
            else:
                self._respawn()

        self._collect_items()
        self._update_enemies(dt)
        self._update_goal()
        self._update_camera(dt)
        self.message_timer = max(0.0, self.message_timer - dt)

    def draw(self) -> None:
        self._draw_world()
        self._draw_ui()
        pygame.display.flip()

    def run(self, smoke_frames: int | None = None) -> int:
        running = True
        frames = 0

        while running:
            dt = self.clock.tick(FPS) / 1000.0
            if dt > 0.05:
                dt = 0.05

            jump_pressed = False
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN:
                    if self.game_state == "mode_select":
                        if event.key in (pygame.K_LEFT, pygame.K_a, pygame.K_UP, pygame.K_w):
                            self.mode_menu_index = (self.mode_menu_index - 1) % len(DIFFICULTY_OPTIONS)
                        elif event.key in (pygame.K_RIGHT, pygame.K_d, pygame.K_DOWN, pygame.K_s):
                            self.mode_menu_index = (self.mode_menu_index + 1) % len(DIFFICULTY_OPTIONS)
                        elif event.key in (pygame.K_RETURN, pygame.K_SPACE):
                            selected = DIFFICULTY_OPTIONS[self.mode_menu_index]
                            self._set_difficulty(selected)
                            self._build_world()
                            self.game_state = "playing"
                            self.message_text = f"Start in {self.difficulty['label']} mode!"
                            self.message_timer = 1.4
                            self._play_sfx("pickup")
                        elif event.key == pygame.K_m:
                            self._toggle_mute()
                    else:
                        if event.key in (pygame.K_SPACE, pygame.K_w, pygame.K_UP, pygame.K_z):
                            jump_pressed = True
                        elif event.key in (pygame.K_x, pygame.K_c, pygame.K_f):
                            self._trigger_ice_attack()
                        elif event.key == pygame.K_i:
                            self._trigger_ice_form()
                        elif event.key == pygame.K_r:
                            self._restart_stage()
                        elif event.key == pygame.K_m:
                            self._toggle_mute()

            if self.game_state == "mode_select":
                self._draw_mode_select()
            else:
                if jump_pressed:
                    self.player.queue_jump()

                keys = pygame.key.get_pressed()
                self.update(dt, keys)
                self.draw()

            frames += 1
            if smoke_frames is not None and frames >= smoke_frames:
                break

        pygame.quit()
        return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Ice Kingdom Penguin side-scrolling action game")
    parser.add_argument("--headless-smoke-test", action="store_true", help="Run short non-interactive smoke test and exit")
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    if args.headless_smoke_test:
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

    root = Path(__file__).resolve().parent
    game = IcePenguinGame(root / "asset", headless=args.headless_smoke_test)
    return game.run(smoke_frames=120 if args.headless_smoke_test else None)


if __name__ == "__main__":
    sys.exit(main())
